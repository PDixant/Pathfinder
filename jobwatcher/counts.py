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


def your_matches_count(jobs, ranks=None, texts=None, now=None):
    """Rows the default Your matches table shows, Applied included.

    Open, repeats folded, Found in the last 5 days unless notes, outreach, or a
    tailored resume keep the row. Closed postings stay out.
    """
    ranks = ranks or {}
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    cutoff = now - dt.timedelta(days=YOUR_MATCHES_DAYS)
    repeats = set()
    if jobs:
        repeats = {k for k, (first, _) in same_job_groups(jobs.values(), ranks, texts).items() if first != k}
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


def match_counts(jobs, ranks=None, texts=None, now=None):
    """Canonical counts: open unacted matches (deduped), applications, and tracked totals."""
    ranks = ranks or {}
    repeats = set()
    if jobs:
        repeats = {k for k, (first, _) in same_job_groups(jobs.values(), ranks, texts).items() if first != k}
    open_matches = sum(1 for k, j in jobs.items() if k not in repeats and open_unacted(j))
    applications = applications_count(jobs)
    return {
        "tracked": len(jobs),
        "open": open_matches,
        "matches": open_matches,
        "applications": applications,
        "open_including_applications": sum(1 for j in jobs.values() if j.get("open")),
        "your_matches": your_matches_count(jobs, ranks, texts, now),
    }
