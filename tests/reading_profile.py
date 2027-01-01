"""Opt-in synthetic Jobs profile. Run python -m pytest -q -s tests/reading_profile.py."""
import datetime as dt
import statistics
import time
import tracemalloc
import zlib
from contextlib import closing

import pytest

pytest.importorskip("fastapi")
from jobwatcher import server
from jobwatcher.ranking import Ranker


def measure(label, operation, repeats=9):
    expected = operation()
    times = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        actual = operation()
        times.append((time.perf_counter_ns() - start) / 1e6)
        assert actual == expected
    tracemalloc.start()
    try:
        operation()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    print(label, "median ms", round(statistics.median(times), 3), "peak traced bytes", peak)


def test_profile(tmp_path):
    cfg = {**server.load_config(), "postings_db": str(tmp_path / "fixture.db"),
           "resume": {"skills": ["SQL", "Python"]}, "titles_include": ["Engineer"], "titles_exclude": []}
    now = dt.datetime.now(dt.timezone.utc)
    jobs = {str(i): {"key": str(i), "title": "Engineer", "found": now.isoformat(), "status": "New"}
            for i in range(10000)}
    ranker = Ranker({})
    measure("neutral 10k", lambda: ranker.learned(jobs.values(), lambda job: [], now=now))
    measure("code stamp", server.code_stamp)
    blob = zlib.compress(b"Python SQL " + b"Build services. " * 256)
    with closing(server.connect(cfg)) as db:
        db.executemany("INSERT INTO postings(key,title,first_seen,open,text) VALUES(?,?,?,1,?)",
                       ((k, "Engineer", now.isoformat(), blob) for k in list(jobs)[:1000]))
        db.executemany("INSERT INTO jobs(key,data) VALUES(?, '{}')", ((k,) for k in list(jobs)[:1000]))
        db.commit()

        def rebuild():
            with db:
                db.execute("DELETE FROM meta WHERE name='skill_idf'")
            return server._skill_idf(cfg)

        assert rebuild()
        measure("skill weights 1k", rebuild, repeats=5)
        readers = server.Signals()
        tracked = dict(list(jobs.items())[:1000])
        warm = lambda: readers._read(db, tracked, None)
        assert len(warm()) == 1000
        measure("warm readings 1k", warm)
        sql = []
        db.set_trace_callback(sql.append)
        warm()
        db.set_trace_callback(None)
        print("warm SELECTs", sum(q.startswith("SELECT") for q in sql))
