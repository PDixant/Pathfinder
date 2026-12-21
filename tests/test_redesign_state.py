"""Dec 2026 redesign: the Interested decision, editable applied dates, and one rule per count."""
import datetime as dt

import pytest

from jobwatcher import counts, filters, tracked
from jobwatcher.base import STATUSES, APPLICATION_STATUSES
from jobwatcher.server import follow_ups, pipeline_stats


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    monkeypatch.setattr(tracked, "STATE_PATH", tmp_path / "state.json")
    return {"postings_db": str(tmp_path / "postings.db"), "outreach": {"follow_up_after_days": 7}}


def _job(key, status="New", **extra):
    return {"key": key, "title": f"Engineer {key}", "company": f"Co {key}", "status": status, "open": True,
            "found": "2026-12-20T07:00:00+00:00", **extra}


def test_interested_is_a_decision_not_an_application():
    assert "Interested" in STATUSES and "Interested" not in APPLICATION_STATUSES
    assert not tracked.is_application({"status": "Interested"})
    # Re-filter only prunes unacted New or Old jobs, so Interested survives a settings change.
    assert not filters.unacted({"status": "Interested"})


def test_interested_leaves_to_review_and_comes_back(cfg):
    for k in "abc":
        tracked.add_job(cfg, k, _job(k))
    jobs = tracked.load_jobs(cfg)
    assert counts.match_counts(jobs)["to_review"] == 3

    tracked.edit_job(cfg, "a", {"status": "Interested"})
    jobs = tracked.load_jobs(cfg)
    c = counts.match_counts(jobs)
    assert (c["to_review"], c["interested"], c["applications"]) == (2, 1, 0)

    undo = {}
    tracked.edit_job(cfg, "a", {"status": "New"}, capture=undo)  # Move back to review
    jobs = tracked.load_jobs(cfg)
    assert counts.match_counts(jobs)["to_review"] == 3 and counts.interested_count(jobs) == 0


def test_interested_then_applied_counts_as_one_application(cfg):
    tracked.add_job(cfg, "a", _job("a"))
    tracked.edit_job(cfg, "a", {"status": "Interested"})
    job = tracked.edit_job(cfg, "a", {"status": "Applied"})
    assert job["applied"]
    jobs = tracked.load_jobs(cfg)
    assert counts.applications_count(jobs) == 1 == pipeline_stats(jobs)["applied_total"]
    assert counts.interested_count(jobs) == 0


def test_closed_interested_job_is_not_counted_as_interested(cfg):
    tracked.add_job(cfg, "a", _job("a", status="Interested", open=False))
    assert counts.interested_count(tracked.load_jobs(cfg)) == 0


def test_applied_date_can_be_set_for_applications_made_elsewhere(cfg):
    tracked.add_job(cfg, "a", _job("a"))
    job = tracked.edit_job(cfg, "a", {"status": "Applied", "applied": "2026-12-01"})
    assert job["applied"].startswith("2026-12-01T12:00")
    assert job["status_changed"].startswith("2026-12-01")  # follow-ups count from the real date
    jobs = tracked.load_jobs(cfg)
    now = dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc)
    assert [d["key"] for d in follow_ups(cfg, jobs, now)] == ["a"]


def test_applied_date_edit_is_undoable_and_validated(cfg):
    tracked.add_job(cfg, "a", _job("a", status="Applied", applied="2026-12-18T09:00:00+00:00"))
    undo = {}
    tracked.edit_job(cfg, "a", {"applied": "2026-12-10"}, capture=undo)
    assert undo.get("group") == "status"
    restored = tracked.edit_job(cfg, "a", {}, undo=undo)
    assert restored["applied"] == "2026-12-18T09:00:00+00:00"
    with pytest.raises(ValueError):
        tracked.edit_job(cfg, "a", {"applied": "not a date"})
    future = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=10)).date().isoformat()
    with pytest.raises(ValueError):
        tracked.edit_job(cfg, "a", {"applied": future})
    tracked.add_job(cfg, "b", _job("b"))
    with pytest.raises(ValueError):
        tracked.edit_job(cfg, "b", {"applied": "2026-12-01"})  # not an application yet


def test_new_since_counts_only_undecided_jobs_found_after_last_seen():
    jobs = {"a": _job("a", found="2026-12-20T07:00:00+00:00"),
            "b": _job("b", found="2026-12-19T07:00:00+00:00"),
            "c": _job("c", status="Interested", found="2026-12-20T07:00:00+00:00")}
    assert counts.new_since(jobs, "2026-12-20T00:00:00+00:00") == 1
    assert counts.new_since(jobs, None) is None


def test_needs_you_and_issue_counts():
    jobs = {"o": _job("o", status="Offer", applied="2026-12-01T00:00:00+00:00"),
            "i": _job("i", status="Interested")}
    assert counts.needs_you_count([{"key": "x"}], jobs) == 2  # one follow-up due plus one offer; Interested never
    rows = [{"company": "A"}, {"company": "B"}, {"company": "C", "enabled": "no"}]
    companies = {"A": {"result": "NOT FOUND"}, "B": {"result": "OK"}, "C": {"result": "ERROR"}}
    on = lambda r: (r.get("enabled") or "yes") != "no"  # noqa: E731
    assert counts.issue_count(rows, companies, on) == 1


@pytest.mark.parametrize("status,to_review,interested,application", [
    ("New", True, False, False), ("Old", True, False, False), ("Interested", False, True, False),
    ("Skipped", False, False, False), ("Applied", False, False, True), ("Interviewing", False, False, True),
    ("Offer", False, False, True), ("Rejected", False, False, True)])
def test_truth_table(status, to_review, interested, application):
    job = _job("k", status=status, **({"applied": "2026-12-01T00:00:00+00:00"} if status in APPLICATION_STATUSES else {}))
    jobs = {"k": job}
    assert (counts.match_counts(jobs)["to_review"] == 1) is to_review
    assert (counts.interested_count(jobs) == 1) is interested
    assert tracked.is_application(job) is application


def test_seen_route_returns_the_previous_visit(tmp_path, monkeypatch):
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from jobwatcher import server
    monkeypatch.setattr(server, "STATE_PATH", tmp_path / "state.json")
    with TestClient(server.create_app("t"), base_url="http://127.0.0.1", headers={"X-Token": "t"}) as client:
        first = client.post("/api/jobs/seen").json()
        second = client.post("/api/jobs/seen").json()
        assert first["previous"] is None and second["previous"] == first["now"]
        assert client.post("/api/jobs/seen", headers={"X-Token": "wrong"}).status_code in (401, 403)


def test_an_application_never_moves_back_to_interested(cfg):
    tracked.add_job(cfg, "a", _job("a", status="Applied", applied="2026-12-01T00:00:00+00:00"))
    with pytest.raises(ValueError):
        tracked.edit_job(cfg, "a", {"status": "Interested"})
    assert tracked.load_jobs(cfg)["a"]["status"] == "Applied"


def test_applied_date_not_long_before_the_job_was_found(cfg):
    tracked.add_job(cfg, "a", _job("a", status="Applied", applied="2026-12-20T09:00:00+00:00"))
    with pytest.raises(ValueError):
        tracked.edit_job(cfg, "a", {"applied": "2026-09-01"})
    assert tracked.edit_job(cfg, "a", {"applied": "2026-11-01"})["applied"].startswith("2026-11-01")
