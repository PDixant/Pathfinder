"""New matches older than two days become Old. A last-run pull keeps them New for 24 hours."""
import datetime as dt
import json

from jobwatcher import aging, tracked
from jobwatcher.base import save_json

NOW = dt.datetime(2026, 12, 18, 15, tzinfo=dt.timezone.utc)
RUN = NOW - dt.timedelta(hours=3)


def _job(**extra):
    job = {"key": "k", "title": "Engineer", "company": "Maple", "status": "New", "open": True,
           "found": RUN.isoformat(), "posted": (NOW - dt.timedelta(days=3)).isoformat()}
    job.update(extra)
    return job


def test_a_new_match_older_than_two_days_and_not_from_the_last_run_becomes_old():
    earlier = NOW - dt.timedelta(days=5)
    job = _job(found=earlier.isoformat(), posted=earlier.isoformat(), notes="still interesting")
    assert aging.apply_new_aging(job, NOW, RUN, present=True)
    assert job["status"] == "Old" and job["status_changed"] == NOW.isoformat()
    assert "applied" not in job and job["notes"] == "still interesting"


def test_two_days_on_the_dot_stays_new_and_one_second_past_does_not():
    posted = NOW - aging.NEW_FOR
    fresh = _job(found=posted.isoformat(), posted=posted.isoformat())
    assert not aging.apply_new_aging(fresh, NOW, RUN, present=True)
    assert fresh["status"] == "New" and "presented_new_at" not in fresh

    older = _job(found=(posted - dt.timedelta(seconds=1)).isoformat(),
                 posted=(posted - dt.timedelta(seconds=1)).isoformat())
    assert aging.apply_new_aging(older, NOW, RUN, present=False)
    assert older["status"] == "Old"


def test_an_application_or_a_skip_is_left_alone():
    for status in ("Applied", "Interviewing", "Offer", "Rejected", "Skipped"):
        job = _job(status=status, applied=NOW.isoformat())
        assert not aging.apply_new_aging(job, NOW, RUN, present=True)
        assert job["status"] == status and "presented_new_at" not in job


def test_a_blank_status_ages_like_new_and_a_match_with_no_date_does_not():
    blank = _job(status="", found=(NOW - dt.timedelta(days=4)).isoformat(),
                 posted=(NOW - dt.timedelta(days=4)).isoformat())
    assert aging.apply_new_aging(blank, NOW, None, present=False)
    assert blank["status"] == "Old"

    undated = _job()
    undated.pop("posted")
    undated.pop("found")
    assert not aging.apply_new_aging(undated, NOW, RUN, present=True)
    assert undated["status"] == "New"


def test_last_run_uses_found_against_last_run_and_posted_or_found_for_age():
    # found is the run clock. A second of slack matches the Jobs screen.
    on_time = _job(found=(RUN - dt.timedelta(seconds=1)).isoformat())
    assert aging.apply_new_aging(on_time, NOW, RUN, present=False) is False
    assert on_time["status"] == "New" and "presented_new_at" not in on_time

    earlier = _job(found=(RUN - dt.timedelta(seconds=2)).isoformat())
    assert aging.apply_new_aging(earlier, NOW, RUN, present=True)
    assert earlier["status"] == "Old"

    # No board date: age from found, which is this match's first_seen.
    stale_run = NOW - dt.timedelta(days=3)
    undated = _job(posted=None, found=stale_run.isoformat())
    del undated["posted"]
    assert aging.apply_new_aging(undated, NOW, stale_run, present=True)
    assert undated["status"] == "New" and undated["presented_new_at"] == NOW.isoformat()


def test_viewing_the_last_run_starts_a_24_hour_hold_and_does_not_refresh_it():
    job = _job()
    assert aging.apply_new_aging(job, NOW, RUN, present=True)
    assert job["status"] == "New" and job["presented_new_at"] == NOW.isoformat()

    later = NOW + dt.timedelta(hours=23)
    assert not aging.apply_new_aging(job, later, RUN, present=True)
    assert job["status"] == "New" and job["presented_new_at"] == NOW.isoformat()

    # A run that is not a view does not age it during the hold, even after a newer run.
    assert not aging.apply_new_aging(job, later, later, present=False)
    assert job["status"] == "New"

    expired = NOW + aging.LAST_RUN_HOLD
    assert aging.apply_new_aging(job, expired, RUN, present=False)
    assert job["status"] == "Old" and job["status_changed"] == expired.isoformat()


def test_a_run_does_not_start_the_hold_for_its_own_old_matches(tmp_path, monkeypatch):
    state_path = tmp_path / "state.json"
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    monkeypatch.setattr(tracked, "STATE_PATH", state_path)
    cfg = {"postings_db": str(tmp_path / "postings.db")}
    save_json(state_path, {"last_run": RUN.isoformat()})
    old = _job(key="old", found=(NOW - dt.timedelta(days=6)).isoformat(),
               posted=(NOW - dt.timedelta(days=6)).isoformat())
    held = _job(key="held")
    tracked.add_job(cfg, "old", old)
    tracked.add_job(cfg, "held", held)

    saved = aging.age_saved_jobs(cfg, present=False, now=NOW, last_run=RUN)
    assert saved["old"]["status"] == "Old"
    assert saved["held"]["status"] == "New" and "presented_new_at" not in saved["held"]

    viewed = aging.age_saved_jobs(cfg, present=True, now=NOW)
    assert viewed["held"]["status"] == "New"
    assert viewed["held"]["presented_new_at"] == NOW.isoformat()
    assert tracked.load_jobs(cfg)["held"]["presented_new_at"] == NOW.isoformat()

    again = aging.age_saved_jobs(cfg, present=True, now=NOW + dt.timedelta(hours=1))
    assert again["held"]["presented_new_at"] == NOW.isoformat()
    assert again["old"]["status"] == "Old"


def test_a_later_run_save_keeps_the_presentation_stamp(tmp_path, monkeypatch):
    state_path = tmp_path / "state.json"
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    monkeypatch.setattr(tracked, "STATE_PATH", state_path)
    cfg = {"postings_db": str(tmp_path / "postings.db")}
    stamp = (NOW - dt.timedelta(hours=2)).isoformat()
    tracked.add_job(cfg, "k", _job(presented_new_at=stamp))
    db = tracked.connect(cfg)
    try:
        with db:
            row = json.loads(db.execute("SELECT data FROM jobs WHERE key='k'").fetchone()["data"])
            db.execute("UPDATE jobs SET data=?, edited=? WHERE key='k'",
                       (json.dumps(row), NOW.isoformat()))
    finally:
        db.close()

    state = {"jobs": {"k": _job()}, "last_run": RUN.isoformat()}
    tracked.save_state(cfg, state, NOW - dt.timedelta(hours=5))
    assert state["jobs"]["k"]["status"] == "New"
    assert state["jobs"]["k"]["presented_new_at"] == stamp
    assert tracked.load_jobs(cfg)["k"]["presented_new_at"] == stamp
