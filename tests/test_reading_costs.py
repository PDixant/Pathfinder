"""Freshness and equivalence guards for the Jobs reading path."""
import datetime as dt
import json
import zlib
from contextlib import closing
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from jobwatcher import server
from jobwatcher.ranking import Ranker, skill_idf_table

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)


def test_single_pass_skill_weights_ignore_empty_descriptions():
    docs = ["Python", "", None, "Python SQL", "other"]
    table = skill_idf_table(iter(docs), ["Python", "SQL"], NOW)
    assert table == {"built": NOW.isoformat(), "docs": 3, "weights": {"Python": 0.644, "SQL": 0.847}}
    assert skill_idf_table(iter(["", None]), [], NOW)["docs"] == 1


def test_neutral_rows_and_opened_jobs_cannot_influence_learned_weights():
    choices = [{"company": "A", "status": "Applied", "found": NOW.isoformat()}] * 2
    neutral = [{"key": "x", "company": "A", "status": "New", "found": NOW.isoformat()}] * 10
    ranker = Ranker({})
    calls = []
    weights = ranker.learned(neutral + choices, lambda j: calls.append(j) or [], opened={"x"}, now=NOW)
    assert calls == choices
    assert weights == {"company:a": 0.75}


def test_readings_recheck_current_blob_and_ranker_across_batches(tmp_path, monkeypatch):
    cfg = {"postings_db": str(tmp_path / "jobs.db")}
    jobs = {str(i): {"title": "Engineer"} for i in range(501)}
    calls = []
    monkeypatch.setattr(server.signals, "read", lambda job, text: calls.append(text) or {"text": text})
    with closing(server.connect(cfg)) as db:
        db.executemany("INSERT INTO postings(key,text) VALUES(?,?)",
                       ((key, zlib.compress(b"first")) for key in jobs))
        db.executemany("INSERT INTO jobs(key,data) VALUES(?, '{}')", ((key,) for key in jobs))
        db.commit()
        reader = server.Signals()
        expected = reader._read(db, jobs, None)
        assert len(calls) == 501
        calls.clear()
        assert reader._read(db, jobs, None) == server.Signals()._read(db, jobs, None) == expected
        assert not calls
        sql = []
        db.set_trace_callback(sql.append)
        assert reader._read(db, jobs, None) == expected
        db.set_trace_callback(None)
        assert not any("FROM readings" in query for query in sql)
        with db:
            db.execute("UPDATE postings SET text=? WHERE key='500'", (zlib.compress(b"changed"),))
        assert reader._read(db, jobs, None)["500"]["text"] == "changed"
        assert calls == ["changed"]
        reader._read(db, {"500": jobs["500"]}, Ranker({}))
        assert calls == ["changed", "changed"]


def test_code_stamp_matches_existing_file_selection(tmp_path, monkeypatch):
    src, dist = tmp_path / "source", tmp_path / "dist"
    for path in (src / "main.py", src / "misc.txt", src / "__pycache__/ignore.py",
                 src / "tray/windows.py", dist / "index.html", dist / "assets/app.js"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture", encoding="utf8")
    monkeypatch.setattr(server, "__file__", str(src / "main.py"))
    monkeypatch.setattr(server, "UI_DIR", dist)
    selected = [p for root, pattern in ((src, "*.py"), (dist, "*"))
                for p in Path(root).rglob(pattern) if p.is_file() and "__pycache__" not in p.parts]
    assert server.code_stamp() == (4, max(p.stat().st_mtime for p in selected))


def test_workplace_provenance_invalidates_memory_and_saved_readings(tmp_path):
    cfg = {"postings_db": str(tmp_path / "jobs.db")}
    jobs = {"a": {"title": "Remote engineer", "locations": ["Remote"]}}
    with closing(server.connect(cfg)) as db:
        if not server.facts_column(db):
            db.execute("ALTER TABLE postings ADD COLUMN facts TEXT")
        db.execute("INSERT INTO jobs(key,data) VALUES('a','{}')")
        db.execute("INSERT INTO postings(key,text) VALUES('a',?)", (zlib.compress(b"Remote"),))
        reader = server.Signals()
        for source, expected in [("inferred", "remote"), ("provider", "on-site"), ("inferred", "remote")]:
            with db:
                db.execute("UPDATE postings SET facts=?", (json.dumps({
                    "workplace": "on-site", "workplace_source": source}),))
            assert reader._read(db, jobs, None)["a"]["workplace"] == expected
            assert server.Signals()._read(db, jobs, None)["a"]["workplace"] == expected
