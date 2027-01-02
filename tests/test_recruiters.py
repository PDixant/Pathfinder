"""Recruiters on the Jobs page: the lookup after runs, its daily share of credits, and drafts about one match."""
import datetime as dt
import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import jobwatcher as jw  # noqa: E402
import outreach  # noqa: E402
from jobwatcher import outreach_app, paid, tracked  # noqa: E402
from jobwatcher.server import create_app  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc)


def spend(credits, limit):
    """What Hunter's own methods do before they ask."""
    if paid.reserve("hunter", credits, limit) is None:
        raise outreach.OutreachError("used up")
RITA = {"value": "rita@maple.example", "first_name": "Rita", "last_name": "Recruit", "position": "Technical Recruiter",
        "type": "personal", "confidence": 90, "verification": {"status": "valid"}}
BOSS = {"value": "ada@maple.example", "first_name": "Ada", "last_name": "Boss", "position": "Chief Executive Officer",
        "type": "personal", "confidence": 99, "verification": {"status": "valid"}}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A tracker of its own with matches at five companies, and a Hunter that counts what it's asked."""
    monkeypatch.setenv("HUNTER_API_KEY", "h-key")
    monkeypatch.setattr(outreach, "OUT", tmp_path / "outreach")
    monkeypatch.setattr(outreach, "CACHE_PATH", tmp_path / "outreach" / "contacts_cache.json")
    for module in (outreach_app, jw.base, tracked):
        monkeypatch.setattr(module, "STATE_PATH", tmp_path / "state.json")
    cfg = jw.load_config()
    cfg = {**cfg, "postings_db": str(tmp_path / "postings.db"),
           "outreach": {**cfg["outreach"], "find_after_runs": True, "departments": [], "monthly_hunter_credit_limit": 50}}
    for i, company in enumerate(["Alder", "Birch", "Cedar", "Dogwood", "Elm"]):
        tracked.add_job(cfg, f"greenhouse:{company.lower()}:{i}", {
            "key": f"greenhouse:{company.lower()}:{i}", "company": company, "title": "Frontend Engineer", "status": "New",
            "open": True, "found": (NOW - dt.timedelta(hours=i)).isoformat(), "url": f"https://x.example/{i}"})
    asked = []

    def search(self, domain=None, company=None, departments=None):
        asked.append(company or domain)
        if company == "Birch":
            return {"emails": []}
        spend(1, self.limit)
        return {"emails": [BOSS, RITA], "domain": "maple.example"}
    monkeypatch.setattr(outreach.Hunter, "domain_search", search)
    return cfg, asked


def test_the_daily_share_spreads_credits_over_the_month(home):
    cfg, _ = home
    tz = NOW.astimezone().tzinfo
    share = lambda day, used=0: (jw.save_json(outreach_app.STATE_PATH, {"hunter": {"credits_by_month": {"2026-12": used}}}),  # noqa: E731
                                 outreach_app.daily_share(cfg, dt.datetime(2026, 12, day, 12, tzinfo=tz)))[1]
    assert share(1) == 2          # 50 over 31 days
    assert share(16) == 4         # 50 over 16 days
    assert share(31) == 50        # unused credits don't carry over, so the last day may use them
    assert share(31, used=50) == 0 and share(10, used=60) == 0


def test_after_a_run_the_best_matches_are_looked_up_once_within_the_share(home, monkeypatch):
    cfg, asked = home
    monkeypatch.setattr(outreach_app, "daily_share", lambda cfg, now=None: 2)
    scores = {"greenhouse:elm:4": 90, "greenhouse:birch:1": 80, "greenhouse:cedar:2": 70}
    assert outreach_app.find_after_run(cfg, lambda k: scores.get(k, 0)) == ["Elm", "Cedar"]
    assert asked == ["Elm", "Birch", "Cedar"]  # best first; Birch had nobody, which is free
    asked.clear()
    outreach_app.find_after_run(cfg, lambda k: scores.get(k, 0))
    assert not {"Elm", "Birch", "Cedar"} & set(asked)  # never asked twice
    assert paid.used("hunter") == 4  # two in each of the two lookups
    cards = {c: outreach_app.best_contact(h) for c, h in outreach_app.looked_up(cfg).items()}
    assert cards["Elm"]["email"] == "rita@maple.example" and cards["Elm"]["by_name"]  # the recruiter, not the CEO
    assert cards["Birch"] == {"state": "none"} and outreach_app.best_contact(None) is None


def test_lookups_after_runs_stay_off_until_turned_on_and_wait_for_runs(home, monkeypatch):
    cfg, asked = home
    assert jw.DEFAULTS["outreach"]["find_after_runs"] is False
    off = {**cfg, "outreach": {**cfg["outreach"], "find_after_runs": False}}
    assert outreach_app.find_after_run(off) == []
    held = jw.RunLock()
    assert held.acquire()
    try:
        assert outreach_app.find_after_run(cfg) == []  # a run is going
    finally:
        held.release()
    monkeypatch.delenv("HUNTER_API_KEY")
    assert outreach_app.find_after_run(cfg) == [] and asked == []


def test_jobs_show_what_is_being_looked_up(home, monkeypatch):
    cfg, _ = home
    monkeypatch.setattr(outreach_app, "daily_share", lambda cfg, now=None: 2)
    scores = {"greenhouse:elm:4": 90, "greenhouse:birch:1": 80, "greenhouse:cedar:2": 70}
    seen = []
    outreach_app.find_after_run(cfg, lambda k: scores.get(k, 0), on_each=lambda c: seen.append((c, set(outreach_app.LOOKING))))
    # Birch had nobody, so Cedar takes its place in the share
    assert seen == [("Elm", {"Elm", "Birch"}), ("Birch", {"Birch"}), ("Cedar", {"Cedar"}), (None, set())]

    def broken(self, **kw):
        assert "Dogwood" in outreach_app.LOOKING
        raise outreach.OutreachError("no")
    monkeypatch.setattr(outreach.Hunter, "domain_search", broken)
    with pytest.raises(outreach_app.OutreachProblem):
        outreach_app.find_contacts(cfg, "Dogwood")
    assert not outreach_app.LOOKING  # never left spinning


def test_a_run_can_start_during_a_lookup_and_keeps_its_credits(home, monkeypatch):
    cfg, _ = home
    month = NOW.astimezone().strftime("%Y-%m")
    loaded = {"hunter": {"credits_by_month": {month: 3, "2026-01": 9}}, "last_run": "x"}  # what a run read when it began
    jw.save_json(outreach_app.STATE_PATH, loaded)
    monkeypatch.setattr(tracked, "STATE_PATH", outreach_app.STATE_PATH)
    asking = outreach.Hunter.domain_search

    def search(self, **kw):
        run = jw.RunLock()
        assert run.acquire()  # nothing stops a run from starting
        run.release()
        return asking(self, **kw)
    monkeypatch.setattr(outreach.Hunter, "domain_search", search)
    monkeypatch.setattr(outreach_app, "daily_share", lambda cfg, now=None: 1)
    assert outreach_app.find_after_run(cfg, lambda k: "elm" in k) == ["Elm"]
    tracked.save_state(cfg, {**json.loads(json.dumps(loaded)), "jobs": tracked.load_jobs(cfg)}, NOW)  # the run finishes
    assert json.loads(outreach_app.STATE_PATH.read_text())["hunter"]["credits_by_month"] == {month: 4, "2026-01": 9}


def test_lookups_stop_when_hunter_refuses(home, monkeypatch):
    cfg, _ = home
    tries = []

    def refuse(self, **kw):
        tries.append(1)
        raise outreach.OutreachError("Hunter rejected the key")
    monkeypatch.setattr(outreach.Hunter, "domain_search", refuse)
    assert outreach_app.find_after_run(cfg) == [] and len(tries) == 1


def test_a_message_about_one_match(home, monkeypatch):
    cfg, _ = home
    key = "greenhouse:cedar:2"
    cfg["resume"] = {"skills": ["React", "TypeScript"], "min_skills": 0}
    monkeypatch.setattr(outreach_app, "_text_of", lambda cfg, key: "We use React and TypeScript.")
    assert outreach_app.for_job(cfg, key)["contacts"] is None
    outreach_app.find_contacts(cfg, "Cedar")
    with pytest.raises(outreach_app.OutreachProblem):
        outreach_app.start_draft(cfg, key, "someone@else.example")
    d = outreach_app.start_draft(cfg, key, "rita@maple.example")
    assert d["subject"].startswith("Frontend Engineer at Cedar") and d["job_keys"] == [key]
    assert d["body"].startswith("Hi Rita,") and "am interested in" in d["body"] and "React and TypeScript" in d["body"]
    assert "\u2014" not in d["body"]
    assert tracked.load_jobs(cfg)[key]["outreach"] == "Prepared"
    assert [x["id"] for x in outreach_app.for_job(cfg, key)["drafts"]] == [d["id"]]
    outreach_app.mark_sent(cfg, d["id"])
    view = outreach_app.for_job(cfg, key)
    assert not view["drafts"] and view["written"][0]["to_email"] == "rita@maple.example"
    assert tracked.load_jobs(cfg)[key]["outreach"] == "Sent"


def test_claude_writes_about_that_match_only(home, monkeypatch):
    cfg, _ = home
    tracked.add_job(cfg, "greenhouse:cedar:9", {"key": "greenhouse:cedar:9", "company": "Cedar", "title": "Data Engineer",
                                                "status": "New", "open": True, "found": NOW.isoformat(), "outreach": "Email"})
    outreach_app.find_contacts(cfg, "Cedar")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    outreach_app.ai.give_consent(cfg)
    monkeypatch.setattr(outreach, "load_about_me", lambda cfg: "Name: Sam Lee")
    sent = []
    monkeypatch.setattr(outreach_app.ai, "tool_call", lambda p, timeout: (sent.append(p), {"emails": [
        {"to": "rita@maple.example", "subject": "s", "body": "b", "linkedin_note": "n"}]})[1])
    made = outreach_app.write_drafts(cfg, "Cedar", ["rita@maple.example"], key="greenhouse:cedar:2")
    assert made[0]["job_keys"] == ["greenhouse:cedar:2"]
    assert "Data Engineer" not in sent[0]["messages"][0]["content"][-1]["text"]
    jobs = tracked.load_jobs(cfg)
    assert jobs["greenhouse:cedar:2"]["outreach"] == "Prepared" and jobs["greenhouse:cedar:9"]["outreach"] == "Email"


def test_fit_tailor_after_scan_drafts_and_followups_share_the_same_allowance(home, tmp_path, monkeypatch):
    cfg, _ = home
    ai = outreach_app.ai
    cfg["ai"].update(monthly_limit=5, score_new_matches=True, resume_tex="resume.tex", resume_rules="rules.md")
    cfg["outreach"].update(resume="not-present.pdf", tailored_resumes_folder="resumes", verify_emails=False)
    (tmp_path / "resume.tex").write_text(r"\begin{document}Fixture\end{document}", encoding="utf-8")
    monkeypatch.setattr(ai, "BASE", tmp_path)
    monkeypatch.setattr(outreach, "BASE", tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture-key")
    monkeypatch.setattr(ai, "compiler", lambda tex=None: (None, None))
    monkeypatch.setattr(ai, "_about", lambda cfg: "Name: Sam Lee")
    monkeypatch.setattr(ai, "_posting", lambda cfg, key: (tracked.load_jobs(cfg)[key], "Role description"))
    monkeypatch.setattr(outreach, "load_about_me", lambda cfg: "Name: Sam Lee")
    monkeypatch.setattr(outreach_app, "_text_of", lambda cfg, key: "Role description")
    address, first, second = "rita@maple.example", "greenhouse:cedar:2", "greenhouse:alder:0"
    called = []

    def vendor(payload, *, timeout):
        tool = (payload.get("tool_choice") or {}).get("name") or payload["tools"][0]["name"]
        assert payload["tool_choice"] == {"type": "auto"} and payload["tools"][0].get("strict") is True
        called.append((tool, payload["messages"][0]["content"][-1]["text"]))
        return {
            "record_fit": {"verdict": "APPLY", "score": 90},
            "save_resume": {"tex": r"\begin{document}Fixture\end{document}"},
            "save_drafts": {"emails": [{"to": address, "subject": "Original", "body": "Original text"}]},
        }[tool]

    monkeypatch.setattr(ai, "tool_call", vendor)
    ai.give_consent(cfg)
    assert ai.score_new(cfg, [second], automatic=True) == 0 and not called
    assert ai.fit(cfg, first)["score"] == 90
    assert ai.tailor(cfg, first)["pdf"] is None
    ai.set_automatic_consent(cfg, True)
    assert ai.score_new(cfg, [second], automatic=True) == 1
    draft, = outreach_app.write_drafts(cfg, "Cedar", [address], key=first)
    outreach_app.mark_sent(cfg, draft["id"])
    follow_up, = outreach_app.write_drafts(cfg, "Cedar", [address], follow_up=True)
    assert follow_up["subject"] == "Re: Original" and "Original text" in called[-1][1]
    assert [tool for tool, _ in called] == ["record_fit", "save_resume", "record_fit", "save_drafts", "save_drafts"]
    assert ai.used_this_month(cfg) == 5
    with pytest.raises(ai.AIProblem, match="limit of 5"):
        ai.fit(cfg, first)
    with pytest.raises(outreach_app.OutreachProblem, match="limit of 5"):
        outreach_app.write_drafts(cfg, "Cedar", [address], follow_up=True)
    assert len(called) == 5


def test_picked_companies_are_looked_up_in_order_until_hunter_refuses(home, monkeypatch):
    cfg, asked = home
    each = []
    result = outreach_app.find_many(cfg, ["Dogwood", "Birch", "Alder"], each.append)
    assert asked == each == ["Dogwood", "Birch", "Alder"] and result == {"asked": 3, "found": 2, "problem": ""}
    assert outreach_app.credits(cfg)["left"] == 48  # nobody at Birch, so no credit
    asked.clear()
    assert outreach_app.find_many(cfg, ["Dogwood"])["found"] == 1 and asked == []  # already known: free

    def refuse(self, **kw):
        raise outreach.OutreachError("used up")
    monkeypatch.setattr(outreach.Hunter, "domain_search", refuse)
    result = outreach_app.find_many(cfg, ["Cedar", "Elm"])
    assert result["asked"] == 0 and "used up" in result["problem"] and not outreach_app.LOOKING


def test_drafts_for_picked_matches_are_one_per_company_and_person(home, monkeypatch):
    cfg, _ = home
    monkeypatch.setattr(outreach_app, "_text_of", lambda cfg, key: "")
    monkeypatch.setattr(outreach.Hunter, "domain_search", lambda self, **kw: (spend(1, self.limit), {
        "emails": [{**RITA, "value": f"rita@{kw['company'].lower()}.example"}]})[1])
    tracked.add_job(cfg, "greenhouse:cedar:9", {"key": "greenhouse:cedar:9", "company": "Cedar", "title": "UI Engineer",
                                                "status": "New", "open": True, "found": NOW.isoformat()})
    outreach_app.find_many(cfg, ["Cedar", "Elm"])
    picked = ["greenhouse:cedar:2", "greenhouse:cedar:9", "greenhouse:elm:4", "greenhouse:alder:0", "gone"]
    made = outreach_app.start_drafts(cfg, picked)
    assert [(d["company"], d["job_keys"]) for d in made] == [("Cedar", ["greenhouse:cedar:2"]), ("Elm", ["greenhouse:elm:4"])]
    assert all(d["status"] == "draft" for d in made) and outreach_app.start_drafts(cfg, picked) == []


def test_the_person_offered_first(home):
    def first(mine=(), posted=(), emails=(), asked=True):
        return outreach_app.card(outreach_app.merge_people(list(mine), list(posted), {"emails": list(emails)} if asked else None),
                                 {"emails": list(emails)} if asked else None)
    me = {"name": "Kim Yu", "position": "", "email": "kim@x.example", "kind": "added by you", "executive": False,
          "verification": "not checked", "source": "you"}
    assert first(asked=False) is None and first() == {"state": "none"}
    assert first(posted=["careers@x.example"], asked=False) is None  # posting inboxes are not auto-offered
    assert first(posted=["careers@x.example"], emails=[RITA])["email"] == "rita@maple.example"  # a recruiter beats an inbox
    assert first(posted=["jane.doe@x.example"], emails=[RITA])["email"] == "rita@maple.example"  # pick posting addresses yourself
    assert first(mine=[me], posted=["jane.doe@x.example"], emails=[RITA])["email"] == "kim@x.example"
    assert first(mine=[{**me, "verification": "invalid"}]) == {"state": "none"}


def test_someone_you_found_yourself(home, monkeypatch):
    cfg, asked = home
    key = "greenhouse:cedar:2"
    monkeypatch.setattr(outreach_app, "_text_of", lambda cfg, k: "Scam notice: we only use @cedar.example" if k == key else "")
    assert outreach_app.guess_addresses(cfg, key, "Jane Doe") == {"domain": "cedar.example", "addresses": outreach_app.contacts.guesses(
        "Jane Doe", "cedar.example")}
    outreach_app.set_website(cfg, "Cedar", "https://www.cedar-hq.example/jobs")
    assert outreach_app.guess_addresses(cfg, key, "Jane Doe")["addresses"][0] == {"email": "jane.doe@cedar-hq.example", "known": False}
    monkeypatch.setattr(outreach.Hunter, "domain_search", lambda self, **kw: (asked.append(kw["domain"]), {
        "emails": [], "pattern": "{f}{last}"})[1])
    outreach_app.find_contacts(cfg, "Cedar")
    assert asked == ["cedar-hq.example"]  # the website, not the name
    best = outreach_app.guess_addresses(cfg, key, "Jane Doe")["addresses"][0]
    assert best == {"email": "jdoe@cedar-hq.example", "known": True}
    for bad in (("", "", "a@b.example"), ("Jane Doe", "", "nope")):
        with pytest.raises(outreach_app.OutreachProblem):
            outreach_app.add_person(cfg, key, *bad)
    outreach_app.add_person(cfg, key, "Jane Doe", "Technical Recruiter", best["email"])
    person = outreach_app.for_job(cfg, key)["people"][0]
    assert (person["source"], person["kind"], person["verification"]) == ("you", "recruiter", "not checked")
    monkeypatch.setattr(outreach.Hunter, "verify", lambda self, a: (spend(0.5, self.limit), "valid")[1])
    assert outreach_app.check_person(cfg, key, best["email"]) == "valid"
    assert outreach_app.for_job(cfg, key)["people"][0]["verification"] == "valid"
    assert outreach_app.start_draft(cfg, key, best["email"])["body"].startswith("Hi Jane,")
    outreach_app.remove_person(cfg, key, best["email"])
    assert outreach_app.for_job(cfg, key)["people"] == []


def test_a_posting_address_works_without_hunter(home, monkeypatch):
    cfg, asked = home
    monkeypatch.delenv("HUNTER_API_KEY")
    monkeypatch.setattr(outreach_app, "_text_of", lambda cfg, k: "Questions? careers [at] elm [dot] example" if ":elm:" in k else "")
    made = outreach_app.start_drafts(cfg, ["greenhouse:elm:4", "greenhouse:cedar:2"])
    assert made == [] and asked == []  # posting-only contacts need you to pick the address first


def test_no_second_credit_when_nobody_is_left_to_find(home, monkeypatch):
    cfg, _ = home
    cfg = {**cfg, "outreach": {**cfg["outreach"], "departments": ["hr"]}}
    tries = []
    monkeypatch.setattr(outreach.Hunter, "domain_search", lambda self, domain=None, company=None, departments=None: (
        tries.append(departments), {"emails": [], "pattern": "{first}" if departments else None})[1])
    answers = iter([{"total": 8, "department": {"sales": 8}}, {"total": 8, "department": {"sales": 5}}, None])
    monkeypatch.setattr(outreach.Hunter, "count", lambda self, domain=None, company=None: next(answers))
    for company, searches in (("Elm", 1), ("Cedar", 2), ("Alder", 2)):  # all in sales; some unlabelled; can't say
        tries.clear()
        assert outreach_app.find_contacts(cfg, company)["pattern"] == "{first}" and len(tries) == searches


def test_the_routes():
    with TestClient(create_app("t"), base_url="http://127.0.0.1", headers={"X-Token": "t"}) as client:
        assert client.get("/api/jobs/recruiter", params={"key": "nope"}).status_code == 404
        assert client.post("/api/outreach/draft", json={"key": "nope", "email": "a@b.example"}).status_code == 404
        assert client.get("/api/jobs/recruiter/guess", params={"key": "nope", "name": "A B"}).status_code == 404
        for path in ("person", "remove", "check", "website"):
            assert client.post(f"/api/jobs/recruiter/{path}", json={"key": "nope"}).status_code == 404
        assert client.get("/api/outreach/credits").json()["limit"] == 50
        assert client.post("/api/outreach/contacts/picked", json={"keys": ["nope"]}).status_code == 400
        assert client.post("/api/outreach/drafts/picked", json={"keys": ["nope"]}).json() == {"made": 0, "first": None}
