"""Pay, work authorization and workplace reading; job-system readers; phone alerts."""
import datetime as dt
import secrets
import string

import jobwatcher as jw
from jobwatcher import alerts, signals, systems


def test_pay_ranges():
    p = signals.pay_range("Base salary: $140,000\u2014$190,000 USD per year", "Vancouver / BC")
    assert (p["min"], p["max"], p["currency"]) == (140000, 190000, "USD")
    p = signals.pay_range("The pay range for this role is $120k - $150k.", "Vancouver / BC")
    assert (p["min"], p["max"], p["currency"]) == (120000, 150000, "CAD")
    p = signals.pay_range("Hourly wage: $45.00 - $60.00 per hour", "Seattle")
    assert p["period"] == "hour" and p["min"] == 45
    assert signals.pay_range("We have 3,000 - 5,000 customers", "") is None


def test_auth_workplace_relocation():
    ids = lambda text: [a["id"] for a in signals.work_auth(text)]  # noqa: E731
    assert ids("We are unable to sponsor visas for this role.") == ["no_sponsorship"]
    assert ids("Must hold an active Secret clearance.") == ["clearance"]
    assert ids("We welcome applicants from anywhere.") == []
    assert signals.workplace("Frontend Developer (Remote)", ["Canada"], "") == "remote"
    assert signals.workplace("Developer", ["Toronto"], "This is a hybrid role, 3 days a week in the office.") == "hybrid"
    assert signals.relocation("Relocation assistance is available.") is True
    assert signals.relocation("No relocation assistance is provided.") is False


def test_detect_job_systems():
    assert systems.detect("https://amazon.jobs", "https://www.amazon.jobs/en/", "")[0] == "amazon"
    o = systems.detect("x", "https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/requisitions", "")
    assert o == ("oracle", {"host": "eeho.fa.us2.oraclecloud.com", "lang": "en", "site": "CX_1"})
    e = systems.detect("x", "https://careers.example.com/careers?domain=example.com", "<script src=eightfold></script>")
    assert e == ("eightfold", {"base": "https://careers.example.com", "domain": "example.com"})
    i = systems.detect("x", "https://www.example.com/careers", '<iframe src="https://careers-example.icims.com/jobs"></iframe>')
    assert i[0] == "icims" and i[1]["search"].startswith("https://careers-example.icims.com/jobs/search")
    assert systems.detect("x", "https://www.example.com/careers", "<p>jobs</p>") is None
    p = systems.detect("x", "https://careers.opentext.com/", '<img src="https://cdn.phenom.com/x.png">')
    assert p == ("phenom", {"base": "https://careers.opentext.com", "locale": "/us/en"})
    p = systems.detect("x", "https://careers.rtx.com/global/en", '<img src="https://cdn.phenompeople.com/x.png">')
    assert p[1]["locale"] == "/global/en"
    j = systems.detect("x", "https://www.orion-digital.com/careers",
                       '<a href="https://mogo.applytojob.com/apply">Jobs</a>')
    assert j[0] == "jazzhr" and "mogo.applytojob.com/apply" in j[1]["board"]
    j = systems.detect("x", "https://netcoins.com/careers",
                       '<a href="https://netcoins.applytojobs.ca/">Jobs</a>')
    assert j == ("jazzhr", {"board": "https://netcoins.applytojobs.ca/apply"})
    o = systems.detect("x", "https://jobs.nokia.com/en/sites/CX_1/jobs",
                       "https://fa-evmr-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI")
    assert o == ("oracle", {"host": "fa-evmr-saasfaprod1.fa.ocs.oraclecloud.com", "lang": "en", "site": "CX_1"})
    r = systems.detect("x", "https://www.framestore.com/careers",
                       '<a href="https://framestore.recruitee.com/l/en">Jobs</a>')
    assert r == ("recruitee", {"slug": "framestore"})
    p = systems.detect("x", "https://www.riipen.com/careers",
                       '<script src="https://riipen.pinpointhq.com/jobs.json"></script>')
    assert p == ("pinpoint", {"slug": "riipen"})
    c = systems.detect("x", "https://www.comeet.com/jobs/fiverr/60.002", "")
    assert c == ("comeet", {"board": "https://www.comeet.com/jobs/fiverr/60.002"})
    d = systems.detect("x", "https://careers.dyedurham.com/",
                       '<a href="https://jobs.dayforcehcm.com/en-CA/dyedurham/CANDIDATEPORTAL">Jobs</a>')
    assert d[0] == "dayforce" and d[1]["namespace"] == "dyedurham"


def test_readers(monkeypatch):
    jw.SETTINGS.setdefault("search_terms", ["frontend"])
    monkeypatch.setitem(jw.SETTINGS, "search_terms", ["frontend"])

    def amazon_json(url, params=None):
        assert "amazon.jobs" in url
        return {"jobs": [{"id_icims": "301", "title": "Frontend Engineer", "normalized_location": "Vancouver, BC, CAN",
                          "job_path": "/en/jobs/301/frontend-engineer", "posted_date": "November 18, 2026",
                          "description": "<p>Build UI</p>", "basic_qualifications": "React"}]}
    monkeypatch.setattr(systems, "get_json", amazon_json)
    r = systems.amazon("https://amazon.jobs")
    j = r["jobs"][0]
    assert j["key"] == "amazon:301" and j["url"].endswith("/en/jobs/301/frontend-engineer")
    assert j["posted"].date() == dt.date(2026, 11, 18) and "Build UI" in j["text"]

    def oracle_json(url, params=None):
        if url.endswith("recruitingCEJobRequisitions"):
            return {"items": [{"TotalJobsCount": 1, "requisitionList": [
                {"Id": "77", "Title": "UI Developer", "PrimaryLocation": "Vancouver, BC, Canada",
                 "PostedDate": "2026-11-15", "secondaryLocations": [{"Name": "Remote, Canada"}]}]}]}
        return {"items": [{"ExternalDescriptionStr": "<p>Design systems</p>"}]}
    monkeypatch.setattr(systems, "get_json", oracle_json)
    r = systems.oracle("x", "h.oraclecloud.com", "en", "CX_1")
    j = r["jobs"][0]
    assert r["complete"] and j["locations"] == ["Vancouver, BC, Canada", "Remote, Canada"]
    assert j["url"].endswith("/sites/CX_1/job/77") and "Design systems" in j["load_detail"]()["text"]

    def eightfold_json(url, params=None):
        return {"count": 1, "positions": [{"id": 9, "name": "Web Engineer", "locations": ["Seattle, WA"],
                                           "t_create": 1763500000, "canonicalPositionUrl": "https://c/job/9"}]}
    monkeypatch.setattr(systems, "get_json", eightfold_json)
    j = systems.eightfold("x", "https://c", "c.com")["jobs"][0]
    assert j["key"] == "eightfold:c.com:9" and j["text"] is None and j["load_detail"] is not None

    def broken(url, params=None):
        raise ValueError("odd answer")
    monkeypatch.setattr(systems, "get_json", broken)
    assert systems.read("amazon", {}, "https://amazon.jobs") is None  # falls back to the careers reader

    def phenom_json(url, body=None, retries=3):
        assert url.endswith("/widgets")
        return {"refineSearch": {"totalHits": 1, "data": {"jobs": [
            {"jobId": "54387", "title": "Cloud Developer", "location": "Mississauga, Ontario",
             "postedDate": "2026-11-16T21:07:23.000+0000"}]}}}
    monkeypatch.setattr(systems, "post_json", phenom_json)
    j = systems.phenom("https://careers.opentext.com/", "https://careers.opentext.com")["jobs"][0]
    assert j["title"] == "Cloud Developer" and j["url"].endswith("/job/54387")

    def ukg_json(url, body=None, retries=3):
        return {"totalCount": 1, "opportunities": [{
            "Id": "abc", "Title": "Labour Relations", "PostedDate": "2026-12-18T23:01:42.152Z",
            "Locations": [{"Address": {"City": "Vancouver", "State": {"Code": "BC"},
                                       "Country": {"Name": "Canada"}}}]}]}
    monkeypatch.setattr(systems, "post_json", ukg_json)
    j = systems.ukg("https://www.vancity.com/careers",
                    "https://recruiting.ultipro.com/VAN5000VCSCU/JobBoard/board")["jobs"][0]
    assert j["title"] == "Labour Relations" and j["locations"] == ["Vancouver, BC, Canada"]

    def recruitee_json(url, params=None):
        return {"offers": [{"id": 7, "title": "FX TD", "city": "Vancouver", "country": "Canada",
                            "careers_url": "https://framestore.recruitee.com/o/fx-td",
                            "published_at": "2026-12-15 22:35:52 UTC", "description": "<p>Shots</p>"}]}
    monkeypatch.setattr(systems, "get_json", recruitee_json)
    j = systems.recruitee("https://www.framestore.com/careers", "framestore")["jobs"][0]
    assert j["title"] == "FX TD" and j["url"].endswith("/o/fx-td") and "Shots" in j["text"]

    html = ('<script>COMPANY_POSITIONS_DATA = [{"uid":"38.168","name":"Business Manager",'
            '"time_updated":"2026-12-15T22:35:52Z","location":{"name":"Tel Aviv","is_remote":false},'
            '"url_comeet_hosted_page":"https://www.comeet.com/jobs/fiverr/60.002/business-manager/38.168",'
            '"custom_fields":{"details":[{"name":"Description","value":"<p>Own the funnel</p>"}]}}];</script>')
    monkeypatch.setattr(systems, "_page", lambda url: (url, html))
    j = systems.comeet("https://www.fiverr.com/careers", "https://www.comeet.com/jobs/fiverr/60.002")["jobs"][0]
    assert j["title"] == "Business Manager" and j["locations"] == ["Tel Aviv"] and "Own the funnel" in j["text"]


def test_phone_alerts(monkeypatch):
    sent = []

    class Reply:
        status_code = 200
    monkeypatch.setattr(alerts.requests, "post", lambda url, data=None, headers=None, timeout=None, **kwargs: sent.append(
        (url, data, headers)) or Reply())
    assert alerts.new_matches({"alerts": {"ntfy_topic": ""}}, [{"company": "A", "title": "B"}]) is False
    cfg = {"alerts": {"ntfy_topic": "jobwatcher-abc", "ntfy_server": "https://ntfy.sh"}}
    assert alerts.new_matches(cfg, [{"company": "Maple", "title": "Frontend", "region": "BC", "url": "https://x"}])
    url, data, headers = sent[0]
    assert url == "https://ntfy.sh/jobwatcher-abc" and b"Maple: Frontend" in data and headers["Click"] == "https://x"
    assert len(alerts.suggest_topic()) > 20


def _synthetic_secret(label):
    """A clearly fake credential made when the test runs: "pf-test-<label>-" and 24 random hex digits. Nothing
    key-shaped is written in the source, and every run uses a different value."""
    return f"pf-test-{label}-{secrets.token_hex(12)}"


def test_keys_never_reach_the_log(monkeypatch, caplog):
    import logging
    hunter, serp = _synthetic_secret("hunter"), _synthetic_secret("serp")
    gmail = " ".join("".join(secrets.choice(string.ascii_lowercase) for _ in range(4)) for _ in range(4))
    monkeypatch.setenv("HUNTER_API_KEY", hunter)
    monkeypatch.setenv("GMAIL_APP_PASSWORD", gmail)
    # A configured key is masked wherever it appears; the whole line is otherwise unchanged.
    hunter_url = "GET /v2/domain-search?domain=x.com&api_key=" + hunter
    assert jw.redact(hunter_url) == "GET /v2/domain-search?domain=x.com&api_key=****"
    assert hunter not in jw.redact(f"bad key {hunter} again {hunter}")
    # A key in a URL parameter is masked even when it is not configured anywhere.
    serp_url = "https://serpapi.com/search.json?q=a&api_key=" + serp
    assert jw.redact(serp_url) == "https://serpapi.com/search.json?q=a&api_key=****"
    # A Gmail app password is masked with and without its spaces.
    assert jw.redact(f"login {gmail.replace(' ', '')} failed") == "login **** failed"
    assert jw.redact(f"login {gmail} failed") == "login **** failed"
    handler = logging.Handler()
    seen = []
    handler.emit = lambda record: seen.append(record.getMessage())
    jw.guard_logs(handler)
    jw.log.addHandler(handler)
    try:
        jw.log.warning("Hunter said %s", "bad key " + hunter)
    finally:
        jw.log.removeHandler(handler)
    assert seen == ["Hunter said bad key ****"]


def test_closing_the_window_quits_by_default():
    from jobwatcher import desktop
    assert jw.load_config()["schedule"]["keep_in_tray"] is False
    assert desktop.keep_in_tray() is False


def test_years_of_experience():
    from jobwatcher.filters import Rules
    from jobwatcher.signals import years_required
    assert years_required("You have 7+ years of professional software development experience.") == 7
    assert years_required("3-5 years of experience building web apps. 2+ years of React experience.") == 3
    assert years_required("At least eight years of experience in software engineering") == 8
    assert years_required("10+ years of experience preferred. 5 years of experience required.") == 5
    assert years_required("We've been helping customers for 20 years. Experience with React.") is None
    cfg = jw.load_config()
    assert not Rules(cfg).too_many_years(9)  # 0 = off
    rules = Rules({**cfg, "years_experience": 5, "years_over_ok": 1})
    assert not rules.too_many_years(6) and rules.too_many_years(7) and not rules.too_many_years(None)
    assert "at most 6 years" in jw.describe_config({**cfg, "years_experience": 5, "years_over_ok": 1})
    years = next(c for c in jw.summarize_config({**cfg, "years_experience": 5, "years_over_ok": 1})["checks"]
                 if c["id"] == "years")
    assert years["text"] == "Asks for 6 years or fewer. You have 5 plus 1 year of stretch."
    assert "years" not in [c["id"] for c in jw.summarize_config(cfg)["checks"]]  # 0 = not checked
