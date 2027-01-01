"""Opt-in SQLite microbenchmarks: python -m pytest -q -s tests/storage_profile.py."""
from contextlib import closing
import datetime as dt
import json
import sqlite3
import statistics
import time
import tracemalloc

from jobwatcher import analytics, tracked
from jobwatcher.store import PostingStore

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)


def _measure(name, operation):
    expected = operation()
    elapsed, cpu = [], []
    for _ in range(9):
        start, work = time.perf_counter(), time.process_time()
        actual = operation()
        cpu.append(time.process_time() - work)
        elapsed.append(time.perf_counter() - start)
        assert actual == expected
    tracemalloc.start()
    try:
        assert operation() == expected
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    print(name, "wall ms (min/median/max)", [round(t * 1000, 2) for t in
          (min(elapsed), statistics.median(elapsed), max(elapsed))],
          "median CPU ms", round(statistics.median(cpu) * 1000, 2), "peak Python bytes", peak)


def test_storage_profile(tmp_path):
    print("SQLite", sqlite3.sqlite_version)
    cfg = {"postings_db": str(tmp_path / "postings.db")}
    with closing(tracked.connect(cfg)) as db, db:
        data = json.dumps({"status": "New", "notes": "fixture " * 64})
        db.executemany("INSERT INTO jobs(key,data) VALUES (?,?)", ((str(i), data) for i in range(10000)))
        db.executemany("INSERT INTO opens(key,at) VALUES (?,?)",
                       ((str(i % 100), NOW.isoformat()) for i in range(300)))
    _measure("opens/10000", lambda: tracked.opens_report(cfg, now=NOW))
    with closing(PostingStore(cfg["postings_db"])) as store:
        rows = [dict(key=str(i), title="Engineer", text=f"Posting {i}. " + "fixture " * 120,
                     url="https://example.test/", locations=["Toronto"]) for i in range(1000)]
        store.save_board("b", "Test", "fixture", rows, NOW, True, True)
        later = NOW + dt.timedelta(hours=1)

        def rescan():
            return store.save_board("b", "Test", "fixture", rows, later, True, False)

        _measure("unchanged/1000", rescan)
        statements = []
        store.db.set_trace_callback(lambda sql: statements.append(sql.split()[0]))
        rescan()
        store.db.set_trace_callback(None)
        print("statements", len(statements), "selects", statements.count("SELECT"))
        with store.db:
            store.db.executemany("INSERT INTO postings(key,first_seen,open) VALUES (?,?,1)",
                                 ((str(i), (NOW - dt.timedelta(hours=i // 1000)).isoformat())
                                  for i in range(1000, 50000)))
        _measure("daily/50000", lambda: analytics.postings_by_day(store.db, NOW))
