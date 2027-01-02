"""Evidence used by the saved description reader must survive cheap prefilters."""
import re

import pytest

from jobwatcher.ranking import AGENCY_TEXT, Ranker, _clip_tail
from jobwatcher.signals import work_auth


@pytest.mark.parametrize("tail", [
    "Our client is hiring", "on behalf of one of our clients", "FOR OUR CLİENT",
    "We are a staffing firm", "WE ARE AN RECRUITMENT COMPANY", "ordinary text",
    "Equal employment and accommodation", "EEO for our clients", "No visa sponsorship",
    "Equal opportunity for our client", "work permit required", "accommodation",
])
@pytest.mark.parametrize("length", [0, 198, 199, 300])
def test_prefilter_matches_unconditional_regex(tail, length):
    text = "x" * length + "\n" + tail
    match = re.search(r"(?im)^.*\b(equal opportunity|equal employment|eeo|accommodation)\b.*$", text)
    expected = text[:match.start()] if match and match.start() >= 200 else text
    assert _clip_tail(text) == expected
    value = Ranker({}).read_text(text)
    assert value["agency_text"] is bool(AGENCY_TEXT.search(expected))
    assert value["work_auth"] == work_auth(expected)


def test_custom_skill_boundaries_in_reading_signature():
    one = Ranker({"resume": {"skills": ["Python|SQL"]}})
    two = Ranker({"resume": {"skills": ["Python", "SQL"]}})
    assert one.read_text("Python and SQL") != two.read_text("Python and SQL")
    assert one.signature != two.signature


def test_empty_resume_needs_no_description_zones(monkeypatch):
    from jobwatcher import ranking

    def unexpected(_):
        pytest.fail("description zones are only needed for resume skills")

    monkeypatch.setattr(ranking, "description_zones", unexpected)
    result = Ranker({"ranking": {"prefer_words": ["Python"]}}).read_text("Python", "Engineer")
    assert result["words"] == ["Python"]
    assert result["skills"] == [] and result["skill_zones"] == {}


def test_history_batch_boundary_and_cross_company_reposts():
    import datetime as dt
    import sqlite3
    from contextlib import closing

    from jobwatcher.signals import posting_history

    now = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    jobs = [{"key": str(i), "company": f"Test {i:04d}", "title": "Engineer", "open": True}
            for i in range(901)]
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE postings(key,company,title,first_seen)")
        db.executemany("INSERT INTO postings VALUES(?,?,?,?)",
                       [(j["key"], j["company"], j["title"], now.isoformat()) for j in jobs])
        db.execute("INSERT INTO postings VALUES('old','Test 0900','Engineer',?)",
                   ((now - dt.timedelta(days=10)).isoformat(),))
        statements = []
        db.set_trace_callback(statements.append)
        history = posting_history(db, jobs, now)
        assert len(statements) == 2
        assert [k for k, item in history.items() if item["reposted"]] == ["900"]
        assert history["900"]["open_days"] == 10


def test_equal_strength_explanations_do_not_depend_on_token_iteration(monkeypatch):
    ranker = Ranker({})
    weights = {"title:beta": 1, "title:alpha": 1, "title:gamma": 1}
    outputs = []
    for order in (list(weights), list(reversed(weights))):
        monkeypatch.setattr(ranker, "tokens", lambda *_: order)
        outputs.append(ranker.score({}, {}, weights=weights))
    assert outputs[0] == outputs[1]
    assert outputs[0]["top"] == "like jobs you applied to (alpha, beta)"
    assert outputs[0]["score"] == 2.5
