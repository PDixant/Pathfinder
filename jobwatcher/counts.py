"""One definition of an open match, used by every screen."""
from __future__ import annotations

import datetime as dt

from .base import parse_date
from .ranking import same_job_groups
from .tracked import is_application

# Default Your matches Found filter. The table keeps a row past this window when it
# already has notes, outreach, or a tailored resume.
YOUR_MATCHES_DAYS = 5


def open_unacted(job):
    """Open, not an application, still New or Old."""
    return bool(job.get("open")) and not is_application(job) and (job.get("status") or "New") in ("New", "Old")


def _kept_in_found_window(job, cutoff):
    """Same Last 5 days rule as the Your matches table."""
    if job.get("notes") or job.get("outreach") or job.get("tailored"):
        return True
    found = parse_date(job.get("found"))
    if found is None:
        return True
    return found >= cutoff


def _repeat_keys(jobs, ranks, texts=None):
    groups = same_job_groups(jobs.values(), ranks or {}, texts)
    return {key for key, (first, _) in groups.items() if key != first}


def your_matches_count(jobs, ranks=None, texts=None, now=None):
    """Rows the default Your matches table shows, Applied included.

    Open, repeats folded, Found in the last 5 days unless notes, outreach, or a
    tailored resume keep the row. Closed postings stay out.
    """
    return _visible_count(jobs, _repeat_keys(jobs, ranks, texts), now)


def _visible_count(jobs, repeats, now):
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    cutoff = now - dt.timedelta(days=YOUR_MATCHES_DAYS)
    return sum(
        1 for k, j in jobs.items()
        if k not in repeats and j.get("open") and _kept_in_found_window(j, cutoff)
    )


def applications_count(jobs):
    """Applied, everywhere it is shown: every application record, repeat postings included.

    Repeats fold for matches because they are the same opening seen twice, but each
    application is something you did, so each one counts (P-09).
    """
    return sum(1 for j in jobs.values() if is_application(j))


# Companies whose last read failed. RETRY is a pause, MANUAL and SAME BOARD are choices, not failures.
FAILED_RESULTS = frozenset(("NO JOBS READ", "NOT FOUND", "ERROR"))


def interested_count(jobs):
    """Interested and still open: the jobs you chose to prepare. Not applications, and never a badge."""
    return sum(1 for j in jobs.values() if j.get("open") and (j.get("status") or "New") == "Interested")


def needs_you_count(due, jobs):
    """Applications that need you: follow-ups due, plus offers waiting for your answer.
    There is no interview date in the data, so interviews are not counted here."""
    return len(due) + sum(1 for j in jobs.values() if (j.get("status") or "New") == "Offer")


def issue_count(rows, companies, enabled):
    """Watched companies whose last read failed."""
    return sum(1 for r in rows if enabled(r) and (companies.get(r.get("company")) or {}).get("result") in FAILED_RESULTS)


def new_since(jobs, seen, ranks=None, texts=None):
    """To review items found after `seen` (when you last opened Jobs after a run)."""
    when = parse_date(seen)
    if when is None:
        return None
    return _new_count(jobs, when, _repeat_keys(jobs, ranks, texts))


def _new_count(jobs, when, repeats):
    return sum(1 for k, j in jobs.items() if k not in repeats and open_unacted(j) and (parse_date(j.get("found")) or when) > when)


def match_counts(jobs, ranks=None, texts=None, now=None):
    """Canonical counts: open unacted matches (deduped), applications, and tracked totals."""
    repeats = _repeat_keys(jobs, ranks, texts)
    return _counts(jobs, repeats, repeats, now)


def summary_counts(jobs, ranks, seen, now):
    """Preserve the unranked review total and ranked visible and unread badges."""
    review = _repeat_keys(jobs, None)
    visible = _repeat_keys(jobs, ranks) if ranks and review else review
    counts = _counts(jobs, review, visible, now)
    when = parse_date(seen)
    counts["last_seen"] = seen
    counts["new_since_seen"] = _new_count(jobs, when, visible) if when is not None else None
    return counts


def _counts(jobs, repeats, visible_repeats, now):
    open_matches = sum(1 for k, j in jobs.items() if k not in repeats and open_unacted(j))
    applications = applications_count(jobs)
    return {
        "tracked": len(jobs),
        "open": open_matches,
        "to_review": open_matches,
        "interested": interested_count(jobs),
        "matches": open_matches,
        "applications": applications,
        "open_including_applications": sum(1 for j in jobs.values() if j.get("open")),
        "your_matches": _visible_count(jobs, visible_repeats, now),
    }
