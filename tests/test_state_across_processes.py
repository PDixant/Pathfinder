"""The run state is one JSON file that the app, a terminal and the scheduled task all change. Each of them here is a
real process with a fresh interpreter, so nothing but the file system holds them apart."""
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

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


def test_nobody_saves_without_owning_the_state(folder, blocked):
    before = read(folder)
    with pytest.raises(tracked.Busy):
        see_jobs()
    with pytest.raises(tracked.Busy):
        discovery.dismiss_site_candidate("https://x.example")
    with pytest.raises(tracked.Busy):
        discovery.add_company({}, "https://jobs.lever.co/acme")
    run(2)
    assert read(folder) == before and not tracked.STATE_EDIT_LOCK.threads.locked()
    assert len(waiting(folder)) == 1
    blocked()
    see_jobs()  # whoever owns it next puts that in first
    after = read(folder)
    assert after["explore"] == {"next_board": 2} and after["jobs_last_seen"] == "now"
    assert waiting(folder) == []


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


def test_what_a_run_found_is_kept_before_it_ends(folder, blocked):
    """save_discovery, in the middle of a run: it waits too, and the end of the run still counts more."""
    state = tracked.load_state({}, excel_edits=False)
    state.update(search={"asked": {"q": 3}}, explore={"next_board": 2})
    del state["site_candidates"]
    tracked.save_discovery(state)
    assert read(folder)["explore"] == {"next_board": 1}
    state["explore"] = {"next_board": 3}
    tracked.save_state({"postings_db": "postings.db"}, state, since=dt.datetime.now(dt.timezone.utc))
    blocked()
    see_jobs()
    after = read(folder)
    assert after["explore"] == {"next_board": 3} and after["search"]["asked"] == {"q": 3}
    assert "site_candidates" not in after and waiting(folder) == []


def test_a_run_killed_after_that_has_counted_its_searches(folder, blocked):
    state = tracked.load_state({}, excel_edits=False)
    state["search"] = {"asked": {"q": 3}}
    tracked.save_discovery(state)
    assert tracked.load_state({}, excel_edits=False)["search"]["asked"] == {"q": 3}


def test_a_file_that_stays_is_never_forgotten(folder, blocked, monkeypatch):
    """Only the ids of the last 50 were kept. With more after it, a file that couldn't be deleted went in again, and
    put the search count and the place in the open list back to what they were."""
    run(1, search={"asked": {"q": 1}})
    for n in range(tracked.DONE_KEPT + 10):
        tracked.save_discovery({"explore": {"next_board": 1}, "search": {"asked": {"q": n}}})
    blocked()
    stuck = waiting(folder)[0]
    unlink = Path.unlink

    def refuse(self, *args, **kw):
        if self == stuck:
            raise PermissionError(13, "open in another program")
        return unlink(self, *args, **kw)
    monkeypatch.setattr(Path, "unlink", refuse)
    for board in range(12, 15):
        run(board, search={"asked": {"q": 9}})
        see_jobs()
        after = read(folder)
        assert after["explore"] == {"next_board": board} and after["search"]["asked"] == {"q": 9}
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
    '{"kind": "fields", "fields": {"waiting_done": {"a": 1}}, "gone": []}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "explore": {"checked": []}}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "explore": []}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "search": {"queries_by_month": {"2026-12": -1}}}}',
    '{"kind": "run", "state": {"companies": {}, "resolved": {}, "search": {"queries_by_month": {"2026-12": 0.5}}}}'])
def test_a_file_that_cannot_be_read_is_left_alone(folder, text):
    file = folder / "job_watcher_state.waiting-1-a.json"
    file.write_text(text, encoding="utf-8")
    tracked.keep_for_later("fields", fields={"explore": {"next_board": 4}}, gone=[])  # a good one after it still goes in
    assert tracked.saved_state()["explore"] == {"next_board": 4}
    see_jobs()
    assert read(folder)["jobs_last_seen"] == "now" and read(folder)["explore"] == {"next_board": 4}
    assert file.read_text(encoding="utf-8") == text and waiting(folder) == [file]


@pytest.mark.parametrize("done", [17, "1-a", {"1-a": 17}, [3], [["1-a"]], None])
def test_a_list_of_what_went_in_that_cannot_be_read_stops_nobody(folder, done):
    """Nobody could save then, and the good files beside it never went in."""
    path = folder / "job_watcher_state.json"
    save_json(path, {"explore": {"next_board": 1}, "last_run": "yesterday", tracked.DONE: done})
    damaged = path.read_bytes()
    for board in (2, 3):
        tracked.keep_for_later("fields", fields={"explore": {"next_board": board}}, gone=[])
    assert tracked.saved_state()["explore"] == {"next_board": 3}
    for _ in range(2):
        see_jobs()
    after = read(folder)
    assert after["explore"] == {"next_board": 3} and after["last_run"] == "yesterday" and waiting(folder) == []
    assert all(isinstance(name, str) for name in after[tracked.DONE])
    assert [f.read_bytes() for f in folder.glob("*.damaged-*.json")] == [damaged]


def test_the_last_one_kept_counts_when_the_clock_stands_still(folder, monkeypatch):
    """The clock of Windows does, for up to 16 ms. Then the random end of the name decided which one went in last."""
    monkeypatch.setattr(tracked.time, "time_ns", lambda: 1_798_916_533_875_689_100)
    ends = iter(f"{n:08x}" for n in range(99, 0, -1))  # the worst order
    monkeypatch.setattr(tracked.secrets, "token_hex", lambda size: next(ends))
    for board in range(2, 12):
        tracked.keep_for_later("fields", fields={"explore": {"next_board": board}}, gone=[])
        assert tracked.saved_state()["explore"] == {"next_board": board}
    see_jobs()
    assert read(folder)["explore"] == {"next_board": 11} and waiting(folder) == []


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
@pytest.mark.parametrize("writer", ["run", "waiting", "company", "discovery"])
def test_a_damaged_state_is_kept_before_anybody_saves_over_it(folder, monkeypatch, raw, writer):
    """Cut off by a power failure, for example. Whoever saved next started with nothing, over the only copy."""
    if writer == "waiting":
        tracked.keep_for_later("run", state={"companies": {}, "resolved": {}, "explore": {"next_board": 7}})
    (folder / "job_watcher_state.json").write_bytes(raw)
    save = {"run": lambda: run(7), "waiting": see_jobs,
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
    assert server.Files().state() == tracked.saved_state() == {}
    assert path.read_bytes() == raw and not list(folder.glob("*.damaged-*"))


def test_other_damaged_files_still_stop_whoever_needs_them(tmp_path):
    """The updater refuses to go on without what it noted. Only the run state starts again from nothing."""
    (tmp_path / "update-seen.json").write_bytes(b"\xff\xfe")
    with pytest.raises(UnicodeDecodeError):
        load_json(tmp_path / "update-seen.json", {})
