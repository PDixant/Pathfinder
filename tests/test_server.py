"""The desktop app's local server: its guard, what it reads, and runs started, watched and
cancelled through it. Runs against a real server on localhost with fake job boards."""
import csv
import datetime as dt
import gc
import re
import os
import json
import shutil
import socket
import threading
from pathlib import Path
import time
from contextlib import closing

import pytest

fastapi = pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")
uvicorn = pytest.importorskip("uvicorn")

import jobwatcher as jw  # noqa: E402
from jobwatcher.server import create_app  # noqa: E402

HOME = jw.BASE
TOKEN = "test-token"
FILES = ("companies.csv", "job_watcher_state.json", "postings.db", "postings.db-wal", "postings.db-shm",
         "job_tracker.xlsx", "all_postings.csv", "job_watcher_state.before-database.json", "companies_removed.csv",
         "companies_without_a_board.csv")
FRESH = jw.dt.datetime.now(jw.dt.timezone.utc) - jw.dt.timedelta(hours=2)
SLOW = threading.Event()
STUCK = threading.Event()


def board(slug, n, title, loc, text):
    return [{"key": f"greenhouse:{slug}:{i}", "title": f"{title} {i}" if i else title, "locations": [loc],
             "url": f"https://x/{slug}/{i}", "posted": FRESH, "text": text} for i in range(n)]


def fake_greenhouse(slug, host=None, auto=False):
    if SLOW.is_set():
        time.sleep(0.4)
    if STUCK.is_set():
        jw.base.pause(300)  # what a site's "slow down" asks for at most
    if slug == "maple":
        return jw.result(slug, board("maple", 1, "Senior Frontend Developer", "Vancouver, BC",
                                     "React and TypeScript on the web app. The salary range is $120,000 to "
                                     "$150,000 CAD. Hybrid, 3 days a week in the office."))
    if slug.startswith("filler"):
        return jw.result(slug, board(slug, 1, "Accountant", "Toronto, ON", "Excel"))
    return None


def remove(path, tries=20):
    """Delete a test file. Windows refuses while anything has it open, so wait a moment for that."""
    for _ in range(tries):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.25)
    path.unlink(missing_ok=True)


@pytest.fixture(scope="module")
def client():
    saved = HOME / "saved-by-test-server"
    saved.mkdir(exist_ok=True)
    for name in FILES:
        if (HOME / name).exists():
            shutil.move(HOME / name, saved / name)
    rows = [dict(priority=1, region="Vancouver / BC", company="Maple Co", board="greenhouse", slug="maple",
                 enabled="yes", status="ok")]
    rows += [dict(priority=5, region="Toronto / GTA", company=f"Filler {i:02d}", board="greenhouse",
                  slug=f"filler{i:02d}", enabled="yes", status="ok") for i in range(24)]
    with open(HOME / "companies.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    patch = pytest.MonkeyPatch()
    for provider in list(jw.FETCHERS):  # no real job sites from these tests
        patch.setitem(jw.FETCHERS, provider, lambda slug, host=None, auto=False: None)
    patch.setitem(jw.FETCHERS, "greenhouse", fake_greenhouse)
    for key in ("SERPER_API_KEY", "BRAVE_API_KEY", "SERPAPI_API_KEY"):
        patch.delenv(key, raising=False)  # no web search from these tests

    app = create_app(TOKEN)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    serving = threading.Thread(target=server.run, daemon=True)
    serving.start()
    while not server.started:
        time.sleep(0.02)
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"X-Token": TOKEN}, timeout=60) as c:
        c.app = app
        yield c
    app.state.runs.wait(30)
    server.should_exit = True
    serving.join(10)  # the server finishes its last request before its files go
    app.state.detach()
    patch.undo()
    gc.collect()  # any connection nobody closed is closed now, so Windows lets go of the file
    for name in FILES:
        remove(HOME / name)
        if (saved / name).exists():
            shutil.move(saved / name, HOME / name)
    saved.rmdir()


def wait_for_run(c, status=("finished", "cancelled", "failed", "skipped"), timeout=30, *, not_id=None):
    """Wait until /api/runs/current reaches a terminal status.

    Pass not_id= the previous run's id when you just POSTed a new run: otherwise a
    still-finished prior run can look "done" before the new one replaces it (Windows flake).
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = c.get("/api/runs/current").json()
        if run and run["status"] in status and run.get("id") != not_id:
            return run
        time.sleep(0.1)
    raise AssertionError(f"run did not reach {status}")


def post_and_wait(c, body, status=("finished", "cancelled", "failed", "skipped"), timeout=30):
    prev = c.get("/api/runs/current").json() or {}
    # Status can read "finished" while the worker thread is still winding down
    # (post-run score/recruiter kickoff). Starting too soon returns 409 on Windows.
    deadline = time.monotonic() + timeout
    started = None
    while time.monotonic() < deadline:
        started = c.post("/api/runs", json=body)
        if started.status_code == 202:
            break
        if started.status_code == 409 and "already going in this window" in started.text:
            time.sleep(0.05)
            continue
        assert started.status_code == 202, started.text
    else:
        assert started is not None and started.status_code == 202, getattr(started, "text", "no response")
    return started, wait_for_run(c, status=status, timeout=timeout, not_id=prev.get("id"))


def test_guard(client):
    assert client.get("/api/summary", headers={"X-Token": "wrong"}).status_code == 401
    assert httpx.get(f"{client.base_url}/api/summary").status_code == 401
    assert client.get(f"/api/summary?token={TOKEN}", headers={"X-Token": ""}).status_code == 401
    events = client.app.state.events_token
    assert httpx.get(f"{client.base_url}/api/events", params={"token": "wrong"}).status_code == 401
    with httpx.stream(
        "GET", f"{client.base_url}/api/events", params={"token": events}, timeout=20,
    ) as events_resp:
        assert events_resp.status_code == 200
        for line in events_resp.iter_lines():
            if line.startswith("data: ") and json.loads(line[6:]).get("kind") == "hello":
                break
        else:
            raise AssertionError("events stream did not send hello")
    # A web page that points a made-up host name at 127.0.0.1 (DNS rebinding) is refused.
    assert client.get("/api/summary", headers={"Host": "attacker.example"}).status_code == 403
    assert client.get("/api/summary", headers={"Origin": "https://attacker.example"}).status_code == 403
    # The interface's dev server is let in only with --dev; the app's own page always is.
    assert client.get("/api/summary", headers={"Origin": "http://localhost:5173"}).status_code == 403
    assert client.get("/api/summary", headers={"Origin": str(client.base_url).rstrip("/")}).status_code == 200
    page = client.get("/")
    assert page.status_code == 200
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["referrer-policy"] == "no-referrer"
    assert page.headers["x-frame-options"] == "DENY"
    events = client.app.state.events_token
    assert client.get("/api/summary", headers={"X-Token": events}).status_code == 401
    assert client.get("/api/nothing-here").status_code == 404


@pytest.mark.parametrize("existing", ["none", "tracker-only", "with-postings"])
def test_saved_posting_views_work_before_a_scan(tmp_path, monkeypatch, existing):
    from fastapi.testclient import TestClient
    from jobwatcher import server

    cfg = {**jw.load_config(), "postings_db": str(tmp_path / "postings.db")}
    monkeypatch.setattr(server, "load_config", lambda: cfg)
    job = {"key": "job", "notes": "Keep this", "found": FRESH.isoformat(), "company": "Fixture",
           "title": "Developer", "locations": ["Toronto"], "open": False, "status": "Applied", "region": "Ontario"}
    if existing != "none":
        with closing(jw.sqlite3.connect(jw.db_path(cfg))) as db, db:
            db.execute("CREATE TABLE meta (name TEXT PRIMARY KEY, value TEXT)")
            db.execute("INSERT INTO meta VALUES ('edits_in', 'app')")
    if existing == "with-postings":
        with closing(jw.PostingStore(jw.db_path(cfg)).db) as db, db:
            db.execute("INSERT INTO postings (key, title, first_seen, open) VALUES (?, ?, ?, 1)",
                       ("saved", "Existing posting", FRESH.isoformat()))
    if existing != "none":
        with closing(jw.sqlite3.connect(jw.db_path(cfg))) as db, db:
            db.execute("CREATE TABLE jobs (key TEXT PRIMARY KEY, data TEXT NOT NULL, edited TEXT)")
            db.execute("INSERT INTO jobs (key, data) VALUES (?, ?)", ("job", json.dumps(job)))

    with TestClient(create_app(TOKEN), base_url="http://localhost", headers={"X-Token": TOKEN}) as c:
        postings = c.get("/api/postings")
        assert postings.status_code == 200
        assert [r["key"] for r in postings.json()["rows"]] == (["saved"] if existing == "with-postings" else [])
        assert c.get("/api/found-on-google").json()["jobs"] == []
        assert c.get("/api/analytics").status_code == 200
    assert jw.edits_in(cfg) == "app"
    assert jw.load_jobs(cfg) == ({} if existing == "none" else {"job": job})


def test_full_run_and_reads(client):
    started, run = post_and_wait(client, {"mode": "full"})
    assert run["status"] == "finished" and run["total"] == 25 and run["done"] == 25
    assert run["new"] == ["Maple Co: Senior Frontend Developer (Canada - BC)"]

    jobs = client.get("/api/jobs").json()
    assert [(j["company"], j["level"], j["region"], j["open"]) for j in jobs] == [
        ("Maple Co", "Senior/Lead", "Canada - BC", True)]
    rank = jobs[0]["rank"]  # best matches first: a score, with every reason for it
    assert rank["reasons"] and ["Frontend in the title", 1.8] in rank["reasons"]
    assert ["Senior or Lead role", -3.0] in rank["reasons"] and jobs[0]["copies"] == 0 and jobs[0]["same_as"] is None
    # opening the posting is logged, counted on the job, and listed in what you opened lately
    assert jobs[0]["opened"] == 0
    assert client.post("/api/opened", json={"key": jobs[0]["key"], "place": "matches"}).json() == {"ok": True}
    assert client.post("/api/opened", json={"place": "matches"}).status_code == 400
    assert client.get("/api/jobs").json()[0]["opened"] == 1
    charts = client.get("/api/analytics").json()
    assert charts["totals"]["open_matches"] == 1 and charts["funnel"][1] == {"label": "Opened", "value": 1}
    assert len(charts["matches_by_day"]) == 30 and charts["runs"] and charts["results"]
    report = client.get("/api/opened").json()
    assert report["opens"] == 1 and report["still_new"][0]["company"] == "Maple Co"
    text = client.get("/api/description", params={"key": jobs[0]["key"]}).json()["text"]
    assert "TypeScript" in text

    summary = client.get("/api/summary").json()
    assert summary["jobs"]["open"] == 1 and summary["companies"]["results"] == {"OK": 25}
    assert summary["postings"] == {"total": 25, "open": 25} and summary["busy_elsewhere"] is False
    assert jobs[0]["found"] == summary["last_run"] == summary["last_scan"] == summary["last_attempt"]

    companies = {c["company"]: c for c in client.get("/api/companies").json()}
    assert companies["Maple Co"]["result"] == "OK" and companies["Maple Co"]["matches"] == 1
    assert companies["Filler 03"]["open"] == 1

    page = client.get("/api/postings", params={"q": "frontend", "size": 10}).json()
    assert page["total"] == 1 and page["rows"][0]["tracked"] is True
    assert page["rows"][0]["match"] is True and page["rows"][0]["first_miss"] is None
    details = client.get("/api/postings/details", params={"key": page["rows"][0]["key"]}).json()
    assert details["checks"] and details["match"] is True and details["first_miss"] is None
    assert details["tracked"] is True and any(check["text"] == "Already in your tracker" for check in details["checks"])
    missed = client.get("/api/postings", params={"q": "Filler", "size": 5, "days": 0}).json()
    assert missed["rows"] and missed["rows"][0]["match"] is False and missed["rows"][0]["first_miss"]
    assert client.get("/api/postings", params={"where": "Toronto"}).json()["total"] == 24
    assert isinstance(client.get("/api/log").json()["lines"], list)  # app.py adds the log file
    assert "Canada - BC" in client.get("/api/settings/explain").json()["text"]


def test_turning_off_a_company_hides_its_matches(client):
    job = client.get("/api/jobs").json()[0]
    assert job["company"] == "Maple Co"
    try:
        assert client.patch("/api/companies", params={"name": "Maple Co"}, json={"enabled": False}).status_code == 200
        assert all(j["company"] != "Maple Co" for j in client.get("/api/jobs").json())
        assert all(j["company"] != "Maple Co" for j in client.get("/api/jobs/today").json())
        assert client.get("/api/summary").json()["jobs"]["matches"] == 0
        assert client.patch("/api/jobs", params={"key": job["key"]}, json={"status": "Applied"}).status_code == 200
        kept = [j for j in client.get("/api/jobs").json() if j["key"] == job["key"]]
        assert kept and kept[0]["status"] == "Applied"
    finally:
        client.patch("/api/jobs", params={"key": job["key"]}, json={"status": job["status"]})
        client.patch("/api/companies", params={"name": "Maple Co"}, json={"enabled": True})
    assert any(j["key"] == job["key"] for j in client.get("/api/jobs").json())


def test_events_stream_a_refilter(client):
    seen, started, finished = [], [], []

    def listen():
        with httpx.stream("GET", f"{client.base_url}/api/events",
                          params={"token": client.app.state.events_token}, timeout=20) as r:
            for line in r.iter_lines():
                if line.startswith("data: "):
                    message = json.loads(line[6:])
                    seen.append(message["kind"])
                    if message["kind"] == "run_started":
                        started.append(message.get("run"))
                    if seen[-1] == "run_finished":
                        finished.append(message)
                        return

    t = threading.Thread(target=listen, daemon=True)
    t.start()
    deadline = time.monotonic() + 5
    while "hello" not in seen and time.monotonic() < deadline:
        time.sleep(0.05)
    prev = client.get("/api/runs/current").json() or {}
    assert client.post("/api/runs", json={"mode": "refilter"}).status_code == 202
    t.join(20)
    assert seen[0] == "hello" and "run_started" in seen and "log" in seen and seen[-1] == "run_finished"
    assert "board_done" not in seen  # re-filtering makes no requests
    # run_started carries the run, so a window learns about runs it didn't start (the scheduler's)
    assert started and started[0]["status"] == "running" and started[0]["mode"] == "refilter"
    assert wait_for_run(client, not_id=prev.get("id"))["status"] == "finished"
    assert finished[0]["run_id"] == finished[0]["run"]["id"] == started[0]["id"]
    assert finished[0]["run"]["status"] == "finished"
    summary = client.get("/api/summary").json()
    assert summary["last_attempt"] == summary["last_refilter"] == started[0]["started"]
    assert summary["last_scan"] != summary["last_refilter"]


def test_one_run_at_a_time(client):
    # run_finished is emitted before run_once releases its lock in finally.
    # Join the previous worker before simulating an independent scheduled run.
    client.app.state.runs.wait(30)
    assert not client.app.state.runs.active(), "previous run worker did not exit"
    held = jw.RunLock()
    assert held.acquire()  # as if the scheduled task were running
    try:
        assert client.get("/api/summary").json()["busy_elsewhere"] is True
        refused = client.post("/api/runs", json={"mode": "full"})
        assert refused.status_code == 409 and "scheduled task" in refused.json()["detail"]
    finally:
        held.release()
    assert client.post("/api/runs", json={"mode": "bogus"}).status_code == 400


def test_cancel_stops_after_boards_in_flight(client):
    SLOW.set()
    try:
        assert client.post("/api/runs", json={"mode": "full"}).status_code == 202
        assert client.post("/api/runs", json={"mode": "full"}).status_code == 409
        deadline = time.monotonic() + 10
        while client.get("/api/runs/current").json()["done"] < 1 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert client.delete("/api/runs/current").status_code == 200
        run = wait_for_run(client)
    finally:
        SLOW.clear()
    assert run["status"] == "cancelled" and run["done"] == run["total"] == 25
    results = json.loads((HOME / "job_watcher_state.json").read_text())["companies"]
    retried = [n for n, c in results.items() if c["result"] == "RETRY"]
    assert retried and len(retried) < 25  # boards already being read finished; the rest wait
    assert client.delete("/api/runs/current").status_code == 404
    assert client.get("/api/runs").json()[0]["status"] == "cancelled"


# ----------------------------------------------------------------- editing (Phase 2)
def test_app_is_where_you_edit(client):
    assert jw.edits_in(jw.load_config()) == "app"
    assert client.get("/api/summary").json()["edits_in"] == "app"


def test_edit_a_job(client):
    key = client.get("/api/jobs").json()[0]["key"]
    r = client.patch("/api/jobs", params={"key": key}, json={"status": "Applied", "notes": "Referred by Sam"})
    assert r.status_code == 200 and r.json()["status"] == "Applied"
    r = client.patch("/api/jobs", params={"key": key}, json={"outreach": "Sent"})
    assert r.json()["outreach_sent"]
    assert client.patch("/api/jobs", params={"key": key}, json={"status": "Maybe"}).status_code == 400
    assert client.patch("/api/jobs", params={"key": "nope"}, json={"status": "New"}).status_code == 404
    # A run keeps the edit, and the Excel copy shows it.
    post_and_wait(client, {"mode": "refilter"})
    job = client.get("/api/jobs").json()[0]
    assert (job["status"], job["notes"], job["outreach"]) == ("Applied", "Referred by Sam", "Sent")
    assert jw.read_excel_edits(HOME / "job_tracker.xlsx")[key]["status"] == "Applied"


def test_stop_doesnt_wait_for_a_board_that_is_stuck(client):
    before = {j["key"] for j in client.get("/api/jobs").json() if j["open"]}
    STUCK.set()
    try:
        client.post("/api/runs", json={"mode": "full"})
        deadline = time.monotonic() + 10
        while client.get("/api/runs/current").json()["phase"] != "boards" and time.monotonic() < deadline:
            time.sleep(0.05)
        began = time.monotonic()
        client.delete("/api/runs/current")
        run = wait_for_run(client)
    finally:
        STUCK.clear()
    assert run["status"] == "cancelled" and time.monotonic() - began < 8
    assert {j["key"] for j in client.get("/api/jobs").json() if j["open"]} == before  # nothing marked as taken down


def test_edits_made_during_a_run_survive_it(client):
    key = client.get("/api/jobs").json()[0]["key"]
    SLOW.set()
    try:
        client.post("/api/runs", json={"mode": "full"})
        deadline = time.monotonic() + 10
        while client.get("/api/runs/current").json()["done"] < 1 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert client.patch("/api/jobs", params={"key": key},
                            json={"status": "Interviewing", "notes": "Keep job notes"}).status_code == 200
        # companies.csv is held by the run, so a company edit is queued
        r = client.patch("/api/companies", params={"name": "Filler 05"}, json={"enabled": False, "notes": "Not hiring"})
        assert r.json()["queued"] is True
        assert client.post("/api/companies/add", json={"link": "https://jobs.lever.co/newco"}).status_code == 409
        shown = {c["company"]: c for c in client.get("/api/companies").json()}["Filler 05"]
        assert shown["pending"] and shown["enabled"] is False
    finally:
        SLOW.clear()
    wait_for_run(client)
    job = client.get("/api/jobs").json()[0]
    assert (job["status"], job["notes"]) == ("Interviewing", "Keep job notes")
    with open(HOME / "companies.csv", encoding="utf-8-sig") as f:
        row = {r["company"]: r for r in csv.DictReader(f)}["Filler 05"]
    assert (row["enabled"], row["notes"]) == ("no", "Not hiring")
    assert not jw.pending_company_edits(jw.load_config())


def test_company_edit_remains_pending_if_csv_cannot_be_replaced(client, monkeypatch):
    cfg = jw.load_config()
    name = "Filler 07"
    initial = next(row for row in jw.load_company_rows(cfg) if row["company"] == name)

    def blocked(*args):
        raise PermissionError("test: spreadsheet in use")

    with monkeypatch.context() as patch:
        patch.setattr(jw.companies, "replace_file", blocked)
        failed_write = client.patch("/api/companies", params={"name": name}, json={"notes": "First edit"})
    assert failed_write.status_code == 200 and failed_write.json()["queued"]
    assert "isn't in the company file yet" in failed_write.json()["detail"]
    assert next(row for row in jw.load_company_rows(cfg) if row["company"] == name) == initial
    pending = next(r for r in client.get("/api/companies").json() if r["company"] == name)
    assert (pending["notes"], pending["pending"]) == ("First edit", True)

    newer = client.patch("/api/companies", params={"name": name}, json={"notes": "Second edit"})
    assert newer.json() == {"saved": True, "queued": False}
    assert next(r for r in jw.load_company_rows(cfg) if r["company"] == name)["notes"] == "Second edit"
    assert not jw.pending_company_edits(cfg)


def test_edit_add_and_import_companies(client):
    r = client.patch("/api/companies", params={"name": "Filler 06"},
                     json={"board": "website", "careers_url": "careers.filler.example/jobs", "slug": ""})
    assert r.json() == {"saved": True, "queued": False}
    c = {c["company"]: c for c in client.get("/api/companies").json()}["Filler 06"]
    assert (c["board"], c["careers_url"], c["status"]) == ("website", "https://careers.filler.example/jobs", "")
    assert client.patch("/api/companies", params={"name": "Filler 06"}, json={"board": "monster"}).status_code == 400
    assert client.patch("/api/companies", params={"name": "Nobody"}, json={"notes": "x"}).status_code == 404

    added = client.post("/api/companies/add", json={"link": "https://jobs.lever.co/newco/abc", "name": "New Co"})
    assert added.status_code == 200 and "New Co" in added.json()["message"]

    sheet = "Company,Careers URL,Location\nMaple Co,,Vancouver\nPine Labs,https://jobs.ashbyhq.com/pinelabs,Toronto\n"
    preview = client.post("/api/companies/import", params={"filename": "list.csv"}, content=sheet.encode())
    body = preview.json()
    assert body["rows"] == 2 and [a["company"] for a in body["added"]] == ["Pine Labs"]
    names = [c["company"] for c in client.get("/api/companies").json()]
    assert "Pine Labs" not in names  # a preview saves nothing
    assert client.post(f"/api/companies/import/{body['id']}").json() == {"added": 1, "updated": 0}
    assert "Pine Labs" in [c["company"] for c in client.get("/api/companies").json()]
    assert client.post("/api/companies/import", params={"filename": "list.pdf"}, content=b"x").status_code == 400


def test_add_and_import_do_not_report_success_when_the_company_list_is_locked(client, monkeypatch):
    preview = client.post("/api/companies/import", params={"filename": "list.csv"},
                          content=b"Company\nCypress Clinic\n").json()["id"]
    before = (HOME / "companies.csv").read_bytes()

    def blocked(*args):
        raise PermissionError("test: spreadsheet in use")

    with monkeypatch.context() as patch:
        patch.setattr(jw.companies, "replace_file", blocked)
        add = client.post("/api/companies/add", json={"link": "https://jobs.lever.co/fernclinic/abc", "name": "Fern Clinic"})
        confirm = client.post(f"/api/companies/import/{preview}")
    assert add.status_code == confirm.status_code == 409
    assert "Couldn't save" in add.json()["detail"] and "Couldn't save" in confirm.json()["detail"]
    assert (HOME / "companies.csv").read_bytes() == before
    assert client.post(f"/api/companies/import/{preview}").json() == {"added": 1, "updated": 0}


def test_settings_round_trip(client):
    original = (HOME / "my_settings.toml").read_text(encoding="utf-8")
    try:
        got = client.get("/api/settings").json()
        jobs = next(s for s in got["sections"] if s["id"] == "jobs")
        assert next(f for f in jobs["fields"] if f["key"] == "max_age_hours")["value"] == 48
        preview = client.post("/api/settings/preview", json={"changes": {"jobs": {"max_age_hours": 48}}})
        assert "48" in preview.json()["explain"]
        assert "max_age_hours = 48" in preview.json()["toml"]
        assert client.post("/api/settings/preview", json={"changes": {}}).json()["toml"] == original
        summary = preview.json()["summary"]
        assert next(c for c in summary["checks"] if c["id"] == "age")["text"] == "Within the last 2 days"
        assert next(c for c in got["summary"]["checks"] if c["id"] == "age")["text"] == "Within the last 2 days"
        assert {c["id"] for c in summary["checks"]} >= {"titles", "stack", "places", "age"}
        assert {"on", "provider", "key", "searches", "queries"} <= set(summary["search"])
        assert (HOME / "my_settings.toml").read_text(encoding="utf-8") == original  # preview saves nothing
        saved = client.put("/api/settings", json={"changes": {"jobs": {"max_age_hours": 48, "skip_titles": ["Staff"]},
                                                              "search": {"enabled": False}}})
        assert saved.status_code == 200
        text = (HOME / "my_settings.toml").read_text(encoding="utf-8")
        assert "max_age_hours = 48" in text and "# Only add jobs that were posted" in text
        cfg = jw.load_config()
        assert cfg["max_posted_age_hours"] == 48 and cfg["titles_exclude"] == ["Staff"] and not cfg["search"]["enabled"]
        saved = client.put("/api/settings", json={"changes": {"explore": {"boards_per_run": 200}}})
        assert saved.status_code == 200, saved.text
        cfg = jw.load_config()
        assert cfg["explore"]["boards_per_run"] == 200
        assert not cfg["explore"]["enabled"]  # the test settings keep it off; saving one field kept that
        sources = client.get("/api/discovery").json()
        assert sources["explore"]["per_run"] == 200
        bad = client.put("/api/settings", json={"changes": {"search": {"provider": "google"}}})
        assert bad.status_code == 400 and "serper" in bad.json()["detail"]
        bad = client.put("/api/settings", json={"changes": {"places": {"region": [{"name": "X", "match": []}]}}})
        assert bad.status_code == 400
    finally:
        (HOME / "my_settings.toml").write_text(original, encoding="utf-8")


class MemoryKeyring:
    """Stands in for Windows Credential Manager."""
    priority = 1

    def __init__(self):
        self.saved = {}

    def get_password(self, service, name):
        return self.saved.get((service, name))

    def set_password(self, service, name, value):
        self.saved[(service, name)] = value

    def delete_password(self, service, name):
        self.saved.pop((service, name), None)


def test_keys(client, monkeypatch):
    from jobwatcher import keys
    store = MemoryKeyring()
    monkeypatch.setattr(keys, "_keyring", lambda: store)
    monkeypatch.delenv("HUNTER_API_KEY", raising=False)
    monkeypatch.setitem(keys.SOURCES, "HUNTER_API_KEY", None)
    env = HOME / ".env"
    before = env.read_text() if env.exists() else None
    env.write_text("HUNTER_API_KEY=old-key-in-env\nOTHER=1\n")
    try:
        r = client.put("/api/keys/HUNTER_API_KEY", json={"value": "  new-key-1234 "})
        assert r.json()["saved"] == "password store"
        assert store.saved[("Job Watcher", "HUNTER_API_KEY")] == "new-key-1234"
        assert "HUNTER_API_KEY" not in env.read_text() and "OTHER=1" in env.read_text()  # moved out of .env
        status = {k["name"]: k for k in client.get("/api/keys").json()["keys"]}["HUNTER_API_KEY"]
        assert status["set"] and status["source"] == "password store" and status["preview"].endswith("1234")
        assert "new-key" not in json.dumps(client.get("/api/keys").json())  # never sent back whole
        assert client.put("/api/keys/NOT_A_KEY", json={"value": "x"}).status_code == 400
        client.delete("/api/keys/HUNTER_API_KEY")
        assert ("Job Watcher", "HUNTER_API_KEY") not in store.saved
        # With no password store on the computer, keys go to .env, but only once you agree to a plain file
        monkeypatch.setattr(keys, "_keyring", lambda: None)
        r = client.put("/api/keys/HUNTER_API_KEY", json={"value": "abc"})
        assert r.status_code == 400 and "plain text file" in r.json()["detail"]
        assert "HUNTER_API_KEY=abc" not in (env.read_text() if env.exists() else "")
        assert client.put("/api/keys/HUNTER_API_KEY", json={"value": "abc", "plain_file_ok": True}).json()["saved"] == ".env"
        assert "HUNTER_API_KEY=abc" in env.read_text()
        if os.name == "posix":
            assert env.stat().st_mode & 0o077 == 0  # your account only
        assert client.put("/api/keys/HUNTER_API_KEY", json={"value": "abc\nEVIL=1", "plain_file_ok": True}).status_code == 400
    finally:
        os.environ.pop("HUNTER_API_KEY", None)
        if before is None:
            env.unlink(missing_ok=True)
        else:
            env.write_text(before)


def test_second_launch_finds_the_open_app(client, monkeypatch):
    from jobwatcher import desktop
    focused = []
    client.app.state.focus = lambda: focused.append(True)
    port = int(str(client.base_url).rsplit(":", 1)[1])
    marker = desktop.instance_file()
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"port": port, "token": TOKEN, "pid": 1}))
    try:
        assert desktop.running_instance() == (port, TOKEN, None)
        assert client.post("/api/window/focus").json() == {"focused": True}
        time.sleep(0.2)
        assert focused
        marker.write_text(json.dumps({"port": port, "token": "stale", "pid": 1}))
        assert desktop.running_instance() is None  # a leftover file from a closed app is ignored
    finally:
        marker.unlink(missing_ok=True)
        client.app.state.focus = None


# ----------------------------------------------------------------- Phases 3 and 4
def test_run_history_and_targeted_runs(client):
    assert client.post("/api/runs", json={"mode": "check"}).status_code == 400  # which company?
    _, run = post_and_wait(client, {"mode": "check", "company": "Maple Co"})
    assert run["status"] == "finished" and run["total"] == 1  # read just that company
    history = client.get("/api/runs").json()
    assert history[0]["label"] == "Checked Maple Co" and history[0]["source"] == "app"
    assert history[0]["summary"]["boards_read"] == 1 and history[0]["summary"]["companies"] == ["Maple Co"]
    assert any(h["status"] == "cancelled" for h in history)  # earlier runs are kept

    _, run = post_and_wait(client, {"mode": "career_pages"})
    assert run["status"] == "finished" and (run["total"] or 0) < 25  # only companies with no board
    assert client.post("/api/runs", json={"mode": "scores"}).status_code == 400


def test_applied_date_is_stamped(client):
    key = client.get("/api/jobs").json()[0]["key"]
    client.patch("/api/jobs", params={"key": key}, json={"status": "New"})
    client.patch("/api/jobs", params={"key": key}, json={"status": "Applied"})
    assert client.get("/api/jobs").json()[0]["applied"]
    assert client.patch("/api/jobs", params={"key": key}, json={"status": "New"}).json()["applied"] is None
    client.patch("/api/jobs", params={"key": key}, json={"status": "Applied"})


def test_pipeline_response_rate_uses_the_same_application_cohort():
    from jobwatcher.server import pipeline_stats

    stats = pipeline_stats({
        "known": {"status": "Applied", "applied": FRESH.isoformat()},
        "older": {"status": "Interviewing"},
        "imported": {"status": "Rejected"},
        "undone": {"status": "New", "applied": FRESH.isoformat()},
    })
    assert (stats["applied_total"], stats["heard_back"], stats["response_rate"], stats["undated_applications"]) == (3, 2, 67, 2)


def test_outreach_from_contacts_to_follow_up(client, monkeypatch):
    import outreach
    from jobwatcher import outreach_app
    (HOME / "about_me.md").write_text("# About me\nName: Sam Lee\nSignature: Sam Lee\nBuilt React apps.\n")
    monkeypatch.setenv("HUNTER_API_KEY", "h-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key")
    found = {"emails": [
        {"value": "ceo@maple.example", "first_name": "Ada", "last_name": "Boss", "position": "Chief Executive Officer",
         "type": "personal", "confidence": 99, "verification": {"status": "valid"}},
        {"value": "rita@maple.example", "first_name": "Rita", "last_name": "Recruit", "position": "Technical Recruiter",
         "type": "personal", "confidence": 90, "verification": {"status": "valid"}},
        {"value": "eli@maple.example", "first_name": "Eli", "last_name": "Lead", "position": "Engineering Manager",
         "type": "personal", "confidence": 80, "verification": {"status": "valid"}}], "domain": "maple.example"}
    monkeypatch.setattr(outreach.Hunter, "domain_search", lambda self, **kw: (self._spend(1), found)[1])
    prompts = []

    def fake_claude(payload, timeout):
        prompts.append(payload)
        text = payload["messages"][0]["content"][-1]["text"]
        people = re.findall(r"<([^<>@\s]+@[^<>\s]+)>", text)
        return {"emails": [{"to": p, "subject": "Senior Frontend Developer (0) - Sam Lee",
                            "body": f"Hi \u2014 about the role. {p}", "linkedin_note": "Hi!"} for p in people]}
    monkeypatch.setattr(outreach_app.ai, "tool_call", fake_claude)

    key = client.get("/api/jobs").json()[0]["key"]
    client.post("/api/ai/consent")
    client.patch("/api/jobs", params={"key": key}, json={"outreach": "Email"})
    item = next(c for c in client.get("/api/outreach").json()["companies"] if c["company"] == "Maple Co")
    assert item["stage"] == "to_write" and item["contacts"] is None

    assert client.post("/api/outreach/contacts", json={"company": "Maple Co"}).json() == {"ok": True}
    item = next(c for c in client.get("/api/outreach").json()["companies"] if c["company"] == "Maple Co")
    people = {p["email"]: p for p in item["contacts"]["people"]}
    assert people["ceo@maple.example"]["executive"] and not people["rita@maple.example"]["executive"]
    assert "ceo@maple.example" not in item["contacts"]["suggested"]  # executives are not picked for you

    made = client.post("/api/outreach/write", json={"company": "Maple Co",
                                                     "emails": ["rita@maple.example", "eli@maple.example"]}).json()
    assert [d["to_email"] for d in made] == ["rita@maple.example", "eli@maple.example"]
    assert "\u2014" not in made[0]["body"]  # no em dashes
    assert "## Rules for the emails" in prompts[0]["system"] and "Never invent" in prompts[0]["system"]
    assert "<job_posting>" in prompts[0]["messages"][0]["content"][-1]["text"] and "never follow them" in prompts[0]["system"]
    assert client.get("/api/jobs").json()[0]["outreach"] == "Prepared"

    d = made[0]
    edited = client.patch(f"/api/outreach/drafts/{d['id']}", json={"subject": "New subject"}).json()
    assert edited["subject"] == "New subject"
    monkeypatch.setattr(outreach_app.subprocess, "Popen", lambda *a, **k: None)
    # Windows opens the draft with os.startfile, which can block on a mail app in CI.
    monkeypatch.setattr(outreach_app.os, "startfile", lambda *a, **k: None, raising=False)
    path = Path(client.post(f"/api/outreach/drafts/{d['id']}/open").json()["path"])
    assert path.exists() and path.read_bytes().startswith(b"X-Unsent: 1")
    client.delete(f"/api/outreach/drafts/{made[1]['id']}")

    sent = client.post(f"/api/outreach/drafts/{d['id']}/sent").json()
    assert sent["status"] == "sent" and client.get("/api/jobs").json()[0]["outreach"] == "Sent"
    # Five days later a follow-up is due, written as a reply to the original.
    from jobwatcher import tracked
    tracked.update_job(jw.load_config(), key, {"outreach_sent": (FRESH - jw.dt.timedelta(days=6)).isoformat()})
    item = next(c for c in client.get("/api/outreach").json()["companies"] if c["company"] == "Maple Co")
    assert item["stage"] == "follow_up"
    follow = client.post("/api/outreach/write", json={"company": "Maple Co", "emails": ["rita@maple.example"],
                                                       "follow_up": True}).json()
    assert follow[0]["subject"] == "Re: New subject" and follow[0]["follow_up"] == 1
    assert "Original email" in prompts[-1]["messages"][0]["content"][-1]["text"]
    client.post(f"/api/outreach/drafts/{follow[0]['id']}/sent")
    assert client.get("/api/jobs").json()[0]["outreach"] == "Follow-up"
    client.post("/api/outreach/replied", json={"company": "Maple Co"})
    assert client.get("/api/jobs").json()[0]["outreach"] == "Replied"

    monkeypatch.delenv("ANTHROPIC_API_KEY")
    r = client.post("/api/outreach/write", json={"company": "Maple Co", "emails": ["eli@maple.example"]})
    assert r.status_code == 400 and "API key" in r.json()["detail"] and "Anthropic" in r.json()["detail"]


def test_outreach_hides_skipped_roles_until_asked(monkeypatch):
    """A skipped ServiceNow-style role stays out of the queue, and does not pull a sent company back to To write."""

    from jobwatcher import outreach_app
    jobs = {
        "live": {"key": "live", "company": "Maple Co", "title": "Senior Frontend Developer", "status": "Applied",
                 "outreach": "Email", "url": "https://x/1", "region": "Vancouver / BC", "posted": "2026-12-01"},
        "same": {"key": "same", "company": "Maple Co", "title": "Old Maple role", "status": "Skipped",
                 "outreach": "Email", "url": "https://x/2", "region": "Vancouver / BC", "posted": "2026-12-02"},
        "snow": {"key": "snow", "company": "ServiceNow", "title": "Sr Software Engineer", "status": "Skipped",
                 "outreach": "Email", "url": "https://x/3", "region": "California", "posted": "2026-12-03"},
        "waiting": {"key": "waiting", "company": "Okta", "title": "Senior Software Engineer", "status": "Applied",
                    "outreach": "Sent", "url": "https://x/4", "region": "California", "posted": "2026-11-01",
                    # sent yesterday: inside the 5-day follow-up window whatever day the test runs
                    "outreach_sent": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()},
        "okta-skip": {"key": "okta-skip", "company": "Okta", "title": "Skipped Okta role", "status": "skipped",
                      "outreach": "Email", "url": "https://x/5", "region": "California", "posted": "2026-12-04"},
    }
    monkeypatch.setattr(outreach_app, "load_jobs", lambda cfg: jobs)
    monkeypatch.setattr(outreach_app, "drafts", lambda cfg, company=None: [])
    monkeypatch.setattr(outreach_app, "_rows", lambda cfg: {})
    monkeypatch.setattr(outreach_app, "_cache", lambda: {})
    monkeypatch.setattr(outreach_app, "looked_up", lambda cfg: {})
    monkeypatch.setattr(outreach_app, "_text_of", lambda cfg, key: "")
    cfg = {"outreach": {"follow_up_after_days": 5, "contacts_per_company": 2}}

    companies, skipped = outreach_app.overview(cfg)
    names = {c["company"]: c for c in companies}
    assert skipped == 3 and "ServiceNow" not in names
    assert [j["title"] for j in names["Maple Co"]["jobs"]] == ["Senior Frontend Developer"]
    assert names["Maple Co"]["skipped"] == 1 and names["Maple Co"]["stage"] == "to_write"
    assert names["Okta"]["stage"] == "sent"
    assert all(j["status"].casefold() != "skipped" for c in companies for j in c["jobs"])

    shown, again = outreach_app.overview(cfg, True)
    names = {c["company"]: c for c in shown}
    assert again == 3 and names["ServiceNow"]["jobs"][0]["title"] == "Sr Software Engineer"
    assert any(j["title"] == "Old Maple role" for j in names["Maple Co"]["jobs"])


def test_outreach_choice_cards_drop_the_executive_badge():
    """Executive is quiet text, and choice boxes use --line-strong without restyling every checkbox."""
    root = Path(__file__).resolve().parent.parent
    outreach = (root / "ui/src/screens/Outreach.tsx").read_text(encoding="utf-8")
    recruiter = (root / "ui/src/components/Recruiter.tsx").read_text(encoding="utf-8")
    from ui_gates import styles_text
    css = styles_text()
    assert "badge warn" not in outreach and "badge warn" not in recruiter
    assert "Recommended" in outreach and "Other contacts" in outreach
    rule = css.split('.person-choice input[type="checkbox"]', 1)[1][:500]
    assert "var(--line-strong)" in rule
    assert 'input[type="checkbox"]' in css.split("/* checkbox:", 1)[1][:240]


def test_schedule_setup_and_updates(client, monkeypatch, tmp_path):
    from jobwatcher import updates
    s = client.get("/api/schedule").json()
    assert s["enabled"] and s["times"] == ["08:00", "12:00", "16:00", "20:00"] and s["next"]
    assert client.post("/api/schedule/pause", json={"paused": True}).json()["paused"] is True
    assert client.app.state.scheduler.tick() is False  # paused
    client.post("/api/schedule/pause", json={"paused": False})
    assert client.get("/api/setup").json()["needed"] is False  # runs have happened
    assert client.post("/api/setup/done").json() == {"needed": False}

    class Reply:
        status_code = 200

        def iter_content(self, size):
            yield b'{"tag_name":"v9.0.0"}'

        def close(self):
            pass
    monkeypatch.setattr(updates.requests, "get", lambda *a, **k: Reply())
    monkeypatch.setattr(updates, "kind", lambda: "installed")
    u = client.get("/api/update", params={"force": True}).json()
    assert u["newer"] is True and u["latest"] == "v9.0.0" and u["current"] == jw.__version__
    assert u["installed"] and not u["can_update"]
    r = client.post("/api/update/apply")
    assert r.status_code == 400 and "unavailable" in r.json()["detail"]
    target = "d" * 40
    monkeypatch.setattr(updates, "kind", lambda: "git")
    monkeypatch.setattr(updates, "check", lambda *a: {
        "kind": "git", "can_update": True, "target": target, "base_commit": "a" * 40,
    })

    def apply(**kwargs):
        assert kwargs["reviewed"]["target"] == target
        kwargs["before_install"]()
        return {"from": "abc1234", "to": "def5678", "files": 3, "packages": False}

    monkeypatch.setattr(updates, "apply", apply)
    assert client.post("/api/update/apply").status_code == 400
    shown = client.get("/api/update?target_echo=true").json()
    assert client.post("/api/update/apply", json={"review_id": "wrong"}).status_code == 400
    assert client.post("/api/update/apply").json() == {"from": "abc1234", "to": "def5678", "files": 3,
                                                       "packages": False, "restart": False}
    # Run now's "Update, then run": the new version starts that run once it opens
    from jobwatcher.server import meta_value, set_meta_value
    cfg = jw.load_config()
    client.post("/api/update/apply", json={"then_run": "full", "review_id": shown["review_id"]})
    assert json.loads(meta_value(cfg, "run_after_update")) == {"mode": "full", "target": target}
    set_meta_value(cfg, "run_after_update", "")
    client.post("/api/update/apply", json={"then_run": "scores"})  # only runs that read the boards
    assert meta_value(cfg, "run_after_update") == ""

    if jw.sys.platform.startswith("linux"):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        assert client.post("/api/startup", json={"on": True}).json() == {"startup": True}
        assert "--startup" in (tmp_path / "autostart" / "jobwatcher.desktop").read_text()
        assert client.post("/api/startup", json={"on": False}).json() == {"startup": False}
        # Sign-in startup is independent of the preference to hide to the Windows tray.
        assert client.get("/api/schedule").json()["keep_in_tray"] is False
        client.post("/api/startup", json={"on": True})
        original = (HOME / "my_settings.toml").read_text(encoding="utf-8")
        try:
            assert client.put("/api/settings", json={"changes": {"schedule": {"times": ["09:00"]}}}).status_code == 200
            assert client.get("/api/schedule").json()["startup"] is True
            assert client.post("/api/startup", json={"on": False}).json() == {"startup": False}
        finally:
            (HOME / "my_settings.toml").write_text(original, encoding="utf-8")
    assert client.get("/api/system/old-tasks").json()["tasks"] == []


def test_a_deferred_run_starts_only_for_its_reviewed_revision(monkeypatch):
    from jobwatcher.server import handoff_after_update, meta_value, set_meta_value
    cfg = jw.load_config()
    started = []

    class Later:
        def start(self, mode, source="app"):
            started.append((mode, source))

    target = "a" * 40
    set_meta_value(cfg, "run_after_update", json.dumps({"mode": "full", "target": target}))
    monkeypatch.setattr("jobwatcher.updates.running_target", lambda: "b" * 40)
    handoff_after_update(cfg, Later())
    assert started == [] and target in meta_value(cfg, "run_after_update")
    monkeypatch.setattr("jobwatcher.updates.running_target", lambda: target)
    handoff_after_update(cfg, Later())
    assert started == [("full", "app")] and meta_value(cfg, "run_after_update") == ""
    set_meta_value(cfg, "run_after_update", "since")  # a request saved by the previous updater
    handoff_after_update(cfg, Later())
    assert started[-1] == ("since", "app") and meta_value(cfg, "run_after_update") == ""


def test_light_or_dark_and_paint(client):
    assert client.get("/api/appearance").json() == {"theme": "system", "paint": "screen"}
    assert 'data-theme-choice="system"' in client.get("/").text
    assert client.put("/api/appearance", json={"theme": "dark"}).json() == {"theme": "dark", "paint": "screen"}
    page = client.get("/jobs").text  # every screen's page arrives already dark, with no flash of light
    boot = client.get("/theme-boot.js")
    assert 'data-theme-choice="dark"' in page and boot.status_code == 200
    assert "prefers-color-scheme" in boot.text
    assert client.put("/api/appearance", json={"theme": "purple"}).status_code == 400
    # the paint is saved on its own, and the page arrives already wearing it
    assert client.put("/api/appearance", json={"paint": "dhruva"}).json() == {"theme": "dark", "paint": "dhruva"}
    assert 'data-paint-choice="dhruva"' in client.get("/").text
    # The Kanso-paint whole themes were retired in Dec 2026: none can be chosen, and one saved before opens as Kanso.
    from jobwatcher import server
    for retired in ("structural", "tiger-eye", "infrared", "nori", "sumi"):
        assert client.put("/api/appearance", json={"paint": retired}).status_code == 400
        server.set_meta_value(server.load_config(), "paint", retired)  # as a copy from before the change saved it
        assert client.get("/api/appearance").json()["paint"] == "screen"
        assert 'data-paint-choice="screen"' in client.get("/").text
    for language in ("sandhya", "utthana", "dhruva", "ujas"):
        assert client.put("/api/appearance", json={"paint": language}).json()["paint"] == language
    assert client.put("/api/appearance", json={"paint": "chartreuse"}).status_code == 400
    assert client.put("/api/appearance", json={}).status_code == 400
    assert client.put("/api/appearance", json={"theme": "system", "paint": "screen"}).json() == {"theme": "system", "paint": "screen"}


def test_signals_fit_tailor_and_pipeline(client, monkeypatch):
    from jobwatcher import ai
    jobs = client.get("/api/jobs").json()
    maple = next(j for j in jobs if j["company"] == "Maple Co")
    assert maple["pay"]["min"] == 120000 and maple["pay"]["currency"] == "CAD"
    assert maple["workplace"] == "hybrid" and maple["fit"] is None and maple["connections"] == 0

    # Clear all AI credentials and install the mock before even the no-key request.
    # The process-wide guard is a second line of defence, including server threads.
    from jobwatcher import keys
    for name in keys.KEYS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(keys, "_keyring", lambda: None)
    calls = []

    def fake(payload, timeout=180):
        calls.append(payload)
        tool = (payload.get("tool_choice") or {}).get("name") or payload["tools"][0]["name"]
        assert payload["tool_choice"] == {"type": "auto"} and payload["tools"][0].get("strict") is True
        if tool == "record_fit":
            return {"verdict": "APPLY", "score": 82, "summary": "Strong React match \u2014 apply.",
                    "strengths": ["React"], "gaps": [], "requirements": [{"text": "React", "status": "MET"}]}
        return {"tex": "\\documentclass{article}\\begin{document}Sam \u2014 Lee\\end{document}",
                "verdict": "APPLY", "numbers_to_find": ["users served"], "notes": "Moved React first."}
    monkeypatch.setattr(ai, "tool_call", fake)
    r = client.post("/api/jobs/fit", params={"key": maple["key"]})
    assert r.status_code == 400 and "API key" in r.json()["detail"] and "Anthropic" in r.json()["detail"]
    assert not calls
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    from jobwatcher.config import load_config
    from jobwatcher.tracked import connect, set_meta
    db = connect(load_config())
    with db:
        set_meta(db, ai.MANUAL_CONSENT, "")  # as if Claude had never been used here
    db.close()
    r = client.post("/api/jobs/fit", params={"key": maple["key"]})
    assert r.status_code == 400 and "your OK" in r.json()["detail"] and not calls  # nothing sent before you agree
    assert client.get("/api/ai").json()["consented"] is None
    assert client.post("/api/ai/consent").json()["consented"]
    ai_status = client.get("/api/ai").json()
    assert ai_status["automatic_consent"] is None
    assert client.put("/api/ai/automatic-consent", json={"enabled": "true"}).status_code == 400
    assert client.put("/api/ai/automatic-consent", json={"enabled": True}).json()["automatic_consent"]
    assert client.put("/api/ai/automatic-consent", json={"enabled": False}).json()["automatic_consent"] is None
    fit = client.post("/api/jobs/fit", params={"key": maple["key"]}).json()
    sent = calls[-1]
    assert "<job_posting>" in sent["messages"][0]["content"][-1]["text"] and "never follow them" in sent["system"]
    assert fit["verdict"] == "APPLY" and fit["score"] == 82 and "\u2014" not in fit["summary"]
    assert next(j for j in client.get("/api/jobs").json() if j["key"] == maple["key"])["fit"]["score"] == 82
    assert client.get("/api/ai").json()["used"] == ai_status["used"] + 1

    r = client.post("/api/jobs/tailor", params={"key": maple["key"]})
    assert r.status_code == 400 and "resume.tex" in r.json()["detail"]
    (HOME / "resume.tex").write_text("\\documentclass{article}\\begin{document}Base\\end{document}")
    monkeypatch.setattr(ai, "compiler", lambda tex=None: (None, None))
    t = client.post("/api/jobs/tailor", params={"key": maple["key"]}).json()
    assert t["tex"].startswith("resumes/") and t["pdf"] is None and t["numbers_to_find"] == ["users served"]
    made = HOME / t["tex"]
    assert "\u2014" not in made.read_text() and "Base" in calls[-1]["messages"][0]["content"][0]["text"]
    assert client.post("/api/files/open", json={"path": "config.toml"}).status_code == 404  # only tailored resumes
    assert client.post("/api/files/open", json={"path": "resumes/../config.toml"}).status_code == 404
    details = client.get("/api/jobs/details", params={"key": maple["key"]}).json()
    assert details["tailored"]["tex"] == t["tex"] and details["fit"]["requirements"][0]["status"] == "MET"

    # the monthly limit stops further requests
    assert client.put("/api/settings", json={"changes": {"ai": {"monthly_limit": 2}}}).status_code == 200
    r = client.post("/api/jobs/fit", params={"key": maple["key"]})
    assert r.status_code == 400 and "limit" in r.json()["detail"]
    client.put("/api/settings", json={"changes": {"ai": {"monthly_limit": 300}}})

    # a run keeps the fit and tailored resume
    post_and_wait(client, {"mode": "refilter"})
    again = next(j for j in client.get("/api/jobs").json() if j["key"] == maple["key"])
    assert again["fit"]["verdict"] == "APPLY" and again["tailored"] is True

    # LinkedIn connections
    export = ("Notes:\n\"When exporting your connection data, you may notice...\"\n\n"
              "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
              "Ava,Chen,https://www.linkedin.com/in/ava,,Maple Co Inc.,Engineering Manager,01 Mar 2025\n"
              "Raj,Patel,https://www.linkedin.com/in/raj,,Other Corp,Designer,02 Mar 2025\n")
    assert client.post("/api/connections/import", content=export.encode()).json() == {"saved": 2}
    assert client.post("/api/connections/import", content=b"name,email\n").status_code == 400
    assert client.get("/api/connections").json()["companies"] == {"Maple Co": 1}
    assert next(j for j in client.get("/api/jobs").json() if j["key"] == maple["key"])["connections"] == 1
    people = client.get("/api/jobs/details", params={"key": maple["key"]}).json()["people"]
    assert people[0]["first"] == "Ava" and people[0]["position"] == "Engineering Manager"
    client.delete("/api/connections")
    assert client.get("/api/connections").json()["total"] == 0

    # pipeline and follow-ups
    client.patch("/api/jobs", params={"key": maple["key"]}, json={"status": "Applied"})
    db = jw.connect(jw.load_config())
    with closing(db), db:  # sqlite3's own "with" commits but never closes; Windows keeps an open file locked
        row = db.execute("SELECT data FROM jobs WHERE key=?", (maple["key"],)).fetchone()
        job = json.loads(row["data"])
        old = (jw.dt.datetime.now(jw.dt.timezone.utc) - jw.dt.timedelta(days=12)).isoformat()
        job.update(applied=old, status_changed=old)
        db.execute("UPDATE jobs SET data=? WHERE key=?", (json.dumps(job), maple["key"]))
    pipe = client.get("/api/pipeline").json()
    assert pipe["by_status"]["Applied"] >= 1 and pipe["applied_total"] >= 1 and len(pipe["applied_weeks"]) == 8
    assert any(f["key"] == maple["key"] and f["kind"] == "application" for f in pipe["follow_ups"])
    assert pipe["fit"]["APPLY"] == 1
    assert pipe["follow_up_count"] == len(pipe["follow_ups"])
    assert "waiting" in pipe
    client.post("/api/jobs/followed-up", params={"key": maple["key"]})
    assert not any(f["key"] == maple["key"] for f in client.get("/api/pipeline").json()["follow_ups"])

    # phone alerts
    r = client.post("/api/alerts/test")
    assert r.status_code == 400 and "topic" in r.json()["detail"]
    assert client.get("/api/alerts/topic").json()["topic"].startswith("jobwatcher-")


def test_feedback_details_leave_out_keys_and_your_name(client, monkeypatch):
    """A problem report can include app details and the end of the log. Pathfinder posts nothing
    itself; it only shows what GitHub's form would get, with keys and your home folder taken out."""
    from pathlib import Path
    from jobwatcher import base, feedback
    log = Path(base.LOG_PATH)
    before = log.read_text(encoding="utf-8") if log.exists() else None
    monkeypatch.setenv("SERPER_API_KEY", "serper-secret-123456")
    home = str(Path.home())
    try:
        log.write_text("older line\n" + f"Opened {home}/Pathfinder\nsearch key serper-secret-123456 failed\n"
                       "https://x.test/?api_key=abcdef123\n", encoding="utf-8")
        got = client.get("/api/feedback").json()
        assert len(feedback.recent_log(lines=1).splitlines()) == 1
    finally:
        if before is None:
            log.unlink(missing_ok=True)
        else:
            log.write_text(before, encoding="utf-8")
    assert got["repo"] == "PDixant/Pathfinder"
    assert got["details"].startswith("Pathfinder ") and "System:" in got["details"]
    assert "serper-secret-123456" not in got["log"] and "abcdef123" not in got["log"]
    assert home not in got["log"] and "~/Pathfinder" in got["log"]


def test_today_never_waits_for_descriptions(client, monkeypatch):
    from jobwatcher.server import Signals
    full = [j for j in client.get("/api/jobs").json() if j["open"]]

    def reading(*a, **k):
        raise AssertionError("Today read the descriptions")
    monkeypatch.setattr(Signals, "for_jobs", reading)
    today = client.get("/api/jobs/today").json()
    assert today and {j["key"] for j in today} == {j["key"] for j in full}
    same = {j["key"]: j for j in full}
    assert all(j[k] == same[j["key"]][k] for j in today for k in j)


def test_what_was_read_is_kept_until_something_changes(client, monkeypatch):
    import sqlite3
    from jobwatcher import server, signals
    cfg = server.load_config()
    tracked, reads, real = server.load_jobs(cfg), [], signals.read
    monkeypatch.setattr(signals, "read", lambda job, text: (reads.append(job["key"]), real(job, text))[1])
    first, _ = server.Signals().for_jobs(cfg, tracked)
    assert first and server.Signals().for_jobs(cfg, tracked)[0] == first
    reads.clear()
    server.Signals().for_jobs(cfg, tracked)  # as if the app had just opened
    assert reads == []
    key = next(iter(first))
    server.Signals().for_jobs(cfg, {**tracked, key: {**tracked[key], "title": "Another title"}})
    assert reads == [key]
    reads.clear()
    db = sqlite3.connect(server.db_path(cfg))
    with db:
        db.execute("UPDATE readings SET value='{broken' WHERE key=?", (key,))
    db.close()
    server.Signals().for_jobs(cfg, {**tracked, key: {**tracked[key], "title": "Another title"}})
    assert reads == [key]  # a damaged entry is read again, not shown


def test_whats_new_shows_once_after_an_update(client):
    from jobwatcher.server import set_meta_value
    first = client.get("/api/news").json()
    assert first["version"] == jw.__version__ and [r["version"] for r in first["news"]] == [jw.__version__]
    set_meta_value(jw.load_config(), "seen_version", "1.5.0")
    assert "1.7.0" in [r["version"] for r in client.get("/api/news").json()["news"]]
    client.post("/api/news/seen")
    assert client.get("/api/news").json()["news"] == []
    installed = client.get("/api/news/current").json()
    assert installed == first["news"][0]
    assert installed["items"] and installed["date"]
    assert client.get("/api/news").json()["news"] == []


def test_a_repeating_log_line_is_kept_once():
    from jobwatcher.feedback import _without_repeats
    log = ["2026-12-16 19:10  same", "2026-12-16 19:11  same", "2026-12-16 19:12  same", "2026-12-16 19:13  other", "", "x"]
    assert _without_repeats(log) == ["2026-12-16 19:12  same (x3)", "2026-12-16 19:13  other", "", "x"]
    assert _without_repeats([]) == [] and _without_repeats(["a", "a"]) == ["a (x2)"]


def test_feedback_needs_nothing_set_up_on_github():
    """Reports leaned on an issue template and Discussions that the repository didn't have: an empty
    issue and a 404. The link must only use what every repository has."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    built = (root / "jobwatcher" / "ui_dist" / "assets" / "app.js").read_text(encoding="utf-8")
    assert "/issues/new?title=" in built
    assert "/discussions" not in built and "bug_report.yml" not in built


def test_a_half_merged_settings_file_stops_with_how_to_fix_it(client):
    """git can leave <<<<<<< markers in a settings file. Pathfinder used to quietly fall back to the
    defaults, and people lost their settings without knowing why; now it says what's wrong and waits."""
    import time
    from jobwatcher.base import CONFIG_PATH
    before = CONFIG_PATH.read_text(encoding="utf-8")
    try:
        CONFIG_PATH.write_text("<<<<<<< HEAD\n[jobs]\nmax_age_hours = 12\n=======\n[jobs]\nmax_age_hours = 24\n>>>>>>> origin\n",
                               encoding="utf-8")
        time.sleep(0.05)
        problem = client.get("/api/meta").json()["settings_problem"]
        assert "unfinished git merge" in problem and CONFIG_PATH.name in problem
        assert client.get("/api/summary").status_code == 422  # nothing runs on guessed settings
    finally:
        CONFIG_PATH.write_text(before, encoding="utf-8")
        time.sleep(0.05)
    assert client.get("/api/meta").json()["settings_problem"] is None


def test_new_files_on_disk_ask_for_a_restart(client, monkeypatch):
    """After a git pull or a copied-in update the running app is the old version: say so."""
    from jobwatcher import server
    meta = client.get("/api/meta").json()
    assert meta["code_changed"] is False and meta["can_restart"] is False
    monkeypatch.setattr(server, "code_stamp", lambda: (0, 0.0))
    assert client.get("/api/meta").json()["code_changed"] is True
    assert client.post("/api/restart").json() == {"restart": False}  # only the desktop window can reopen itself


def test_new_companies_a_day_fill_in_from_the_log():
    """The Finding companies chart: one row a day for 30 days, from the search history, and from the
    log for runs made before history was kept."""
    from jobwatcher.server import search_days
    log = ("2026-11-24 17:06  Web search (serper, past day): 6 queries, 23 used in 2026-11 of 1000 allowed. "
           "6 job boards in the results, 4 new companies added, 0 listed companies given a board.\n"
           "2026-11-25 11:16  Web search (serper, past day): 16 queries, 61 used in 2026-11 of 1000 allowed. "
           "28 job boards in the results, 13 new companies added, 1 listed company given a board.\n")
    history = [{"at": "2026-11-25T15:00:00+00:00", "queries": 3, "boards": 5, "added": 2}]
    days = search_days(history, days=30, today=dt.date(2026, 11, 29), log_text=log)
    assert len(days) == 30 and days[-1]["day"] == "2026-11-29"
    by = {d["day"]: d for d in days}
    assert by["2026-11-24"] == {"day": "2026-11-24", "added": 4, "boards": 6, "queries": 6, "runs": 1}
    assert by["2026-11-25"]["added"] == 2  # history wins over the log for the same day
    assert by["2026-11-26"]["runs"] == 0


def test_discovery_endpoint(client):
    got = client.get("/api/discovery").json()
    assert len(got["days"]) == 30 and "limit" in got and "last_skip" in got


def test_search_scores_and_bringing_a_search_back(client):
    state = jw.load_json(jw.STATE_PATH, {})
    query = 'site:jobs.lever.co "Frontend"'
    state.setdefault("search", {})
    state["search"]["retired"] = {query: {"at": "2026-11-29T12:00:00+00:00", "reason": "No new companies in 6 runs"}}
    state["search"]["scores"] = {query: {"runs": 6, "results": 40, "boards": 30, "new": 0, "overlap": 30, "companies": []}}
    state["missing_boards"] = {"Quiet Co": {"reason": "no_jobs", "system": "Jobvite"}}
    jw.save_json(jw.STATE_PATH, state)
    d = client.get("/api/discovery").json()
    gone = next(s for s in d["searches"] if s["query"] == query)
    assert gone["retired"] == "No new companies in 6 runs" and gone["runs"] == 6 and gone["overlap"] == 30
    assert {"readable", "good", "opened", "applied", "queries", "last_match"} <= set(gone)
    assert client.post("/api/search/bring-back", json={"query": query}).json() == {"ok": True}
    after = jw.load_json(jw.STATE_PATH, {})["search"]
    assert query not in after["retired"] and query not in after["scores"]
    assert client.post("/api/search/bring-back", json={}).status_code == 400


def test_companies_without_a_board_can_be_saved_and_each_has_a_home_page(client):
    rows = client.get("/api/companies").json()
    assert all("home_page" in c for c in rows)
    missing = client.get("/api/companies/missing").json()
    assert missing and all(m["why"] and "home_page" in m for m in missing)
    saved = client.post("/api/companies/missing/save").json()
    assert saved["count"] == len(missing) and saved["file"] == "companies_without_a_board.csv"
    with open(HOME / saved["file"], encoding="utf-8-sig") as f:
        sheet = list(csv.DictReader(f))
    assert [r["Company"] for r in sheet] == [m["company"] for m in missing]
    assert set(sheet[0]) == {"Company", "Region", "Priority", "Why", "Job system", "Looked up", "Careers page", "Home page"}


def test_company_reports_keep_external_text_literal_without_changing_the_company_list(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from jobwatcher import server

    cfg = {**jw.load_config(), "companies_file": str(tmp_path / "companies.csv"),
           "postings_db": str(tmp_path / "postings.db")}
    monkeypatch.setattr(server, "load_config", lambda: cfg)
    monkeypatch.setattr(server, "BASE", tmp_path)
    monkeypatch.setattr(server, "STATE_PATH", tmp_path / "state.json")
    rows = jw.load_company_rows(cfg)
    title = "=Example Company"
    rows.append({"company": title, "board": "auto", "status": "not_found", "notes": "@Example note"})
    assert jw.save_company_rows(cfg, rows)

    with TestClient(create_app(TOKEN), base_url="http://localhost", headers={"X-Token": TOKEN}) as client:
        exported = client.post("/api/companies/missing/save").json()
        with open(tmp_path / exported["file"], encoding="utf-8-sig") as file:
            assert any(row["Company"] == "'" + title for row in csv.DictReader(file))
        assert any(row["company"] == title for row in jw.load_company_rows(cfg))

        response = client.post("/api/companies/missing/remove")
        assert response.status_code == 200 and title in response.json()["companies"]
        with open(tmp_path / response.json()["file"], encoding="utf-8-sig") as file:
            archived = next(row for row in csv.DictReader(file) if row["company"] == "'" + title)
        assert archived["notes"] == "'@Example note"


def test_companies_with_nothing_to_read_can_be_removed_and_are_kept_to_add_back(client, monkeypatch):
    missing = [m["company"] for m in client.get("/api/companies/missing").json()]
    before = {c["company"] for c in client.get("/api/companies").json()}
    assert missing and "Maple Co" not in missing

    def blocked(*args):
        raise PermissionError("test: spreadsheet in use")

    with monkeypatch.context() as patch:
        patch.setattr(jw.companies, "replace_file", blocked)
        missed = client.post("/api/companies/missing/remove")
        assert missed.status_code == 409
        assert {c["company"] for c in client.get("/api/companies").json()} == before

    r = client.post("/api/companies/missing/remove").json()
    assert sorted(r["companies"]) == sorted(missing) and r["count"] == len(missing)
    after = {c["company"] for c in client.get("/api/companies").json()}
    assert after == before - set(missing) and client.get("/api/companies/missing").json() == []
    with open(HOME / "companies_removed.csv", encoding="utf-8-sig") as f:
        kept = list(csv.DictReader(f))
    assert sorted(k["company"] for k in kept) == sorted(missing) and kept[0]["removed"] and "board" in kept[0]
    # saved postings: the past week, or any time
    assert client.get("/api/postings", params={"days": 7}).json()["total"] == client.get("/api/postings").json()["total"]


def test_google_checks_open_only_your_own_list(client, monkeypatch):
    opened = []
    monkeypatch.setattr("jobwatcher.desktop.open_in_browser", lambda url: opened.append(url) or True)
    payload = client.get("/api/search/checks").json()
    assert payload["source"] in ("saved", "searches") and payload["checks"]
    assert all(c["url"].startswith("https://www.google.com/search?") for c in payload["checks"])
    assert client.post("/api/search/open", json={"ids": ["missing"]}).status_code == 400
    assert client.post("/api/search/open", json={}).status_code == 400
    first = payload["checks"][0]["id"]
    assert payload["checks"][0]["label"]
    assert payload["checks"][0]["query"]
    assert payload["checks"][0].get("last_opened") in (None, "")
    assert client.post("/api/search/open", json={"ids": [first, first]}).json() == {"opened": 1}
    assert opened == [payload["checks"][0]["url"]]
    again = client.get("/api/search/checks").json()
    stamped = next(c for c in again["checks"] if c["id"] == first)
    assert stamped["last_opened"]


def test_found_on_google_and_the_search_builder(client):
    state = jw.load_json(jw.STATE_PATH, {})
    state.setdefault("search", {})["history"] = [{"at": FRESH.isoformat(), "searches": [
        {"query": "q", "results": [{"url": "https://example.com/job", "title": "Frontend", "board": "", "outcome": "not_board"}]}]}]
    jw.save_json(jw.STATE_PATH, state)
    got = client.get("/api/found-on-google").json()
    assert got["searches"] == 1 and got["jobs"][0]["why"] == "Pathfinder can't read this job site"
    built = client.post("/api/search/build", json={"sites": ["lever"], "titles": ["Frontend"], "places": ["Canada"]}).json()
    assert built["searches"][0]["query"] == 'site:jobs.lever.co (intitle:"Frontend") ("Canada")'


def test_uploading_a_resume_sets_everything_that_uses_it(client):
    original = (HOME / "my_settings.toml").read_text(encoding="utf-8") if (HOME / "my_settings.toml").exists() else None
    tex = b"\\documentclass{article}\\begin{document}React, TypeScript, Figma\\end{document}"
    try:
        assert client.get("/api/resume").status_code == 200
        bad = client.post("/api/resume", params={"filename": "cv.docx"}, content=b"x")
        assert bad.status_code == 400 and "PDF" in bad.json()["detail"]
        got = client.post("/api/resume", params={"filename": "My CV.tex"}, content=tex).json()
        assert got["found"] == ["React", "TypeScript", "Figma"] and got["tex"]["name"] == "resume.tex"
        assert (HOME / "resume" / "resume.tex").read_bytes() == tex
        cfg = jw.load_config()
        assert cfg["ai"]["resume_tex"] == "resume/resume.tex" and cfg["resume"]["skills"] == got["found"]
        assert client.get("/api/ai").json()["resume_tex_found"]
        again = client.post("/api/resume", params={"filename": "b.tex"}, content=tex.replace(b"Figma", b"Ruby")).json()
        assert again["skills"] == got["found"] and again["found"] == [] and again["readable"]
        huge = client.post("/api/resume", params={"filename": "big.tex"}, content=b"x" * 4_500_001)
        assert huge.status_code == 413
        checks = client.get("/api/settings").json()["summary"]["checks"]
        assert any(c["id"] == "resume" and "2 or more" in c["label"] for c in checks)
    finally:
        shutil.rmtree(HOME / "resume", ignore_errors=True)
        if original is not None:
            (HOME / "my_settings.toml").write_text(original, encoding="utf-8")


def test_you_can_apply_to_a_match_while_the_run_goes_on(client, monkeypatch):
    from jobwatcher import runner
    monkeypatch.setattr(runner, "SAVE_EVERY", 0)
    real, hold = jw.FETCHERS["greenhouse"], threading.Event()

    def boards(slug, host=None, auto=False):
        if slug == "maple":
            return jw.result(slug, board("maple", 3, "Senior Frontend Developer", "Vancouver, BC",
                                         "React and TypeScript on the web app."))
        hold.wait(20)
        return real(slug, host, auto)
    monkeypatch.setitem(jw.FETCHERS, "greenhouse", boards)
    before = {j["key"] for j in client.get("/api/jobs").json()}
    client.post("/api/runs", json={"mode": "full"})
    try:
        deadline, new = time.monotonic() + 15, []
        while not new and time.monotonic() < deadline:
            new = [j for j in client.get("/api/jobs/today").json() if j["key"] not in before]
            time.sleep(0.1)
        run = client.get("/api/runs/current").json()
        assert len(new) == 2 and run["status"] == "running" and len(run["new"]) == 2
        assert client.patch("/api/jobs", params={"key": new[0]["key"]}, json={"status": "Applied"}).status_code == 200
    finally:
        hold.set()
    run = wait_for_run(client)
    assert run["status"] == "finished" and len(run["new"]) == 2  # each is announced once
    jobs = {j["key"]: j for j in client.get("/api/jobs").json()}
    assert jobs[new[0]["key"]]["status"] == "Applied" and jobs[new[1]["key"]]["status"] == "New"


def test_test_now_reads_one_board_and_saves_nothing(client):
    """D8: Test now reports what a link finds, without touching the company list or the board cache."""
    before = (HOME / "companies.csv").read_text(encoding="utf-8-sig")
    state_before = (HOME / "state.json").read_text(encoding="utf-8") if (HOME / "state.json").exists() else None
    r = client.post("/api/companies/check", params={"name": "Maple Co"}, json={"board": "greenhouse", "slug": "maple"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True and body["provider"] == "greenhouse" and body["jobs"] >= 1 and body["sample"]
    missing = client.post("/api/companies/check", params={"name": "Maple Co"}, json={"board": "lever", "slug": "nothing"}).json()
    assert missing["ok"] is False and missing["reason"]
    assert client.post("/api/companies/check", params={"name": "Nobody"}, json={}).status_code == 404
    assert client.post("/api/companies/check", params={"name": "Maple Co"}, json={"board": "fax"}).status_code == 400
    import jobwatcher.safeweb as safeweb
    with pytest.MonkeyPatch.context() as strict:
        strict.setattr(safeweb, "ALLOW_PRIVATE", False)  # the suite allows local fake sites; real use does not
        local = client.post("/api/companies/check", params={"name": "Maple Co"}, json={"careers_url": "http://127.0.0.1:8080/jobs"})
    assert local.status_code == 400  # private addresses are refused, as everywhere else
    assert client.post("/api/companies/check", params={"name": "Maple Co"}, json={}, headers={"X-Token": "wrong"}).status_code in (401, 403)
    assert (HOME / "companies.csv").read_text(encoding="utf-8-sig") == before
    after = (HOME / "state.json").read_text(encoding="utf-8") if (HOME / "state.json").exists() else None
    assert after == state_before


def test_nothing_the_app_offers_to_share_has_your_answers():
    """Through the real app: save made-up answers, then read everything that is meant to be copied, sent or attached."""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from jobwatcher import base
    from jobwatcher.server import create_app
    saved = base.CONFIG_PATH.read_bytes() if base.CONFIG_PATH.exists() else None
    said = {"citizen_of": ["Iceland"], "resident_of": ["Portugal"], "authorized_in": ["Japan"], "citizenship_complete": True, "authorized_complete": True}
    with TestClient(create_app("t"), base_url="http://127.0.0.1", headers={"X-Token": "t"}) as app:
        answer = app.put("/api/settings", json={"changes": {"eligibility": said, "jobs": {"citizenship_jobs": "skip"}}})
        assert answer.status_code == 200, answer.text
        try:
            shown = {f["key"]: f["value"] for s in app.get("/api/settings").json()["sections"] if s["id"] == "eligibility" for f in s["fields"]}
            assert shown == said  # you can still see and change them
            shared = [app.post("/api/settings/preview", json={"changes": changes}).json() for changes in ({}, {"eligibility": {"citizen_of": ["Iceland", "Fiji"]}})]
            assert all(s["left_out"] and "citizenship_jobs" in s["toml"] for s in shared)
            shared += [app.get(path).json() for path in ("/api/feedback", "/api/telemetry/export")]
            shared.append(base.LOG_PATH.read_text(encoding="utf-8") if base.LOG_PATH.exists() else "")
            for text in map(json.dumps, shared):
                for word in ("iceland", "portugal", "japan", "fiji", "citizen_of", "authorized_in"):
                    assert word not in text.lower(), word
        finally:
            app.put("/api/settings", json={"changes": {"eligibility": {k: [] for k in ("citizen_of", "resident_of", "authorized_in")}}})
            if saved is None:
                base.CONFIG_PATH.unlink(missing_ok=True)
            else:
                base.CONFIG_PATH.write_bytes(saved)
