"""One definition of an open match, used by every screen."""
from __future__ import annotations

from .ranking import same_job_groups
from .tracked import is_application


def open_unacted(job):
    """Open, not an application, still New or Old."""
    return bool(job.get("open")) and not is_application(job) and (job.get("status") or "New") in ("New", "Old")


def match_counts(jobs, ranks=None, texts=None):
    """Canonical counts: open unacted matches (deduped), applications, and tracked totals."""
    ranks = ranks or {}
    repeats = set()
    if jobs:
        repeats = {k for k, (first, _) in same_job_groups(jobs.values(), ranks, texts).items() if first != k}
    open_matches = sum(1 for k, j in jobs.items() if k not in repeats and open_unacted(j))
    applications = sum(1 for j in jobs.values() if is_application(j))
    return {
        "tracked": len(jobs),
        "open": open_matches,
        "matches": open_matches,
        "applications": applications,
        "open_including_applications": sum(1 for j in jobs.values() if j.get("open")),
    }
