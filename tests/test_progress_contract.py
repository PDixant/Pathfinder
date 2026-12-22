"""Hermetic acquisition tests; no user data, credentials or live transport."""
import json
from types import SimpleNamespace

import pytest

from jobwatcher import acquisition, base, boards, systems


def scan(fetch, previous=None, cap=3, scope="all"):
    with acquisition.scan_context(previous) as evidence:
        items, complete, _, _ = base.scan_recent(fetch, lambda r: r.get("age"), lambda r: r.get("id"),
                                                 2, max_pages=cap, scope=scope)
        result = {"res": base.result("x", list(items.values()), complete=complete)}
        evidence.attach(result)
        return items, result


def test_short_pages_and_old_prefix_do_not_hide_fresh_tail():
    pages = {0: ([{"id": "old", "age": 75, "title": "Old"}], 2),
             1: ([{"id": "fresh", "age": 0, "title": "New"}], 2)}
    rows, out = scan(pages.get)
    assert list(rows) == ["old", "fresh"]
    assert out["metrics"]["outcome"] == "complete"
    assert out["metrics"]["raw"] == out["metrics"]["pages"] == 2


def test_resume_across_serialization_is_scoped_partial_and_safe():
    offsets = []

    def page(offset):
        offsets.append(offset)
        return [{"id": f"secret-{i}", "title": "Engineer"} for i in range(offset, min(7, offset + 2))], 7

    _, first = scan(page, cap=2, scope="query-secret")
    cursor = json.dumps(first["progress"])
    assert "secret" not in cursor and first["metrics"]["continuation"]
    rows, resumed = scan(page, json.loads(cursor), cap=2, scope="query-secret")
    assert "secret-4" in rows and offsets == [0, 2, 0, 4]
    rows, tail = scan(page, resumed["progress"], cap=2, scope="query-secret")
    assert "secret-6" in rows and not tail["metrics"]["continuation"]
    assert tail["metrics"]["outcome"] == "partial"
    scan(page, json.loads(cursor), cap=2, scope="different-source")
    assert offsets[-2:] == [0, 2]


@pytest.mark.parametrize("second", [None, 4, -1, True, "unknown"])
def test_invalid_or_changed_total_preserves_inventory(second):
    def page(offset):
        return [{"id": offset, "title": "Role"}], second if offset else 2
    _, out = scan(page)
    assert not out["res"]["complete"]


def test_mid_scan_rate_limit_and_repeated_page_preserve_rows():
    def fetch(offset):
        if offset:
            raise base.RateLimited("slow down")
        return [{"id": "a", "title": "One"}], 4
    rows, out = scan(fetch)
    assert list(rows) == ["a"]
    assert out["metrics"]["failure"] == "rate_limited" and out["metrics"]["continuation"]
    rows, out = scan(lambda _: ([{"id": "a", "title": "One"}, {}], 4))
    assert out["metrics"]["invalid"] == 2 and out["metrics"]["duplicates"] == 1
    assert not out["res"]["complete"] and list(rows) == ["a"]


@pytest.mark.parametrize("code, reason", [(403, "blocked"), (404, "not_found"), (200, "malformed")])
def test_bad_http_status_does_not_become_empty(monkeypatch, code, reason):
    reply = SimpleNamespace(status_code=code, close=lambda: None, headers={"Content-Type": "text/html"})
    monkeypatch.setattr(base, "session", lambda: SimpleNamespace(get=lambda *a, **k: reply))
    monkeypatch.setattr(base.LIMITER, "wait", lambda site: None)
    with acquisition.scan_context() as evidence:
        assert base._request("GET", "https://example.test", retries=1) is None
        out = {"missing": True}
        evidence.attach(out)
    assert out["metrics"]["outcome"] == reason
    assert out["metrics"]["raw"] is None


def test_workday_zero_country_facets_still_find_remote(monkeypatch):
    def fake(tenant, shard, site, term, offset, only=None):
        assert not only
        return {"jobPostings": [{"externalPath": f"/job/{i}", "title": "Developer",
                                "locationsText": "Remote" if i == 20 else "India"}
                               for i in range(offset, min(21, offset + 20))],
                "facets": [{"facetParameter": "country", "values": [{"descriptor": "India", "id": "i", "count": 21}]}],
                "total": 0 if offset else 21}
    monkeypatch.setattr(boards, "_wd_list", fake)
    monkeypatch.setitem(base.SETTINGS, "countries", {"canada"})
    with acquisition.scan_context():
        found = boards.fetch_workday("acme/wd5/Ext")
    assert found["jobs"][-1]["locations"] == ["Remote"] and found["complete"]


def test_ukg_zero_and_changed_totals(monkeypatch):
    monkeypatch.setattr(systems, "post_json", lambda *a: {"opportunities": [], "totalCount": 0})
    assert systems.ukg("home", "board")["complete"]
    monkeypatch.setattr(systems, "post_json", lambda _, data: {
        "opportunities": [{"Id": data["opportunitySearch"]["Skip"]}], "totalCount": 2 - data["opportunitySearch"]["Skip"]})
    assert not systems.ukg("home", "board")["complete"]
