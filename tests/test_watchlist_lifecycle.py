"""Exercise real enrollment, CSV replacement and dispatch across fresh interpreters."""
from contextlib import closing
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys

from fixture_isolation import isolate_test_process, sanitized_environment


def _run(number):
    import jobwatcher as jw
    from jobwatcher import companies, discovery, openlists, paid, runner, tracked

    now = dt.datetime(2026, 12, number, 16, tzinfo=dt.timezone.utc)
    paid.this_month = lambda: "2026-12"  # the month that the searches go out in
    cfg = jw.load_config()
    cfg.update(companies=[], companies_file="watch.csv", parallel_requests=1)
    cfg["search"].update(enabled=True, provider="serper", built_queries=False,
                         my_queries=["site:greenhouse.io software engineer"], pages_per_query=1,
                         monthly_query_limit=100, new_companies="review" if number == 10 else "watch")
    cfg["explore"].update(enabled=number == 3, boards_per_run=3)
    path = companies.companies_path(cfg)
    if number == 1:
        assert companies.save_company_rows(cfg, [
            dict(company="Seed", slug="seed", board="greenhouse", enabled="yes", notes="original"),
            dict(company="Paused", slug="paused", board="greenhouse", enabled="no", notes="manual",
                 careers_url="https://paused.invalid/careers")])
        tracked.use_app_for_edits(cfg)
    before = companies.load_company_rows(cfg)
    old = jw.load_json(jw.STATE_PATH, {}).get("search", {}).get("queries_by_month", {}).get("2026-12", 0)
    if number == 9:
        cfg["search"]["monthly_query_limit"] = old
    if number != 8:
        os.environ["SERPER_API_KEY"] = "fixture"
    control = runner.RunControl()
    calls, fetched, done, failures = [], [], [], []

    def search(*args):
        calls.append(1)
        if number == 7:
            control.cancel()
            raise jw.Stopped(sent=True)
        if number == 14:
            raise discovery.SearchError("fixture rate limit")
        hits = {1: ["alder"], 2: ["alder", "paused", "bad-staffing"],
                6: ["cedar"], 10: ["reviewed"], 13: ["maple"]}.get(number, [])
        results = [(f"https://job-boards.greenhouse.io/{slug}/jobs/1",
                    "Job Application for Software Engineer at " + slug.replace("-", " ").title()) for slug in hits]
        if number == 2:
            results.append(("https://jobs.lever.co/alder/abc", "Alder - Software Engineer"))
        return results

    def board(provider):
        def fetch(slug, host=None, auto=False):
            fetched.append([provider, slug])
            job = dict(key=f"{provider}:{slug}:1", title="Accountant" if slug == "irrelevant" else "Software Engineer",
                       locations=["Toronto, ON"], posted=now, text="Build Python services.",
                       url=f"https://jobs.invalid/{slug}/1")
            return jw.result(slug, [job], partial=number == 14, complete=number != 14)
        return fetch

    discovery.search_page = search
    openlists.download_list = lambda: {"boards": {"greenhouse": ["birch", "irrelevant", "alder"]}}
    for provider in ("greenhouse", "lever"):
        jw.FETCHERS[provider] = board(provider)
    if number == 4:
        tracked.queue_company_edit(cfg, "Seed", {"notes": "queued"})
        replace = companies.replace_file

        def locked(tmp, target, *args, **kwargs):
            if target == path:
                failures.append(True)
                raise PermissionError("fixture CSV locked")
            return replace(tmp, target, *args, **kwargs)
        companies.replace_file = locked

    def listen(kind, data):
        if kind == "board_done":
            done.append([data["company"], data["outcome"]])

    jw.on_event(listen)
    jw.run_once(cfg, started=now, control=control, offline=number == 12,
                search=None if number == 13 else True, only=["Seed"] if number == 11 else None,
                scheduled_slot=now if number == 13 else None)
    rows = companies.load_company_rows(cfg)
    search_state = jw.load_json(jw.STATE_PATH, {}).get("search", {})
    used = search_state.get("queries_by_month", {}).get("2026-12", 0)
    with closing(tracked.connect(cfg)) as db:
        postings = [list(r) for r in db.execute("SELECT board, company, key FROM postings ORDER BY key")]
    return dict(postings=postings, enabled=[r["slug"] for r in rows if companies.is_enabled(r)], run=number, before=[r["slug"] for r in before], rows=rows, fetched=fetched, done=done,
                calls=len(calls), charged=used-old, failed=len(failures), cancelled=control.is_cancelled(),
                skip=search_state.get("last_skip", {}).get("reason"), queued=len(tracked.pending_company_edits(cfg)))


def _child(home, action):
    env = sanitized_environment(os.environ)
    env["JOBWATCHER_HOME"] = str(home)
    (home / "watchlist.fixture").touch()
    return subprocess.run([sys.executable, __file__, str(action)], cwd=Path(__file__).resolve().parents[1],
                          env=env, capture_output=True, text=True, timeout=90)


def _writer(action):
    from jobwatcher import RunLock, companies, tracked

    cfg = {"companies_file": "watch.csv"}
    if action == "queue":
        assert not RunLock().acquire()
        tracked.queue_company_edit(cfg, "Seed", {"notes": "pending"})
        return

    def interrupt(settings, rows):
        assert companies.save_company_rows(settings, rows)
        os._exit(73)  # Die before acknowledgement or lock cleanup.

    with RunLock():
        tracked.save_company_rows = interrupt
        tracked.save_company_rows_with_edits(cfg, companies.load_company_rows(cfg))


def test_crash_after_replace_releases_lock_and_preserves_newer_edits(tmp_path):
    from jobwatcher import RunLock, companies, tracked

    cfg = {"companies_file": str(tmp_path / "watch.csv"), "postings_db": str(tmp_path / "postings.db")}
    assert companies.save_company_rows(cfg, [{"company": "Seed", "notes": "original"}])
    lock = tmp_path / "job_watcher.lock"
    with RunLock(lock):
        proc = _child(tmp_path, "queue")
        assert proc.returncode == 0, proc.stderr
        assert companies.load_company_rows(cfg)[0]["notes"] == "original"
    first, = tracked.pending_company_edits(cfg)
    proc = _child(tmp_path, "crash")
    assert proc.returncode == 73, proc.stderr
    assert companies.load_company_rows(cfg)[0]["notes"] == "pending"
    assert tracked.pending_company_edits(cfg) == [first]
    newer = tracked.queue_company_edit(cfg, "Seed", {"notes": "newer"})
    with RunLock(lock):
        applied = tracked.save_company_rows_with_edits(cfg, companies.load_company_rows(cfg))
    assert applied == [first[0], newer]
    assert companies.load_company_rows(cfg)[0]["notes"] == "newer"
    assert not tracked.pending_company_edits(cfg)


def test_watchlist_across_restarts(tmp_path):
    previous = {"seed", "paused"}
    for n in range(1, 16):
        proc = _child(tmp_path, n)
        assert proc.returncode == 0, (n, proc.stderr[-1800:])
        report = json.loads(proc.stdout.splitlines()[-1])
        assert set(report["before"]) == previous, n
        rows = {r["slug"]: r for r in report["rows"]}
        assert len(rows) == len(report["rows"]), n
        eligible = {slug for day, slug in [(1, "seed"), (1, "alder"), (3, "birch"),
                                           (6, "cedar"), (13, "maple")] if day <= n}
        assert set(report["enabled"]) == eligible, n
        assert set(rows) == eligible | {"paused"} | ({"reviewed"} if n >= 10 else set()), n
        assert rows["paused"]["notes"] == "manual"
        assert rows["paused"]["careers_url"] == "https://paused.invalid/careers"
        assert rows["seed"]["notes"] == ("original" if n <= 4 else "queued")
        assert bool(report["failed"]) == (n == 4)
        assert report["queued"] == int(n == 4)
        assert report["calls"] == int(n not in (8, 9, 11, 12))
        assert report["charged"] == int(n not in (8, 9, 11, 12, 14))
        assert report["cancelled"] == (n == 7)
        if n in (8, 9):
            assert report["skip"] == ("no_key" if n == 8 else "limit")

        # Count companies only once, even when a second provider has a real posting.
        fetched = {tuple(pair) for pair in report["fetched"]}
        if n in (7, 12):
            assert not fetched
        elif n == 11:
            assert fetched == {("greenhouse", "seed")}
        else:
            assert {("greenhouse", slug) for slug in eligible} <= fetched, n
            assert eligible <= {name.lower() for name, status in report["done"] if status == "read"}, n
        assert not {"paused", "reviewed", "bad-staffing"} & {slug for _, slug in fetched}
        for slug in eligible:
            board = "greenhouse:" + slug
            assert [board, slug.title(), board + ":1"] in report["postings"], n
        if n == 2:
            assert ("lever", "alder") in fetched
        previous = set(rows)


if __name__ == "__main__":
    if not (Path(os.environ["JOBWATCHER_HOME"]) / "watchlist.fixture").is_file():
        raise RuntimeError("Use pytest to create a temporary watchlist")
    isolate_test_process()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    if sys.argv[1] in ("queue", "crash"):
        _writer(sys.argv[1])
    else:
        print(json.dumps(_run(int(sys.argv[1]))))
