"""Process boundaries around a suspended desktop editor and interrupted replay."""
import json
import os
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
import time

from fixture_isolation import sanitized_environment


def _worker(home, mode):
    from fixture_isolation import isolate_test_process
    isolate_test_process()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from jobwatcher import base, outreach_app, tracked
    from jobwatcher.server import Files

    assert base.STATE_PATH.parent.resolve() == home.resolve()
    tracked.StateEditLock.PATIENCE = 0.15 if mode == "scan" else 10
    tracked.StateEditLock.NO_FILE_PATIENCE = 0.05
    if mode == "owner":
        with Files().edit_state() as state:
            state["jobs_last_seen"] = "desktop"
            state["google_checks_opened"] = {"desktop": True}
            (home / "held").touch()
            assert sys.stdin.readline().strip() == "resume"
    elif mode == "scan":
        state = tracked.load_state({}, excel_edits=False)
        state.update(search={"queries_by_month": {"2027-01": 1}}, explore={"next_board": 7})
        tracked.save_state({}, state, since="2027-01-01")
        # The accounting follow-up journals per-process deltas instead of snapshots.
        if hasattr(tracked, "Meter"):
            meter = tracked.Meter("hunter")
            meter.add("2027-01", 3)
            meter.close()
        else:
            outreach_app._save_hunter_usage(SimpleNamespace(used={"2027-01": 3}))
    elif mode == "reopen":
        with tracked.STATE_EDIT_LOCK:
            assert tracked.saved_state() == json.loads(base.STATE_PATH.read_text(encoding="utf-8"))
    elif mode == "crash":
        # Die after the atomic replacement but before acknowledging journal files.
        tracked._delete = lambda files: os._exit(73)
        with tracked.STATE_EDIT_LOCK:
            raise AssertionError("No work waiting to be replayed")
    else:
        with Files().edit_state() as state:
            state.setdefault("visits", []).append(mode)
        with tracked.STATE_EDIT_LOCK:
            assert tracked.saved_state() == json.loads(base.STATE_PATH.read_text(encoding="utf-8"))


def _start(home, mode):
    (home / "replay.fixture").touch()
    env = sanitized_environment(os.environ)
    env["JOBWATCHER_HOME"] = str(home)
    return subprocess.Popen([sys.executable, __file__, str(home), mode], cwd=home, env=env,
                            stdin=subprocess.PIPE, text=True)


def _finish(process, code=0, send=None):
    try:
        process.communicate(send, timeout=60)
        assert process.returncode == code
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)


def test_suspended_owner_then_killed_replayer_and_two_restarts(tmp_path):
    path = tmp_path / "job_watcher_state.json"
    path.write_text("{}", encoding="utf-8")
    owner = _start(tmp_path, "owner")
    try:
        deadline = time.monotonic() + 60
        while not (tmp_path / "held").exists():
            assert owner.poll() is None and time.monotonic() < deadline
            time.sleep(0.02)
        _finish(_start(tmp_path, "scan"))
        assert path.read_bytes() == b"{}"
        assert len(list(tmp_path.glob("*.waiting-*.json"))) == 2
    finally:
        _finish(owner, send="resume\n")
    _finish(_start(tmp_path, "crash"), 73)
    expected = json.loads(path.read_text(encoding="utf-8"))
    assert expected["jobs_last_seen"] == "desktop"
    assert expected["google_checks_opened"] == {"desktop": True}
    assert expected["explore"]["next_board"] == 7
    assert expected["search"]["queries_by_month"] == {"2027-01": 1}
    assert expected["hunter"]["credits_by_month"] == {"2027-01": 3}
    assert len(list(tmp_path.glob("*.waiting-*.json"))) == 2
    first, second = _start(tmp_path, "first"), _start(tmp_path, "second")
    try:
        _finish(first)
    finally:
        _finish(second)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert sorted(saved.pop("visits")) == ["first", "second"]
    assert saved == expected
    assert not list(tmp_path.glob("*.waiting-*.json"))
    # A later owner with no pending work must not reapply either monthly total.
    _finish(_start(tmp_path, "reopen"))
    reopened = json.loads(path.read_text(encoding="utf-8"))
    assert sorted(reopened.pop("visits")) == ["first", "second"]
    assert reopened == expected
    assert not list(tmp_path.glob("*.waiting-*.json"))


if __name__ == "__main__":
    home = Path(sys.argv[1])
    if not (home / "replay.fixture").is_file() or os.environ.get("JOBWATCHER_HOME") != str(home):
        raise RuntimeError("Run through pytest with a temporary home")
    _worker(home, sys.argv[2])
