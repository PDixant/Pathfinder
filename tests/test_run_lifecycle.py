import datetime as dt
import subprocess
import threading
from collections import Counter
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

try:
    import tzdata  # noqa: F401 — ZoneInfo on Windows needs the IANA database from this package
except ImportError:
    pytest.skip("tzdata is required for ZoneInfo on Windows", allow_module_level=True)

from zoneinfo import ZoneInfo
from fastapi import HTTPException

from jobwatcher import base, cli, desktop, runner, runstate, scheduler, server, system, tracked
from jobwatcher.config import load_config

UTC = dt.timezone.utc
TORONTO = ZoneInfo("America/Toronto")


def utc(month, day, hour, minute=0):
    return dt.datetime(2025, month, day, hour, minute, tzinfo=UTC)


def test_wall_slots_use_the_date_and_only_one_fold():
    next_day = scheduler.next_slot(["09:00"], utc(3, 8, 18), TORONTO)
    assert next_day.isoformat() == "2025-03-09T09:00:00-04:00"
    assert scheduler.next_slot(["02:30", "09:00"], utc(3, 9, 6), TORONTO) == next_day
    assert scheduler.due_slot(["02:30"], utc(3, 8, 7), utc(3, 9, 7, 45), TORONTO) is None

    before_fold = utc(11, 2, 5)
    first = scheduler.next_slot(["01:30"], before_fold, TORONTO)
    assert first.astimezone(UTC) == utc(11, 2, 5, 30)
    second_occurrence = utc(11, 2, 6, 30).astimezone(TORONTO)
    assert scheduler.due_slot(["01:30"], before_fold, second_occurrence, TORONTO).astimezone(UTC) == first.astimezone(UTC)
    assert scheduler.due_slot(["01:30"], first, second_occurrence, TORONTO) is None
    assert scheduler.next_slot(["01:30"], second_occurrence, TORONTO).day == 3
    assert scheduler.due_slot(["01:30"], before_fold, utc(11, 2, 17, 30), TORONTO) == first
    assert scheduler.due_slot(["01:30"], before_fold, utc(11, 2, 17, 31), TORONTO) is None


def test_system_local_zone_resolves_each_wall_date(monkeypatch):
    if not hasattr(base.time, "tzset"):
        pytest.skip("This OS cannot inject the process-local zone without system changes.")
    with monkeypatch.context() as env:
        env.setenv("TZ", "America/Toronto")
        base.time.tzset()
        try:
            assert scheduler.next_slot(["09:00"], utc(3, 8, 18)).isoformat() == "2025-03-09T09:00:00-04:00"
            assert scheduler.next_slot(["02:30"], utc(3, 9, 6)).day == 10
            assert scheduler.next_slot(["01:30"], utc(11, 2, 5)).astimezone(UTC) == utc(11, 2, 5, 30)
        finally:
            env.undo()
            base.time.tzset()


@pytest.fixture
def local_run(monkeypatch, tmp_path):
    cfg = load_config()
    cfg.update(postings_db=str(tmp_path / "postings.db"), excel_file=str(tmp_path / "tracker.xlsx"),
               all_postings_csv="", desktop_notifications=False)
    cfg["schedule"]["times"] = ["12:00", "16:00"]
    cfg["schedule"]["enabled"] = True
    state = tmp_path / "job_watcher_state.json"
    monkeypatch.setattr(base, "BASE", tmp_path)
    monkeypatch.setattr(tracked, "STATE_PATH", state)
    monkeypatch.setattr(runstate, "STATE_PATH", state)
    monkeypatch.setattr(server, "load_config", lambda: cfg)
    monkeypatch.setattr(scheduler, "load_config", lambda: cfg)
    monkeypatch.setattr(runner, "load_company_rows", lambda cfg: [])
    monkeypatch.setattr(runner, "fetch_all", lambda *args, **kwargs: (False, Counter()))
    monkeypatch.setattr(runner, "save_company_rows_with_edits", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner, "refresh_metrics", lambda *args, **kwargs: False)
    tracked.use_app_for_edits(cfg)
    return cfg, state


def test_run_clocks_distinguish_attempts_scan_refilter_and_report(local_run, monkeypatch):
    cfg, state = local_run
    first = utc(7, 1, 11)
    runner.run_once(cfg, started=first, offline=True)
    assert runstate.scan_baseline(cfg) is None  # a refilter doesn't arm a fresh installation
    assert runstate.clocks(cfg)["last_refilter"] == first.isoformat()

    scan = utc(7, 1, 12, 1)
    runner.run_once(cfg, started=scan, search=False, since_check=True)
    assert runstate.scan_baseline(cfg) == scan
    assert runstate.clocks(cfg)["last_check"] == base.load_json(state, {})["last_check"] == scan.isoformat()

    for mode in ({"offline": True}, {"only": ["Other"]}, {"hours": 1}):
        runner.run_once(cfg, started=utc(7, 1, 13), search=False, since_check=True, **mode)
        assert runstate.clocks(cfg)["last_check"] == scan.isoformat()
    assert runstate.scan_baseline(cfg) == utc(7, 1, 13)  # fixed report window still scanned all boards

    def stop_fetch(*args, **kwargs):
        base.CANCEL.set()
        return False, Counter()

    with monkeypatch.context() as stop:
        stop.setattr(runner, "fetch_all", stop_fetch)
        stopped_at = utc(7, 1, 16, 1)
        runner.run_once(cfg, started=stopped_at, search=False, since_check=True)
        assert not base.CANCEL.is_set()
        assert tracked.run_history(cfg)[0]["status"] == "cancelled"
        assert base.load_json(state, {})["last_run"] == stopped_at.isoformat()
        assert runstate.clocks(cfg)["last_attempt"] == stopped_at.isoformat()
        assert runstate.clocks(cfg)["last_check"] == scan.isoformat()
        assert scheduler.due_slot(cfg["schedule"]["times"], runstate.scan_baseline(cfg), utc(7, 1, 16, 2), UTC)

    failed_at = utc(7, 1, 16, 3)
    with monkeypatch.context() as fail:
        fail.setattr(runner, "write_excel", lambda *args: (_ for _ in ()).throw(OSError("disk full")))
        with pytest.raises(OSError, match="disk full"):
            runner.run_once(cfg, started=failed_at, search=False, since_check=True)
        assert tracked.run_history(cfg)[0]["status"] == "failed"
        assert runstate.clocks(cfg)["last_attempt"] == failed_at.isoformat()
        assert runstate.clocks(cfg)["last_check"] == scan.isoformat()
        assert runstate.scan_baseline(cfg) == utc(7, 1, 13)


def test_legacy_baseline_survives_refilter_and_scheduler_recovers(local_run):
    cfg, state = local_run
    first = utc(7, 1, 11)
    base.save_json(state, {"last_run": first.isoformat(), "last_check": utc(7, 1, 10).isoformat()})
    runner.run_once(cfg, started=utc(7, 1, 12, 1), offline=True)
    assert runstate.clocks(cfg)["last_scan"] is None
    assert runstate.scan_baseline(cfg) == first
    assert runstate.clocks(cfg)["last_check"] == utc(7, 1, 10).isoformat()

    launches = []
    tick = [0]
    busy = [True]

    def start(mode, **kwargs):
        if busy[0]:
            raise HTTPException(409)
        launches.append((mode, kwargs))

    sched = scheduler.Scheduler(SimpleNamespace(start=start), lambda: True, zone=UTC, monotonic=lambda: tick[0])
    assert not sched.tick(utc(7, 1, 12, 2))  # a lost start race doesn't claim the slot
    busy[0] = False
    assert sched.tick(utc(7, 1, 12, 3))
    assert not sched.tick(utc(7, 1, 12, 4))
    tick[0] = scheduler.RETRY_AFTER
    assert sched.tick(utc(7, 1, 12, 8))
    assert launches == [("full", {"source": "schedule", "scheduled_slot": utc(7, 1, 12)})] * 2

    runner.run_once(cfg, started=utc(7, 1, 12, 9), search=False)
    assert not sched.tick(utc(7, 1, 12, 10))
    runner.run_once(cfg, scheduled_slot=utc(7, 1, 12), started=utc(7, 1, 12, 11), search=False)
    assert runstate.clocks(cfg)["last_attempt"] == utc(7, 1, 12, 9).isoformat()  # rechecked with the lock held
    sched.start()
    sched.close()
    assert not sched.thread.is_alive()
    assert not sched.tick(utc(7, 1, 16, 1))


def test_early_cancel_and_events_belong_to_only_one_run(local_run, monkeypatch):
    cfg, _ = local_run
    load = threading.Event()
    monkeypatch.setattr(server, "load_config", lambda: (load.wait(5), cfg)[1])
    events = []
    runs = server.Runs(SimpleNamespace(publish=lambda kind, data: events.append((kind, data))))
    other_events = []
    other = server.Runs(SimpleNamespace(publish=lambda kind, data: other_events.append(kind)))
    try:
        started = runs.start("refilter")
        runs.cancel()
        base.emit("run_failed", run_id="unrelated", error="should not be observed")
        load.set()
        runs.wait(5)
        assert runs.snapshot()["status"] == "cancelled"
        assert other_events == []
        assert [kind for kind, _ in events] == ["run_cancelling", "run_started", "run_finished"]
        for _, event in events:
            assert event["run_id"] == event["run"]["id"] == started["id"]
            assert event["run"]["started"] == started["started"]
        record = tracked.run_history(cfg)[0]
        assert record["started"] == started["started"]
        assert record["finished"] == events[-1][1]["run"]["finished"]
        assert runstate.clocks(cfg)["last_refilter"] is None
        assert not base.CANCEL.is_set()
        runs.shutdown()
        with pytest.raises(HTTPException, match="closing"):
            runs.start("refilter")
    finally:
        load.set()
        runs.shutdown()
        base.off_event(runs._on_event)
        base.off_event(other._on_event)


def test_failed_run_closes_store_releases_lock_and_removes_listener(local_run, monkeypatch):
    cfg, _ = local_run
    listeners = tuple(base._LISTENERS)
    settings = base.SETTINGS.copy()
    closed = []

    def fail(*args):
        raise RuntimeError("prune failed")

    close = runner.PostingStore.close

    def counted(store):
        closed.append(store)
        close(store)

    with monkeypatch.context() as problem:
        problem.setattr(runner.PostingStore, "forget_providers", fail)
        problem.setattr(runner.PostingStore, "close", counted)
        with pytest.raises(RuntimeError, match="prune failed"):
            runner.run_once(cfg, offline=True)
    assert len(closed) == 1
    assert tuple(base._LISTENERS) == listeners and base.SETTINGS == settings
    with base.RunLock():
        pass
    runner.run_once(cfg, offline=True)
    assert tracked.run_history(cfg)[0]["status"] == "finished"


def test_windows_startup_registration_in_memory(monkeypatch):
    registry = {"Job Watcher": "legacy --tray"}

    def get_value(key, name):
        if name not in key:
            raise FileNotFoundError(name)
        return key[name], 1

    def delete_value(key, name):
        get_value(key, name)
        del key[name]

    fake = SimpleNamespace(
        OpenKey=lambda *args: nullcontext(registry), CreateKey=lambda *args: nullcontext(registry),
        SetValueEx=lambda key, name, unused, kind, value: key.update({name: value}),
        QueryValueEx=get_value, DeleteValue=delete_value, HKEY_CURRENT_USER=0, REG_SZ=1)
    with monkeypatch.context() as windows:
        windows.setattr(system.sys, "platform", "win32")
        windows.setitem(system.sys.modules, "winreg", fake)
        windows.setattr(system, "launch_command", lambda *, at_login: [r"C:\Program Files\Pathfinder.exe", "--startup"])
        assert system.startup_supported() and system.startup_enabled()
        assert system.set_startup(True) and registry == {"Pathfinder": '"C:\\Program Files\\Pathfinder.exe" --startup'}
        assert not system.set_startup(False) and registry == {}


@pytest.mark.parametrize("configured,supported,hidden", [(False, True, False), (True, False, False), (True, True, True)])
def test_login_is_hidden_only_with_a_configured_and_available_tray(monkeypatch, tmp_path, configured, supported, hidden):
    options = {}

    class Closing:
        def __iadd__(self, callback):
            self.fire = callback
            return self

    calls = []

    def window(*args, **kwargs):
        options.update(kwargs)
        return SimpleNamespace(events=SimpleNamespace(closing=Closing()), hide=lambda: calls.append("hidden"))

    window_ = window()
    webview = SimpleNamespace(create_window=lambda *args, **kwargs: (options.update(kwargs), window_)[1],
                              start=lambda **kwargs: calls.append(window_.events.closing.fire()))
    monkeypatch.setitem(desktop.sys.modules, "webview", webview)
    monkeypatch.setattr(desktop, "keep_in_tray", lambda: configured)
    monkeypatch.setattr(desktop, "use_own_taskbar_icon", lambda: None)
    monkeypatch.setattr(desktop.Tray, "available", lambda: supported)
    monkeypatch.setattr(desktop.Tray, "start", lambda tray, *args: setattr(tray.app.state, "tray", True))
    runs = SimpleNamespace(active=lambda: False)
    desktop.open_window("http://127.0.0.1", SimpleNamespace(state=SimpleNamespace()), runs, tmp_path, start_hidden=True)
    assert options["hidden"] is hidden
    assert calls == (["hidden", False] if hidden else [True])


def test_cli_one_shot_failure_and_loop_recovery(local_run, monkeypatch):
    cfg, _ = local_run
    outcomes = iter([OSError("test failure"), None])

    def fail_then_work(*args, **kwargs):
        if exc := next(outcomes):
            raise exc

    monkeypatch.setattr(cli, "load_config", lambda: cfg)
    monkeypatch.setattr(cli, "LOG_PATH", base.BASE / "cli.log")
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setattr(cli, "run_once", fail_then_work)
    assert desktop.main(["run", "--refilter"]) == 1
    assert desktop.main(["run", "--refilter"]) == 0
    calls = []

    def loop_once(*args, **kwargs):
        calls.append(None)
        if len(calls) == 1:
            raise OSError("test failure")
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run_once", loop_once)
    monkeypatch.setattr(cli.time, "sleep", lambda n: None)
    assert desktop.main(["run", "--loop", "--refilter"]) == 130
    assert len(calls) == 2


@pytest.mark.parametrize("script,extra", [("job_watcher.py", []), ("app.py", ["run"])])
def test_script_exit_status_when_the_lock_is_busy(monkeypatch, tmp_path, script, extra):
    monkeypatch.setenv("JOBWATCHER_HOME", str(tmp_path))
    root = base.SOURCE_DIR
    (tmp_path / "my_settings.toml").write_text((root / "config.toml").read_text(encoding="utf-8"), encoding="utf-8")
    command = [base.sys.executable, str(root / script), *extra, "--refilter"]
    with base.RunLock(tmp_path / "job_watcher.lock"):
        skipped = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert skipped.returncode == 1 and "in progress" in skipped.stdout
