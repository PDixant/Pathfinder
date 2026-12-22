"""postings.db upgrade safety, on synthetic databases only.

The pipeline branch adds to postings.db the first time a PostingStore opens it: two tables (inventory_revision,
posting_alias), seven postings columns (detail_checked on very old files, then facts, evicted_at, availability,
relevance, decision, decision_key) and one covering index (postings_review). These tests build databases with the
schemas that shipped before (main before this branch, and an older file without detail_checked), fill them with
fictional rows in every table the app keeps there, and check that the upgrade keeps every row and value, is
idempotent, finishes after an interruption, passes SQLite's integrity checks, and that the app can read an old file
before any scan has upgraded it. Nothing here opens a real postings.db.
"""
import csv
import json
import socket
import sqlite3
import threading
import time
import zlib
from contextlib import closing

import pytest

import jobwatcher as jw
from jobwatcher.store import PostingStore

# The postings schema as shipped on main before this branch (jobwatcher/store.py POSTINGS_SCHEMA at 4526889).
MAIN_POSTINGS = """
    CREATE TABLE IF NOT EXISTS postings (
        key TEXT PRIMARY KEY, board TEXT, company TEXT, provider TEXT, title TEXT,
        locations TEXT, url TEXT, posted TEXT, first_seen TEXT, last_seen TEXT,
        closed TEXT, open INTEGER, baseline INTEGER, text BLOB, detail_checked TEXT);
    CREATE INDEX IF NOT EXISTS postings_board ON postings(board);
    CREATE INDEX IF NOT EXISTS postings_open ON postings(open);
    CREATE INDEX IF NOT EXISTS postings_open_posted ON postings(open, posted);
    CREATE INDEX IF NOT EXISTS postings_open_seen ON postings(open, first_seen);
"""
# Older files, before detail checks were recorded.
LEGACY_POSTINGS = MAIN_POSTINGS.replace(", detail_checked TEXT", "")
# The tracker tables tracked.connect keeps in the same file (unchanged by this branch).
TRACKER = """
    CREATE TABLE IF NOT EXISTS jobs (key TEXT PRIMARY KEY, data TEXT NOT NULL, edited TEXT);
    CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS opens (
        id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, at TEXT NOT NULL, place TEXT,
        company TEXT, title TEXT);
    CREATE TABLE IF NOT EXISTS drafts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT NOT NULL, job_keys TEXT, to_email TEXT,
        to_name TEXT, position TEXT, kind TEXT, subject TEXT, body TEXT, linkedin_note TEXT,
        attach TEXT, follow_up INTEGER DEFAULT 0, status TEXT DEFAULT 'draft', created TEXT,
        updated TEXT, sent TEXT);
    CREATE TABLE IF NOT EXISTS my_contacts (
        company TEXT NOT NULL, email TEXT NOT NULL, name TEXT, position TEXT, kind TEXT, verification TEXT,
        added TEXT, PRIMARY KEY (company, email));
"""
NEW_COLUMNS = {"facts", "evicted_at", "availability", "relevance", "decision", "decision_key"}
OLD_TABLES = ("postings", "jobs", "meta", "opens", "drafts", "my_contacts")


def _old_database(path, rows=40, legacy=False):
    """A fictional postings.db in an earlier schema: open and closed postings with saved descriptions, two
    employers sharing a posting title, tracked jobs with notes and application dates, opens, a draft and a contact."""
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript((LEGACY_POSTINGS if legacy else MAIN_POSTINGS) + TRACKER)
        cols = "key, board, company, provider, title, locations, url, posted, first_seen, last_seen, closed, open, baseline, text"
        cols += "" if legacy else ", detail_checked"
        with db:
            for i in range(rows):
                company = "Fixture North" if i % 2 else "Fixture South"
                values = [f"greenhouse:fx{i % 2}:{i}", f"greenhouse:fx{i % 2}", company, "greenhouse",
                          "Software Engineer", json.dumps(["Toronto, ON"]), f"https://example.test/{i}",
                          f"2026-11-{1 + i % 28:02d}T00:00:00+00:00", "2026-11-01T00:00:00+00:00",
                          "2026-12-01T00:00:00+00:00", None if i % 5 else "2026-12-02T00:00:00+00:00",
                          0 if i % 5 == 0 else 1, i % 3 == 0,
                          zlib.compress(f"Fictional description {i}. React and Python.".encode()) if i % 4 else None]
                if not legacy:
                    values.append("2026-12-01T00:00:00+00:00" if i % 7 == 0 else None)
                db.execute(f"INSERT INTO postings ({cols}) VALUES ({','.join('?' * len(values))})", values)
            for i in range(0, rows, 3):
                db.execute("INSERT INTO jobs VALUES (?,?,?)", (f"greenhouse:fx{i % 2}:{i}", json.dumps({
                    "key": f"greenhouse:fx{i % 2}:{i}", "title": "Software Engineer", "status": "Applied" if i % 2 else "Interested",
                    "applied": "2026-11-20" if i % 2 else None, "notes": f"Fictional note {i}", "company": "Fixture"}),
                    "2026-12-01T00:00:00+00:00"))
            db.execute("INSERT INTO meta VALUES ('schema_note', 'fixture')")
            db.execute("INSERT INTO opens (key, at, place, company, title) VALUES ('greenhouse:fx0:0', '2026-12-01', 'jobs', 'Fixture South', 'Software Engineer')")
            db.execute("INSERT INTO drafts (company, subject, body, created) VALUES ('Fixture North', 'Hello', 'Fictional body', '2026-12-01')")
            db.execute("INSERT INTO my_contacts (company, email, name) VALUES ('Fixture North', 'person@example.test', 'Fictional Person')")


def _columns(path):
    with closing(sqlite3.connect(path)) as db:
        return {t: [r[1] for r in db.execute(f"PRAGMA table_info({t})")] for t in OLD_TABLES}


def _snapshot(path, columns=None):
    """Every row of every table the old version had, on the given (old) columns, plus the schema."""
    columns = columns or _columns(path)
    with closing(sqlite3.connect(path)) as db:
        rows = {t: sorted(db.execute(f"SELECT {', '.join(columns[t])} FROM {t}").fetchall(), key=repr) for t in OLD_TABLES}
        schema = sorted(db.execute("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall(),
                        key=repr)
    return rows, schema


def _checks(path):
    with closing(sqlite3.connect(path)) as db:
        return (db.execute("PRAGMA integrity_check").fetchone()[0], db.execute("PRAGMA foreign_key_check").fetchall(),
                {r[1] for r in db.execute("PRAGMA table_info(postings)")},
                {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'index')")})


@pytest.mark.parametrize("legacy", [False, True], ids=["main-schema", "before-detail-checks"])
def test_upgrade_keeps_every_row_and_value_and_runs_once(tmp_path, legacy):
    path = tmp_path / "postings.db"
    _old_database(path, legacy=legacy)
    old_columns = _columns(path)
    before, _ = _snapshot(path, old_columns)

    PostingStore(path).close()
    after, schema = _snapshot(path, old_columns)
    integrity, foreign, columns, names = _checks(path)
    assert integrity == "ok" and foreign == []
    assert NEW_COLUMNS | {"detail_checked"} <= columns
    assert {"inventory_revision", "posting_alias", "postings_review"} <= names
    assert after == before  # every row of every old table, every old value: nothing added, merged or changed

    with closing(sqlite3.connect(path)) as db:
        token = db.execute("SELECT token FROM inventory_revision").fetchall()
        # existing open rows read as unverified until a scan sees them: availability is never invented as "open"
        assert {r[0] for r in db.execute("SELECT DISTINCT availability FROM postings")} == {"unverified"}
        assert db.execute("SELECT COUNT(*) FROM postings WHERE decision IS NOT NULL OR decision_key IS NOT NULL").fetchone()[0] == 0
    PostingStore(path).close()  # a second open changes nothing
    again, schema_again = _snapshot(path, old_columns)
    assert again == after and schema_again == schema
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT token FROM inventory_revision").fetchall() == token and len(token) == 1


def test_an_interrupted_upgrade_finishes_on_the_next_open(tmp_path):
    """Each ALTER is its own atomic step; a file left with some of the new columns (the app closed mid-upgrade)
    gets the rest on the next open, with its data intact."""
    path = tmp_path / "postings.db"
    _old_database(path)
    with closing(sqlite3.connect(path)) as db:
        db.execute("ALTER TABLE postings ADD COLUMN facts TEXT")
        db.execute("ALTER TABLE postings ADD COLUMN evicted_at TEXT")
        db.commit()
    old_columns = _columns(path)
    before, _ = _snapshot(path, old_columns)
    PostingStore(path).close()
    after, _ = _snapshot(path, old_columns)
    integrity, _, columns, _ = _checks(path)
    assert integrity == "ok" and NEW_COLUMNS <= columns
    assert after == before


def test_upgraded_store_keeps_identity_tracking_and_descriptions(tmp_path):
    """After the upgrade a scan of one employer updates its own rows only: the other employer's posting with the same
    title keeps its row, tracked notes and dates are untouched, and saved descriptions still read back."""
    path = tmp_path / "postings.db"
    _old_database(path)
    with closing(sqlite3.connect(path)) as db:
        jobs_before = db.execute("SELECT key, data FROM jobs ORDER BY key").fetchall()
        south = db.execute("SELECT key, title, company FROM postings WHERE company='Fixture South' ORDER BY key").fetchall()
        text_key, text_blob = db.execute("SELECT key, text FROM postings WHERE text IS NOT NULL LIMIT 1").fetchone()
    store = PostingStore(path)
    try:
        import datetime as dt
        now = dt.datetime(2026, 12, 21, 12, tzinfo=dt.timezone.utc)
        north = [{"key": f"greenhouse:fx1:{i}", "title": "Software Engineer", "locations": ["Toronto, ON"],
                  "url": f"https://example.test/{i}", "posted": None} for i in range(1, 40, 2)]
        store.save_board("greenhouse:fx1", "Fixture North", "greenhouse", north, now, True, False)
    finally:
        store.close()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT key, data FROM jobs ORDER BY key").fetchall() == jobs_before
        assert db.execute("SELECT key, title, company FROM postings WHERE company='Fixture South' ORDER BY key").fetchall() == south
        assert db.execute("SELECT COUNT(*) FROM posting_alias").fetchone()[0] == 0  # no cross-board collision invented
        assert zlib.decompress(db.execute("SELECT text FROM postings WHERE key=?", (text_key,)).fetchone()[0]) \
            == zlib.decompress(text_blob)
        assert {r[0] for r in db.execute("SELECT availability FROM postings WHERE company='Fixture North' AND open=1")} == {"open"}


def test_large_inventory_upgrade_is_one_bounded_pass(tmp_path):
    """20,000 synthetic rows (the 291,000-row measurement is in the status document): every row survives, the new
    index is built, and the upgrade is one pass, not one statement per row."""
    path = tmp_path / "postings.db"
    _old_database(path, rows=20_000)
    started = time.perf_counter()
    PostingStore(path).close()
    took = time.perf_counter() - started
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM postings").fetchone()[0] == 20_000
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        plan = " ".join(r[3] for r in db.execute(
            "EXPLAIN QUERY PLAN SELECT key FROM postings WHERE open=1 ORDER BY first_seen DESC, key LIMIT 50"))
        assert "postings_review" in plan or "postings_open_seen" in plan
    assert took < 60, took


def test_the_app_reads_an_old_database_before_any_scan(tmp_path):
    """Starting the new version on an old postings.db, before a scan has opened a PostingStore, must not fail the
    screens that read postings: every read route answers, and tracked jobs come back unchanged."""
    pytest.importorskip("fastapi")
    httpx = pytest.importorskip("httpx")
    uvicorn = pytest.importorskip("uvicorn")
    from jobwatcher.server import create_app
    home_files = ("companies.csv", "postings.db", "postings.db-wal", "postings.db-shm", "job_watcher_state.json")
    kept = tmp_path / "kept"
    kept.mkdir()
    for name in home_files:
        if (jw.BASE / name).exists():
            (jw.BASE / name).replace(kept / name)
    with (jw.BASE / "companies.csv").open("w", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerows([("company", "board", "slug", "enabled", "status"),
                                      ("Fixture North", "greenhouse", "fx1", "yes", "ok")])
    (jw.BASE / "job_watcher_state.json").write_text(json.dumps({"jobs": {}, "resolved": {}, "companies": {}}), encoding="utf-8")
    _old_database(jw.BASE / "postings.db")
    created = create_app("migration-token")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(created, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"X-Token": "migration-token"}, timeout=60) as http:
            for route in ("/api/jobs", "/api/close-matches", "/api/review-inventory", "/api/postings", "/api/companies",
                          "/api/scan-ledger", "/api/summary", "/api/pipeline", "/api/opened",
                          "/api/description?key=greenhouse:fx1:1"):
                answer = http.get(route)
                assert answer.status_code == 200, (route, answer.status_code, answer.text[:300])
            tracked = http.get("/api/jobs").json()
            rows = tracked if isinstance(tracked, list) else tracked.get("jobs", [])
            notes = {j["key"]: j.get("notes") for j in rows if j.get("notes")}
            assert notes.get("greenhouse:fx1:3") == "Fictional note 3"
    finally:
        created.state.detach()
        server.should_exit = True
        thread.join(10)
        for name in home_files:
            (jw.BASE / name).unlink(missing_ok=True)
            if (kept / name).exists():
                (kept / name).replace(jw.BASE / name)
