"""What was paid for, through everything that can happen to it. Each step is a process of its own, so what one knows about
the last is only what reached the disk. The services are made up, and a file counts what was sent to them.

The names of the tests have the line of the acceptance matrix in pull request 258 that they stand for (A1 to A14)."""
import contextlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import textwrap
from contextlib import closing
from pathlib import Path

import pytest

from fixture_isolation import isolate_test_process, sanitized_environment

ROOT = Path(__file__).resolve().parent.parent
TRY = "print(search(), hunt())"
MORE = "print(search(99), hunt(99))"  # the limit is far away
SPEND = "save(); " + TRY
# Everybody who saves the run state. The last one is a run's waiting result that somebody else puts in.
WRITERS = ["save()", "run()", "add()", "dismiss()", "seen()", "later(); own()"]


class Home:
    """A Pathfinder folder, and processes that work in it."""

    def __init__(self, folder):
        self.folder, self.state = folder, folder / "job_watcher_state.json"
        self.db, self.start_from = folder / ".app_window" / "paid.db", folder
        (folder / "my_settings.toml").touch()
        (folder / "paid.fixture").touch()

    def start(self, code):
        return subprocess.Popen([sys.executable, __file__, textwrap.dedent(code)], cwd=self.folder, text=True,
                                env={**sanitized_environment(os.environ), "JOBWATCHER_HOME": str(self.folder),
                                     "START_FROM": str(self.start_from)},
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def do(self, code, ends=0):
        process = self.start(code)
        out, err = process.communicate(timeout=120)
        assert process.returncode == ends, err
        return out.strip()

    def sent(self):
        file = self.folder / "sent"
        return len(file.read_text()) if file.exists() else 0


@pytest.fixture
def home(tmp_path):
    return Home(tmp_path)


@pytest.fixture(scope="module")
def used_up(tmp_path_factory):
    home = Home(tmp_path_factory.mktemp("used_up"))
    home.state.write_text(json.dumps({"site_candidates": {f"https://{n}.example/careers": "2026-12-01" for n in range(4)}}))
    assert home.do(SPEND) == "sent sent" and home.do(TRY + "; save()") == "no no" and home.sent() == 2
    return home.folder


@pytest.fixture
def spent(used_up, home):
    """One search and one credit were paid for, and the run state was saved after that."""
    shutil.copytree(used_up, home.folder, dirs_exist_ok=True)
    home.start_from = used_up
    return home


def held(file):
    """Another process has this lock."""
    from jobwatcher.base import RunLock  # not at the top: a step is this file, started without the app's folder
    return RunLock(file)


def keep(size):
    return lambda file: file.write_bytes(file.read_bytes()[:size])


def no_folder(file):
    shutil.rmtree(file.parent)


def other_month(file):
    """A row that no transaction here can write."""
    with closing(sqlite3.connect(file)) as db:
        db.execute("PRAGMA ignore_check_constraints=1")
        db.execute("UPDATE paid SET month = '2027-13'")
        db.commit()


STATE_TROUBLE = {"missing": lambda f: f.unlink(missing_ok=True), "8 bytes": keep(8), "empty": keep(0), "cut": keep(-1),
                 "a list": lambda f: f.write_text("[]"), "counts that are none": lambda f: f.write_text('{"search": 3, "hunter": {"credits_by_month": [1]}}')}
DB_TROUBLE = {"missing": Path.unlink, "empty": keep(0), "100 bytes": keep(100), "half": keep(6000),
              "text": lambda f: f.write_text("{"), "folder gone": no_folder, "month 13": other_month}


def test_a1_several_processes_stay_under_the_limit_together(home):
    code = "print([search(10) for _ in range(6)].count('sent'), [hunt(8) for _ in range(6)].count('sent'))"
    running = [home.start(code) for _ in range(6)]
    done = [[int(n) for n in p.communicate(timeout=120)[0].split()] for p in running]
    assert [sum(d[i] for d in done) for i in (0, 1)] == [10, 8] and home.sent() == 18
    assert home.do("print(paid.used('search'), paid.used('hunter'))") == "10 8"


def test_a2_killed_while_a_request_is_out_it_stays_counted(home):
    for ask in ("search()", "hunt()"):
        home.do("answer['is'] = 'killed'; " + ask, ends=9)
    assert home.do(TRY) == "no no" and home.sent() == 2


@pytest.mark.parametrize("answer, free", [
    ("requests.ConnectTimeout()", "serper brave serpapi hunter"),  # never there
    ("reply(400)", "brave serpapi"), ("reply(401)", "brave serpapi"), ("reply(429)", "brave serpapi"),  # they say so
    ("reply(302)", ""), ("reply(503)", ""), ("requests.ReadTimeout()", ""), ("requests.ConnectionError()", ""),
    ("reply(200, b'<')", ""), ("reply(200, b'[]')", ""), ("reply(200, b'{}')", ""), ("reply(200, b'{\"data\": {}}')", ""),
    ("reply(202, b'{\"data\": {\"emails\": []}}')", ""), ("reply(200, b'{\"data\": {\"emails\": []}}')", "hunter")])
def test_a3_a4_only_what_certainly_cost_nothing_is_taken_back(home, answer, free):
    assert home.do(f"""
        answer["is"], out = {answer}, []
        for service in ("serper", "brave", "serpapi", "hunter"):
            before = paid.used("search") + paid.used("hunter")
            with contextlib.suppress(Exception):
                hunt(9) if service == "hunter" else search(9, service)
            if paid.used("search") + paid.used("hunter") == before:
                out.append(service)
        print(*out)""") == free


@pytest.mark.parametrize("first, then", [("reply(202, b'{}')", "reply(429)"), ("reply(202, b'{}')", "requests.ConnectTimeout()"),
                                         ("reply(202, b'{}')", "reply(200, b'{\"data\": {\"emails\": []}}')")])
def test_a4_after_hunter_said_that_it_is_working_nothing_is_taken_back(home, first, then):
    assert home.do(f"answer['list'] = [{first}, {then}]; hunt(9); print(paid.used('hunter'), len(answer['list']))") == "1 0"


def test_a4_a_count_that_cannot_be_taken_back_stays(home):
    assert home.do("""
        def full(*args):
            raise paid.sqlite3.OperationalError("database or disk is full")
        def refused(*args, connect=paid._connect):
            paid._connect = full
            raise requests.ConnectTimeout()
        connect, answer["do"] = paid._connect, refused
        print(search(1)); paid._connect = connect; answer.clear(); print(search(1), paid.used("search"))""").split() == ["no", "no", "1"]


def test_a4_what_is_taken_back_belongs_to_one_request(home):
    """And to its month: January's stays January's."""
    assert home.do("""
        clock("2027-01-31T23:59:00"); first, second = paid.reserve("search", 1, 9), paid.reserve("search", 1, 9)
        clock("2027-02-01T00:01:00"); paid.reserve("search", 1, 9)
        for _ in range(3):
            paid.take_back(first)
        print(paid.used("search", "2027-01"), paid.used("search", "2027-02"))""") == "1 1"


@pytest.mark.parametrize("trouble", STATE_TROUBLE)
def test_a5_a_damaged_state_pays_for_nothing_twice(spent, trouble):
    """The limit is used up, and paid.db still knows. Before and after everybody who saves the state."""
    assert spent.do(f"try_every_writer(lambda: STATE_TROUBLE[{trouble!r}](state), 1)") == "[] 2"


@pytest.mark.parametrize("trouble", DB_TROUBLE)
def test_a6_without_the_count_nothing_more_is_paid_for_this_month(spent, trouble):
    """The limit is far away, and nobody knows how far. Everything else goes on."""
    assert spent.do(f"try_every_writer(lambda: DB_TROUBLE[{trouble!r}](paid._file()), 99)") == "[] 2"
    assert spent.do(MORE) == "no no"


def test_a6_wherever_the_file_is_cut_the_count_is_right_or_unknown(spent):
    """SQLite reads what is missing of the last page as zeros, so a cut there can be one that loses nothing."""
    assert spent.do("""
        whole, wrong, known = paid._file().read_bytes(), [], 0
        for size in range(0, len(whole), 512):
            for file in paid._file().parent.glob("paid*"):
                file.unlink()
            paid._file().write_bytes(whole[:size])
            paid._file().with_suffix(".made").touch()
            try:
                mine = paid.reserve("search", 1, 99)
            except paid.CountUnknown:
                continue
            paid.take_back(mine)
            known += 1
            if (paid.used("search"), paid.used("hunter")) != (1, 1):
                wrong.append(size)
        print(wrong, 0 < known < 9)""") == "[] True"


def test_a6_a_damaged_count_is_kept_beside_the_new_one(spent):
    keep(6000)(spent.db)
    damaged = spent.db.read_bytes()
    spent.do(TRY)
    assert [f.read_bytes() for f in spent.db.parent.glob("paid.damaged-*.db")] == [damaged]


@pytest.mark.parametrize("state, db", [("8 bytes", "empty"), ("8 bytes", "missing"), ("empty", "half"), ("missing", "100 bytes"), ("missing", "month 13")])
def test_a7_both_are_damaged(spent, state, db):
    assert spent.do(f"try_every_writer(lambda: (STATE_TROUBLE[{state!r}](state), DB_TROUBLE[{db!r}](paid._file())), 99)") == "[] 2"


@pytest.mark.parametrize("damage, writer", [
    ("cut", "save()"), ("cut", "run()"), ("cut", "add()"), ("cut", "later(); own()"),
    ("empty", "save()"), ("counts that are none", "save()"), ("missing, and a run waits", "save()")])
def test_a7_a10_a_damaged_state_while_paid_db_cannot_be_opened(home, damage, writer):
    """Whoever saves then replaces the only sign of the count, and can't note that in paid.db. So the new state says it."""
    month = home.do("print(paid.this_month())")
    used = {"search": {"queries_by_month": {month: 1}}, "hunter": {"credits_by_month": {month: 1}}}
    whole = json.dumps({"companies": {}, "resolved": {}, **used})
    if damage == "missing, and a run waits":
        (home.folder / "job_watcher_state.waiting-1-a.json").write_text('{"kind": "run", "state": %s}' % whole)
    else:
        home.state.write_text({"cut": whole[:-1], "empty": "", "counts that are none": '{"search": 3, "hunter": {"credits_by_month": [1]}}'}[damage])
    home.db.parent.mkdir()
    with held(home.db.with_suffix(".lock")):
        assert home.do(f"paid.PATIENCE = 0.1; {writer}; {MORE}; {writer}") == "no no"
        assert not home.db.exists()
    assert home.do(f"{MORE}; {writer}; {MORE}").split() == ["no"] * 4 and home.sent() == 0
    state = json.loads(home.state.read_text())
    assert state["search"]["queries_by_month"][month] == state["hunter"]["credits_by_month"][month] == 1_000_000


@pytest.mark.parametrize("trouble", STATE_TROUBLE)
def test_a7_first_the_state_and_later_all_of_the_count(spent, trouble):
    """Whoever saves the state after the first says in it that there was a count."""
    assert spent.do(f"try_every_writer(lambda: STATE_TROUBLE[{trouble!r}](state), 99, later=lambda: no_folder(paid._file()))") == "[] 2"


def test_a8_the_counts_of_an_older_version_go_on(home):
    month = home.do("print(paid.this_month())")
    home.state.write_text(json.dumps({"search": {"queries_by_month": {month: 3, "2025-01": 7}},
                                      "hunter": {"credits_by_month": {month: 1.5}}}))
    assert home.do("print(search(4), search(4), hunt(2.5), hunt(2.5)); save()") == "sent no sent no"
    state = json.loads(home.state.read_text())
    assert state["search"]["queries_by_month"] == {"2025-01": 7, month: 4}
    assert state["hunter"]["credits_by_month"] == {month: 2.5}


@pytest.mark.parametrize("moment", ["before", "after"])
def test_a8_killed_while_those_are_taken_over(home, moment):
    """Right before and right after the file of its own has them for good. Then six processes come at once."""
    month = home.do("print(paid.this_month())")
    home.state.write_text(json.dumps({"search": {"queries_by_month": {month: 3}}, "hunter": {"credits_by_month": {month: 1.5}}}))
    home.do("""
        class Killed(paid.sqlite3.Connection):
            def execute(self, sql, *args):
                if sql != "COMMIT":
                    return super().execute(sql, *args)
                "MOMENT" == "after" and super().execute(sql)
                os._exit(9)
        paid._connect = lambda path: paid.sqlite3.connect(path, isolation_level=None, factory=Killed)
        search(9)""".replace("MOMENT", moment), ends=9)
    running = [home.start("print([search(10) for _ in range(3)].count('sent'), [hunt(8) for _ in range(3)].count('sent'))")
               for _ in range(6)]
    done = [[int(n) for n in p.communicate(timeout=120)[0].split()] for p in running]
    assert [sum(d[i] for d in done) for i in (0, 1)] == [7, 6] and home.sent() == 13
    assert home.do("print(paid.used('search'), paid.used('hunter'))") == "10 7.5"


@pytest.mark.parametrize("sign", ["state", "copy", "waiting", "credits"])
def test_a8_what_a_draft_of_this_counted_is_unknown(home, sign):
    """Only folders that ran a draft of pull request 258 can have these."""
    month = home.do("print(paid.this_month())")
    state = {"search": {"queries_by_month": {month: 1}}}
    if sign == "state":
        state["paid_counts_lost"] = month
    home.state.write_text(json.dumps(state))
    if sign == "copy":
        home.db.parent.mkdir()
        (home.db.parent / "paid-counts.json").write_text("{}")
    if sign in ("waiting", "credits"):
        (home.folder / "job_watcher_state.waiting-1-a.json").write_text(json.dumps(
            {"kind": "count", "section": "search", "months": {month: 2}} if sign == "waiting" else {"kind": "credits", "credits": {month: 2}}))
    assert home.do(f"{MORE}; save(); {MORE}").split() == ["no"] * 4 and home.sent() == 0


def test_a9_a_new_installation_can_pay(home):
    assert home.do(TRY) == "sent sent"


def test_a9_so_can_one_that_was_killed_before_it_had_counted_anything(home):
    home.do("""
        connect = paid._connect
        def until_the_tables(path):
            db = connect(path)
            db.set_trace_callback(lambda sql: os._exit(9) if sql.startswith("COMMIT") else None)
            return db
        paid._connect = until_the_tables
        search()""", ends=9)
    assert home.sent() == 0 and home.do(TRY) == "sent sent"


def test_a10_what_cannot_be_written_down_is_not_sent_and_stops_nobody_from_saving(spent):
    out = spent.do("""
        def full(path):
            raise paid.sqlite3.OperationalError("database or disk is full")
        connect, paid._connect = paid._connect, full
        print(search(9), hunt(9))
        save(7); run(8)
        paid._connect = connect
        print(paid.used("search"), paid.used("hunter"))""")
    assert out.split() == ["no", "no", "1", "1"] and spent.sent() == 2
    state = json.loads(spent.state.read_text())
    assert state["explore"] == {"next_board": 8} and list(state["search"]["queries_by_month"].values()) == [1]
    assert spent.do("print(search(2), hunt(2))") == "sent sent"  # only that moment was bad


def test_a10_another_program_has_it_open_all_the_time(spent):
    with closing(sqlite3.connect(spent.db, isolation_level=None)) as db:
        db.execute("BEGIN EXCLUSIVE")
        assert spent.do("paid.PATIENCE = 0.2; print(search(9), hunt(9)); save(7)") == "no no"
    assert spent.sent() == 2 and json.loads(spent.state.read_text())["explore"] == {"next_board": 7}


def test_a11_the_month_is_the_one_in_which_it_is_sent(home):
    """A run and its Hunter began in January. What they ask in February counts there."""
    assert home.do("""
        clock("2027-01-31T23:59:00"); early = outreach.Hunter("k", 1); print(search(), hunt(1, early))
        clock("2027-02-01T00:01:00"); print(search(), hunt(1, early), search(), hunt(1, early))""").split() == [
            "sent", "sent", "sent", "sent", "no", "no"]
    assert home.do('clock("2027-02-01T08:00:00"); ' + TRY) == "no no" and home.sent() == 4


@pytest.mark.parametrize("moment, ask", [
    ("discovery.LIMITER, 'wait'", "search(1)"), ("tracked, 'save_discovery'", "search(1, save=lambda: save())"),
    ("tracked, '_save_state'", "search(1)"), ("tracked, '_save_state'", "hunt(1)"), ("tracked, '_save_state'", "test_a_key()")])
def test_a11_another_month_begins_between_the_count_and_the_request(home, moment, ask):
    """Waiting for the turn of a service, or for the run state, can take a while."""
    assert home.do(f"""
        def test_a_key():
            return "sent" if keys.test_key("SERPER_API_KEY", {{"search": {{"monthly_query_limit": 1}}}})[0] else "no"
        def midnight(thing, name):
            real_one = getattr(thing, name)
            setattr(thing, name, lambda *args, **kw: (real_one(*args, **kw), clock("2027-02-01T00:00:01"))[0])
        clock("2027-01-31T23:59:59")
        midnight({moment})
        print({ask}, {ask})
        print(*(paid.used("search", month) + paid.used("hunter", month) for month in ("2027-01", "2027-02")))""").splitlines() == [
            "sent no", "0 1"]
    assert home.sent() == 1


def test_a11_a_clock_that_never_stands_still_pays_for_nothing(home):
    assert home.do("""
        months = iter(range(1, 99))
        paid.this_month = lambda: f"2027-{next(months) % 12 + 1:02}"
        print(search(9), hunt(9))""") == "no no"
    assert home.sent() == 0


def test_a12_the_next_month_starts_over_after_a_count_was_lost(home):
    home.do('clock("2027-01-10T08:00:00"); ' + SPEND)
    home.db.unlink()
    assert home.do('clock("2027-01-31T08:00:00"); save(); print(search(99), hunt(99))') == "no no"
    assert home.do(f'clock("2027-02-01T08:00:00"); {TRY}; {TRY}').split() == ["sent", "sent", "no", "no"]


def test_a13_testing_a_key_counts_too(home):
    assert home.do("""
        test = lambda name, limit: keys.test_key(name, {"search": {"monthly_query_limit": limit}})[0]
        print(test("SERPER_API_KEY", 0), test("BRAVE_API_KEY", 0), test("SERPER_API_KEY", 2), test("BRAVE_API_KEY", 2),
              test("SERPER_API_KEY", 2))""") == "False False True True False"
    assert home.sent() == 2


def test_a13_in_a_month_whose_count_was_lost_a_key_is_not_tested(spent):
    spent.db.unlink()
    assert spent.do("""
        for name in ("SERPER_API_KEY", "BRAVE_API_KEY"):
            ok, message = keys.test_key(name, {"search": {"monthly_query_limit": 99}})
            print(ok, "isn't known" in message)""").split() == ["False", "True"] * 2
    assert spent.sent() == 2


def test_a14_back_to_an_older_version_and_forward_again(home):
    """It counts in the run state, from the copy there. What it paid for is taken over, and only once."""
    month = home.do("[search(9) for _ in range(3)]; save(); print(paid.this_month())")
    total = 3
    for more in (2, 0, 1):
        state = json.loads(home.state.read_text())
        assert state["search"]["queries_by_month"] == {month: total}
        state["search"]["queries_by_month"][month] = total = total + more
        home.state.write_text(json.dumps(state))
        for _ in range(2):  # killed before it could save the state: the second time changes nothing
            assert home.do(f"print(search({total}), paid.used('search'))") == f"no {total}"
        home.do("save()")
    assert home.do("print(search(7), search(7))") == "sent no"


@pytest.mark.parametrize("ask", ["keys.test_key('BRAVE_API_KEY', {'search': {'monthly_query_limit': 1}})", "search(1, 'brave')", "hunt(1)"])
def test_a3_a14_what_was_free_stays_free_through_every_save(home, ask):
    """The copy in the run state still had it, next to a count of nothing. That looked like an older version's."""
    answer = "reply(200, b'{\"data\": {\"emails\": []}}')" if "hunt" in ask else "reply(429)"
    again = "hunt(1)" if "hunt" in ask else "search(1)"
    assert home.do(f"answer['is'] = {answer}; {ask}; answer.clear(); " + "; ".join(WRITERS * 2)
                   + f"; print(paid.used('search'), paid.used('hunter'), {again}, {again})") == "0 0 sent no"


def test_a14_opening_jobs_copies_what_the_run_state_does_not_have_yet(home):
    """What the guide says to do before going back to an older version, after a run that was killed while another program
    kept the run state busy."""
    home.do("save(); search(9); hunt(9)")
    with held(home.db.with_name("run-state.lock")):
        home.do("tracked.StateEditLock.PATIENCE = 0.1; search(9); search(9); hunt(9); answer['is'] = 'killed'; search(9)", ends=9)
    counted = lambda: [*json.loads(home.state.read_text())["search"]["queries_by_month"].values(),  # noqa: E731
                       *json.loads(home.state.read_text())["hunter"]["credits_by_month"].values()]
    assert counted() == [1, 1] and home.do("print(paid.used('search'), paid.used('hunter'))") == "4 2"
    home.do("seen()")
    assert counted() == [4, 2]


@pytest.mark.parametrize("state, sent", [("installed", "no no"), ("swapping", "no no"), ("healthy", "sent sent"), ("failed", "sent sent")])
def test_a14_a_new_version_on_trial_pays_for_nothing(home, state, sent):
    """The updater of the Windows app puts the version before back by itself until then. Nobody can look at the counts first."""
    home.db.parent.mkdir()
    (home.db.parent / "packaged-update.json").write_text(json.dumps({"state": state}))
    assert home.do(f"sys.frozen = True; {TRY}; save()") == sent
    assert home.sent() == 2 * (sent == "sent sent")
    assert home.do(TRY) == ("no no" if sent == "sent sent" else "sent sent")  # from source, that file says nothing


def test_a14_an_older_version_that_started_the_state_over(home):
    """It found a damaged one, and counted from 0. Less than paid.db has says nothing, and more is taken over."""
    month = home.do("[search(9) for _ in range(3)]; save(); print(paid.this_month())")
    for theirs, total in ((1, 3), (5, 5)):
        home.state.write_text(json.dumps({"search": {"queries_by_month": {month: theirs}}}))
        for _ in range(2):
            assert home.do("print(paid.reserve('search', 1, 0), paid.used('search'))") == f"None {total}"


def test_a_run_never_lowers_a_count(home):
    """The app, or another process, paid while the run worked from the number that it had loaded."""
    assert home.do("""
        search(9); save()
        cfg = {"postings_db": str(folder / "postings.db")}
        loaded = tracked.load_state(cfg, excel_edits=False)
        search(9); hunt(9)
        tracked.save_discovery(loaded); tracked.save_state(cfg, loaded, real.datetime.now(real.timezone.utc))
        state = json.loads((folder / "job_watcher_state.json").read_text())
        print(*state["search"]["queries_by_month"].values(), *state["hunter"]["credits_by_month"].values())""") == "2 1"


def test_a10_the_run_state_cannot_be_read_right_now(spent):
    """On Windows, while another program has it open."""
    assert spent.do("""
        def busy(file):
            raise PermissionError(13, "in use")
        read, paid.read_steadily = paid.read_steadily, busy
        print(search(9), hunt(9))
        try:
            paid.copy_into({"last_run": "x"})
        except PermissionError:
            print("nobody replaces it")
        paid.read_steadily = read
        print(search(2), hunt(2))""").splitlines() == ["no no", "nobody replaces it", "sent sent"]


def test_a14_the_older_version_sees_a_request_before_it_is_sent(home):
    """Killed while it is out, and then somebody goes back to the version before."""
    for service, ask, field in (("search", "search(9)", "queries_by_month"), ("hunter", "hunt(9)", "credits_by_month")):
        home.do("answer['is'] = 'killed'; " + ask, ends=9)
        assert list(json.loads(home.state.read_text())[service][field].values()) == [1]


def test_a14_the_older_version_pays_for_nothing_in_a_month_whose_count_was_lost(spent):
    spent.db.unlink()
    spent.do("save()")
    state = json.loads(spent.state.read_text())
    assert [*state["search"]["queries_by_month"].values(), *state["hunter"]["credits_by_month"].values()] == [1_000_000] * 2
    spent.db.unlink()
    assert spent.do(MORE + "; save(); print(paid.used('search'), paid.used('hunter'))").split() == ["no", "no", "0", "0"]


def test_a14_an_old_paid_db_that_somebody_puts_back_is_not_trusted(home):
    home.do("search(99); save()")
    old = home.db.read_bytes()
    home.do("search(99); answer['is'] = requests.ConnectTimeout(); search(99)")  # the last one was free, and still says something
    home.db.write_bytes(old)
    assert home.do(MORE) == "no no" and home.sent() == 3


def _process(code):
    """One process. The code has: search(), hunt(), and the ways to save the run state."""
    isolate_test_process()
    sys.path.insert(0, str(ROOT))
    import datetime as real

    import requests

    import outreach
    from jobwatcher import discovery, keys, paid, server, tracked
    folder, answer = Path(os.environ["JOBWATCHER_HOME"]), {}

    def reply(status, body=b'{"organic": [], "web": {"results": []}, "data": {"emails": [{"value": "a@b.example"}], "status": "valid"}}'):
        r = requests.Response()
        r.status_code, r._content = status, body
        return r

    def request(*args, **kw):
        with open(folder / "sent", "a") as f:
            f.write("x")
        if answer.get("is") == "killed":
            os._exit(9)
        if answer.get("do"):
            answer["do"]()
        if answer.get("list"):
            answer["is"] = answer["list"].pop(0)
        if isinstance(answer.get("is"), Exception):
            raise answer["is"]
        return reply(200) if answer.get("is") is None else answer["is"]
    requests.get = requests.post = requests.Session.request = request
    outreach.time.sleep = lambda seconds: None
    web = type("Web", (), {"get": staticmethod(request), "post": staticmethod(request)})
    discovery.session = web
    os.environ.update(SERPER_API_KEY="k", BRAVE_API_KEY="k")

    def clock(text):
        now = real.datetime.fromisoformat(text).astimezone()
        paid.dt = type("dt", (), {"datetime": type("D", (real.datetime,), {"now": classmethod(lambda cls, tz=None: now)})})

    def search(limit=1, provider="serper", save=None):
        try:
            discovery.paid_search(limit, provider, "k", "q", 1, "day", save=save)
        except discovery.SearchError:
            return "no"
        return "sent"

    def hunt(limit=1, hunter=None):
        try:
            (hunter or outreach.Hunter("k", limit)).domain_search(domain="b.example")
        except outreach.OutreachError:
            return "no"
        return "sent"

    # Everybody who saves the run state
    def save(n=1):
        tracked.save_discovery({**tracked.saved_state(), "explore": {"next_board": n}})

    def run(n=1):
        cfg = {"postings_db": str(folder / "postings.db")}
        tracked.save_state(cfg, {**tracked.load_state(cfg, excel_edits=False), "explore": {"next_board": n}},
                           real.datetime.now(real.timezone.utc))

    def add():
        discovery.add_company({"companies_file": str(folder / "my_companies.csv"), "companies": []}, "https://new.example/careers", "New")

    def dismiss():
        for site in discovery.site_candidates(tracked.saved_state())[:1]:
            assert discovery.dismiss_site_candidate(site["url"])

    def seen():
        with contextlib.suppress(json.JSONDecodeError, AttributeError):  # it never replaces a damaged state
            with server.Files().edit_state() as latest:
                latest.update(jobs_last_seen="now")

    def later(n=1):
        tracked.keep_for_later("run", state={"companies": {}, "resolved": {}, "explore": {"next_board": n}})

    def own():
        with tracked.STATE_EDIT_LOCK:
            pass

    def try_every_writer(harm, limit, later=None):
        """Harm a file, save the state in each of the ways, and try to pay. Prints after which of them that worked or the
        state wasn't saved, and how many requests went out in all."""
        wrong, state = [], folder / "job_watcher_state.json"
        for writer in WRITERS:
            for file in folder.iterdir():
                shutil.rmtree(file) if file.is_dir() else file.unlink()
            shutil.copytree(os.environ["START_FROM"], folder, dirs_exist_ok=True)
            for _ in range(2):
                harm()
                for _ in range(2):
                    exec(writer, names)
                    if later and not state.exists():
                        break  # nobody saved anything since, so nothing is left that says that there was a count
                    if later:
                        later()
                    if (search(limit), hunt(limit)) != ("no", "no"):
                        wrong.append(writer)
                if writer in ("save()", "run()", "add()") and paid.COPIED not in json.loads(state.read_text()):
                    wrong.append(f"{writer}: not saved")
            harm()
            if (later is None or state.exists()) and (search(limit), hunt(limit)) != ("no", "no"):
                wrong.append("nobody")
        print(wrong, len((folder / "sent").read_text()))
    state = folder / "job_watcher_state.json"
    names = {**globals(), **locals(), "keys": keys}
    exec(code, names)


if __name__ == "__main__":
    if not (Path(os.environ.get("JOBWATCHER_HOME", ".")) / "paid.fixture").is_file():
        raise RuntimeError("Run through pytest with a temporary home")
    _process(sys.argv[1])
