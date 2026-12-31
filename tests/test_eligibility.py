"""Who a posting says may apply, compared with what you wrote about yourself (#91). Every posting here is made up."""
import datetime as dt
import json
import time

import pytest

import jobwatcher as jw
from jobwatcher import ai, eligibility, settings
from jobwatcher.config import ConfigError, config_from_text
from jobwatcher.eligibility import annotate, profile, requirements
from jobwatcher.filters import Rules, check_posting
from jobwatcher.ranking import Ranker
from jobwatcher.signals import work_auth

NOW = dt.datetime(2026, 12, 30, 12, tzinfo=dt.timezone.utc)
CA, US = "canada", "united states"


def me(**lists):
    return profile({"eligibility": lists})


def seen(text):
    return [(f["id"], f.get("countries")) for f in work_auth(text)]


@pytest.mark.parametrize("text,expected", [
    ("Canadian citizenship is required", [("citizens_only", [CA])]),
    ("Requires US citizenship due to ITAR", [("citizens_only", [US])]),
    ("Must be a Canadian citizen or permanent resident", [("citizen_or_resident", [CA])]),
    ("Must be authorized to work in Canada", [("authorized", [CA])]),
    ("Must be a US person under ITAR", [("us_person", [US])]),
    ("Citizenship preferred, not required", []),
    ("US citizenship is not required", []),
    ("Must obtain security clearance", [("clearance", None)]),
    ("No visa sponsorship available", [("no_sponsorship", None)]),
    ("Visa sponsorship is available", [("sponsorship", None)]),
    ("Citizenship required", [("citizens_only", [])]),
    ("We build payments software in Toronto", []),
    # wording, places and lists
    ("Applicants must be U.S. citizens or lawful permanent residents.", [("citizen_or_resident", [US])]),
    ("Must be a citizen or permanent resident of Canada.", [("citizen_or_resident", [CA])]),
    ("Must be a citizen of the United States of America", [("citizens_only", [US])]),
    ("Must be a US citizen or a Canadian citizen", [("citizens_only", [US, CA])]),
    ("Must be a citizen of France or Germany", [("citizens_only", ["france", "germany"])]),
    ("You must be a Canadian citizen, permanent resident, or hold a valid work permit.", [("authorized", [CA])]),
    ("US citizenship is not required, but Canadian citizenship is required.", [("citizens_only", [CA])]),
    ("Must be a U.S. Person (U.S. citizen, permanent resident, refugee or asylee) as defined by ITAR", [("us_person", [US])]),
    # countries Pathfinder can't name are unknown, never guessed
    ("US or EU citizens only", [("citizens_only", [])]),
    ("Must be a citizen of a NATO country", [("citizens_only", [])]),
    # words that only look like a rule
    ("We do not discriminate on the basis of citizenship and require respect.", []),
    ("You do not need to be a US citizen.", []),
    ("We must be good corporate citizens.", []),
    ("You need to be able to work with citizens across government", []),
    ("We welcome Canadian citizens and permanent residents.", []),
])
def test_what_the_posting_says(text, expected):
    assert seen(text) == expected


def test_a_rule_keeps_the_words_it_was_read_from_and_long_text_stays_fast():
    flag = requirements("We ship often. Canadian citizenship is required. Lunch is free.")[0]
    assert flag["quote"] == "Canadian citizenship is required." and flag["label"] == "Canadian citizens only"
    started = time.monotonic()
    requirements(("US or " * 3000) + "citizens must " + ("citizen of canada or " * 2000))
    assert time.monotonic() - started < 3


@pytest.mark.parametrize("text,mine,status", [
    ("Canadian citizenship is required", None, "unknown"),
    ("Canadian citizenship is required", dict(citizen_of=["Canada"]), "meets"),
    ("Canadian citizenship is required", dict(resident_of=["Canada"]), "mismatch"),
    ("Canadian citizenship is required", dict(authorized_in=["Canada"]), "mismatch"),
    ("Must be a Canadian citizen or permanent resident", dict(resident_of=["Canada"]), "meets"),
    ("Must be authorized to work in Canada", dict(authorized_in=["Canada"]), "meets"),
    ("Must be authorized to work in Canada", dict(resident_of=["Canada"]), "meets"),
    # not listed is unknown, until you say the lists are complete
    ("US citizenship is required", dict(citizen_of=["Canada"]), "unknown"),
    ("US citizenship is required", dict(citizen_of=["Canada"], complete=True), "mismatch"),
    ("Must be a US citizen or a Canadian citizen", dict(citizen_of=["Canada"], complete=True), "meets"),
    ("Must be a US person under ITAR", dict(resident_of=["United States"]), "meets"),
    ("Must be a US person under ITAR", dict(authorized_in=["United States"], complete=True), "unknown"),  # may be a refugee
    # unclear postings are never a mismatch
    ("Citizenship required", dict(citizen_of=["Canada"], complete=True), "unknown"),
    ("Must be a US citizen, refugee or asylee", dict(citizen_of=["Canada"], complete=True), "unknown"),
    ("US citizenship required. Canadian citizens may also apply.", dict(citizen_of=["Canada"], complete=True), "unknown"),
])
def test_compared_with_your_own_lists(text, mine, status):
    assert [f["status"] for f in annotate(work_auth(text), me(**mine) if mine else None)] == [status]


def test_contradicting_rules_are_left_for_a_person():
    text = "Must be a Canadian citizen.\nMust be a Canadian citizen or permanent resident."
    assert [f["status"] for f in annotate(work_auth(text), me(resident_of=["Canada"]))] == ["unknown", "meets"]


# ------------------------------------------------------------------ leaving jobs out
def decide(text, **settings_):
    cfg = {**jw.DEFAULTS, "titles_include": ["Engineer"], "require_stack_match": False, "resume": {"skills": [], "min_skills": 0},
           "regions": [{"name": "Any", "match": ["Toronto"]}], **settings_}
    row = {"key": "k", "title": "Engineer", "locations": json.dumps(["Toronto"]), "posted": NOW.isoformat(), "first_seen": NOW.isoformat(),
           "baseline": 0, "has_text": 1, "company": "Acme", "provider": "x", "url": "https://example.invalid", "facts": None}
    rules = Rules(cfg)
    return check_posting(row, lambda key: text, rules, NOW, rules.max_age)[0]


CANADIAN = {"citizen_of": ["Canada"], "resident_of": [], "authorized_in": [], "complete": True}
US_ONLY, CA_ONLY = "US citizenship is required.", "Canadian citizenship is required."


def test_the_example_in_the_issue():
    """A Canadian who leaves out US-citizen jobs still gets the Canadian ones."""
    on = dict(citizenship_jobs="skip", eligibility=CANADIAN)
    assert decide(US_ONLY, **on) == "citizenship"
    assert decide(CA_ONLY, **on) is None
    assert decide("Citizenship required.", **on) is None  # no country named: kept and marked


def test_nothing_is_left_out_without_a_clear_answer():
    assert decide(US_ONLY) is None  # new default
    assert decide(US_ONLY, citizenship_jobs="show", eligibility=CANADIAN) is None
    assert decide(US_ONLY, citizenship_jobs="skip") is None  # asked, but nothing said about yourself
    assert decide(US_ONLY, citizenship_jobs="skip", eligibility={**CANADIAN, "complete": False}) is None
    assert decide("Must be authorized to work in the US.", citizenship_jobs="skip", eligibility=CANADIAN) is None  # its own rule


def test_clearance_and_citizenship_are_separate():
    clearance = "Must hold an active Secret clearance."
    assert decide(clearance, reject_clearance=True, citizenship_jobs="show") == "clearance"
    assert decide(US_ONLY, reject_clearance=True, citizenship_jobs="show") is None
    assert decide(clearance, citizenship_jobs="skip", eligibility=CANADIAN) is None


def test_an_older_setting_hides_no_more_than_before():
    """reject_clearance used to cover both. Until you choose, it keeps hiding what it hid, and nothing newly recognised."""
    old = dict(reject_clearance=True)
    assert decide("Must be a U.S. citizen.", **old) == "citizenship"
    assert decide(CA_ONLY, **old) is None  # not recognised before, so not hidden now
    assert decide("Must be a Canadian citizen or permanent resident.", **old) is None  # was wrongly hidden
    assert decide("Must be a Canadian citizen.", **old, eligibility=CANADIAN) is None  # you meet it
    assert decide("Must hold an active Secret clearance.", **old) == "clearance"


def test_settings_from_before_and_a_switch_turned_on_now():
    old = '[jobs]\nreject_clearance = true  # mine\n'
    cfg, _ = config_from_text(old)
    shown = {f["key"]: f["value"] for s in settings.current(cfg)["sections"] if s["id"] == "jobs" for f in s["fields"]}
    assert shown["citizenship_jobs"] == "before" and Rules(cfg).citizenship_jobs == "before"
    text, cfg = settings.apply_changes(old, {"places": {"skip": []}})
    assert "citizenship_jobs" not in text and "# mine" in text  # an unrelated save decides nothing
    text, cfg = settings.apply_changes(old, {"jobs": {"citizenship_jobs": "skip"}})
    assert Rules(cfg).citizenship_jobs == "skip" and cfg["reject_clearance"] is True
    text, cfg = settings.apply_changes("[jobs]\n", {"jobs": {"reject_clearance": True}})
    assert Rules(cfg).citizenship_jobs == "show"


def test_your_lists_can_be_added_checked_and_removed():
    text, cfg = settings.apply_changes("", {"eligibility": {"citizen_of": ["canada", "CANADA"], "resident_of": ["usa"], "complete": True}})
    assert cfg["eligibility"] == {"citizen_of": ["Canada"], "resident_of": ["United States"], "authorized_in": [], "complete": True}
    with pytest.raises(ConfigError, match="doesn't know the country"):
        settings.apply_changes(text, {"eligibility": {"citizen_of": ["Atlantis"]}})
    text, cfg = settings.apply_changes(text, {"eligibility": {"citizen_of": [], "resident_of": [], "complete": False}})
    assert profile(cfg) is None and "Canada" not in text


def test_only_people_it_concerns_have_saved_decisions_made_again():
    base = {**jw.DEFAULTS, "resume": {"skills": [], "min_skills": 0}}
    assert Rules(base).policy_key == Rules({**base, "eligibility": CANADIAN}).policy_key
    skip = {**base, "citizenship_jobs": "skip"}
    assert Rules(skip).policy_key != Rules({**skip, "eligibility": CANADIAN}).policy_key


# ------------------------------------------------------------------ the score
def score(text, **mine):
    ranker = Ranker({"ranking": {"enabled": True, "learn_from_choices": False}, "regions": [{"name": "Toronto"}],
                     "resume": {"skills": []}, "years_experience": 0, "eligibility": mine})
    return ranker.score({"title": "Engineer", "company": "Acme", "region": "Toronto"}, {"rank": ranker.read_text(text)})["score"]


def test_a_permit_rule_costs_points_only_when_it_is_clearly_not_yours():
    plain = score("We build software.")
    for text in ("Must be authorized to work in Canada", CA_ONLY, "Citizenship required", "Must be a US person under ITAR"):
        assert score(text) == plain  # nothing said about yourself
    assert score("Must be authorized to work in Canada", authorized_in=["Canada"]) == plain
    assert score(US_ONLY, citizen_of=["Canada"], complete=True) == plain - 2.5
    for text in ("Must hold an active Secret clearance", "No visa sponsorship available"):
        assert score(text) == plain - 2.5  # as before


# ------------------------------------------------------------------ it stays here
def test_your_answers_never_reach_an_ai_prompt_an_alert_or_the_usage_log(monkeypatch):
    from jobwatcher import alerts, telemetry
    secret = {"citizen_of": ["Iceland"], "resident_of": ["Portugal"], "authorized_in": ["Japan"], "complete": True}
    cfg = {**jw.DEFAULTS, "eligibility": secret, "alerts": {"ntfy_topic": "jobwatcher-test", "ntfy_server": "https://ntfy.sh"}}
    flags = annotate(work_auth(US_ONLY), profile(cfg))
    assert flags[0]["status"] == "mismatch"
    job = {"key": "k", "title": "Engineer", "company": "Acme", "region": "Toronto", "url": "https://example.invalid", "work_auth": flags}
    texts = [ai._tailor_extras(cfg, job), ai.posting_block(job, "Build things.")]
    sent = []
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    monkeypatch.setattr(alerts.requests, "post", lambda url, data=None, headers=None, **k: sent.append((data, headers)) or type("R", (), {"status_code": 200})())
    alerts.new_matches(cfg, [job])
    assert sent
    texts += [repr(sent), json.dumps(jw.config.summarize_config(cfg), default=str), repr(jw.config.describe_config(cfg)), repr(vars(telemetry).get("EVENTS"))]
    for text in texts:
        for word in ("Iceland", "Portugal", "Japan", "mismatch", "eligibility"):
            assert word not in str(text)
    assert set(eligibility.profile(cfg)) == {"citizen_of", "resident_of", "authorized_in", "complete"}
