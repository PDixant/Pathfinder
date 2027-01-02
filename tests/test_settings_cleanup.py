"""Deterministic settings cleanup interleavings on independent SQLite connections."""
import datetime as dt
import json
import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest

from jobwatcher import DEFAULTS, api_reading, filters, server, tracked
from jobwatcher.store import PostingStore


@pytest.fixture
def cfg(tmp_path):
    config = {**DEFAULTS, "postings_db": str(tmp_path / "cleanup.db"),
              "titles_include": ["Engineer"], "require_stack_match": False,
              "resume": {"skills": [], "min_skills": 0},
              "regions": [{"name": "Toronto", "match": ["Toronto"]}],
              "years_experience": 4, "years_over_ok": 1, "too_many_years": "skip"}
    now = dt.datetime.now(dt.timezone.utc)
    with closing(PostingStore(tracked.db_path(config))) as store:
        store.save_board("greenhouse:example", "Example", "greenhouse", [
            dict(key=k, title="Software Engineer", locations=["Toronto"], posted=now,
                 url="https://example.invalid/" + k, text="Requires 12 years of experience.")
            for k in ("target", "control")], now, complete=True, first_time=False)
    with closing(tracked.connect(config)) as db, db:
        tracked.set_meta(db, "jobs_migrated", "yes")
        db.executemany("INSERT INTO jobs (key, data) VALUES (?, ?)", [
            (k, json.dumps(dict(key=k, open=True, status="New"))) for k in ("target", "control")])
    return config


def undo_batch(cfg):
    with closing(tracked.connect(cfg)) as db:
        return json.loads(tracked.get_meta(db, "refilter_prune") or "{}")


def undo_endpoint(cfg):
    from fastapi import FastAPI
    app = FastAPI()
    ctx = Mock()
    ctx.config_or_fail.return_value = cfg
    api_reading.register(app, ctx)
    return next(route.endpoint for route in app.routes if route.path == "/api/jobs/undo-prune")


@pytest.mark.parametrize("changes", [
    {"status": "Applied", "notes": "Interview on Friday"},
    {"status": "Interested"}, {"notes": "Follow up"}, {"outreach": "Sent"},
])
def test_edit_after_selection_survives(cfg, monkeypatch, changes):
    original = server.prune_unacted
    saved = {}

    def interleave(*args, **kwargs):
        candidates = original(*args, **kwargs)
        assert set(candidates) == {"target", "control"}
        saved.update(tracked.edit_job(cfg, "target", changes))
        assert tracked.load_jobs(cfg)["target"] == saved
        return candidates

    monkeypatch.setattr(server, "prune_unacted", interleave)
    count = server._prune_after_settings(cfg)
    assert tracked.load_jobs(cfg) == {"target": saved}
    assert count == 1
    assert set(undo_batch(cfg)) == {"control"}


@pytest.mark.parametrize("fields", [
    {"outreach_sent": "sent"}, {"outreach_prepared": "ready"}, {"outreach_followup": "done"},
    {"fit": {"score": 80}}, {"tailored": {"path": "example"}}, {"nominated": True},
    {"status": "Old", "status_changed": "saved"}, {"status": "New", "status_changed": "reset"},
    {"application_recorded": True}, {"status": "Applied"}, {"notes": "Keep"},
])
def test_existing_actions_survive(cfg, fields):
    tracked.update_job(cfg, "target", fields)
    before = tracked.load_jobs(cfg)["target"]
    assert server._prune_after_settings(cfg) == 1
    assert tracked.load_jobs(cfg) == {"target": before}


def test_prune_and_undo_survive_reopening_and_preserve_replacements(cfg):
    original = tracked.load_jobs(cfg)
    assert server._prune_after_settings(cfg) == 2
    assert undo_batch(cfg) == original
    tracked.add_found(cfg, {"target": dict(original["target"], status="Applied", notes="Newer")})
    undo = undo_endpoint(cfg)
    before_undo = dt.datetime.now(dt.timezone.utc).isoformat()
    assert undo()["restored"] == 1
    with closing(tracked.connect(cfg)) as db:
        assert db.execute("SELECT edited FROM jobs WHERE key='control'").fetchone()[0] >= before_undo
    assert tracked.load_jobs(cfg) == {"control": original["control"],
                                      "target": dict(original["target"], status="Applied", notes="Newer")}
    assert undo_batch(cfg) == {}
    assert undo()["restored"] == 0


def test_undo_write_failure_rolls_back_deletions(cfg):
    original = tracked.load_jobs(cfg)
    with closing(tracked.connect(cfg)) as db, db:
        db.execute("""CREATE TRIGGER reject_undo BEFORE INSERT ON meta WHEN NEW.name='refilter_prune'
                      BEGIN SELECT RAISE(ABORT, 'undo unavailable'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="undo unavailable"):
        server._prune_after_settings(cfg)
    assert tracked.load_jobs(cfg) == original
    assert undo_batch(cfg) == {}


@pytest.mark.parametrize("action", ["draft", "open", "no timestamp", "replacement", "deleted"])
def test_separate_actions_and_changes_after_selection(cfg, monkeypatch, action):
    original = server.prune_unacted

    def interleave(*args, **kwargs):
        candidates = original(*args, **kwargs)
        with closing(tracked.connect(cfg)) as db, db:
            if action == "draft":
                db.execute("INSERT INTO drafts (company, job_keys) VALUES ('Example', ?)", (json.dumps(["target"]),))
            elif action == "open":
                tracked.log_open(cfg, "target", "jobs")
            elif action == "no timestamp":
                changed = dict(candidates["target"], future_field="saved by another writer")
                db.execute("UPDATE jobs SET data=? WHERE key='target'", (json.dumps(changed),))
            elif action == "replacement":
                db.execute("UPDATE jobs SET edited=? WHERE key='target'",
                           (dt.datetime.now(dt.timezone.utc).isoformat(),))
            else:
                db.execute("DELETE FROM jobs WHERE key='target'")
        return candidates

    monkeypatch.setattr(server, "prune_unacted", interleave)
    assert server._prune_after_settings(cfg) == 1
    assert ("target" in tracked.load_jobs(cfg)) == (action != "deleted")
    assert set(undo_batch(cfg)) == {"control"}


def test_failed_undo_retains_batch_and_rolls_back_restores(cfg):
    original = tracked.load_jobs(cfg)
    server._prune_after_settings(cfg)
    with closing(tracked.connect(cfg)) as db, db:
        db.execute("""CREATE TRIGGER reject_clear BEFORE UPDATE ON meta WHEN NEW.name='refilter_prune'
                      BEGIN SELECT RAISE(ABORT, 'cannot clear'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="cannot clear"):
        undo_endpoint(cfg)()
    assert tracked.load_jobs(cfg) == {}
    assert undo_batch(cfg) == original


def test_preview_and_followup_refilter_protect_separate_activity(cfg):
    tracked.log_open(cfg, "target", "jobs")
    with closing(tracked.connect(cfg)) as db, db:
        db.execute("INSERT INTO drafts (company, job_keys) VALUES ('Example', ?)", (json.dumps(["control"]),))
    jobs = tracked.load_jobs(cfg)
    assert server._prune_after_settings(cfg) == 0
    rules = filters.Rules(cfg)
    now = dt.datetime.now(dt.timezone.utc)
    with closing(PostingStore(tracked.db_path(cfg))) as store:
        assert filters.preview_counts(store, jobs, rules, now, rules.max_age)["leaving"] == 0
        assert filters.prune_unacted(store, jobs, rules, now, rules.max_age) == {}
    assert tracked.load_jobs(cfg) == jobs


@pytest.fixture
def offline_runner(cfg, tmp_path, monkeypatch):
    from jobwatcher import runner, runstate

    state = tmp_path / "state.json"
    monkeypatch.setattr(tracked, "STATE_PATH", state)
    monkeypatch.setattr(runstate, "STATE_PATH", state)
    monkeypatch.setattr(runner, "load_company_rows", lambda cfg: [])
    monkeypatch.setattr(runner, "save_company_rows_with_edits", lambda *args, **kwargs: None)
    cfg.update(excel_file=str(tmp_path / "tracker.xlsx"), all_postings_csv="", desktop_notifications=False)
    return runner


def test_offline_prune_keeps_undo_after_reopen(cfg, offline_runner):
    original = tracked.load_jobs(cfg)
    offline_runner.run_once(cfg, offline=True)
    assert tracked.load_jobs(cfg) == {}
    assert undo_batch(cfg) == original
    # A second pass with nothing to remove must not consume the previous undo.
    offline_runner.run_once(cfg, offline=True)
    assert undo_endpoint(cfg)()["restored"] == 2
    assert tracked.load_jobs(cfg) == original
    assert undo_batch(cfg) == {}


def test_offline_legacy_cleanup_preserves_actions(cfg, offline_runner):
    old = dict(status="New", open=True, title="Engineer", company="Example", provider="greenhouse",
               region="Toronto", locations=["Toronto"], level="", stack=[], url="https://example.invalid/",
               found="2026-12-20T00:00:00Z", posted="2026-11-01T00:00:00Z")
    tracked.add_found(cfg, {k: dict(old, key=k, **fields) for k, fields in {
        "old": {"outreach": "Sent"}, "jobicy:kept": {"application_recorded": True},
        "jobicy:gone": {}, "untouched": {},
    }.items()})
    tracked.update_job(cfg, "target", old)
    tracked.update_job(cfg, "control", old)
    tracked.log_open(cfg, "target", "jobs")
    with closing(tracked.connect(cfg)) as db, db:
        db.execute("INSERT INTO drafts (company, job_keys) VALUES ('Example', ?)", (json.dumps(["control"]),))
    assert server._prune_after_settings(cfg) == 0
    offline_runner.run_once(cfg, offline=True)
    jobs = tracked.load_jobs(cfg)
    assert set(jobs) == {"target", "control", "old", "jobicy:kept"}
    assert jobs["old"]["outreach"] == "Sent" and jobs["jobicy:kept"]["application_recorded"]


@pytest.fixture
def offline(cfg, offline_runner):
    """Both are on the list as a run leaves them."""
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    with closing(tracked.connect(cfg)) as db, db:
        for key in ("target", "control"):
            db.execute("UPDATE jobs SET data=? WHERE key=?", (json.dumps(dict(
                key=key, open=True, status="New", title="Software Engineer", company="Example", provider="greenhouse",
                region="Toronto", locations=["Toronto"], level="", stack=[], url="https://example.invalid/", allowed_age_h=48,
                found=now, posted=now)), key))
    return offline_runner


def test_the_refilter_adds_to_the_undo_of_the_settings_change_that_started_it(cfg, offline):
    tracked.edit_job(cfg, "target", {"notes": "mine"})
    assert server._prune_after_settings(cfg) == 1  # only control
    with closing(tracked.connect(cfg)) as db, db:
        db.execute("UPDATE jobs SET data=json_remove(data, '$.notes'), edited=NULL WHERE key='target'")
    offline.run_once(cfg, offline=True)  # and now target
    assert set(undo_batch(cfg)) == {"target", "control"}
    assert undo_endpoint(cfg)()["restored"] == 2


@pytest.mark.parametrize("action", ["open", "draft", "edit"])
def test_what_you_do_while_the_refilter_runs_stays(cfg, offline, monkeypatch, action):
    original = filters.prune_unacted

    def interleave(*args, **kwargs):
        candidates = original(*args, **kwargs)
        assert set(candidates) == {"target", "control"}
        if action == "open":
            tracked.log_open(cfg, "target", "jobs")
        elif action == "edit":
            tracked.edit_job(cfg, "target", {"status": "Applied", "notes": "Interview"})
        else:
            with closing(tracked.connect(cfg)) as db, db:
                db.execute("INSERT INTO drafts (company, job_keys) VALUES ('Example', ?)", (json.dumps(["target"]),))
        return candidates

    monkeypatch.setattr(filters, "prune_unacted", interleave)
    offline.run_once(cfg, offline=True)
    jobs = tracked.load_jobs(cfg)
    assert set(jobs) == {"target"} and set(undo_batch(cfg)) == {"control"}
    assert action != "edit" or (jobs["target"]["status"], jobs["target"]["notes"]) == ("Applied", "Interview")
