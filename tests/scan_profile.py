"""Synthetic local work, excluding network and SQLite. Run with python -m pytest -q -s tests/scan_profile.py."""
import datetime as dt
import json
import statistics
import time
import tracemalloc

from jobwatcher import DEFAULTS, filters, runner


NOW = dt.datetime(2026, 12, 21, tzinfo=dt.timezone.utc)


def _measure(name, run):
    expected = run()
    wall, cpu = [], []
    for _ in range(7):
        start, process = time.perf_counter(), time.process_time()
        result = run()
        wall.append(round((time.perf_counter() - start) * 1000, 2))
        cpu.append(round((time.process_time() - process) * 1000, 2))
        assert result == expected
    tracemalloc.start()
    try:
        assert run() == expected
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    print(json.dumps(dict(case=name, wall_ms=wall, median_ms=statistics.median(wall),
                          median_cpu_ms=statistics.median(cpu), peak_python_bytes=peak)))


def test_local_filter():
    rules = filters.Rules({**DEFAULTS, "stack_keywords": ["React"]})
    rows = [dict(key=str(i), board=f"greenhouse:c{i % 1000}", provider="greenhouse", company=f"C{i % 1000}",
                 title="Sales Manager" if i % 5 else "Frontend Developer", locations='["Toronto"]',
                 posted=NOW.isoformat(), has_text=1, url="https://example.invalid/job") for i in range(10000)]

    class Store:
        def open_postings(self, boards):
            return iter(rows)

        def text_of(self, key):
            return "Requirements:\nReact and TypeScript. " * 5

    state = dict(jobs={}, catchup_ready=True, catchup_shown=[f"greenhouse:c{i}" for i in range(1000)])

    def run():
        return filters.find_new_matches(Store(), state, rules, NOW, rules.max_age, None)

    assert len(run()) == 2000
    _measure("10000 postings across 1000 shown boards", run)


def test_board_dispatch(monkeypatch):
    # Empty verified boards isolate the bookkeeping even when the provider has no vacancies.
    rows = [dict(company=f"C{i}", board="greenhouse", slug=f"c{i}") for i in range(1000)]
    tracked = {f"greenhouse:c{i % 1000}:{i}" for i in range(10000)}
    monkeypatch.setattr(runner, "load_company", lambda entry, *_: ("greenhouse", {"slug": entry, "jobs": []}))
    state = {"resolved": {}}

    def run():
        keys = frozenset(tracked)
        return sum(runner.fetch_board(row, state, None, {}, NOW, dt.timedelta(days=1), None, (), 25,
                                      tracked=keys)["details"] for row in rows)

    assert run() == 0
    _measure("1000 boards with 10000 tracked keys", run)
