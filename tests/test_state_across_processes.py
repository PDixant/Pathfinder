"""The run state is one JSON file that the app, a terminal and the scheduled task all change. Each of them here is a
real process with a fresh interpreter, so nothing but the file system holds them apart."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from jobwatcher import server, tracked

TESTS = Path(__file__).resolve().parent
START = """
import os, sys, time
sys.path[:0] = [{tests!r}, {root!r}]
from fixture_isolation import isolate_test_process
isolate_test_process()
from jobwatcher import tracked
from jobwatcher.base import STATE_PATH, BASE, dt, load_json, save_json
from jobwatcher.server import Files
def go():
    (BASE / ("ready" + sys.argv[1])).write_text("")
    while not (BASE / "go").exists():
        time.sleep(0.001)
"""
APP = """
files, seen = Files(), 0
go()
for i in range(40):
    with files.edit_state() as state:
        board = state.get("explore", {}).get("next_board", 0)
        assert board >= seen, f"a scan's results went back from {seen} to {board}"
        seen = board
        state.setdefault("app", {})[sys.argv[1] + "." + str(i)] = 1
"""
SCAN = """
cfg = {}
state = tracked.load_state(cfg, excel_edits=False)
go()
for i in range(40):
    state["explore"] = {"next_board": i}
    state["companies"] = {str(n): {"result": "OK"} for n in range(300)}
    tracked.save_state(cfg, state, since=dt.datetime.now(dt.timezone.utc))
    saved = load_json(STATE_PATH, {})["explore"]["next_board"]
    assert saved == i, f"the app put {saved} back over {i}"
"""
HOLD = """
with tracked.STATE_EDIT_LOCK:
    go()
    {end}
"""


def start(home, number, code):
    (home / "my_settings.toml").touch()
    text = START.format(tests=str(TESTS), root=str(TESTS.parent)) + code
    return subprocess.Popen([sys.executable, "-c", text, str(number)], cwd=home,
                            env={**os.environ, "JOBWATCHER_HOME": str(home)}, stderr=subprocess.PIPE, text=True)


def release(home, processes):
    deadline = time.monotonic() + 60
    while len(list(home.glob("ready*"))) < len(processes):
        assert time.monotonic() < deadline and all(p.poll() is None for p in processes), \
            [p.stderr.read() for p in processes if p.poll() is not None]
        time.sleep(0.01)
    (home / "go").write_text("")


def finish(processes):
    for p in processes:
        _, error = p.communicate(timeout=120)
        assert p.returncode == 0, error


def test_two_apps_keep_each_others_changes(tmp_path):
    apps = [start(tmp_path, n, APP) for n in range(3)]
    release(tmp_path, apps)
    finish(apps)
    saved = json.loads((tmp_path / "job_watcher_state.json").read_text(encoding="utf-8"))
    assert len(saved["app"]) == 120


def test_opening_jobs_never_undoes_a_scan_in_another_process(tmp_path):
    """The app read the state, a scan saved its results, and the app wrote the old state over them: the companies
    found, the place in the open list and the searches used this month were gone."""
    both = [start(tmp_path, 1, APP), start(tmp_path, 2, SCAN)]
    release(tmp_path, both)
    finish(both)
    saved = json.loads((tmp_path / "job_watcher_state.json").read_text(encoding="utf-8"))
    assert saved["explore"] == {"next_board": 39} and len(saved["companies"]) == 300


def test_a_killed_process_leaves_nothing_locked(tmp_path, monkeypatch):
    holder = start(tmp_path, 1, HOLD.format(end="os._exit(0)"))
    release(tmp_path, [holder])
    finish([holder])
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    began = time.monotonic()
    with tracked.STATE_EDIT_LOCK:
        pass
    assert time.monotonic() - began < 5


def test_a_process_that_never_lets_go_does_not_lose_a_run(tmp_path, monkeypatch):
    holder = start(tmp_path, 1, HOLD.format(end="time.sleep(60)"))
    try:
        release(tmp_path, [holder])
        monkeypatch.setattr(tracked, "BASE", tmp_path)
        monkeypatch.setattr(tracked.StateEditLock, "PATIENCE", 0.2)
        with tracked.STATE_EDIT_LOCK:
            assert tracked.STATE_EDIT_LOCK.threads.locked()
        assert not tracked.STATE_EDIT_LOCK.threads.locked()
        # A small edit in the app gives way instead: its copy could be older than what the other one is saving.
        path = tmp_path / "state.json"
        path.write_text('{"explore": {"next_board": 7}}', encoding="utf-8")
        monkeypatch.setattr(server, "STATE_PATH", path)
        with pytest.raises(tracked.Busy), server.Files().edit_state() as state:
            state["jobs_last_seen"] = "now"
        assert json.loads(path.read_text(encoding="utf-8")) == {"explore": {"next_board": 7}}
        assert not tracked.STATE_EDIT_LOCK.threads.locked()
    finally:
        holder.kill()
        holder.communicate()


def test_a_folder_without_locks_still_saves(tmp_path, monkeypatch):
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    (tmp_path / ".app_window").write_text("a file where the folder should be")
    with tracked.STATE_EDIT_LOCK:
        pass
    assert not tracked.STATE_EDIT_LOCK.threads.locked()


def test_an_error_while_editing_releases_both_locks(tmp_path, monkeypatch):
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    for _ in range(2):
        with pytest.raises(ValueError), tracked.STATE_EDIT_LOCK:
            raise ValueError
    assert list(tmp_path.iterdir()) == [tmp_path / ".app_window"]  # nothing new at the top of the folder


def test_the_app_says_that_another_process_is_saving(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    monkeypatch.setattr(tracked.StateEditLock, "PATIENCE", 0.1)
    (tmp_path / ".app_window").mkdir()
    client = TestClient(server.create_app(token="t"), base_url="http://127.0.0.1:8765")
    with tracked.RunLock(tmp_path / ".app_window" / "run-state.lock"):
        refused = client.post("/api/jobs/seen", headers={"X-Token": "t"})
    assert refused.status_code == 503 and "saving" in refused.json()["detail"]
    assert client.post("/api/jobs/seen", headers={"X-Token": "t"}).status_code == 200
