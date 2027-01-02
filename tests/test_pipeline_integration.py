"""The recovered job pipeline end to end: storage, review outcomes, evidence, discovery and the API over them.
Synthetic postings only; nothing here contacts a job site."""
import csv
import datetime as dt
import json
import socket
import threading
import time
from contextlib import closing
from pathlib import Path

import pytest

import jobwatcher as jw
from jobwatcher import acquisition, discovery, openlists, runner, signals, website
from jobwatcher.config import load_config
from jobwatcher.evidence import posting_facts
from jobwatcher.filters import Rules, decide_postings, review_inventory_page
from jobwatcher.store import PostingStore
from jobwatcher.tracked import apply_company_edit, load_jobs
from jobwatcher.base import tomllib  # tomllib on 3.11+, tomli on 3.10

NOW = dt.datetime(2026, 12, 21, 12, tzinfo=dt.timezone.utc)
ROOT = Path(__file__).resolve().parent.parent


def settings(**more):
    return {**jw.DEFAULTS, "stack_keywords": ["React"], "titles_include": ["Software Engineer"], "titles_exclude": ["Sales"],
            "regions": [{"name": "Local", "match": ["Toronto"]}], "locations_exclude": [], "require_stack_match": True,
            "resume": {"skills": [], "min_skills": 0}, **more}


def job(key, title="Software Engineer", where="Toronto", text="Build it with React.", **more):
    facts = posting_facts({"title": title, "locations": [where] if where else [], "text": text, **more})
    return {"key": key, "title": title, "locations": [where] if where else [], "url": f"https://example.test/{key}",
            "posted": NOW, "text": text, "facts": facts}


@pytest.fixture
def store(tmp_path):
    found = PostingStore(tmp_path / "p.db")
    yield found
    found.close()


def save(store, board, company, postings, now=NOW, complete=False):
    return store.save_board(board, company, board.split(":")[0], postings, now, complete, False)


def outcomes(store, rules, **more):
    page = review_inventory_page(store, more.pop("tracked", {}), rules, NOW, **more)
    return {j["key"]: j["outcome"] for j in page["jobs"]}, page


# ---- the shipped settings template
def test_shipped_settings_parse_and_reach_the_config():
    raw = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    assert "onsite_cities" in raw["places"] and "remote_regions" in raw["places"]
    assert raw["advanced"]["open_text_budget_mib"] == 64
    cfg = load_config()
    assert cfg["open_text_budget_mib"] == 64
    assert cfg["onsite_cities"] == raw["places"]["onsite_cities"]
    assert cfg["remote_regions"] == raw["places"]["remote_regions"]


# ---- stable keys: a move keeps the posting, a clash never merges two employers
def test_a_posting_that_moves_boards_keeps_its_row_and_a_clash_gets_its_own(store):
    save(store, "greenhouse:acme", "Acme", [job("n1")])
    save(store, "ashby:acme", "Acme", [job("n1", title="Senior Software Engineer")])
    rows = [dict(r) for r in store.db.execute("SELECT key, board, company, title FROM postings")]
    assert rows == [{"key": "n1", "board": "ashby:acme", "company": "Acme", "title": "Senior Software Engineer"}]

    save(store, "jazzhr:other", "Other Ltd", [job("n1", title="Nurse")])
    rows = store.db.execute("SELECT key, company, title FROM postings ORDER BY company").fetchall()
    assert [(r["company"], r["title"]) for r in rows] == [("Acme", "Senior Software Engineer"), ("Other Ltd", "Nurse")]
    assert rows[0]["key"] == "n1" and rows[1]["key"] != "n1"
    other = rows[1]["key"]
    save(store, "jazzhr:other", "Other Ltd", [job("n1", title="Nurse")])  # the same key again on the next read
    assert store.db.execute("SELECT key FROM postings WHERE company='Other Ltd'").fetchone()[0] == other


# ---- saved review decisions
def test_saved_outcomes_follow_your_settings_and_the_posting(store):
    save(store, "greenhouse:a", "A", [job("fits"), job("sales", title="Sales Lead"), job("waiting", text=None)])
    rules = Rules(settings())
    found, page = outcomes(store, rules)
    assert found == {"fits": "eligible", "sales": "excluded", "waiting": "pending"}
    assert page["unchecked"] == 0 and page["total_open"] == 3

    # A setting no decision reads keeps them; one that matters makes them stale at once.
    assert Rules(settings(keep_postings_days=9)).policy_key == rules.policy_key
    stricter = Rules(settings(titles_include=["Data Analyst"]))
    assert stricter.policy_key != rules.policy_key
    assert outcomes(store, stricter)[0]["fits"] != "eligible"

    outcomes(store, rules)
    save(store, "greenhouse:a", "A", [job("fits", text="Only COBOL here."), job("waiting")], NOW + dt.timedelta(hours=1))
    found, _ = outcomes(store, rules)
    assert found["fits"] != "eligible" and found["waiting"] == "eligible"


def test_postings_not_sorted_yet_are_counted_apart(store):
    save(store, "greenhouse:a", "A", [job(f"k{i}") for i in range(5)])
    rules = Rules(settings())
    _, page = outcomes(store, rules, budget=0, outcome="eligible")
    assert page["unchecked"] == page["total_open"] == 5
    assert page["counts"]["eligible"] == 0 and page["jobs"] == []
    assert decide_postings(store, rules, NOW) == 0
    _, page = outcomes(store, rules, budget=0, outcome="eligible")
    assert page["unchecked"] == 0 and page["counts"]["eligible"] == len(page["jobs"]) == 5


def test_each_group_pages_without_gaps_and_adds_up(store):
    save(store, "greenhouse:a", "A", [job(f"yes{i:02d}") for i in range(23)] + [job(f"no{i}", title="Sales") for i in range(4)])
    save(store, "greenhouse:off", "Off", [job("off1")])
    rules, seen, offset = Rules(settings()), [], 0
    own = dict(tracked={"yes00": {"key": "yes00"}}, disabled={"Off"}, skipped={"yes01"})
    while offset is not None:
        _, page = outcomes(store, rules, outcome="eligible", limit=10, offset=offset, **own)
        seen += [j["key"] for j in page["jobs"]]
        offset = page["next_offset"]
    assert sorted(seen) == [f"yes{i:02d}" for i in range(2, 23)] and len(set(seen)) == len(seen) == page["total"]
    assert sum(page["counts"].values()) + page["unchecked"] == page["total_open"] == 28
    assert (page["hidden_disabled"], page["hidden_skipped"], page["counts"]["tracked"]) == (1, 1, 1)
    excluded, page = outcomes(store, rules, outcome="excluded", **own)
    assert set(excluded) == {"yes01", "off1", "no0", "no1", "no2", "no3"}
    assert [j["key"] for j in page["jobs"] if j["skipped"]] == ["yes01"]


# ---- evidence
def test_a_guess_never_replaces_what_the_job_board_states(store):
    save(store, "ashby:a", "A", [job("k", workplace="OnSite", compensation={"min": 100000, "max": 120000, "currency": "CAD",
                                                                           "period": "1 YEAR"})])
    save(store, "ashby:a", "A", [job("k", text="Fully remote. React.")], NOW + dt.timedelta(hours=1))
    facts = json.loads(store.db.execute("SELECT facts FROM postings").fetchone()[0])
    assert (facts["workplace"], facts["workplace_source"]) == ("on-site", "provider")
    assert facts["compensation"]["min"] == 100000

    value = signals.stated({"pay": None, "workplace": "remote"}, facts)
    assert value["workplace"] == "on-site"
    assert {k: value["pay"][k] for k in ("min", "max", "currency", "period")} == {
        "min": 100000, "max": 120000, "currency": "CAD", "period": "year"}
    # Without a currency and a known period the numbers can't be shown honestly.
    vague = {"compensation": {"min": 5, "max": 9, "source": "provider", "currency": None, "period": None}}
    assert signals.stated({"pay": None, "workplace": ""}, vague)["pay"] is None


def test_a_missing_description_is_only_chased_for_likely_titles(monkeypatch):
    asked = []

    def listing(slug, host=None, auto=False):
        def one(key, title):
            return {"key": key, "title": title, "url": f"https://example.test/{key}", "locations": [], "posted": NOW,
                    "text": None, "load_detail": lambda: asked.append(key) or {"text": "React.", "locations": ["Toronto"]}}
        return {"slug": slug, "complete": True, "jobs": [one("likely", "Software Engineer"), one("nurse", "Nurse")]}

    monkeypatch.setitem(jw.FETCHERS, "greenhouse", listing)
    row = {"company": "A", "board": "greenhouse", "slug": "a", "status": "ok"}
    state = {"resolved": {}, "companies": {}, "jobs": {}}
    out = runner.fetch_board(row, state, Rules(settings()), {}, NOW, dt.timedelta(days=30), None, {"greenhouse:a"}, 10)
    assert asked == ["likely"]
    assert {p["key"]: p["locations"] for p in out["postings"]} == {"likely": ["Toronto"], "nurse": []}


# ---- first look at a new company
def test_a_board_stays_new_until_its_waiting_matches_are_read_or_the_limit(tmp_path, monkeypatch, store):
    row = {"company": "Acme", "board": "greenhouse", "slug": "acme", "enabled": "yes", "status": "ok"}
    waiting = {"n": 2}

    def fetch(row, *_args):
        return {"row": row, "provider": "greenhouse", "details": 0, "postings": [], "attempted": True,
                "res": {"slug": "acme", "complete": True, "pending_matches": waiting["n"]}}

    monkeypatch.setattr(runner, "fetch_board", fetch)
    state = {"resolved": {}, "companies": {}, "jobs": {}, "catchup_ready": True, "catchup_shown": []}

    def scan():
        runner.fetch_all({"check_all_every_run": True}, state, store, [dict(row)], None, NOW, dt.timedelta(days=1), None, False)
        return "greenhouse:acme" in state["catchup_shown"]
    assert not scan()
    waiting["n"] = 0
    assert scan()
    state["catchup_shown"], waiting["n"] = [], 2
    assert [scan() for _ in range(runner.CATCHUP_READS)] == [False] * (runner.CATCHUP_READS - 1) + [True]
    assert not state["catchup_reads"]


def test_a_board_the_stopped_scan_never_asked_keeps_its_last_check(monkeypatch, store):
    row = {"company": "Acme", "board": "greenhouse", "slug": "acme", "enabled": "yes", "status": "ok"}
    monkeypatch.setattr(runner, "fetch_board", lambda row, *_a: {"row": row, "cancelled": True, "deferred": True, "outcome": "cancelled"})
    before = {"provider": "greenhouse", "slug": "acme", "result": "ok", "checked": "2026-12-19T00:00:00+00:00",
              "attempted": "2026-12-19T00:00:00+00:00", "last_complete": "2026-12-18T00:00:00+00:00", "progress": {"offset": 40}}
    state = {"resolved": {}, "companies": {"Acme": dict(before)}, "jobs": {}}
    jw.CANCEL.set()
    try:
        _, stats = runner.fetch_all({"check_all_every_run": True}, state, store, [row], None, NOW, dt.timedelta(days=1), None, False)
    finally:
        jw.CANCEL.clear()
    after = state["companies"]["Acme"]
    assert after["result"] == "RETRY" and stats["deferred"] == stats["cancelled"] == 1
    assert {k: after[k] for k in ("checked", "attempted", "last_complete", "progress")} == {
        k: before[k] for k in ("checked", "attempted", "last_complete", "progress")}


# ---- discovery
def test_an_unclear_place_is_read_before_a_board_is_dropped():
    rules = Rules(settings())

    def listed(places):
        return {"title": "Software Engineer", "locations": ["Multiple locations"], "ambiguous_location": True,
                "load_detail": lambda: {"locations": places}}
    assert openlists.place_from_details(rules, [listed(["Toronto"])]) is True
    assert openlists.place_from_details(rules, [listed(["Berlin"])]) is False
    assert openlists.place_from_details(rules, [listed([])]) is None
    calls = []
    many = [{**listed([]), "load_detail": lambda: calls.append(1) or {}} for _ in range(20)]
    assert openlists.place_from_details(rules, many) is None and len(calls) == openlists.DETAILS_PER_BOARD
    assert openlists.place_from_details(rules, [{**listed(["Toronto"]), "title": "Nurse"}]) is False


def test_public_feeds_need_the_same_site_and_a_plain_jobs_path(monkeypatch):
    asked = []
    monkeypatch.setattr(website.safeweb, "ALLOW_PRIVATE", False)
    monkeypatch.setattr(website, "address_problem", lambda link: asked.append(link) or "stop here")
    page = "https://example.test/careers"

    def tried(href):
        asked.clear()
        website._public_feed(type("Parsed", (), {"feeds": [href]})(), page)
        return bool(asked)
    assert all(tried(h) for h in ("/jobs.json", "/api/openings.jsonld", "/careers"))
    assert not any(tried(h) for h in ("https://elsewhere.test/jobs.json", "/jobs.json?token=1", "/jobsXjson", "/admin.json", "/jobs.xml"))


def _small_web(monkeypatch, pages):
    """website.get_page over a few pretend pages. Any other address is a 404, as on a real site without it."""
    def get(url, *args, **kwargs):
        if url in pages:
            return url, pages[url]
        acquisition.http_failure(404)
        return None
    monkeypatch.setattr(website, "get_page", get)
    monkeypatch.setattr(website, "address_problem", lambda *args, **kwargs: None)
    website._ROBOTS.clear()


def test_an_ok_for_extra_requests_is_not_carried_to_another_site(monkeypatch):
    """The careers page of a.test sends you to b.test for its jobs. The OK was for a.test."""
    asked = []
    monkeypatch.setattr(website, "_public_feed", lambda parsed, final: asked.append(final) or [])
    page = '<a href="{}">Search jobs</a>'
    for there, expected in (("https://b.test/jobs/search", ["https://a.test/careers"]),
                            ("https://a.test/jobs/search", ["https://a.test/jobs/search", "https://a.test/careers"])):
        asked.clear()
        _small_web(monkeypatch, {"https://a.test/careers": page.format(there), there: "<p>Loading</p>"})
        monkeypatch.setattr(website, "_site_of", lambda host: "one company")  # so that the link is followed at all
        with acquisition.scan_context({}, allow_public=True):
            website.fetch_website("https://a.test/careers")
        assert asked == expected
        website._ROBOTS.clear()


def test_a_missing_sitemap_does_not_make_the_careers_page_missing(monkeypatch):
    pages = {"https://a.test/careers": "<p>Loading</p>"}
    _small_web(monkeypatch, pages)

    def outcome():
        with acquisition.scan_context({}) as scan:
            packed = {"provider": "website", "res": website.fetch_website("https://a.test/careers")}
            scan.attach(packed)
        return packed["metrics"]["outcome"]
    assert outcome() == "unsupported"
    pages.clear()
    website._ROBOTS.clear()
    assert outcome() == "not_found"  # the page itself still says so
    website._ROBOTS.clear()


def test_consent_to_read_a_public_feed_belongs_to_one_address():
    row = {"company": "A", "careers_url": "https://a.test/jobs", "allow_public": "yes"}
    apply_company_edit(row, {"careers_url": "https://b.test/jobs"})
    assert "allow_public" not in row
    apply_company_edit(row, {"careers_url": "https://c.test/jobs", "allow_public": True})
    assert row["allow_public"] == "yes"
    apply_company_edit(row, {"slug": "c", "allow_public": True})  # another board: agreeing to the old address doesn't carry
    assert "allow_public" not in row


# ---- the API the screens use
HOME_FILES = ("companies.csv", "postings.db", "postings.db-wal", "postings.db-shm", "job_watcher_state.json")


@pytest.fixture
def app(tmp_path):
    pytest.importorskip("fastapi")
    httpx = pytest.importorskip("httpx")
    uvicorn = pytest.importorskip("uvicorn")
    from jobwatcher.server import create_app
    kept = tmp_path / "kept"
    kept.mkdir()
    for name in HOME_FILES:
        if (jw.BASE / name).exists():
            (jw.BASE / name).replace(kept / name)
    with (jw.BASE / "companies.csv").open("w", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerows([("company", "board", "slug", "enabled", "status"), ("Acme", "greenhouse", "acme", "yes", "ok")])
    (jw.BASE / "job_watcher_state.json").write_text(json.dumps({
        "jobs": {}, "resolved": {}, "companies": {"Acme": {"result": "ok", "metrics": {"pages": 2, "raw": 9}}},
        "additional_sources": {"Acme": {"lever:acme": {"provider": "lever", "slug": "acme", "active": True}}},
        "source_health": {"Acme": {"lever:acme": {"coverage": "partial", "open": 4}}},
        "scan_ledger": {"planned": 2, "attempted": 2, "evicted": 0},
        "site_candidates": {"https://jobs.example.test/": NOW.isoformat(), "https://old.example.test/": ""}}), encoding="utf-8")
    created = create_app("pipeline-token")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(created, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"X-Token": "pipeline-token"}, timeout=30) as http:
            yield http
    finally:
        created.state.detach()
        server.should_exit = True
        thread.join(10)
        for name in HOME_FILES:
            (jw.BASE / name).unlink(missing_ok=True)
            if (kept / name).exists():
                (kept / name).replace(jw.BASE / name)


def test_companies_and_scan_ledger_report_every_source(app):
    assert app.get("/api/scan-ledger").json()["planned"] == 2
    acme = next(c for c in app.get("/api/companies").json() if c["company"] == "Acme")
    assert acme["allow_public"] is False and acme["metrics"]["raw"] == 9
    assert [(s["provider"], s["coverage"], s["active"]) for s in acme["sources"]] == [("lever", "partial", True)]


def test_possible_careers_sites_wait_for_you(app):
    assert [s["host"] for s in app.get("/api/site-candidates").json()["sites"]] == ["jobs.example.test"]
    assert app.post("/api/site-candidates/dismiss", json={"url": "https://jobs.example.test/"}).status_code == 200
    assert app.get("/api/site-candidates").json() == {"total": 0, "sites": []}
    assert app.post("/api/site-candidates/dismiss", json={"url": "https://jobs.example.test/"}).status_code == 404
    kept = json.loads((jw.BASE / "job_watcher_state.json").read_text(encoding="utf-8"))["site_candidates"]
    assert kept["https://jobs.example.test/"] == ""  # remembered, so the next search doesn't bring it back


def test_review_inventory_add_skip_and_undo(app):
    empty = app.get("/api/review-inventory").json()
    assert empty["jobs"] == [] and empty["next_offset"] is None and set(empty["counts"]) >= {"eligible", "excluded"}
    assert app.get("/api/review-inventory?outcome=nonsense").status_code == 400

    cfg = load_config()
    title, place = cfg["titles_include"][0], cfg["regions"][0]["match"][0]
    with closing(PostingStore(jw.db_path(cfg))) as saved:
        save(saved, "greenhouse:acme", "Acme", [job("near", title=title, where=place, text="We use COBOL."),
                                                job("wrong", title=cfg["titles_exclude"][0], where=place)],
             dt.datetime.now(dt.timezone.utc))

    def group(key):
        return next(j for j in app.get("/api/review-inventory").json()["jobs"] if j["key"] == key)
    before = group("near")["outcome"]
    assert before in ("review", "eligible") and group("wrong")["hard"]
    assert app.post("/api/close-matches/skip", json={"key": "near"}).status_code == 200
    assert (group("near")["outcome"], group("near")["skipped"]) == ("excluded", True)
    assert app.post("/api/close-matches/skip", json={"key": "near", "undo": True}).status_code == 200
    assert (group("near")["outcome"], group("near")["skipped"]) == (before, False)

    refused = app.post("/api/close-matches/add", json={"key": "wrong", "confirm": True})
    assert refused.status_code == 409 and "leave this job out" in refused.json()["detail"]
    assert app.post("/api/close-matches/add", json={"key": "gone"}).status_code == 404
    assert app.post("/api/close-matches/add", json={"key": "near", "why": "worth a look", "confirm": True}).status_code == 200
    assert app.post("/api/close-matches/add", json={"key": "near", "confirm": True}).status_code == 409
    assert group("near")["outcome"] == "tracked" and load_jobs(cfg)["near"]["match_origin"] == "close_match"


def test_possible_site_is_forgotten_once_added(tmp_path, monkeypatch):
    state = {"jobs": {}, "site_candidates": {"https://jobs.example.test": NOW.isoformat()}}
    monkeypatch.setattr(discovery, "latest_state", lambda *_a: state)
    monkeypatch.setattr(discovery, "load_company_rows", lambda cfg: [])
    monkeypatch.setattr(discovery, "require_company_rows_saved", lambda *_a: None)
    monkeypatch.setattr(discovery, "save_json", lambda *_a: None)
    discovery.add_company({}, "https://jobs.example.test")
    assert state["site_candidates"] == {}
