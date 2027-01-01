"""The desktop factory creates separate file caches and reads live application paths."""
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("fastapi")
from jobwatcher import server


def test_two_apps_read_live_state_with_independent_caches(tmp_path, monkeypatch, request):
    path = tmp_path / "state.json"
    path.write_text('{"other": 1}', encoding="utf8")
    apps = []
    for token in ("first-test", "other-test"):
        app = server.create_app(token)
        request.addfinalizer(app.state.detach)
        apps.append(app)
    monkeypatch.setattr(server, "STATE_PATH", path)
    first, second = [app.state.files for app in apps]
    assert first.state() == second.state() == {"other": 1}
    assert first.state() is not second.state()
    first.forget("state")
    assert first.state() == {"other": 1}


def test_state_cache_distinguishes_paths_with_identical_metadata(tmp_path, monkeypatch):
    files = server.Files()
    for i in (1, 2):
        path = tmp_path / f"{i}.json"
        path.write_text(json.dumps({"n": i}), encoding="utf8")
        os.utime(path, (100, 100))
        monkeypatch.setattr(server, "STATE_PATH", path)
        assert files.state() == {"n": i}


def test_state_edits_do_not_mutate_snapshots_or_publish_failed_changes(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    path.write_text('{"unknown": 7}', encoding="utf8")
    monkeypatch.setattr(server, "STATE_PATH", path)
    files = server.Files()
    before = files.state()
    with pytest.raises(ValueError):
        with files.edit_state() as state:
            state["discard"] = True
            raise ValueError("abort")
    assert files.state() == before == {"unknown": 7}
    with files.edit_state() as state:
        state["seen"] = True
    assert before == {"unknown": 7}
    assert files.state() == {"unknown": 7, "seen": True}

    def fail(*args):
        raise OSError("full")

    monkeypatch.setattr(server, "save_json", fail)
    with pytest.raises(OSError):
        with files.edit_state() as state:
            state["seen"] = False
    assert files.state()["seen"]


@pytest.mark.parametrize("separate", [False, True])
def test_overlapping_route_edits_preserve_both_fields(tmp_path, monkeypatch, separate):
    monkeypatch.setattr(server, "STATE_PATH", tmp_path / "state.json")
    files = server.Files()
    other = server.Files() if separate else files
    ready = threading.Barrier(2)

    def edit(key):
        ready.wait(timeout=5)
        writer = files if key == "jobs_last_seen" else other
        with writer.edit_state() as state:
            state[key] = True

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(edit, ["google_checks_opened", "jobs_last_seen"]))
    assert files.state() == {"google_checks_opened": True, "jobs_last_seen": True}


def test_same_metadata_edit_and_atomic_replace(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    monkeypatch.setattr(server, "STATE_PATH", path)
    files = server.Files()
    for i in (1, 2, 3):
        target = path if i < 3 else tmp_path / "next.json"
        target.write_text(json.dumps({"n": i}), encoding="utf8")
        os.utime(target, (100, 100))
        if target != path:
            target.replace(path)
        assert files.state() == {"n": i}


def test_unreadable_state_cannot_be_replaced_by_a_route_edit(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    monkeypatch.setattr(server, "STATE_PATH", path)
    files = server.Files()
    path.write_bytes(b'{"partial":')
    with pytest.raises(json.JSONDecodeError):
        with files.edit_state() as state:
            state["jobs_last_seen"] = "now"
    assert path.read_bytes() == b'{"partial":'


def test_scan_save_preserves_route_changes_made_after_load(tmp_path, monkeypatch):
    from jobwatcher import tracked

    cfg = {"postings_db": str(tmp_path / "jobs.db")}
    path = tmp_path / "state.json"
    monkeypatch.setattr(server, "STATE_PATH", path)
    monkeypatch.setattr(tracked, "STATE_PATH", path)
    scan = {"jobs": {}, "jobs_last_seen": "old", "last_run": "finished"}
    files = server.Files()
    with files.edit_state() as state:
        state.update(jobs_last_seen="new", google_checks_opened={"one": "now"})
    tracked.save_state(cfg, scan, "2026-01-01T00:00:00+00:00")
    assert files.state() == {"jobs_last_seen": "new", "google_checks_opened": {"one": "now"},
                             "last_run": "finished"}
