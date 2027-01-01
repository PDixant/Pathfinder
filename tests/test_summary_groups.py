"""Summary counter parity for ranked and unranked copies."""
import datetime as dt

import pytest

from jobwatcher import counts


@pytest.mark.parametrize("seen", [None, "invalid", "2026-12-20T00:00:00Z"])
@pytest.mark.parametrize("duplicate", [True, False])
def test_summary_grouping(monkeypatch, seen, duplicate):
    now = dt.datetime(2026, 12, 22, tzinfo=dt.timezone.utc)
    job = dict(open=True, company="Example", title="Developer", url="https://example.org/jobs/1")
    jobs = {
        "old": dict(job, key="old", found="2026-12-01T00:00:00Z"),
        "new": dict(job, key="new", found="2026-12-21T00:00:00Z"),
    }
    if not duplicate:
        jobs["new"]["url"] += "2"
    ranks = {"old": {"score": 90}, "new": {"score": 30}}
    expected = counts.match_counts(jobs, now=now)
    expected.update(last_seen=seen, new_since_seen=counts.new_since(jobs, seen, ranks),
                    your_matches=counts.your_matches_count(jobs, ranks, now=now))
    calls = []
    group = counts.same_job_groups

    def record(rows, scores, texts):
        calls.append(scores)
        return group(rows, scores, texts)

    monkeypatch.setattr(counts, "same_job_groups", record)
    actual = counts.summary_counts(jobs, ranks, seen, now)
    assert actual == expected
    assert actual["your_matches"] == (0 if duplicate else 1)
    assert calls == ([{}, ranks] if duplicate else [{}])
