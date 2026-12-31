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
    ("Canadian citizenship is required", dict(authorized_in=["Canada"]), "unknown"),
    ("Must be a Canadian citizen or permanent resident", dict(resident_of=["Canada"]), "meets"),
    ("Must be authorized to work in Canada", dict(authorized_in=["Canada"]), "meets"),
    ("Must be authorized to work in Canada", dict(resident_of=["Canada"]), "meets"),
    # not listed is unknown, until you say the lists are complete
    ("US citizenship is required", dict(citizen_of=["Canada"]), "unknown"),
    ("US citizenship is required", dict(citizen_of=["Canada"], citizenship_complete=True, authorized_complete=True), "mismatch"),
    ("Must be a US citizen or a Canadian citizen", dict(citizen_of=["Canada"], citizenship_complete=True, authorized_complete=True), "meets"),
    ("Must be a US person under ITAR", dict(resident_of=["United States"]), "meets"),
    ("Must be a US person under ITAR", dict(authorized_in=["United States"], citizenship_complete=True, authorized_complete=True), "unknown"),  # may be a refugee
    # the two lists are complete separately: every citizenship says nothing about where else you may work
    ("Must be authorized to work in the US", dict(citizen_of=["Canada"], citizenship_complete=True), "unknown"),
    ("US citizenship is required", dict(citizen_of=["Canada"], authorized_complete=True), "unknown"),
    ("US citizenship is required", dict(authorized_in=["United States"], citizenship_complete=True), "mismatch"),
    # both, sometimes and other ways in
    ("Must be both a US and Canadian citizen", dict(citizen_of=["Canada"], citizenship_complete=True), "unknown"),
    ("Must be both a US and Canadian citizen", dict(citizen_of=["Canada", "United States"]), "meets"),
    ("Dual US and Canadian citizenship is required", dict(citizen_of=["France"], citizenship_complete=True), "mismatch"),
    ("US citizenship may be required for some projects", dict(citizen_of=["Canada"], citizenship_complete=True), "unknown"),
    ("If assigned to a federal project, US citizenship is required", dict(citizen_of=["Canada"], citizenship_complete=True), "unknown"),
    ("US citizenship is required for certain roles", dict(citizen_of=["Canada"], citizenship_complete=True), "unknown"),
    ("Our client requires US citizenship", dict(citizen_of=["Canada"], citizenship_complete=True), "mismatch"),
    ("US citizens only, no exceptions", dict(citizen_of=["Canada"], citizenship_complete=True), "mismatch"),
    # unclear postings are never a mismatch
    ("Citizenship required", dict(citizen_of=["Canada"], citizenship_complete=True, authorized_complete=True), "unknown"),
    ("Must be a US citizen, refugee or asylee", dict(citizen_of=["Canada"], citizenship_complete=True, authorized_complete=True), "unknown"),
    ("US citizenship required. Canadian citizens may also apply.", dict(citizen_of=["Canada"], citizenship_complete=True, authorized_complete=True), "unknown"),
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


CANADIAN = {"citizen_of": ["Canada"], "resident_of": [], "authorized_in": [], "citizenship_complete": True, "authorized_complete": True}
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
    assert decide(US_ONLY, citizenship_jobs="skip", eligibility={**CANADIAN, "citizenship_complete": False}) is None
    assert decide("Must be authorized to work in the US.", citizenship_jobs="skip", eligibility=CANADIAN) is None  # its own rule


def test_clearance_and_citizenship_are_separate():
    clearance = "Must hold an active Secret clearance."
    assert decide(clearance, reject_clearance=True, citizenship_jobs="show") == "clearance"
    assert decide(US_ONLY, reject_clearance=True, citizenship_jobs="show") is None
    assert decide(clearance, citizenship_jobs="skip", eligibility=CANADIAN) is None


def test_no_sponsorship_is_not_a_problem_where_you_may_already_work():
    text = "We do not sponsor visas."
    assert decide(text, reject_no_sponsorship=True) == "no_sponsorship"
    assert decide(text, reject_no_sponsorship=True, eligibility=CANADIAN) is None  # the job is in Toronto
    assert decide(text, reject_no_sponsorship=True, eligibility={**CANADIAN, "citizen_of": ["France"]}) == "no_sponsorship"


@pytest.mark.parametrize("places,answer", [
    (["Toronto, ON, Canada"], True), (["New York, NY"], False), (["San Francisco, CA", "Toronto"], True), (["Remote"], None), ([], None), (["CA"], True),
])
def test_where_a_job_is(places, answer):
    assert eligibility.can_work(places, me(**CANADIAN)) is answer


def test_being_able_to_get_a_clearance_is_not_having_one():
    assert [f["label"] for f in work_auth("Must be eligible to obtain a US security clearance.")] == ["Able to get a security clearance"]
    for text in ("Must hold an active Secret clearance.", "Must have a security clearance and be able to obtain a higher clearance."):
        assert [f["label"] for f in work_auth(text)] == ["Security clearance"]


def test_an_older_clearance_setting_no_longer_hides_jobs_for_citizenship():
    """reject_clearance used to cover both, whoever you are. Now citizenship is only ever your own choice, and Settings says so."""
    old = '[jobs]\nreject_clearance = true  # mine\n'
    cfg, _ = config_from_text(old)
    for text in ("Must be a U.S. citizen.", "Citizens only.", CA_ONLY):
        assert decide(text, reject_clearance=True) is None
    assert decide("Must hold an active Secret clearance.", reject_clearance=True) == "clearance"

    def field(cfg):
        return next(f for s in settings.current(cfg)["sections"] if s["id"] == "jobs" for f in s["fields"] if f["key"] == "citizenship_jobs")
    assert field(cfg)["value"] == "show" and "Changed: Skip clearance jobs used to" in field(cfg)["help"]
    text, cfg = settings.apply_changes(old, {"places": {"skip": []}})
    assert "citizenship_jobs" not in text and "# mine" in text  # an unrelated save decides nothing
    text, cfg = settings.apply_changes(old, {"jobs": {"citizenship_jobs": "skip"}})
    assert Rules(cfg).citizenship_jobs == "skip" and cfg["reject_clearance"] is True and "Changed" not in field(cfg)["help"]


def test_jobs_your_answers_took_off_the_list_come_back_whole(tmp_path, monkeypatch):
    from jobwatcher import server, tracked
    from jobwatcher.store import PostingStore
    base = {**jw.DEFAULTS, "titles_include": ["Engineer"], "require_stack_match": False, "resume": {"skills": [], "min_skills": 0},
            "regions": [{"name": "Any", "match": ["Toronto"]}]}
    skip = {**base, "citizenship_jobs": "skip", "eligibility": CANADIAN}
    now = dt.datetime.now(dt.timezone.utc)
    monkeypatch.setattr(server, "db_path", lambda cfg: tmp_path / "p.db")
    monkeypatch.setattr(tracked, "db_path", lambda cfg: tmp_path / "p.db")
    store = PostingStore(tmp_path / "p.db")
    texts = {"us": US_ONLY, "ca": CA_ONLY, "applied": US_ONLY, "noted": US_ONLY}
    store.save_board("greenhouse:acme", "Acme", "greenhouse", [{"key": k, "title": "Engineer", "url": "u", "locations": ["Toronto"], "posted": now, "text": t}
                                                             for k, t in texts.items()], now, complete=True, first_time=False)
    store.close()
    db = tracked.connect(base)
    before = {k: {"key": k, "status": "Applied" if k == "applied" else "New", "open": True, "notes": "call them" if k == "noted" else "", "title": "Engineer", "mark": k}
              for k in texts}
    with db:
        db.executemany("INSERT INTO jobs (key, data) VALUES (?, ?)", [(k, json.dumps(j)) for k, j in before.items()])
    db.close()
    assert server._prune_after_settings(skip) == 1
    assert set(server.load_jobs(skip)) == {"ca", "applied", "noted"}
    assert server._prune_after_settings(skip) == 0 and "us" not in server.load_jobs(skip)  # saving something else changes nothing
    assert server._prune_after_settings(base) == 0
    after = server.load_jobs(base)
    assert set(after) == set(texts) and after["us"]["mark"] == "us" and after["noted"]["notes"] == "call them"


def test_your_lists_can_be_added_checked_and_removed():
    text, cfg = settings.apply_changes("", {"eligibility": {"citizen_of": ["canada", "CANADA"], "resident_of": ["usa"], "citizenship_complete": True, "authorized_complete": True}})
    assert cfg["eligibility"] == {"citizen_of": ["Canada"], "resident_of": ["United States"], "authorized_in": [], "citizenship_complete": True, "authorized_complete": True}
    with pytest.raises(ConfigError, match="doesn't know the country"):
        settings.apply_changes(text, {"eligibility": {"citizen_of": ["Atlantis"]}})
    text, cfg = settings.apply_changes(text, {"eligibility": {"citizen_of": [], "resident_of": [], "citizenship_complete": False, "authorized_complete": False}})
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
    assert score(US_ONLY, citizen_of=["Canada"], citizenship_complete=True, authorized_complete=True) == plain - 2.5
    assert score("Must hold an active Secret clearance") == plain - 2.5  # as before
    assert score("No visa sponsorship available") == plain  # not known whether you need one


# ------------------------------------------------------------------ it stays here
def test_your_answers_never_reach_an_ai_prompt_an_alert_or_the_usage_log(monkeypatch):
    from jobwatcher import alerts, telemetry
    secret = {"citizen_of": ["Iceland"], "resident_of": ["Portugal"], "authorized_in": ["Japan"], "citizenship_complete": True, "authorized_complete": True}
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
    assert set(eligibility.profile(cfg)) == {"citizen_of", "resident_of", "authorized_in", "citizenship_complete", "authorized_complete"}


def test_copied_settings_leave_your_answers_out_and_keep_the_rest():
    text = '# top\n[jobs]\ncitizenship_jobs = "skip"  # my choice\n\n[eligibility]\ncitizen_of = ["Iceland"]  # born there\ncitizenship_complete = true\n\n[places]\nskip = ["Paris"]\n'
    out, left_out = settings.shareable(text)
    assert left_out and "Iceland" not in out and "born there" not in out and "eligibility" not in out
    assert "# top" in out and "# my choice" in out and 'skip = ["Paris"]' in out
    inline = 'eligibility = { citizen_of = ["Iceland"] }\n[jobs]\nyears_experience = 3\n'
    assert "Iceland" not in settings.shareable(inline)[0]
    dotted = 'eligibility.citizen_of = ["Iceland"]\neligibility.resident_of = ["Portugal"]\n[jobs]\nyears_experience = 3\n'
    out = settings.shareable(dotted)[0]
    assert "Iceland" not in out and "Portugal" not in out and "years_experience = 3" in out
    assert settings.shareable("[jobs]\nyears_experience = 3\n") == ("[jobs]\nyears_experience = 3\n", False)
