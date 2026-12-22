"""S02: a careers site's list can't prove it is complete, so a posting that leaves it becomes "unverified", never
closed by its absence alone. Positive evidence closes it (its own page answers 404/410, or its own job data has
expired); its page still publishing the job makes it open again; anything else leaves it unverified. The recheck is
bounded per company and per run, skipped after a complete read, and never repeated within days. Fictional sites only."""
import datetime as dt
import json

import pytest

import jobwatcher as jw
from jobwatcher import runner, website
from jobwatcher.store import PostingStore

NOW = dt.datetime(2026, 12, 21, 12, tzinfo=dt.timezone.utc)
BOARD = "website:https://careers.fixture.test/jobs"


def posting(key):
    return {"key": key, "title": "Software Engineer", "locations": ["Toronto"], "url": f"https://careers.fixture.test/jobs/{key}",
            "posted": None}


def page(valid_through=None):
    data = {"@type": "JobPosting", "title": "Software Engineer", "description": "<p>Build.</p>"}
    if valid_through:
        data["validThrough"] = valid_through
    return f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'


@pytest.mark.parametrize(("answer", "said"), [
    ("404", "gone"), ("410", "gone"),
    (page(), "present"),
    (page("2026-01-01"), "gone"),          # its own data says it expired
    ("<html><h1>Careers</h1></html>", None),  # redirected to the careers page: no evidence
    ("500", None), ("403", None), ("blocked", None), ("robots", None),
])
def test_a_postings_own_page_is_evidence_only_when_it_is_clear(monkeypatch, answer, said):
    from jobwatcher import acquisition
    monkeypatch.setattr(website, "robots_allow", lambda url: answer != "robots")

    def get_page(url, retries=2):
        if answer == "blocked":
            raise jw.base.BlockedAddress("private address")
        if answer.isdigit():
            acquisition.http_failure(int(answer))
            return None
        return url, answer
    monkeypatch.setattr(website, "get_page", get_page)
    assert website.posting_page_state("https://careers.fixture.test/jobs/1") == said


@pytest.fixture
def store(tmp_path):
    found = PostingStore(tmp_path / "p.db")
    yield found
    found.close()


def test_store_transitions_keep_identity_and_touch_only_unverified_rows(store):
    store.save_board(BOARD, "Fixture", "website", [posting("a"), posting("b"), posting("c")], NOW - dt.timedelta(days=4), False, False)
    store.save_board("website:https://other.fixture.test", "Other", "website", [posting("z")], NOW - dt.timedelta(days=4), False, False)
    store.save_board(BOARD, "Fixture", "website", [posting("c")], NOW - dt.timedelta(days=3), False, False)  # a, b left the list
    states = dict(store.db.execute("SELECT key, availability FROM postings").fetchall())
    assert states == {"a": "unverified", "b": "unverified", "c": "open", "z": "open"}  # absence alone closes nothing
    found = store.unverified_postings((NOW - dt.timedelta(days=2)).isoformat())
    assert {k for k, _ in found[BOARD]} == {"a", "b"} and "website:https://other.fixture.test" not in found
    assert store.resolve_unverified(BOARD, {"a": "gone", "b": "present", "c": "gone", "z": "gone"}, NOW.isoformat()) == 2
    rows = {r["key"]: (r["open"], r["availability"]) for r in store.db.execute("SELECT key, open, availability FROM postings")}
    assert rows == {"a": (0, "closed"), "b": (1, "open"), "c": (1, "open"), "z": (1, "open")}  # c and z were not unverified
    store.save_board(BOARD, "Fixture", "website", [posting("a"), posting("c")], NOW + dt.timedelta(days=1), False, False)
    assert store.status_of(["a"]) == {"a": True}  # it came back: open again, same key and row
    assert tuple(store.db.execute("SELECT availability, closed FROM postings WHERE key='a'").fetchone()) == ("open", None)


def _run(monkeypatch, store, state, listed, said, complete=False, now=NOW):
    asked = []

    def fake_board(row, *args):
        return {"row": row, "provider": "website", "details": 0, "postings": [posting(k) for k in listed],
                "res": {"slug": "https://careers.fixture.test/jobs", "complete": complete, "note": ""}}

    def page_state(url):
        asked.append(url.rsplit("/", 1)[1])
        return said.get(url.rsplit("/", 1)[1])
    monkeypatch.setattr(runner, "fetch_board", fake_board)
    monkeypatch.setattr(website, "posting_page_state", page_state)
    cfg = jw.load_config()
    row = {"company": "Fixture", "board": "website", "slug": "", "careers_url": "https://careers.fixture.test/jobs", "enabled": "yes"}
    runner.fetch_all(cfg, state, store, [row], jw.filters.Rules(cfg), now, dt.timedelta(days=1), None, True)
    store.db.commit()
    return sorted(asked)


def test_a_run_rechecks_missing_postings_boundedly_and_applies_only_clear_evidence(monkeypatch, store):
    keys = [f"p{i}" for i in range(8)]
    store.save_board(BOARD, "Fixture", "website", [posting(k) for k in keys], NOW - dt.timedelta(days=5), False, False)
    store.save_board(BOARD, "Fixture", "website", [posting("p7")], NOW - dt.timedelta(days=4), False, False)  # p0..p6 left the list
    state = {"resolved": {}, "jobs": {}, "companies": {}}
    asked = _run(monkeypatch, store, state, ["p7"], {"p0": "gone", "p1": "present", "p2": None})
    assert len(asked) == runner.RECHECK_PER_BOARD and asked == ["p0", "p1", "p2", "p3", "p4"]  # oldest first, bounded
    rows = {r["key"]: (r["open"], r["availability"]) for r in store.db.execute("SELECT key, open, availability FROM postings")}
    assert rows["p0"] == (0, "closed") and rows["p1"] == (1, "open") and rows["p2"] == (1, "unverified")
    assert rows["p5"] == (1, "unverified")  # not asked this run
    # the next run asks the ones not asked yet, never the same ones again within RECHECK_EVERY
    asked = _run(monkeypatch, store, state, ["p7"], {}, now=NOW + dt.timedelta(hours=1))
    assert asked == ["p5", "p6"]
    assert _run(monkeypatch, store, state, ["p7"], {}, now=NOW + dt.timedelta(hours=2)) == []


def test_a_complete_read_or_a_recent_disappearance_is_not_rechecked(monkeypatch, store):
    store.save_board(BOARD, "Fixture", "website", [posting("old"), posting("keep")], NOW - dt.timedelta(days=1), False, False)
    store.save_board(BOARD, "Fixture", "website", [posting("keep")], NOW - dt.timedelta(hours=12), False, False)
    state = {"resolved": {}, "jobs": {}, "companies": {}}
    assert _run(monkeypatch, store, state, ["keep"], {}) == []  # last seen only a day ago
    assert _run(monkeypatch, store, state, ["keep"], {"old": "gone"}, complete=True, now=NOW + dt.timedelta(days=3)) == []
