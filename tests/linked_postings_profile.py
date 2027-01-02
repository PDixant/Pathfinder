"""Run python -m pytest -q -s tests/linked_postings_profile.py on each revision."""
from contextlib import closing
import sqlite3
import statistics
import time
import tracemalloc

from jobwatcher.found import found_on_google


def test_sparse_board_profile():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE postings(board, key, company, provider, title, locations, url, posted,"
                   " first_seen, baseline, open, text)")
        db.executemany("INSERT INTO postings(board,key,open) VALUES ('ashby:X',?,1)",
                       ((f"ashby:X:{n}",) for n in range(5000)))
        for count in (1, 500):
            ids = range(5000 - count, 5000)
            hits = [{"url": f"https://jobs.ashbyhq.com/X/{n}"} for n in ids]
            history = [{"searches": [{"results": hits}]}]
            expected = [f"ashby:X:{n}" for n in ids]
            tracked = set(expected)
            queries, samples = [], []
            db.set_trace_callback(queries.append)
            for attempt in range(6):
                queries.clear()
                if attempt == 5:
                    tracemalloc.start()
                try:
                    start = time.perf_counter()
                    result = found_on_google(history, db, tracked, [], {}, None, None)
                    elapsed = (time.perf_counter() - start) * 1000
                    if attempt == 5:
                        peak = tracemalloc.get_traced_memory()[1]
                    else:
                        samples.append(elapsed)
                finally:
                    if attempt == 5:
                        tracemalloc.stop()
                assert [r["key"] for r in result] == expected
                assert all(r["kind"] == "match" for r in result)
                assert len(queries) == 2
            print(count, "links", statistics.median(samples), "ms", peak, "peak Python bytes")
