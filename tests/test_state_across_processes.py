"""The run state is one JSON file that the app, a terminal and the scheduled task all change. Each of them here is a
real process with a fresh interpreter, so nothing but the file system holds them apart."""
import contextlib
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
import requests
from urllib3.exceptions import MaxRetryError, NewConnectionError

import outreach
from jobwatcher import discovery, openlists, outreach_app, server, tracked
from jobwatcher.base import load_json, save_json

TESTS = Path(__file__).resolve().parent
START = """
import os, sys, time
sys.path[:0] = [{tests!r}, {root!r}]
from fixture_isolation import isolate_test_process
isolate_test_process()
from jobwatcher import tracked
from jobwatcher.base import STATE_PATH, BASE, dt, load_json, save_json
from jobwatcher.server import Files
def go():
    (BASE / ("ready" + sys.argv[1])).write_text("")
    while not (BASE / "go").exists():
        time.sleep(0.001)
"""
APP = """
files, seen = Files(), 0
go()
for i in range(40):
    with files.edit_state() as state:
        board = state.get("explore", {}).get("next_board", 0)
        assert board >= seen, f"a scan's results went back from {seen} to {board}"
        seen = board
        state.setdefault("app", {})[sys.argv[1] + "." + str(i)] = 1
"""
SCAN = """
cfg = {}
state = tracked.load_state(cfg, excel_edits=False)
go()
for i in range(40):
    state["explore"] = {"next_board": i}
    state["companies"] = {str(n): {"result": "OK"} for n in range(300)}
    tracked.save_state(cfg, state, since=dt.datetime.now(dt.timezone.utc))
    saved = load_json(STATE_PATH, {})["explore"]["next_board"]
    assert saved == i, f"the app put {saved} back over {i}"
"""
HOLD = """
with tracked.STATE_EDIT_LOCK:
    go()
    {end}
"""


def start(home, number, code):
    (home / "my_settings.toml").touch()
    text = START.format(tests=str(TESTS), root=str(TESTS.parent)) + code
    return subprocess.Popen([sys.executable, "-c", text, str(number)], cwd=home,
                            env={**os.environ, "JOBWATCHER_HOME": str(home)}, stderr=subprocess.PIPE, text=True)


def release(home, processes):
    deadline = time.monotonic() + 60
    while len(list(home.glob("ready*"))) < len(processes):
        assert time.monotonic() < deadline and all(p.poll() is None for p in processes), \
            [p.stderr.read() for p in processes if p.poll() is not None]
        time.sleep(0.01)
    (home / "go").write_text("")


def finish(processes):
    for p in processes:
        _, error = p.communicate(timeout=120)
        assert p.returncode == 0, error


def test_two_apps_keep_each_others_changes(tmp_path):
    apps = [start(tmp_path, n, APP) for n in range(3)]
    release(tmp_path, apps)
    finish(apps)
    saved = json.loads((tmp_path / "job_watcher_state.json").read_text(encoding="utf-8"))
    assert len(saved["app"]) == 120


def test_opening_jobs_never_undoes_a_scan_in_another_process(tmp_path):
    """The app read the state, a scan saved its results, and the app wrote the old state over them: the companies
    found, the place in the open list and the searches used this month were gone."""
    both = [start(tmp_path, 1, APP), start(tmp_path, 2, SCAN)]
    release(tmp_path, both)
    finish(both)
    saved = json.loads((tmp_path / "job_watcher_state.json").read_text(encoding="utf-8"))
    assert saved["explore"] == {"next_board": 39} and len(saved["companies"]) == 300


def test_a_killed_process_leaves_nothing_locked(tmp_path, monkeypatch):
    holder = start(tmp_path, 1, HOLD.format(end="os._exit(0)"))
    release(tmp_path, [holder])
    finish([holder])
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    began = time.monotonic()
    with tracked.STATE_EDIT_LOCK:
        pass
    assert time.monotonic() - began < 5


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A Pathfinder folder of this process, with a state, and little patience."""
    path = tmp_path / "job_watcher_state.json"
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    for module in (tracked, server, discovery, outreach_app):
        monkeypatch.setattr(module, "STATE_PATH", path)
    monkeypatch.setattr(tracked.StateEditLock, "PATIENCE", 0.1)
    monkeypatch.setattr(tracked.StateEditLock, "NO_FILE_PATIENCE", 0.05)
    save_json(path, {"explore": {"next_board": 1}, "site_candidates": {"https://x.example": "2026-12-01"}})
    return tmp_path


def read(folder):
    return json.loads((folder / "job_watcher_state.json").read_text(encoding="utf-8"))


def waiting(folder):
    return sorted(folder.glob("job_watcher_state.waiting-*.json"))


def run(board, **more):
    """A scan: it reads the state, changes it, and saves it."""
    cfg = {"postings_db": "postings.db"}
    state = tracked.load_state(cfg, excel_edits=False)
    state.update(explore={"next_board": board}, **more)
    tracked.save_state(cfg, state, since=dt.datetime.now(dt.timezone.utc))


def spend(n, section="hunter", month="2026-12", close=True):
    meter = tracked.Meter(section)
    meter.add(month, n)
    if close:
        meter.close()
    return meter


def see_jobs(when="now"):
    with server.Files().edit_state() as state:
        state["jobs_last_seen"] = when


@pytest.fixture(params=["kept by another process", "no lock file"])
def blocked(request, folder):
    """Nobody here can own the state. Returns what ends that."""
    place = folder / ".app_window"
    if request.param == "no lock file":
        place.write_text("a file where the folder should be")
        return place.unlink
    place.mkdir()
    lock = tracked.RunLock(place / "run-state.lock")
    assert lock.acquire()
    return lock.release


def test_nobody_saves_without_owning_the_state(folder, blocked, monkeypatch):
    before = read(folder)
    with pytest.raises(tracked.Busy):
        see_jobs()
    with pytest.raises(tracked.Busy):
        discovery.dismiss_site_candidate("https://x.example")
    with pytest.raises(tracked.Busy):
        discovery.add_company({}, "https://jobs.lever.co/acme")
    run(2)
    spend(4)
    spend(3, "search")
    assert read(folder) == before and not tracked.STATE_EDIT_LOCK.threads.locked()
    assert len(waiting(folder)) == 3
    # Whoever reads sees all of it. The screens and the monthly limits of Hunter looked at the old count.
    for seen in (server.Files().state(), tracked.saved_state()):
        assert seen["explore"] == {"next_board": 2} and seen["hunter"]["credits_by_month"] == {"2026-12": 4}
    with monkeypatch.context() as m:
        m.setattr(outreach_app.dt, "datetime", type("Then", (dt.datetime,), {
            "now": classmethod(lambda cls, tz=None: cls(2026, 12, 15, 12, tzinfo=tz))}))
        m.setattr(outreach_app, "_cache", dict)
        assert outreach_app.credits({"outreach": {"monthly_hunter_credit_limit": 5, "find_after_runs": False}})["left"] == 1
    blocked()
    see_jobs()  # whoever owns it next puts both in first
    after = read(folder)
    assert after["explore"] == {"next_board": 2} and after["jobs_last_seen"] == "now"
    assert after["hunter"]["credits_by_month"] == {"2026-12": 4} and waiting(folder) == []
    assert after["search"]["queries_by_month"] == {"2026-12": 3}


def test_an_owner_that_was_suspended_cannot_undo_a_scan(tmp_path, folder):
    """It read the state, was put to sleep, and saves its old copy long after the scan ended."""
    owner = start(tmp_path, 1, """
with Files().edit_state() as state:
    go()
    while not (BASE / "wake").exists():
        time.sleep(0.01)
    state["jobs_last_seen"] = "by the owner"
""")
    release(tmp_path, [owner])
    run(7, last_run="x")
    assert read(folder)["explore"] == {"next_board": 1}
    (tmp_path / "wake").write_text("")
    finish([owner])
    assert read(folder)["explore"] == {"next_board": 1}  # the old copy, with the scan still waiting beside it
    with tracked.STATE_EDIT_LOCK:
        pass
    after = read(folder)
    assert (after["explore"], after["jobs_last_seen"], after["last_run"]) == ({"next_board": 7}, "by the owner", "x")


def test_the_next_run_builds_on_what_waits(folder, blocked):
    """Also while nobody can own the state, and without a pile of files."""
    for board in (2, 3, 4):
        assert tracked.load_state({}, excel_edits=False)["explore"] == {"next_board": max(1, board - 1)}
        run(board)
        assert len(waiting(folder)) == 1
    blocked()
    run(5)
    assert read(folder)["explore"] == {"next_board": 5} and waiting(folder) == []


def test_killed_before_the_file_is_deleted_it_does_not_go_in_twice(folder, blocked, monkeypatch):
    run(2)
    blocked()
    with monkeypatch.context() as m:
        m.setattr(tracked, "_delete", lambda files: None)
        see_jobs("first")
        assert len(waiting(folder)) == 1 and read(folder)["explore"] == {"next_board": 2}
        run(3)  # newer than the file that is still there
    see_jobs("second")
    assert read(folder)["explore"] == {"next_board": 3} and waiting(folder) == []


def test_killed_before_it_is_saved_it_still_waits(folder, blocked, monkeypatch):
    run(2)
    blocked()
    with monkeypatch.context() as m:
        m.setattr(tracked, "save_json", lambda *args: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            see_jobs()
    assert read(folder)["explore"] == {"next_board": 1} and len(waiting(folder)) == 1
    see_jobs()
    assert read(folder)["explore"] == {"next_board": 2}


def test_a_state_file_that_cannot_be_replaced_does_not_lose_a_run(folder, monkeypatch):
    real = tracked.save_json

    def locked(path, data):
        if path.name == "job_watcher_state.json":
            raise PermissionError(13, "open in another program")
        real(path, data)
    with monkeypatch.context() as m:
        m.setattr(tracked, "save_json", locked)
        run(2)
    assert read(folder)["explore"] == {"next_board": 1}
    see_jobs()
    assert read(folder)["explore"] == {"next_board": 2}


def test_a_run_that_cannot_be_kept_anywhere_says_so(folder, blocked, monkeypatch):
    monkeypatch.setattr(tracked, "save_json", lambda *args: (_ for _ in ()).throw(OSError(28, "No space left")))
    with pytest.raises(OSError):
        run(2)


@pytest.mark.parametrize("section", ["hunter", "search"])
def test_a_run_never_lowers_a_count(folder, blocked, section):
    """The app, or another process, paid while the run worked from the number that it had loaded."""
    field = tracked.COUNTS[section]
    save_json(folder / "job_watcher_state.json", {section: {field: {"2026-11": 9, "2026-12": 3}}})
    state = tracked.load_state({}, excel_edits=False)
    spend(2, section)
    tracked.save_discovery(state)
    tracked.save_state({"postings_db": "postings.db"}, state, since=dt.datetime.now(dt.timezone.utc))
    for _ in range(2):
        assert tracked.saved_state()[section][field] == {"2026-11": 9, "2026-12": 5}
    blocked()
    for _ in range(2):
        see_jobs()
        assert read(folder)[section][field] == {"2026-11": 9, "2026-12": 5}


def test_credits_of_several_processes_add_up(tmp_path, folder):
    """Each saved the total that it knew, and the highest one won."""
    spenders = [start(tmp_path, n, """
go()
for i in range(30):
    meter = tracked.Meter("hunter")
    meter.add("2026-12", 0.5)
    meter.close()
""") for n in range(3)]
    release(tmp_path, spenders)
    finish(spenders)
    see_jobs()
    assert read(folder)["hunter"]["credits_by_month"] == {"2026-12": 45} and waiting(folder) == []


def test_a_process_killed_after_paying_has_counted_it_once(tmp_path, folder):
    payer = start(tmp_path, 1, """
tracked.Meter("search").add("2026-12", 3)
go()
os._exit(0)
""")
    release(tmp_path, [payer])
    finish([payer])
    for _ in range(3):
        see_jobs()
        assert read(folder)["search"]["queries_by_month"] == {"2026-12": 3} == tracked.saved_state()["search"]["queries_by_month"]
    os.utime(waiting(folder)[0], (1, 1))  # nobody can know that its process is gone, so it stays for a month
    for _ in range(3):
        see_jobs()
        assert read(folder)["search"]["queries_by_month"] == {"2026-12": 3}
    assert waiting(folder) == []


def test_a_count_goes_on_after_it_was_put_in(folder):
    """The app puts in what a run has noted so far, while that run goes on. A refused search is taken back."""
    meter = spend(1, "search", close=False)
    for total, step in ((2, 1), (1, -1), (3, 2)):
        meter.add("2026-12", step)
        see_jobs()
        assert read(folder)["search"]["queries_by_month"] == {"2026-12": total}
    meter.close()
    assert read(folder)["search"]["queries_by_month"] == {"2026-12": 3} and waiting(folder) == []


@pytest.mark.parametrize("save", ["before", "after"])
def test_killed_while_a_count_is_put_in_it_counts_once(tmp_path, folder, save):
    lock = tracked.RunLock(folder / ".app_window" / "run-state.lock")
    (folder / ".app_window").mkdir()
    with lock:
        run(2)
        spend(4)
    dies = start(tmp_path, 1, {
        "before": "tracked.save_json = lambda *a: os._exit(0)", "after": "tracked._delete = lambda files: os._exit(0)",
    }[save] + "\ngo()\nwith tracked.STATE_EDIT_LOCK:\n    pass\nos._exit(5)")
    release(tmp_path, [dies])
    finish([dies])
    assert len(waiting(folder)) == 2
    for _ in range(2):
        see_jobs()
        assert read(folder)["hunter"]["credits_by_month"] == {"2026-12": 4} and read(folder)["explore"] == {"next_board": 2}
    assert waiting(folder) == []


def test_a_search_that_cannot_be_counted_is_not_sent(folder, monkeypatch):
    monkeypatch.setattr(tracked, "save_json", lambda *args: (_ for _ in ()).throw(OSError(28, "No space left")))
    monkeypatch.setattr(discovery, "search_page", lambda *args: pytest.fail("it was paid for"))
    with discovery.counted_searches():
        with pytest.raises(discovery.SearchError, match="note the search"):
            discovery.paid_search("2026-12", 100, "serper", "key", "query", 1, "day")
        assert discovery._meter.months == {}
    hunter = a_hunter()
    monkeypatch.setattr(hunter, "_get", lambda *args: pytest.fail("it was paid for"))
    with pytest.raises(outreach.OutreachError, match="note the credit"):
        hunter.verify("a@b.example")
    assert hunter.used == {}


def a_hunter(limit=10):
    return outreach.Hunter("key", tracked.saved_state(), limit, dt.datetime(2026, 12, 15, 12, tzinfo=dt.timezone.utc),
                           tracked.Meter("hunter"))


def reply(status, body):
    r = requests.Response()
    r.status_code, r._content = status, body
    return r


NOT_SENT = requests.ConnectionError(MaxRetryError(None, "/", NewConnectionError(None, "refused")))
ANSWERS = [  # what came back, and whether it may have been charged
    (requests.ReadTimeout("no answer"), True), (requests.ConnectionError("reset while reading"), True),
    (reply(200, b"<html>"), True), (reply(502, b"bad gateway"), True), (reply(502, b"{}"), True),
    (requests.ConnectTimeout("nobody there"), False), (NOT_SENT, False),
    (requests.exceptions.SSLError("CERTIFICATE_VERIFY_FAILED"), False),
    (reply(401, b"{}"), False), (reply(402, b"{}"), False), (reply(429, b"{}"), False),
]


@pytest.mark.parametrize("answer, charged", ANSWERS)
@pytest.mark.parametrize("service", ["serper", "hunter"])
def test_only_a_refusal_gives_a_paid_request_back(folder, monkeypatch, service, answer, charged):
    """A timeout after the request went out, or an answer that makes no sense, says nothing about the bill."""
    noted = []

    def send(*args, **kwargs):
        noted.append({s: tracked.saved_state().get(s, {}).get(f) for s, f in tracked.COUNTS.items()})
        if isinstance(answer, Exception):
            raise answer
        return answer

    if service == "serper":
        monkeypatch.setattr(requests.Session, "request", send)
        with discovery.counted_searches(), pytest.raises(discovery.SearchError) as problem:
            discovery.paid_search("2026-12", 10, "serper", "key", "query", 1, "day")
        section, n = "search", 1
        assert problem.value.sent is charged
    else:
        monkeypatch.setattr(requests, "get", send)
        hunter, section, n = a_hunter(), "hunter", 1
        try:
            hunter.domain_search(domain="b.example")
        except outreach.OutreachError as problem:
            assert problem.sent is charged
        hunter.meter.close()
        assert hunter.used["2026-12"] == charged
    assert noted == [{"search": None, "hunter": None, section: {"2026-12": n}}]  # before it went out
    assert tracked.saved_state()[section][tracked.COUNTS[section]] == {"2026-12": n * charged}


@pytest.mark.parametrize("later, charged", [
    (requests.ConnectTimeout("nobody there"), 0.5), (reply(429, b"{}"), 0.5), (reply(401, b"{}"), 0.5),
    (requests.ReadTimeout("no answer"), 0.5), (reply(500, b"{}"), 0.5), (reply(503, b"<html>"), 0.5),
    (reply(200, b"<html>"), 0.5), (reply(200, b'{"data": {"status": "valid"}}'), 0.5)])
def test_a_refusal_after_hunter_accepted_the_check_gives_nothing_back(folder, monkeypatch, later, charged):
    """It said that the check is running (202). That a later question was refused doesn't make the check free."""
    answers = iter([reply(202, b"{}"), later])

    def send(*args, **kwargs):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(requests, "get", send)
    monkeypatch.setattr(outreach.time, "sleep", lambda seconds: None)
    hunter = a_hunter()
    with contextlib.suppress(outreach.OutreachError):
        hunter.verify("a@b.example")
    hunter.meter.close()
    assert next(answers, None) is None and hunter.used["2026-12"] == charged
    assert tracked.saved_state()["hunter"]["credits_by_month"] == {"2026-12": charged}


DAMAGED_COUNTS = ['{"kind": "count", "section": "search", "mon', "", '{"kind": "count"}',
                  '{"kind": "count", "section": "search", "months": {"2026-12": 1, "2026-11": -1}}']


@pytest.mark.parametrize("damage", DAMAGED_COUNTS)
def test_a_damaged_count_stops_paying_and_nothing_else(folder, monkeypatch, damage):
    """What it held isn't known. Saving goes on, and the message says which file it is."""
    other = spend(1, "search", close=False).file
    whole = other.read_text(encoding="utf-8")
    other.write_text(damage, encoding="utf-8")
    sent = []
    monkeypatch.setattr(discovery, "search_page", lambda *args: sent.append(1))
    with discovery.counted_searches():
        with pytest.raises(discovery.SearchError, match=re.escape(other.name)):
            discovery.paid_search("2026-12", 5, "serper")
    run(3)
    see_jobs()
    assert sent == [] and read(folder)["explore"] == {"next_board": 3} and other.read_text(encoding="utf-8") == damage
    other.write_text(whole, encoding="utf-8")
    assert tracked.saved_state()["search"]["queries_by_month"]["2026-12"] == 1


@pytest.mark.parametrize("left", [-1, 8, 0])
@pytest.mark.parametrize("replaced_by", ["a waiting run", "a run", "part of a run", "a company that you add", "a waiting part of a run"])
def test_a_damaged_state_never_starts_the_count_over(folder, monkeypatch, replaced_by, left):
    """Only so many characters of it were left. Whoever replaced it began the month at 0, and the limit was free again."""
    path = folder / "job_watcher_state.json"
    spend(1, "search")
    spend(2.5)
    killed = spend(1, "search", month="2026-11", close=False).file  # its process is gone, and its file stays for a month
    see_jobs()
    damaged = path.read_text(encoding="utf-8").rstrip()[:left]
    path.write_text(damaged, encoding="utf-8")
    fields = {"explore": {"next_board": 4}}
    if replaced_by == "a waiting run":
        tracked.keep_for_later("run", state={"companies": {}, "resolved": {}, **fields})
        assert killed.exists()
    elif replaced_by == "a run":
        run(4)
    elif replaced_by == "part of a run":
        tracked.save_discovery(fields)
    elif replaced_by == "a company that you add":
        tracked.keep_for_later("fields", fields=fields, gone=[])
        monkeypatch.setattr(discovery, "load_company_rows", lambda cfg: [])
        monkeypatch.setattr(discovery, "require_company_rows_saved", lambda cfg, rows: None)
        discovery.add_company({}, "https://jobs.lever.co/acme")
    else:
        tracked.keep_for_later("fields", fields=fields, gone=[])
    with tracked.STATE_EDIT_LOCK:
        pass
    sent = []
    monkeypatch.setattr(discovery, "search_page", lambda *args: sent.append(1))
    with discovery.counted_searches(), pytest.raises(discovery.SearchError, match="used up"):
        discovery.paid_search("2026-12", 1, "serper")
    assert sent == []
    assert [f.read_text(encoding="utf-8") for f in folder.glob("*.damaged-*.json")] == [damaged]
    seen = tracked.saved_state()
    assert seen["explore"] == {"next_board": 4}
    assert seen["search"]["queries_by_month"] == {"2026-11": 1, "2026-12": 1}  # and the one that is still there, once
    assert seen["hunter"]["credits_by_month"] == {"2026-12": 2.5}


def test_the_copy_of_the_counts_is_only_read_when_the_state_is_damaged(folder):
    """You can put an older state back. And a damaged copy is made again with the next count."""
    spend(5)
    copy = folder / ".app_window" / "paid-counts.json"
    save_json(folder / "job_watcher_state.json", {"hunter": {"credits_by_month": {"2026-12": 2}}})
    assert tracked.saved_state()["hunter"]["credits_by_month"] == {"2026-12": 2}
    for damage in ("{", '{"hunter": 3}'):
        copy.write_text(damage, encoding="utf-8")
        assert tracked._read(folder / "job_watcher_state.json") == ({"hunter": {"credits_by_month": {"2026-12": 2}}}, None)
    spend(1)
    assert json.loads(copy.read_text(encoding="utf-8"))["hunter"] == {"credits_by_month": {"2026-12": 3}}


@pytest.mark.parametrize("copy", ["none", "damaged"])
@pytest.mark.parametrize("writer", ["run", "waiting run", "company", "discovery", "credits", "nobody"])
def test_a_count_that_is_lost_stays_lost_for_its_month(folder, monkeypatch, writer, copy):
    """The state is damaged, and so is the copy of the counts, or there is none yet. Nobody can know then what is left of
    this month's limits. The new state said 0, and every limit was free again."""
    path, month = folder / "job_watcher_state.json", dt.datetime.now().astimezone().strftime("%Y-%m")
    counts = folder / ".app_window" / "paid-counts.json"
    spend(1, "search", month=month)
    spend(1, month=month)
    sent = []
    monkeypatch.setattr(discovery, "search_page", lambda *args: sent.append(1))
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: sent.append(1))
    monkeypatch.setattr(discovery, "load_company_rows", lambda cfg: [])
    monkeypatch.setattr(discovery, "require_company_rows_saved", lambda cfg, rows: None)
    write = {"run": lambda: run(8), "waiting run": see_jobs, "company": lambda: discovery.add_company({}, "https://jobs.lever.co/acme"),
             "discovery": lambda: tracked.save_discovery({**tracked.saved_state(), "explore": {"next_board": 8}}),
             "credits": lambda: spend(0.5, month="2026-12"), "nobody": lambda: None}[writer]
    if writer == "waiting run":
        tracked.keep_for_later("run", state={"companies": {}, "resolved": {}, "explore": {"next_board": 7}})
    path.write_bytes(path.read_bytes()[:8])
    counts.write_text("{", encoding="utf-8") if copy == "damaged" else counts.unlink()
    for _ in range(2):  # and after one more save
        write()
        with discovery.counted_searches(), pytest.raises(discovery.SearchError, match="lost with a damaged file"):
            discovery.paid_search(month, 50, "serper")
        hunter = outreach.Hunter("key", tracked.saved_state(), 50, dt.datetime.now(dt.timezone.utc), tracked.Meter("hunter"))
        with pytest.raises(outreach.OutreachError, match="lost with a damaged file"):
            hunter.verify("a@b.example")
        run(9)
    path.write_bytes(path.read_bytes()[:8])  # damaged once more: the copy knows it too
    assert tracked.saved_state()[tracked.LOST] == month and sent == []
    with discovery.counted_searches():
        discovery.paid_search("2099-01", 50, "serper")  # another month has a count of its own
    assert sent == [1]


@pytest.mark.parametrize("name", ["SERPER_API_KEY", "BRAVE_API_KEY"])
def test_checking_a_search_key_counts_and_stays_under_the_limit(folder, monkeypatch, name):
    """It used one search that nobody counted, also with the limit at 0."""
    from jobwatcher import keys
    monkeypatch.setenv(name, "key")
    month = dt.datetime.now().astimezone().strftime("%Y-%m")
    answers, sent = [], []

    def send(*args, **kwargs):
        sent.append(1)
        answer = answers.pop()
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(requests, "get", send)
    monkeypatch.setattr(requests, "post", send)
    counted = []
    for answer, ok in ((reply(200, b"{}"), True), (reply(401, b"{}"), False), (requests.ReadTimeout(), False),
                       (requests.ConnectTimeout(), False)):
        answers.append(answer)
        assert keys.test_key(name, {"search": {"monthly_query_limit": 3}})[0] is ok
        counted.append(tracked.saved_state()["search"]["queries_by_month"][month])
    assert counted == [1, 1, 2, 2] and len(sent) == 4 and waiting(folder) == []
    for limit in (2, 0):
        ok, why = keys.test_key(name, {"search": {"monthly_query_limit": limit}})
        assert not ok and "limit is used up" in why
    spend(1, "search", close=False).file.write_text("{", encoding="utf-8")
    ok, why = keys.test_key(name, {"search": {"monthly_query_limit": 9}})
    assert not ok and "isn't known" in why and len(sent) == 4


@pytest.mark.parametrize("trouble", ["another count", "the state"])
def test_nothing_is_paid_for_while_nobody_knows_what_was_spent(folder, monkeypatch, trouble):
    """A count of another process that couldn't be read was left out, so there seemed to be room for one more.
    Reading and saving go on, and nothing of the count is lost."""
    other = spend(1, "search", close=False)
    state, real = folder / "job_watcher_state.json", tracked._read_steadily

    def read_steadily(file):
        if file == {"another count": other.file, "the state": state}.get(trouble):
            raise PermissionError(13, "open in another program")
        return real(file)
    sent, hunter = [], a_hunter()
    monkeypatch.setattr(discovery, "search_page", lambda *args: sent.append(1))
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: sent.append(1))
    with monkeypatch.context() as m, discovery.counted_searches():
        m.setattr(tracked, "_read_steadily", read_steadily)
        with pytest.raises(discovery.SearchError, match="isn't known"):
            discovery.paid_search("2026-12", 1, "serper")
        with pytest.raises(outreach.OutreachError, match="isn't known"):
            hunter.verify("a@b.example")
        assert sent == []
        if trouble == "another count":
            see_jobs()
    see_jobs("later")
    assert read(folder)["search"]["queries_by_month"] == {"2026-12": 1}
    with discovery.counted_searches():
        for limit in (1, 2):
            with contextlib.suppress(discovery.SearchError):
                discovery.paid_search("2026-12", limit, "serper")
    assert sent == [1]


@pytest.mark.parametrize("state, known", [({"explore": []}, True), ({"website_pages": 3, "site_candidates": None}, True),
                                          ({"search": {"queries_by_month": {"2026-12": -1}}}, False),
                                          ({"hunter": []}, False)])
def test_only_the_counts_decide_whether_something_can_be_paid(folder, monkeypatch, state, known):
    """Something odd elsewhere in the state says nothing about this month's searches."""
    sent = []
    monkeypatch.setattr(discovery, "search_page", lambda *args: sent.append(1))
    save_json(folder / "job_watcher_state.json", state)
    with discovery.counted_searches(), contextlib.nullcontext() if known else pytest.raises(discovery.SearchError, match="isn't known"):
        discovery.paid_search("2026-12", 5, "serper")
    assert len(sent) == known


def test_two_that_start_from_the_same_count_never_go_over_the_limit(folder, monkeypatch):
    sent = []
    monkeypatch.setattr(requests, "get", lambda *a, **k: (sent.append(1), reply(200, b'{"data": {"emails": [{}]}}'))[1])
    both = [a_hunter(limit=1), a_hunter(limit=1)]
    assert both[0].domain_search(domain="b.example")["emails"]
    with pytest.raises(outreach.OutreachError, match="used up"):
        both[1].domain_search(domain="b.example")
    assert sent == [1] and tracked.saved_state()["hunter"]["credits_by_month"] == {"2026-12": 1}
    monkeypatch.setattr(discovery, "search_page", lambda *args: sent.append(2))
    with discovery.counted_searches():
        discovery.paid_search("2026-12", 1, "serper")
        with pytest.raises(discovery.SearchError, match="used up"):
            discovery.paid_search("2026-12", 1, "serper")
    assert sent == [1, 2] and tracked.saved_state()["search"]["queries_by_month"] == {"2026-12": 1}


def test_processes_that_ask_at_once_stay_under_the_limit(tmp_path, folder):
    """Real processes, and far more that want a credit than there are."""
    asking = [start(tmp_path, n, """
meter, got = tracked.Meter("hunter"), 0
go()
for i in range(30):
    got += meter.reserve("2026-12", 1, 20)
meter.close()
(BASE / ("got" + sys.argv[1])).write_text(str(got))
""") for n in range(4)]
    release(tmp_path, asking)
    finish(asking)
    got = sum(int((tmp_path / f"got{n}").read_text()) for n in range(4))
    see_jobs()
    assert 0 < got <= 20 and read(folder)["hunter"]["credits_by_month"] == {"2026-12": got}


def test_killed_while_hunter_answers_it_counts(tmp_path, folder):
    """Hunter credits were noted after the answer."""
    dies = start(tmp_path, 1, """
import outreach, requests
requests.get = lambda *a, **k: os._exit(0)
hunter = outreach.Hunter("key", {}, 10, dt.datetime(2026, 12, 15, 12, tzinfo=dt.timezone.utc), tracked.Meter("hunter"))
go()
hunter.verify("a@b.example")
""")
    release(tmp_path, [dies])
    finish([dies])
    assert tracked.saved_state()["hunter"]["credits_by_month"] == {"2026-12": 0.5}


def test_what_a_run_found_is_kept_before_it_ends(folder, blocked):
    """save_discovery, in the middle of a run: it waits too, and the end of the run still counts more."""
    state = tracked.load_state({}, excel_edits=False)
    state.update(search={"queries_by_month": {"2026-12": 3}}, explore={"next_board": 2})
    del state["site_candidates"]
    tracked.save_discovery(state)
    assert read(folder)["explore"] == {"next_board": 1}
    state["explore"] = {"next_board": 3}
    tracked.save_state({"postings_db": "postings.db"}, state, since=dt.datetime.now(dt.timezone.utc))
    blocked()
    see_jobs()
    after = read(folder)
    assert after["explore"] == {"next_board": 3} and after["search"]["queries_by_month"] == {"2026-12": 3}
    assert "site_candidates" not in after and waiting(folder) == []


def test_a_run_killed_after_that_has_counted_its_searches(folder, blocked):
    state = tracked.load_state({}, excel_edits=False)
    state["search"] = {"queries_by_month": {"2026-12": 3}}
    tracked.save_discovery(state)
    assert tracked.load_state({}, excel_edits=False)["search"]["queries_by_month"] == {"2026-12": 3}


def test_a_file_that_stays_is_never_forgotten(folder, blocked, monkeypatch):
    """Only the ids of the last 50 were kept. With more after it, a file that couldn't be deleted went in again, and
    put the search count and the place in the open list back to what they were."""
    run(1, search={"queries_by_month": {"2026-12": 1}})
    for n in range(tracked.DONE_KEPT + 10):
        tracked.save_discovery({"explore": {"next_board": 1}, "search": {"queries_by_month": {"2026-12": 1}}})
    spend(4)
    blocked()
    stuck = waiting(folder)[0]
    unlink = Path.unlink

    def refuse(self, *args, **kw):
        if self == stuck:
            raise PermissionError(13, "open in another program")
        return unlink(self, *args, **kw)
    monkeypatch.setattr(Path, "unlink", refuse)
    for board in range(12, 15):
        run(board, search={"queries_by_month": {"2026-12": 9}})
        see_jobs()
        after = read(folder)
        assert after["explore"] == {"next_board": board} and after["search"]["queries_by_month"] == {"2026-12": 9}
        assert after["hunter"]["credits_by_month"] == {"2026-12": 4}
    assert waiting(folder) == [stuck] and len(after[tracked.DONE]) <= tracked.DONE_KEPT + 1
    monkeypatch.undo()


@pytest.mark.parametrize("text", [
    '{"kind": "fields", "fields": {"waiting_done": 17}, "gone": []}', '{"kind": "fields", "fields": {}, "gone": [[]]}',
    '{"kind": "fields", "fields": {"search": 3}, "gone": []}', '{"kind": "fields", "fields": {}, "gone": ["jobs"]}',
    '{"kind": "fields", "fields": {"search": {"queries_by_month": {"2026-12": -1}}}, "gone": []}',
    '{"kind": "fields"}', '{"kind": "fields", "fields": {}}', '{"kind": "fields", "fields": [], "gone": []}',
    "", "{", "[]", "3", "null", '{"kind": "from a later version"}', '{"kind": []}', '{"kind": "run"}',
    '{"kind": "run", "state": []}', '{"kind": "run", "state": {"companies": {}, "resolved": {}, "hunter": 3}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "hunter": {"credits_by_month": {"2026-12": "x"}}}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "waiting_done": 3}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "waiting_done": [3]}}', '{"kind": "run", "state": {}}',
    '{"kind": "fields", "fields": {"waiting_done": 17}, "gone": []}', '{"kind": "fields", "fields": {"search": 3}, "gone": []}',
    '{"kind": "count"}', '{"kind": "count", "section": [], "months": {}}',
    '{"kind": "count", "section": "search", "months": {"2026-12": "3"}}',
    '{"kind": "count", "section": "search", "months": {"2026-12": -3}}',
    '{"kind": "count", "section": "search", "months": {"2026-12": NaN}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "explore": {"checked": []}}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "explore": []}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "search": {"queries_by_month": {"2026-12": -1}}}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "search": {"queries_by_month": {"2026-12": 0.5}}}}',
    '{"kind": "count", "section": "hunter", "months": {"2027-13": 1}}', '{"kind": "count", "section": "search", "months": {"2026-12": 0.5}}'])
def test_a_file_that_cannot_be_read_is_left_alone(folder, text):
    file = folder / "job_watcher_state.waiting-1-a.json"
    file.write_text(text, encoding="utf-8")
    save_json(folder / "job_watcher_state.json", {**read(folder), "search": {"queries_by_month": {"2026-12": 3}}})
    spend(4, close=False)._note(done=True)  # a good one after it still goes in
    assert tracked.saved_state()["hunter"]["credits_by_month"] == {"2026-12": 4}
    see_jobs()
    assert read(folder)["jobs_last_seen"] == "now" and read(folder)["hunter"]["credits_by_month"] == {"2026-12": 4}
    assert read(folder)["search"]["queries_by_month"] == {"2026-12": 3}
    assert file.read_text(encoding="utf-8") == text and waiting(folder) == [file]


def test_readers_do_not_wait_for_another_process(folder):
    (folder / ".app_window").mkdir()
    with tracked.RunLock(folder / ".app_window" / "run-state.lock"):
        began = time.monotonic()
        assert server.Files().state()["explore"] == {"next_board": 1}
        assert time.monotonic() - began < 0.1


def test_an_error_while_editing_releases_both_locks(tmp_path, monkeypatch):
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    for _ in range(2):
        with pytest.raises(ValueError), tracked.STATE_EDIT_LOCK:
            raise ValueError
    assert list(tmp_path.iterdir()) == [tmp_path / ".app_window"]  # nothing new at the top of the folder


def test_the_app_says_that_another_process_is_saving(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    monkeypatch.setattr(tracked.StateEditLock, "PATIENCE", 0.1)
    (tmp_path / ".app_window").mkdir()
    client = TestClient(server.create_app(token="t"), base_url="http://127.0.0.1:8765")
    with tracked.RunLock(tmp_path / ".app_window" / "run-state.lock"):
        refused = client.post("/api/jobs/seen", headers={"X-Token": "t"})
    assert refused.status_code == 503 and "saving" in refused.json()["detail"]
    assert client.post("/api/jobs/seen", headers={"X-Token": "t"}).status_code == 200


DAMAGED = [b'{"explore": {"next_board": 1', b"\0" * 300, b"\xff\xfe\x00broken", b"[]", b""]


@pytest.mark.parametrize("raw", DAMAGED)
@pytest.mark.parametrize("writer", ["run", "credits", "waiting", "company", "discovery"])
def test_a_damaged_state_is_kept_before_anybody_saves_over_it(folder, monkeypatch, raw, writer):
    """Cut off by a power failure, for example. Whoever saved next started with nothing, over the only copy."""
    if writer == "waiting":
        tracked.keep_for_later("run", state={"companies": {}, "resolved": {}, "explore": {"next_board": 7}})
    (folder / "job_watcher_state.json").write_bytes(raw)
    save = {"run": lambda: run(7), "credits": lambda: spend(2), "waiting": see_jobs,
            "company": lambda: discovery.add_company({}, "https://jobs.lever.co/acme"),
            "discovery": lambda: tracked.save_discovery({"explore": {}, "search": {}})}[writer]
    if writer == "company":
        monkeypatch.setattr(discovery, "load_company_rows", lambda cfg: [])
        monkeypatch.setattr(discovery, "require_company_rows_saved", lambda cfg, rows: None)
    save()
    kept = list(folder.glob("job_watcher_state.damaged-*.json"))
    assert [f.read_bytes() for f in kept] == [raw] and isinstance(read(folder), dict)
    save()  # healthy again: no second copy
    assert list(folder.glob("job_watcher_state.damaged-*.json")) == kept and not list(folder.glob("*.tmp"))


def test_a_damaged_state_that_cannot_be_copied_is_not_replaced(folder, monkeypatch):
    path = folder / "job_watcher_state.json"
    path.write_bytes(DAMAGED[0])

    def full(tmp, target, *args, **kw):
        if ".damaged-" in target.name:
            raise OSError(28, "No space left on device")
        os.replace(tmp, target)
    monkeypatch.setattr(tracked, "replace_file", full)
    run(7)
    assert path.read_bytes() == DAMAGED[0] and len(waiting(folder)) == 1
    monkeypatch.undo()


def test_every_damaged_state_has_a_copy_of_its_own(folder):
    for raw in DAMAGED[:3]:
        (folder / "job_watcher_state.json").write_bytes(raw)
        run(7)
    assert {f.read_bytes() for f in folder.glob("job_watcher_state.damaged-*.json")} == set(DAMAGED[:3])


def test_half_credits_are_real(folder):
    spend(2.5)
    assert read(folder)["hunter"]["credits_by_month"] == {"2026-12": 2.5} and not waiting(folder)


def test_a_bad_date_for_one_board_does_not_stop_the_open_list(monkeypatch):
    """Whatever it says, the board counts as never read. It raised ValueError, in every run."""
    now = openlists.dt.datetime(2027, 1, 2, tzinfo=openlists.dt.timezone.utc)
    read_now = []
    monkeypatch.setattr(openlists, "load_list", lambda state, now: [("greenhouse", "acme"), ("greenhouse", "globex")])
    monkeypatch.setitem(openlists.FETCHERS, "greenhouse", lambda slug, *a, **kw: read_now.append(slug) or [])
    state = {"explore": {"checked": {"greenhouse:acme": "broken", "greenhouse:globex": now.isoformat()}}}
    cfg = {**tracked.DEFAULTS, "explore": {"enabled": True, "boards_per_run": 5, "recheck_days": 60}}
    openlists.explore(cfg, state, [], None, now)
    assert read_now == ["acme"]


@pytest.mark.parametrize("raw", DAMAGED)
def test_a_damaged_state_stops_no_reader_and_is_left_as_it_is(folder, raw):
    path = folder / "job_watcher_state.json"
    path.write_bytes(raw)
    lost = {tracked.LOST: dt.datetime.now().astimezone().strftime("%Y-%m")}
    assert server.Files().state() == tracked.saved_state() == lost  # a new one that knows what it doesn't know
    assert path.read_bytes() == raw and not list(folder.glob("*.damaged-*"))


def test_other_damaged_files_still_stop_whoever_needs_them(tmp_path):
    """The updater refuses to go on without what it noted. Only the run state starts again from nothing."""
    (tmp_path / "update-seen.json").write_bytes(b"\xff\xfe")
    with pytest.raises(UnicodeDecodeError):
        load_json(tmp_path / "update-seen.json", {})
