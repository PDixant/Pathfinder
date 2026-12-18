"""New matches become Old once they are older than two days.

Age uses the date the last run stored. `posted` is the board's publish time. When the board
gave none, `found` is the match's first_seen: the run clock written on the match, the same
instant as `last_run` in the saved state. The postings table's `first_seen` is that moment or
earlier; the tracker does not copy it.

Last run is that saved `last_run`. It is not `last_scan`, `last_attempt`, `last_refilter` or
`last_check` (those clocks are in runstate). A match belongs to the last run when `found` is
within a second of that clock or later, the same rule as the Jobs screen. A match you have
moved to Applied, Interviewing, Offer, Rejected or Skipped is left alone. `applied` is set
only on that move, so an application is never still New.

A last-run match that is already past two days stays New when you pull the tracker. The pull
stores `presented_new_at` on the job. Twenty-four hours after that timestamp it becomes Old.
Until you pull it, a run does not age that last-run match. Anything else still New and past
two days becomes Old immediately.
"""
from __future__ import annotations

from . import tracked
from .base import dt, json, load_json, parse_date

NEW_FOR = dt.timedelta(days=2)
LAST_RUN_HOLD = dt.timedelta(hours=24)
# Jobs treats found and last_run as the same run when found is at most a second earlier.
RUN_SLACK = dt.timedelta(seconds=1)


def posting_appeared(job):
    """When this match started aging: the board date, or found when there is no board date."""
    return parse_date(job.get("posted")) or parse_date(job.get("found"))


def from_last_run(found, last_run):
    """True when this match is part of the saved last run (or a run still going after it)."""
    found_at, run_at = parse_date(found), parse_date(last_run)
    return found_at is not None and run_at is not None and found_at >= run_at - RUN_SLACK


def apply_new_aging(job, now, last_run, *, present):
    """Move one still-New match to Old, or start its last-run hold. Mutates job. Returns True
    when something was written."""
    if (job.get("status") or "New") != "New":
        return False
    appeared = posting_appeared(job)
    if appeared is None or now - appeared <= NEW_FOR:
        return False
    presented = parse_date(job.get("presented_new_at"))
    if presented is not None:
        if now - presented >= LAST_RUN_HOLD:
            _become_old(job, now)
            return True
        return False
    if from_last_run(job.get("found"), last_run):
        # Older than two days because the last run's posted/found dates say so.
        if present:
            job["presented_new_at"] = now.isoformat()
            return True
        return False
    _become_old(job, now)
    return True


def _become_old(job, now):
    job["status"] = "Old"
    job["status_changed"] = now.isoformat()


def age_saved_jobs(cfg, *, present, now=None, last_run=None):
    """Apply the rules to every tracked job and return them. present=True is a tracker pull."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if last_run is None:
        last_run = load_json(tracked.STATE_PATH, {}).get("last_run")
    db = tracked.connect(cfg)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            jobs = {}
            for row in db.execute("SELECT key, data FROM jobs"):
                job = json.loads(row["data"])
                jobs[row["key"]] = job
                if not apply_new_aging(job, now, last_run, present=present):
                    continue
                db.execute("UPDATE jobs SET data=?, edited=? WHERE key=?",
                           (json.dumps(job, default=str), now.isoformat(), row["key"]))
        return jobs
    finally:
        db.close()
