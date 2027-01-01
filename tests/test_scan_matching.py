"""Invariants of one pass over saved postings and one run across multiple boards."""
import datetime as dt
import json
import random

from jobwatcher import DEFAULTS, filters, runner
from jobwatcher.store import PostingStore

NOW = dt.datetime(2026, 11, 1, 6, tzinfo=dt.timezone.utc)


def test_match_pass_reloads_shown_boards_and_policy():
    rng = random.Random(20270101)
    rows = [dict(key=str(i), company="Acme", provider="lever", board=f"lever:c{i % 9}", url="x",
                 posted=(NOW - dt.timedelta(hours=rng.choice([0, 24, 72]))).isoformat(),
                 locations=json.dumps([rng.choice(["Toronto; Paris", "Remote, CA", "Vancouver"])]),
                 title=rng.choice(["SWE", "Frontend Developer", "Sales", "Front-End"]), has_text=1)
            for i in range(100)]

    class Store:
        def open_postings(self, boards):
            return iter(rows)

        def text_of(self, key):
            return "Requirements:\nReact and TypeScript."

    store = Store()
    state = {"jobs": {}}
    for i in range(10):
        rules = filters.Rules({**DEFAULTS, "title_aliases": bool(i % 2), "stack_keywords": ["React"]})
        expected = []
        for row in rows:
            if row["key"] in state["jobs"]:
                continue
            catchup = state.get("catchup_ready", False) and row["board"] not in state["catchup_shown"]
            match = filters.check_posting(row, store.text_of, rules, NOW, rules.max_age, None, catchup)[2]
            if match:
                expected.append(match)
        assert filters.find_new_matches(store, state, rules, NOW, rules.max_age, None) == expected
        filters.mark_catchup_shown(state, [f"lever:c{i}"])
        state["jobs"] = {str(rng.randrange(100)): {}}


def test_workers_see_pre_scan_tracked_jobs_and_shown_boards(tmp_path, monkeypatch):
    rows = [dict(company=f"C{i}", board="greenhouse", slug=f"c{i}", enabled="yes") for i in range(20)]
    state = {"jobs": {"previous": {}}, "resolved": {}, "companies": {},
             "catchup_ready": True, "catchup_shown": ["greenhouse:c0"]}
    seen = []

    def fetch(row, *args):
        tracked, _, shown = args[-3:]
        seen.append((tracked, shown))
        return dict(row=row, provider="greenhouse", res={"slug": row["slug"], "complete": True},
                    postings=[], details=0)

    def saved(boards):
        state["jobs"]["added"] = {}

    monkeypatch.setattr(runner, "fetch_board", fetch)
    store = PostingStore(tmp_path / "postings.db")
    try:
        runner.fetch_all({"parallel_requests": 2}, state, store, rows, None, NOW, dt.timedelta(days=5),
                         None, False, on_saved=saved)
    finally:
        store.close()
    assert len(seen) == len(rows)
    assert "added" in state["jobs"]
    assert all(tracked is seen[0][0] and shown is seen[0][1] for tracked, shown in seen)
    assert all(isinstance(index, frozenset) for index in seen[0])
    assert all(tracked == {"previous"} and shown == {"greenhouse:c0"} for tracked, shown in seen)
    assert set(state["catchup_shown"]) == {f"greenhouse:c{i}" for i in range(len(rows))}


def test_detail_rotation_keeps_priority_and_pending_counts(monkeypatch):
    calls = []

    def listing(key, title):
        def detail():
            calls.append(key)
            return {"text": "React"} if key != "unknown-4" else {}

        return dict(key=key, title=title, url="https://example.invalid/job", locations=["Toronto"],
                    posted=NOW, load_detail=detail)

    def load(*args):
        jobs = [listing(f"match-{i}", "Frontend Developer") for i in range(12)]
        jobs.extend(listing(f"unknown-{i}", "Unknown") for i in range(5))
        return "greenhouse", dict(slug="x", jobs=jobs)

    monkeypatch.setattr(runner, "load_company", load)
    row = dict(company="X", board="greenhouse", slug="x", _pipeline_offset=4)
    result = runner.fetch_board(row, {"resolved": {}}, filters.Rules(DEFAULTS), {}, NOW,
                                dt.timedelta(days=1), None, set(), 10)
    assert calls == [f"match-{i}" for i in range(8)] + ["unknown-4", "unknown-0"]
    assert result["res"]["pending_matches"] == 4
    assert result["res"]["pending_details"] == 8
    assert result["res"]["next_detail"] == 1
    assert result["details"] == 10


def test_work_checks_only_read_applicable_evidence(monkeypatch):
    calls = []

    def flags(text):
        calls.append(text)
        return [{"id": "clearance"}]

    monkeypatch.setattr(filters, "work_auth", flags)
    office = filters.Rules({**DEFAULTS, "reject_on_site": True})
    assert filters._work_reject(office, "Engineer", ["Toronto"], "On-site") == ("on_site", "The posting is on-site")
    assert calls == []
    clearance = filters.Rules({**DEFAULTS, "reject_clearance": True})
    assert filters._work_reject(clearance, "Engineer", [], "Clearance")[0] == "clearance"
    assert calls == ["Clearance"]
