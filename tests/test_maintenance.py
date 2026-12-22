"""Finishing an update before Pathfinder's modules load (jobwatcher/maintenance.py), with synthetic data only.

pip, the old-package cleanup and the import check run through a fake interpreter (tests/maintenance_fake_python.py)
whose answers each test sets; the real thing runs in CI's upgrade-from-published job (install/validation/
upgrade_from_published.py). Waiting for the previous copy uses real processes on every platform."""
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from jobwatcher import maintenance as m

HERE = Path(__file__).resolve().parent
MAINTENANCE = HERE.parent / "jobwatcher" / "maintenance.py"
FAKE = HERE / "maintenance_fake_python.py"


@pytest.fixture
def env(tmp_path, monkeypatch):
    root, base = tmp_path / "Pathfinder", tmp_path / "data"
    (root / "jobwatcher").mkdir(parents=True)
    base.mkdir()
    script = tmp_path / "fake.json"
    script.write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setenv("PATHFINDER_FAKE_PYTHON", str(script))
    monkeypatch.setenv("PATHFINDER_NO_PROGRESS_WINDOW", "1")
    monkeypatch.setattr(m, "BUSY_WAIT_SECONDS", 0.5)
    monkeypatch.setattr(m, "LOCK_WAIT_SECONDS", 0.5)

    def answers(**kw):
        script.write_text(json.dumps(kw), encoding="utf-8")

    def calls():
        log = tmp_path / "fake.calls"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

    def go(**kw):
        return m.maintain(root=root, base=base, python=[sys.executable, str(FAKE)],
                          progress=SimpleNamespace(say=lambda text: None, close=lambda: None), **kw)
    return SimpleNamespace(root=root, base=base, answers=answers, calls=calls, go=go, tmp=tmp_path)


def old_database(path, rows=3, wal=True):
    """postings.db as v1.10.0 left it (no S02/review columns), in WAL mode with rows still in the -wal file."""
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA wal_autocheckpoint=0")
    db.executescript("""
        CREATE TABLE postings (key TEXT PRIMARY KEY, board TEXT, company TEXT, provider TEXT, title TEXT,
            locations TEXT, url TEXT, posted TEXT, first_seen TEXT, last_seen TEXT, closed TEXT, open INTEGER,
            baseline INTEGER, text BLOB, detail_checked TEXT);
        CREATE TABLE jobs (key TEXT PRIMARY KEY, data TEXT NOT NULL, edited TEXT);
    """)
    for i in range(rows):
        db.execute("INSERT INTO postings(key, board, company, title, open) VALUES(?,?,?,?,1)",
                   (f"k{i}", "b", "Fictional Co", f"Role {i}"))
    db.execute("INSERT INTO jobs VALUES('k0', '{\"notes\": \"synthetic note\", \"status\": \"applied\"}', NULL)")
    db.commit()
    return db  # kept open, so the -wal file still holds the rows


def mark(root, packages=True, pending=True):
    if packages:
        (root / m.PACKAGES_FLAG).write_text("1", encoding="utf-8")
    if pending:
        (root / m.PENDING).write_text("{}", encoding="utf-8")


# ---------------------------------------------------------------- the module itself
def test_maintenance_loads_only_the_standard_library():
    code = textwrap.dedent(f"""
        import sys, runpy
        before = set(sys.modules)
        runpy.run_path({str(MAINTENANCE)!r}, run_name="check")
        new = sorted(n.split(".")[0] for n in set(sys.modules) - before)
        third_party = [n for n in new if n in ("jobwatcher", "openpyxl", "PIL", "pystray", "webview", "requests",
                                                "tomlkit", "clr", "AppKit", "objc", "packaging", "pip")]
        print(third_party)
    """)
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "[]", out.stderr


def test_the_package_calls_maintenance_before_anything_else():
    text = (HERE.parent / "jobwatcher" / "__init__.py").read_text(encoding="utf-8")
    first_import = text.index("from . import maintenance")
    assert first_import < text.index("from .base import")
    assert "_maintenance.before_import()" in text[first_import:text.index("from .base import")]


def test_store_upgrade_columns_match_what_the_store_adds():
    from jobwatcher import store
    text = Path(store.__file__).read_text(encoding="utf-8")
    added = set(__import__("re").findall(r'\("([a-z_]+)", "(?:TEXT|INTEGER)', text))
    assert set(store.UPGRADE_COLUMNS) == added


# ---------------------------------------------------------------- waiting for the copy that updated (real processes)
def _parent_and_child(tmp_path, parent_lives, child_waits):
    """A parent process that starts a child and lives on for parent_lives seconds; the child waits for it."""
    result = tmp_path / "waited.json"
    child = textwrap.dedent(f"""
        import json, runpy, sys, time, os
        mod = runpy.run_path({str(MAINTENANCE)!r}, run_name="maint")
        start = time.monotonic()
        try:
            mod["wait_for_parent"](os.getppid(), seconds={child_waits})
            outcome = "exited"
        except mod["Failed"] as exc:
            outcome = "timeout"
        open({str(result)!r}, "w").write(json.dumps({{"outcome": outcome, "seconds": time.monotonic() - start}}))
    """)
    parent = textwrap.dedent(f"""
        import subprocess, sys, time
        subprocess.Popen([sys.executable, "-I", "-c", {child!r}])
        time.sleep({parent_lives})
    """)
    started = time.monotonic()
    proc = subprocess.Popen([sys.executable, "-I", "-c", parent])
    proc.wait(timeout=60)
    parent_ended = time.monotonic() - started
    for _ in range(300):
        if result.exists() and result.read_text():
            return json.loads(result.read_text()), parent_ended
        time.sleep(0.1)
    raise AssertionError("the child never reported")


def test_the_next_copy_waits_until_the_previous_one_has_really_exited(tmp_path):
    report, parent_ended = _parent_and_child(tmp_path, parent_lives=2.0, child_waits=30)
    assert report["outcome"] == "exited"
    assert report["seconds"] >= 1.2  # it waited for the real exit, not a fixed pause


def test_waiting_has_a_bound(tmp_path):
    report, _ = _parent_and_child(tmp_path, parent_lives=4.0, child_waits=0.5)
    assert report["outcome"] == "timeout"


def test_on_windows_a_venv_launcher_parent_means_waiting_for_its_parent():
    exe = r"C:\P\.venv\Scripts\python.exe"
    launcher = {200: (100, exe)}  # our parent is the venv launcher; its parent is the old app
    assert m.previous_copy(200, platform="win32", describe=lambda pid: launcher[pid], executable=exe) == 100
    other = {200: (100, r"C:\Python312\python.exe")}  # the parent is the old app itself
    assert m.previous_copy(200, platform="win32", describe=lambda pid: other[pid], executable=exe) == 200
    assert m.previous_copy(200, platform="darwin", describe=lambda pid: launcher[pid], executable=exe) == 200


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process table")
def test_windows_process_table_reads_this_process():
    parent, image = m._windows_process(os.getpid())
    assert parent == os.getppid() and image and Path(image).name.lower().startswith("python")


def test_a_parent_that_is_already_gone_is_not_waited_for():
    assert m.wait_for_parent(None) == 0.0 and m.wait_for_parent(1) == 0.0
    assert m.wait_for_parent(4242, platform="linux", getppid=lambda: 1) == 0.0  # already re-parented


# ---------------------------------------------------------------- the whole maintenance run
def test_nothing_waiting_means_nothing_happens(env):
    state = env.go()
    assert state["result"] == "already_done" and env.calls() == []


def test_an_update_is_finished_backed_up_installed_cleaned_and_checked(env):
    db = old_database(env.base / "postings.db")
    mark(env.root)
    env.answers(retired={"removed": ["pystray", "pillow"], "kept": {}, "skipped": "", "note": "",
                         "still_installed": []})
    state = env.go()
    db.close()
    assert state["result"] == "done", state
    steps = state["steps"]
    assert [c["what"] for c in env.calls()] == ["pip install", "retired", "pip check", "import check"]
    assert steps["backup"]["status"] == "done" and steps["packages"]["status"] == "done"
    assert steps["cleanup"]["status"] == "done" and steps["verify"]["status"] == "done"
    assert not (env.root / m.PACKAGES_FLAG).exists() and not (env.root / m.PENDING).exists()
    backup = env.base / steps["backup"]["file"]
    copy = sqlite3.connect(backup)
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert copy.execute("SELECT COUNT(*) FROM postings").fetchone()[0] == 3  # including rows only in the -wal file
    assert "synthetic note" in copy.execute("SELECT data FROM jobs").fetchone()[0]
    copy.close()
    assert m.migration_blocked(env.root, env.base, managed=True) == ""


def test_the_backup_is_made_before_packages_change_and_old_backups_are_pruned(env):
    old_database(env.base / "postings.db").close()
    folder = env.base / "backups"
    folder.mkdir()
    for i in range(5):
        (folder / f"postings-before-update-2026010{i}-000000.db").write_bytes(b"x")
    mark(env.root)
    env.answers(retired={"removed": [], "kept": {}, "skipped": "", "note": "", "still_installed": []})
    state = env.go()
    assert state["result"] == "done"
    assert len(list(folder.glob("postings-before-update-*.db"))) == m.KEEP_BACKUPS
    assert dt.datetime.fromisoformat(state["steps"]["backup"]["at"]) <= dt.datetime.fromisoformat(
        state["steps"]["packages"]["at"])


def test_not_enough_disk_space_stops_before_anything_changes(env):
    old_database(env.base / "postings.db").close()
    mark(env.root)
    state = env.go(disk_usage=lambda path: SimpleNamespace(free=10_000))
    assert state["result"] == "failed" and state["failed_step"] == "backup"
    assert "disk space" in state["message"]
    assert env.calls() == []  # pip never ran
    assert (env.root / m.PACKAGES_FLAG).exists()  # retried at the next start
    assert "disk space" in m.migration_blocked(env.root, env.base, managed=True)


def test_a_failed_package_install_keeps_its_marker_and_is_retried(env):
    old_database(env.base / "postings.db").close()
    mark(env.root)
    env.answers(pip_install=1)
    state = env.go()
    assert state["result"] == "failed" and state["failed_step"] == "packages"
    assert [c["what"] for c in env.calls()] == ["pip install", "pip install"]  # one retry
    assert (env.root / m.PACKAGES_FLAG).exists() and state["steps"]["packages"]["status"] == "failed"
    assert m.migration_blocked(env.root, env.base, managed=True) == ""  # the backup was made: the database may change
    env.answers(retired={"removed": [], "kept": {}, "skipped": "", "note": "", "still_installed": []})
    again = env.go()
    assert again["result"] == "done" and not (env.root / m.PACKAGES_FLAG).exists()


def test_a_failed_import_check_is_not_success(env):
    mark(env.root)
    env.answers(retired={"removed": [], "kept": {}, "skipped": "", "note": "", "still_installed": []}, import_check=1)
    state = env.go()
    assert state["result"] == "failed" and state["failed_step"] == "verify"
    assert (env.root / m.PENDING).exists()


def test_pip_check_problems_are_reported_not_hidden(env):
    mark(env.root, packages=False)
    env.answers(retired={"removed": [], "kept": {}, "skipped": "", "note": "", "still_installed": []}, pip_check=1)
    state = env.go()
    assert state["result"] == "done" and state["steps"]["verify"]["pip_check"] == "problems"
    assert "pip check reported" in (env.base / m.LOG).read_text(encoding="utf-8")


def test_an_update_without_package_changes_skips_pip_install(env):
    mark(env.root, packages=False)
    env.answers(retired={"removed": [], "kept": {}, "skipped": "", "note": "", "still_installed": []})
    state = env.go()
    assert state["result"] == "done" and "packages" not in state["steps"]
    assert state["steps"]["backup"]["status"] == "not_needed"  # no database yet
    assert [c["what"] for c in env.calls()] == ["retired", "pip check", "import check"]


def test_old_packages_still_in_use_are_retried_later_with_backoff_then_given_up(env, monkeypatch):
    mark(env.root)
    still = {"removed": ["pillow"], "kept": {}, "skipped": "", "note": "", "still_installed": ["pillow"]}
    env.answers(retired=still)
    state = env.go()
    assert state["result"] == "done"  # the update itself finished
    cleanup = state["steps"]["cleanup"]
    assert cleanup["status"] == "deferred" and cleanup["tries"] == 1
    assert not m.pending(env.root, env.base)  # not before its time
    for tries in range(2, m.CLEANUP_TRIES + 1):
        st = m.State(env.root, env.base)
        st.data["steps"]["cleanup"]["next_try"] = "2000-01-01T00:00:00+00:00"
        st.save()
        assert m.pending(env.root, env.base)
        before = len(env.calls())
        state = env.go()
        assert [c["what"] for c in env.calls()[before:]] == ["retired"]  # only the cleanup, no reinstall or backup
        assert state["steps"]["cleanup"]["tries"] == tries
    st = m.State(env.root, env.base)
    st.data["steps"]["cleanup"]["next_try"] = "2000-01-01T00:00:00+00:00"
    st.save()
    assert not m.pending(env.root, env.base)  # stops after CLEANUP_TRIES, not every start forever


def test_packages_kept_on_purpose_are_not_retried(env):
    mark(env.root)
    env.answers(retired={"removed": [], "kept": {}, "skipped": "other packages share this environment (tabulate)",
                         "note": "Pathfinder no longer uses pystray or Pillow, but left them installed because ...",
                         "still_installed": ["pillow", "pystray"]})
    state = env.go()
    assert state["result"] == "done" and state["steps"]["cleanup"]["status"] == "retained"
    assert not m.pending(env.root, env.base)
    assert "retained" in m.status_summary(env.root)


def test_a_cleanup_without_a_report_counts_as_failed_not_done(env):
    mark(env.root)
    env.answers(retired=None)
    state = env.go()
    assert state["steps"]["cleanup"]["status"] == "failed"


def test_a_running_scan_postpones_the_whole_update(env):
    mark(env.root)
    lock = m.FileLock(env.base / "job_watcher.lock")
    assert lock.acquire()
    try:
        state = env.go()
    finally:
        lock.release()
    assert state["result"] == "failed" and "scan" in state["message"]
    assert env.calls() == [] and (env.root / m.PACKAGES_FLAG).exists()


def test_two_starts_never_finish_the_same_update_twice(env):
    mark(env.root)
    other = m.FileLock(env.root / m.LOCK)
    assert other.acquire()
    try:
        state = env.go()
    finally:
        other.release()
    assert state["result"] == "failed" and "Another start" in state["message"] and env.calls() == []


@pytest.mark.skipif(os.name != "posix", reason="symlinks need privileges on Windows")
def test_a_state_file_replaced_by_a_link_is_never_followed(env, tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text("{}")
    (env.root / m.STATE).symlink_to(target)
    mark(env.root)
    state = env.go()
    assert state["result"] == "failed"
    assert target.read_text() == "{}"


def test_the_log_has_no_home_paths_or_secrets(env):
    log = m.Log(env.base)
    log(f"pip said: could not write {Path.home() / 'x'} with token=abc123secret")
    text = (env.base / m.LOG).read_text(encoding="utf-8")
    assert str(Path.home()) not in text and "abc123secret" not in text


# ---------------------------------------------------------------- the database guard
def test_an_old_database_is_not_changed_while_its_backup_is_missing(env, monkeypatch):
    from jobwatcher import store
    path = env.base / "postings.db"
    old_database(path).close()
    before = sqlite3.connect(path).execute("PRAGMA table_info(postings)").fetchall()
    monkeypatch.setattr(m, "migration_blocked", lambda *a, **k: "An update is waiting to be finished.")
    with pytest.raises(store.UpgradeBlocked):
        store.PostingStore(path)
    assert sqlite3.connect(path).execute("PRAGMA table_info(postings)").fetchall() == before
    monkeypatch.setattr(m, "migration_blocked", lambda *a, **k: "")
    store.PostingStore(path).db.close()  # allowed once backed up
    assert {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(postings)")} >= set(store.UPGRADE_COLUMNS)


def test_new_and_current_databases_always_open(env, monkeypatch):
    from jobwatcher import store
    monkeypatch.setattr(m, "migration_blocked", lambda *a, **k: "blocked")
    store.PostingStore(env.base / "new.db").db.close()  # created by this version
    store.PostingStore(env.base / "new.db").db.close()  # already current


# ---------------------------------------------------------------- how a start decides
@pytest.mark.parametrize(("argv", "tool"), [(["app.py"], False), (["jobwatcher-app"], False),
                                            (["pathfinder", "run"], True), (["job_watcher.py"], True),
                                            (["pathfinder", "folder"], True)])
def test_terminal_and_scheduled_runs_leave_the_update_to_the_app(monkeypatch, argv, tool):
    monkeypatch.setattr(m.sys, "argv", argv)
    assert m._command_line_tool() is tool


def test_only_a_windows_pip_launcher_hands_over(monkeypatch):
    monkeypatch.setattr(m.sys, "platform", "win32")
    monkeypatch.setattr(m.sys, "executable", r"C:\P\.venv\Scripts\python.exe")
    monkeypatch.setattr(m.sys, "argv", [r"C:\P\.venv\Scripts\pathfinder.exe"])
    assert m._windows_entry_launcher()
    monkeypatch.setattr(m.sys, "argv", [r"C:\P\app.py"])
    assert not m._windows_entry_launcher()
    monkeypatch.setattr(m.sys, "platform", "darwin")
    assert not m._windows_entry_launcher()


def test_the_database_setting_is_read_without_third_party_code(tmp_path):
    (tmp_path / "my_settings.toml").write_text('postings_db = "other.db"\n', encoding="utf-8")
    assert m.database_paths(tmp_path) == []
    (tmp_path / "other.db").write_bytes(b"")
    assert m.database_paths(tmp_path) == [tmp_path / "other.db"]


def test_the_updater_records_every_applied_update(tmp_path, monkeypatch):
    from jobwatcher import updates
    monkeypatch.setattr(updates, "ROOT", tmp_path)
    monkeypatch.setattr(updates, "cache_path", lambda: tmp_path / "cache.json")
    monkeypatch.setattr(updates, "_apply_download", lambda *a: {"from": "a", "to": "b", "files": 1, "packages": False})
    updates._apply({"kind": "download"}, False, lambda text: None, lambda: None)
    assert json.loads((tmp_path / m.PENDING).read_text()) == {"to": "b", "packages": False}


def test_retired_reports_in_json(monkeypatch, capsys):
    from jobwatcher import retired
    monkeypatch.setattr(retired, "decide", lambda: retired.Decision(remove=[], keep={"pillow": "x"}))
    monkeypatch.setattr(retired, "still_installed", lambda: ["pillow"])
    retired.main(["--json"])
    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert report["kept"] == {"pillow": "x"} and report["still_installed"] == ["pillow"]
