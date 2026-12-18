"""Opt-in synthetic benchmark: python -m pytest -q -s tests/performance_hot_paths.py.

Run each parameter in a fresh process for comparable RSS high-water marks.
"""
import datetime as dt
import json
import os
import random
import sqlite3
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not os.getenv("PATHFINDER_HOT_PATHS"),
    reason="Set PATHFINDER_HOT_PATHS=1 to run the synthetic benchmark.",
)

from jobwatcher import runner
from jobwatcher.config import load_config
from jobwatcher.signals import posting_history
from jobwatcher.store import PostingStore
from jobwatcher.tracker import read_excel_edits, write_excel


NOW = dt.datetime(2026, 12, 17, tzinfo=dt.timezone.utc)


def _report(case, **evidence):
    status = Path("/proc/self/status")
    rss = next((int(line.split()[1]) for line in status.read_text().splitlines() if line.startswith("VmHWM:")), None) \
        if status.exists() else None
    print(json.dumps({"case": case, "rss_hwm_kib": rss, **evidence}))


def _elapsed(call):
    start = time.perf_counter()
    value = call()
    return round((time.perf_counter() - start) * 1000, 1), value


def _disk(db, path):
    pages = db.execute("PRAGMA page_count").fetchone()[0]
    free = db.execute("PRAGMA freelist_count").fetchone()[0]
    page_size = db.execute("PRAGMA page_size").fetchone()[0]
    boards = db.execute("SELECT COUNT(DISTINCT board) FROM postings").fetchone()[0]
    rows = db.execute("SELECT COUNT(*), SUM(open), COUNT(text), COALESCE(SUM(length(text)),0) FROM postings").fetchone()
    return dict(pages=pages, free_pages=free, live_pages=pages - free, page_size=page_size,
                main_bytes=path.stat().st_size,
                wal_bytes=path.with_name(path.name + "-wal").stat().st_size
                if path.with_name(path.name + "-wal").exists() else 0,
                boards=boards, postings=rows[0], open=rows[1], described=rows[2], description_bytes=rows[3])


def test_disk(tmp_path):
    path = tmp_path / "postings.db"
    store = PostingStore(path)
    db = store.db
    db.execute("PRAGMA journal_mode=WAL")
    # 77 ordinary boards and three noisier boards; each rotates one quarter of its jobs.
    # Deterministic varied text is not an all-identical compression best case.
    words = "python build deliver access design platform resilient stable simplify support analysis test ".split()
    rng = random.Random(4875)
    texts = [" ".join(rng.choices(words, k=500)) for _ in range(500)]
    sizes = [1600] * 3 + [200] * 77
    keeper = {"0:0", "0:1200"}
    db.execute("CREATE TABLE jobs (key TEXT PRIMARY KEY, data TEXT NOT NULL, edited TEXT)")
    db.executemany("INSERT INTO jobs VALUES (?, ?, ?)", [(key, '{"status":"Applied","notes":"keep"}', NOW.isoformat())
                                                        for key in keeper])
    db.commit()
    for day, epoch in ((0, 0), (1, 0), (3, 1), (6, 1), (8, 2), (10, 3), (13, 3), (16, 3)):
        stamp = NOW + dt.timedelta(days=day)
        reader = sqlite3.connect(path) if day == 6 else None
        if reader:
            reader.execute("BEGIN")
            pinned = reader.execute("SELECT COUNT(text) FROM postings").fetchone()[0]
        start = time.perf_counter()
        new = 0
        for board, size in enumerate(sizes):
            rotating = size // 4
            postings = [dict(key=f"{board}:{i if i < size - rotating else i + epoch * rotating}",
                             title=f"Engineer team {i % 25}", locations=["Toronto, ON"], posted=NOW,
                             url=f"https://example.invalid/{board}/{i}", text=texts[(board + i) % len(texts)])
                        for i in range(size)]
            new += store.save_board(f"fixture:{board}", f"Fixture {board}", "fixture", postings, stamp,
                                    complete=True, first_time=(day == 0))
        scan_ms = round((time.perf_counter() - start) * 1000, 1)
        prune_ms, (deleted, dropped) = _elapsed(lambda: store.prune(5, keeper, stamp))
        assert all(store.text_of(key) for key in keeper)
        if epoch == 0 and day > 0 or day in (6, 13, 16):
            assert new == 0
        _report("disk", day=day, epoch=epoch, new=new, deleted=deleted, dropped=dropped,
                scan_ms=scan_ms, prune_ms=prune_ms, reader_pinned=bool(reader), **_disk(db, path))
        if reader:
            assert reader.execute("SELECT COUNT(text) FROM postings").fetchone()[0] == pinned
            reader.close()
    groups = [dict(key=f"{board}:0", company=f"Fixture {board}", title="Engineer team 0", open=True)
              for board in range(80)]
    history_ms, expected = _elapsed(lambda: posting_history(db, groups, NOW))
    query = "EXPLAIN QUERY PLAN SELECT key, company, title, first_seen FROM postings WHERE company IN (?, ?)"
    without = [r[3] for r in db.execute(query, ("Fixture 0", "Fixture 1"))]
    db.execute("CREATE INDEX bench_postings_company ON postings(company)")
    with_index = [r[3] for r in db.execute(query, ("Fixture 0", "Fixture 1"))]
    indexed_ms, indexed = _elapsed(lambda: posting_history(db, groups, NOW))
    assert indexed == expected
    _report("history", unindexed=without, indexed=with_index, history_ms=history_ms, indexed_ms=indexed_ms)
    store.close()


def test_queue(tmp_path, monkeypatch):
    size = int(os.getenv("PATHFINDER_QUEUE_BOARDS", 12000))
    rows = [dict(company=f"Company {i}", board=("greenhouse", "lever", "ashby")[i % 3],
                 slug=f"company-{i}", enabled="yes", status="ok") for i in range(size)]
    actual_executor = runner.ThreadPoolExecutor
    queued = high = 0
    from threading import Lock
    lock = Lock()

    class CountedExecutor(actual_executor):
        def submit(self, *args, **kwargs):
            nonlocal queued, high
            with lock:
                queued += 1
                high = max(high, queued)
            future = super().submit(*args, **kwargs)
            previous_result = future.result

            def result(*args, **kwargs):
                nonlocal queued
                with lock:
                    queued -= 1
                return previous_result(*args, **kwargs)
            future.result = result
            return future

    def fetch(row, *_args):
        n = int(row["slug"].rsplit("-", 1)[1])
        keys = [f"{n}:{i}" for i in range(30 if n % 17 == 0 else 0)]
        return dict(row=row, provider=row["board"], res={"slug": row["slug"], "complete": True},
                    postings=[dict(key=key, title="Engineer", url="https://example.invalid", text=key * 200)
                              for key in keys], details=0)

    monkeypatch.setattr(runner, "ThreadPoolExecutor", CountedExecutor)
    monkeypatch.setattr(runner, "fetch_board", fetch)
    notified = []
    store = PostingStore(tmp_path / "postings.db")
    cfg = {"parallel_requests": 8, "check_all_every_run": True}
    state = {"resolved": {}, "companies": {}}
    elapsed, (_, stats) = _elapsed(lambda: runner.fetch_all(cfg, state, store, rows, None, NOW,
                                                           dt.timedelta(days=5), None, False,
                                                           on_saved=lambda batch: notified.append(len(batch))))
    assert stats["fetched"] == size
    assert queued == 0
    _report("queue", elapsed_ms=elapsed, boards=size, peak_unconsumed_futures=high,
            saved_boards=sum(notified), peak_save_batch=max(notified))
    store.close()


@pytest.mark.parametrize("kind", ["csv", "xlsx-app", "xlsx-legacy"])
def test_exports(tmp_path, kind):
    jobs = {}
    for i in range(10000):
        key = f"fixture:{i}"
        jobs[key] = dict(key=key, title=f"Engineer {i}", url=f"https://example.invalid/{i}", locations=["Toronto, ON"],
                         company=f"Fixture {i % 100}", found=NOW.isoformat(), posted=NOW.isoformat(), open=True,
                         region="Toronto", stack=["Python", "SQL"], provider="fixture", level="Mid", status="Applied",
                         notes="Synthetic notes", outreach="")
    if kind == "csv":
        store = PostingStore(tmp_path / "postings.db")
        for i in range(100):
            store.save_board(f"fixture:{i}", f"Fixture {i}", "fixture",
                             [dict(jobs[f"fixture:{j}"], posted=NOW) for j in range(i, 10000, 100)],
                             NOW, complete=True, first_time=False)
        target = tmp_path / "all.csv"
        elapsed, _ = _elapsed(lambda: store.export_csv(target, jobs, now=NOW))
        store.close()
        _report(kind, write_ms=elapsed, bytes=target.stat().st_size)
    else:
        target = tmp_path / "jobs.xlsx"
        cfg = load_config()
        elapsed, _ = _elapsed(lambda: write_excel(target, {"jobs": jobs}, cfg, {}))
        read_ms = None
        if kind == "xlsx-legacy":
            read_ms, edits = _elapsed(lambda: read_excel_edits(target))
            assert len(edits) == len(jobs)
        _report(kind, write_ms=elapsed, read_ms=read_ms, bytes=target.stat().st_size)
