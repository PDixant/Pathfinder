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
