"""Offline fixtures for complete ATS reads, description refresh, and distinct requisitions."""
import datetime as dt
import sqlite3
import zlib

from jobwatcher.base import RateLimited
from jobwatcher.ranking import Ranker, requisition_identity, same_job_groups
from jobwatcher.store import PostingStore


NOW = dt.datetime(2026, 12, 17, 15, tzinfo=dt.timezone.utc)


def _job(key, title="Engineer", where="Toronto", text=None, **extra):
    return {"key": key, "title": title, "locations": [where] if where else [], "url": f"https://example.test/{key}",
            "text": text, **extra}


class _Rules:
    def title_ok(self, title):
        return title == "Engineer"

    def region_for(self, locations):
        return "Here" if locations == ["Toronto"] else None


def test_listing_reads_need_a_consistent_total_before_closure(monkeypatch):
    from jobwatcher import boards, systems

    def greenhouse(payload):
        monkeypatch.setattr(boards, "get_json", lambda *args: payload)
        return boards.fetch_greenhouse("acme")

    one = {"id": 7, "title": "Engineer", "location": {"name": "Toronto"}, "absolute_url": "https://example.test/7"}
    assert greenhouse({"jobs": [one, dict(one, id=8)]})["complete"] is True
    assert greenhouse({"jobs": [one, dict(one)]})["complete"] is False
    assert greenhouse({"jobs": [one], "meta": {"total": 2}})["complete"] is False
    assert greenhouse({"jobs": {}}) is None

    pages = [
        {"content": [{"id": f"j{i}", "name": "Engineer"} for i in range(100)], "totalFound": 101},
        {"content": [{"id": "last", "name": "Engineer"}], "totalFound": 101},
    ]
    monkeypatch.setattr(boards, "get_json", lambda url, params=None: pages.pop(0))
    assert boards.fetch_smartrecruiters("acme")["complete"] is True

    monkeypatch.setattr(boards, "get_json", lambda url, params=None: {
        "content": [{"id": "only", "name": "Engineer"}], "totalFound": "soon"})
    assert boards.fetch_smartrecruiters("acme")["complete"] is False

    monkeypatch.setattr(boards, "get_json", lambda url, params=None: {
        "content": [{"id": f"j{i}", "name": "Engineer"} for i in range(100)], "totalFound": 5000})
    assert boards.fetch_smartrecruiters("acme")["complete"] is False

    def oracle_page(url, params=None):
        offset = int(params["finder"].split("offset=")[1].split(",")[0])
        if offset >= 200:
            return None
        rows = [{"Id": str(i), "Title": "Engineer"} for i in range(offset, offset + 200)]
        return {"items": [{"requisitionList": rows, "TotalJobsCount": 400}]}

    monkeypatch.setattr(systems, "get_json", oracle_page)
    partial = systems.oracle("https://example.test/jobs", "jobs.example.test", "en", "site")
    assert partial["complete"] is False and len(partial["jobs"]) == 200

    monkeypatch.setattr(systems, "get_json", lambda url, params=None: {
        "items": [{"requisitionList": [{"Id": "9", "Title": "Engineer"}], "TotalJobsCount": 1}]})
    assert systems.oracle("https://example.test/jobs", "jobs.example.test", "en", "site")["complete"] is True

    monkeypatch.setattr(systems, "get_json", lambda url, params=None: {
        "positions": [{"id": "e1", "name": "Engineer", "job_description": "<p>Rust</p>"}], "count": 1})
    found = systems.eightfold("https://example.test/jobs", "https://example.test", "example.test")
    assert found["complete"] is True and found["jobs"][0]["text"].strip() == "Rust"
    assert found["jobs"][0]["load_detail"] is None


def test_lever_does_not_treat_one_empty_region_as_the_whole_board(monkeypatch):
    from jobwatcher import boards

    def get_json(url, params=None):
        if url.startswith("https://api.lever.co/"):
            return []
        raise RuntimeError("region unavailable")

    monkeypatch.setattr(boards, "get_json", get_json)
    found = boards.fetch_lever("acme")
    assert found["jobs"] == [] and found["complete"] is False and found["host"] is None


def test_lever_reads_a_large_board_in_pages(monkeypatch):
    from jobwatcher import boards

    pages = {
        0: [{"id": f"a{i}", "text": f"Role {i}", "hostedUrl": f"https://jobs.lever.co/acme/a{i}",
             "categories": {}, "createdAt": 1766000000000} for i in range(100)],
        100: [{"id": "last", "text": "Last Role", "hostedUrl": "https://jobs.lever.co/acme/last",
               "categories": {}, "createdAt": 1766000000000}],
    }

    def get_json(url, params=None):
        if url.startswith("https://api.lever.co/") or url.startswith("https://api.eu.lever.co/"):
            return pages.get((params or {}).get("skip"), [])
        raise RuntimeError("region unavailable")

    monkeypatch.setattr(boards, "get_json", get_json)
    found = boards.fetch_lever("acme")
    assert len(found["jobs"]) == 101 and found["jobs"][-1]["title"] == "Last Role" and found["complete"] is True


def test_changed_descriptions_refresh_without_losing_the_posting(tmp_path):
    path = tmp_path / "postings.db"
    old = NOW - dt.timedelta(days=20)
    legacy = sqlite3.connect(path)
    legacy.execute("CREATE TABLE postings (key TEXT PRIMARY KEY, board TEXT, company TEXT, provider TEXT,"
                   " title TEXT, locations TEXT, url TEXT, posted TEXT, first_seen TEXT, last_seen TEXT,"
                   " closed TEXT, open INTEGER, baseline INTEGER, text BLOB)")
    legacy.execute("INSERT INTO postings (key, board, company, provider, title, locations, url, first_seen,"
                   " last_seen, open, baseline, text) VALUES ('kept','old','Acme','greenhouse','Engineer','[]',"
                   "'https://example.test/kept',?,?,1,0,?)", (old.isoformat(), old.isoformat(), zlib.compress(b"Hello")))
    legacy.commit()
    legacy.close()

    store = PostingStore(path, keep_days=5)
    try:
        assert store.text_of("kept") == "Hello"
        names = {row["name"] for row in store.db.execute("PRAGMA table_info(postings)")}
        assert "detail_checked" in names
        fresh = _job("kept", text="Rust services", posted=NOW)
        fresh["detail_attempted"] = True
        assert store.save_board("greenhouse:acme", "Acme", "greenhouse", [fresh], NOW, False, False,
                                 keep_keys={"kept"}) == 0
        assert store.text_of("kept") == "Rust services"
        row = store.db.execute("SELECT first_seen, board, detail_checked, open, closed FROM postings").fetchone()
        assert row["first_seen"] == old.isoformat() and row["board"] == "greenhouse:acme"
        assert row["detail_checked"] == NOW.isoformat() and row["open"] == 1 and row["closed"] is None

        blank = _job("kept", text="  ")
        store.save_board("greenhouse:acme", "Acme", "greenhouse", [blank], NOW, False, False, keep_keys={"kept"})
        assert store.text_of("kept") == "Rust services"

        aged = _job("aged", text="Python", posted=old)
        store.save_board("greenhouse:acme", "Acme", "greenhouse", [aged], old, True, False)
        store.db.execute("UPDATE postings SET text=NULL WHERE key='aged'")
        store.save_board("greenhouse:acme", "Acme", "greenhouse", [_job("aged", text="Python again")], NOW, False, False)
        assert store.text_of("aged") is None
        store.save_board("greenhouse:acme", "Acme", "greenhouse", [_job("aged", text="Still tracked")], NOW, False, False,
                          keep_keys={"aged"})
        assert store.text_of("aged") == "Still tracked"

        store.save_board("greenhouse:acme", "Acme", "greenhouse", [_job("open"), _job("gone")], NOW, True, False)
        store.save_board("greenhouse:acme", "Acme", "greenhouse", [_job("open")], NOW, False, False)
        assert store.status_of(["open", "gone"]) == {"open": True, "gone": True}
        later = NOW + dt.timedelta(hours=1)
        store.save_board("greenhouse:acme", "Acme", "greenhouse", [_job("open")], later, True, False)
        assert store.status_of(["gone"]) == {"gone": False}
        store.save_board("greenhouse:acme", "Acme", "greenhouse", [_job("gone")], later, True, False)
        assert store.status_of(["gone"])["gone"] is True
        assert store.db.execute("SELECT first_seen FROM postings WHERE key='gone'").fetchone()[0] == NOW.isoformat()
    finally:
        store.close()

    ranker = Ranker({"ranking": {"prefer_words": ["rust"]}, "years_experience": 0, "regions": []})
    before = ranker.score({"title": "Engineer", "company": "Acme"}, {"rank": ranker.read_text("Python services")})
    after = ranker.score({"title": "Engineer", "company": "Acme"}, {"rank": ranker.read_text("Rust services")})
    assert after["score"] > before["score"]


def test_detail_fetches_learn_dates_and_refresh_within_the_cap(monkeypatch):
    from jobwatcher import runner

    calls = []

    def detail(name, **body):
        def run():
            calls.append(name)
            if name == "limited":
                raise RateLimited("slow down")
            return body
        return run

    def jobs():
        return [
            {"key": "greenhouse:acme:new", "title": "Engineer", "locations": ["Toronto"],
             "url": "https://example.test/new", "posted": NOW - dt.timedelta(hours=1), "text": None,
             "load_detail": detail("new", text=" Python ")},
            {"key": "greenhouse:acme:undated", "title": "Engineer", "locations": ["Toronto"],
             "url": "https://example.test/undated", "posted": None, "text": " ",
             "load_detail": detail("undated", text="Go", posted=NOW - dt.timedelta(hours=2))},
            {"key": "greenhouse:acme:fresh", "title": "Engineer", "locations": ["Toronto"],
             "url": "https://example.test/fresh", "posted": NOW - dt.timedelta(hours=3), "text": None,
             "load_detail": detail("refresh", text="Rust")},
            {"key": "greenhouse:acme:old", "title": "Engineer", "locations": ["Toronto"],
             "url": "https://example.test/old", "posted": NOW - dt.timedelta(days=40), "text": None,
             "load_detail": detail("old", text="Skip")},
            {"key": "greenhouse:acme:tracked", "title": "Engineer", "locations": ["Toronto"],
             "url": "https://example.test/tracked", "posted": NOW - dt.timedelta(days=40), "text": None,
             "load_detail": detail("tracked", text="Still open")},
            {"key": "greenhouse:acme:checked", "title": "Engineer", "locations": ["Toronto"],
             "url": "https://example.test/checked", "posted": NOW - dt.timedelta(hours=4), "text": None,
             "load_detail": detail("checked", text="Skip")},
            {"key": "greenhouse:acme:listed", "title": "Engineer", "locations": ["Toronto"],
             "url": "https://example.test/listed", "posted": NOW, "text": " Already listed ",
             "load_detail": detail("listed", text="Should not fetch")},
            {"key": "greenhouse:acme:other", "title": "Accountant", "locations": ["Toronto"],
             "url": "https://example.test/other", "posted": NOW, "text": None,
             "load_detail": detail("other", text="Skip")},
        ]

    recent = (NOW - dt.timedelta(days=1)).isoformat()
    stale = (NOW - dt.timedelta(days=30)).isoformat()
    state = {
        "greenhouse:acme:fresh": (recent, recent, (NOW - dt.timedelta(days=2)).isoformat(), True),
        "greenhouse:acme:old": (stale, stale, (NOW - dt.timedelta(days=2)).isoformat(), True),
        "greenhouse:acme:tracked": (stale, stale, (NOW - dt.timedelta(days=2)).isoformat(), True),
        "greenhouse:acme:checked": (recent, recent, (NOW - dt.timedelta(hours=2)).isoformat(), True),
    }
    monkeypatch.setattr(runner, "load_company", lambda *args: ("greenhouse", {"slug": "acme", "jobs": jobs(),
                                                                              "complete": True}))
    row = {"company": "Acme", "board": "greenhouse", "slug": "acme", "enabled": "yes"}
    found = runner.fetch_board(row, {"resolved": {}}, _Rules(), state, NOW, dt.timedelta(days=1), None, set(), 10,
                                tracked={"greenhouse:acme:tracked"}, keep_days=5)
    assert calls == ["new", "undated", "refresh", "tracked"]
    saved = {item["key"]: item for item in found["postings"]}
    assert saved["greenhouse:acme:new"]["text"] == "Python" and saved["greenhouse:acme:new"]["detail_attempted"]
    assert saved["greenhouse:acme:undated"]["posted"] == NOW - dt.timedelta(hours=2)
    assert saved["greenhouse:acme:listed"]["text"] == "Already listed"
    assert "detail_attempted" not in saved["greenhouse:acme:listed"]
    assert saved["greenhouse:acme:old"]["text"] is None

    calls.clear()
    monkeypatch.setattr(runner, "load_company", lambda *args: ("greenhouse", {"slug": "acme", "jobs": jobs(),
                                                                              "complete": True}))
    runner.fetch_board(row, {"resolved": {}}, _Rules(), state, NOW, dt.timedelta(days=1), None, set(), 1,
                        tracked={"greenhouse:acme:tracked"}, keep_days=5)
    assert calls == ["new"]

    calls.clear()
    runner.fetch_board(row, {"resolved": {}}, _Rules(), state, NOW, dt.timedelta(days=1), None, set(), 1,
                       catchup_shown=set())
    assert calls == ["new"]

    calls.clear()
    limited = jobs()
    limited[0]["load_detail"] = detail("limited")
    monkeypatch.setattr(runner, "load_company", lambda *args: ("greenhouse", {"slug": "acme", "jobs": limited,
                                                                              "complete": True}))
    stopped = runner.fetch_board(row, {"resolved": {}}, _Rules(), state, NOW, dt.timedelta(days=1), None, set(), 10,
                                  tracked={"greenhouse:acme:tracked"}, keep_days=5)
    assert calls == ["limited"]
    assert stopped["details"] == 1
    new = next(item for item in stopped["postings"] if item["key"] == "greenhouse:acme:new")
    assert "detail_attempted" not in new


def test_distinct_requisitions_stay_visible_and_known_duplicates_group():
    assert requisition_identity("greenhouse:acme:100") == ("greenhouse", "100")
    assert requisition_identity("amazon:9") == ("amazon", "9")
    assert requisition_identity("workday:acme/wd5/Ext:/job/Toronto/Dev_R1-2") == ("workday", "dev_r1")
    assert requisition_identity("website:jobs.example.test:abc") is None

    jobs = [
        {"key": "greenhouse:acme:100", "company": "Acme", "title": "Backend Engineer", "open": True, "found": "1"},
        {"key": "greenhouse:acme:200", "company": "Acme", "title": "Backend Engineer", "open": True, "found": "2"},
        {"key": "workday:acme/wd5/Ext:/job/Toronto/Dev_R1", "company": "Acme", "title": "Backend Engineer",
         "open": True, "found": "3"},
        {"key": "workday:acme/wd5/Ext:/job/Toronto/Dev_R1-2", "company": "Acme", "title": "Backend Engineer (Toronto)",
         "open": True, "status": "Applied", "found": "4"},
        {"key": "a", "company": "Cog", "title": "Java Full Stack Engineer", "open": True, "found": "2026-12-01"},
        {"key": "b", "company": "Cog", "title": "Java Full Stack Engineer (Toronto)", "open": True, "found": "2026-12-02"},
        {"key": "closed", "company": "Cog", "title": "Java Full Stack Engineer", "open": False},
    ]
    groups = same_job_groups(jobs, {})
    assert "greenhouse:acme:100" not in groups and "greenhouse:acme:200" not in groups
    assert groups["workday:acme/wd5/Ext:/job/Toronto/Dev_R1"][0] == "workday:acme/wd5/Ext:/job/Toronto/Dev_R1-2"
    assert "a" not in groups and "b" not in groups  # title similarity is not identity
    assert "closed" not in groups


def test_adp_duplicate_ids_are_not_a_complete_board(monkeypatch):
    from jobwatcher import systems
    page = {"jobRequisitions": [{"itemID": "1", "requisitionTitle": "Engineer"},
                                 {"itemID": "1", "requisitionTitle": "Engineer again"}],
            "meta": {"totalNumber": 2}}
    monkeypatch.setattr(systems, "get_json", lambda *args: page)
    assert systems.adp("https://example.test/jobs", "cid", "cc", "en")["complete"] is False


def test_opaque_listings_need_identity_evidence_and_keep_query_ids():
    jobs = [dict(key=key, company="Acme", title="Software Engineer", open=True,
                 locations=["Toronto"], url=url) for key, url in (
        ("website:acme:a", "https://acme.example/job?id=1"),
        ("website:acme:b", "https://acme.example/job?id=2"),
        ("website:acme:c", "https://acme.example/job?id=1"),
        ("website:acme:d", "https://acme.example/job?utm_source=mail&id=1&utm_medium=email"),
    )]
    groups = same_job_groups(jobs, {}, {j["key"]: "Identical boilerplate" for j in jobs})
    assert "website:acme:b" not in groups
    assert groups["website:acme:a"] == groups["website:acme:c"] == groups["website:acme:d"]


def test_dayforce_unverified_or_duplicate_pages_do_not_close_jobs(monkeypatch):
    from jobwatcher import systems
    from types import SimpleNamespace
    monkeypatch.setattr(systems, "get_json", lambda *args: {"csrfToken": "fixture"})
    monkeypatch.setattr(systems.LIMITER, "wait", lambda *args: None)
    monkeypatch.setattr(systems, "unless_stopped", lambda fn: fn())
    cases = [
        ({"jobPostings": [{"jobPostingId": "1"}]}, False),
        ({"jobPostings": [], "maxCount": 0}, True),
        ({"jobPostings": [{"jobPostingId": "1"}], "maxCount": 1}, True),
        ({"jobPostings": [{"jobPostingId": "1"}, {"jobPostingId": "1"}], "maxCount": 1}, False),
        ({"jobPostings": [{"jobPostingId": "1"}], "maxCount": 2}, False),
    ]
    for payload, complete in cases:
        reply = SimpleNamespace(status_code=200, headers={"Content-Type": "application/json"}, json=lambda: payload)
        monkeypatch.setattr(systems, "session", lambda: SimpleNamespace(post=lambda *a, **kw: reply))
        res = systems.dayforce("https://example.test/jobs", "https://example.test/jobs", "tenant", "site")
        assert res["complete"] is complete
        assert res["partial"] is not complete
