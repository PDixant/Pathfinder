"""Finishing an update before Pathfinder's own modules load.

The Update button puts the new source in place and starts Pathfinder again (the version that updated may be older
than this file: v1.10.0 marks changed packages with .jobwatcher-update-packages and restarts with
JOBWATCHER_AFTER_UPDATE=1; newer versions also leave .jobwatcher-update-pending). The first thing
jobwatcher/__init__.py does is call before_import(). If an update is waiting to be finished, it:

  1. waits until the copy that updated has really exited (its process handle on Windows, the parent link elsewhere),
     never a guessed sleep, and holds the maintenance lock so two starts never do this twice;
  2. holds the update and run locks, so no scan or other update writes meanwhile;
  3. backs up postings.db with SQLite's backup API and checks the copy (before the new version can change its schema);
  4. installs the packages the new version needs into Pathfinder's own environment (`pip install -e .[extras]`);
  5. removes packages earlier versions used and this one does not (pystray, Pillow), only where retired.py can prove
     the environment is Pathfinder's;
  6. checks the result (`pip check`, then importing the app in a separate process);
  7. returns, and the same process goes on to open Pathfinder: it reopens exactly once.

Only the standard library is used here, and nothing from the jobwatcher package, so no third-party package (Pillow
through openpyxl, the tray, the window) is loaded while packages are installed or removed. Progress shows in a small
separate window when one can be shown. What happened is kept in .jobwatcher-maintenance.json and
update_maintenance.log, without personal data. A step that fails leaves its marker, so the next start tries again;
cleanup retries back off and stop after a few tries.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    from . import channel  # which Pathfinder this is; standard library only, like this file
except ImportError:  # run by path, outside the package
    import importlib.util
    _spec = importlib.util.spec_from_file_location("pathfinder_channel", Path(__file__).with_name("channel.py"))
    channel = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(channel)

ROOT = Path(__file__).resolve().parent.parent
PACKAGES_FLAG = ".jobwatcher-update-packages"  # written by every updater since before v1.10.0
PENDING = ".jobwatcher-update-pending"  # written by updaters from this version on, for every applied update
STATE = ".jobwatcher-maintenance.json"
LOCK = ".jobwatcher-maintenance.lock"
UPDATE_LOCK = ".jobwatcher-update.lock"
MANIFEST = "jobwatcher-install.json"
LOG = "update_maintenance.log"
CHILD = "PATHFINDER_MAINTENANCE"  # "child" in processes maintenance starts; "off" turns it off
PARENT_WAIT_SECONDS = 120
LOCK_WAIT_SECONDS = 600
BUSY_WAIT_SECONDS = 60
PIP_SECONDS = 900
CHECK_SECONDS = 180
CLEANUP_TRIES = 5
KEEP_BACKUPS = 3
SPARE_BYTES = 300_000_000  # room for pip's downloads and the app's own writes, besides the backup
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
CREATE_NO_WINDOW_GROUP = 0x08000000 | 0x00000200 if sys.platform == "win32" else 0  # and CREATE_NEW_PROCESS_GROUP


class Failed(Exception):
    """A step that could not finish; its message is safe to show and to log."""


def now():
    return dt.datetime.now(dt.timezone.utc)


def data_dir(env=None, root=ROOT):
    """The folder with settings and postings.db, decided as jobwatcher.base.find_home does."""
    env = channel.chosen_home() if env is None else env
    if env:
        return Path(env)
    if channel.DATA_IN_SOURCE and (root / "job_watcher.py").exists():
        return root
    return channel.user_data_dir()


def _regular(path):
    """The path only if it is a regular file or absent, never a link or reparse point (no path escapes)."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return path
    import stat
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise Failed(f"{Path(path).name} is not a regular file; maintenance left it alone.")
    return path


# ---------------------------------------------------------------- state
class State:
    def __init__(self, root=ROOT, base=None):
        self.root, self.base = Path(root), Path(base) if base else data_dir(root=Path(root))
        self.path = self.root / STATE
        self.data = self._load()

    def _load(self):
        try:
            _regular(self.path)
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError, Failed):
            return {}

    def save(self):
        _regular(self.path)
        tmp = self.path.with_name(self.path.name + ".tmp")
        _regular(tmp)
        tmp.write_text(json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.path)

    def step(self, name, status, **extra):
        self.data.setdefault("steps", {})[name] = {"status": status, "at": now().isoformat(timespec="seconds"), **extra}
        self.save()


def markers(root=ROOT, base=None):
    base = Path(base) if base else data_dir(root=Path(root))
    return [p for p in (Path(root) / PACKAGES_FLAG, Path(root) / PENDING, base / ".app_window" / "update-packages")
            if p.exists()]


def cleanup_due(state):
    cleanup = (state.data.get("steps") or {}).get("cleanup") or {}
    if cleanup.get("status") not in ("deferred", "failed"):
        return False
    if int(cleanup.get("tries", 0)) >= CLEANUP_TRIES:
        return False
    try:
        return now() >= dt.datetime.fromisoformat(cleanup.get("next_try"))
    except (TypeError, ValueError):
        return True


def pending(root=ROOT, base=None):
    return bool(markers(root, base)) or cleanup_due(State(root, base))


def migration_blocked(root=ROOT, base=None, managed=None):
    """Why postings.db must not change shape yet, or "" when it may: its pre-update backup failed, or (in Pathfinder's
    own environment) an update is waiting to be finished and so has not been backed up yet."""
    backup = (State(root, base).data.get("steps") or {}).get("backup") or {}
    if backup.get("status") == "failed":
        return backup.get("message") or "The job database could not be backed up before the update."
    managed = sys.prefix != sys.base_prefix if managed is None else managed
    waiting = markers(root, base) if managed else []
    if waiting and not _backed_up_since(backup, waiting):
        return "An update is waiting to be finished. Open the Pathfinder app once to finish it."
    return ""


def _backed_up_since(backup, waiting):
    """Whether the backup step finished after the newest update marker was written."""
    if backup.get("status") not in ("done", "not_needed"):
        return False
    try:
        at = dt.datetime.fromisoformat(backup["at"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return False
    try:
        return at + 1 >= max(p.stat().st_mtime for p in waiting)
    except OSError:
        return False


# ---------------------------------------------------------------- log (redacted: no paths under home, no secrets)
class Log:
    def __init__(self, base):
        self.path = Path(base) / LOG

    def __call__(self, text):
        line = f"{now().isoformat(timespec='seconds')}  {redact(text)}\n"
        try:
            _regular(self.path)
            if self.path.exists() and self.path.stat().st_size > 500_000:
                self.path.unlink()
            with open(self.path, "a", encoding="utf-8") as stream:
                stream.write(line)
        except (OSError, Failed):
            pass


def redact(text):
    text = str(text)
    home = str(Path.home())
    if len(home) > 3:
        text = text.replace(home, "~")
    return re.sub(r"(?i)(key|token|secret|password)(\s*[=:]\s*)\S+", r"\1\2****", text)


# ---------------------------------------------------------------- waiting for the copy that updated
def _windows_wait(pid, seconds):
    """True once process pid has exited. A pid that now belongs to a process started after this one is a reuse:
    the copy that started this one is already gone."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.c_void_p,) * 4
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    times = ctypes.c_ulonglong * 4

    def created(handle):
        t = times()
        base = ctypes.addressof(t)
        if not kernel.GetProcessTimes(handle, base, base + 8, base + 16, base + 24):
            return None
        return t[0]  # creation time, 100 ns units since 1601

    handle = kernel.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return True  # gone (or never ours)
    try:
        theirs, mine = created(handle), created(kernel.GetCurrentProcess())
        if theirs is not None and mine is not None and theirs > mine:
            return True  # pid reused by a newer process
        result = kernel.WaitForSingleObject(handle, int(seconds * 1000))
        return result == 0  # WAIT_OBJECT_0; WAIT_TIMEOUT is 0x102
    finally:
        kernel.CloseHandle(handle)


def _windows_process(pid):
    """(parent pid, image path) of a running Windows process, or (None, None)."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD))
    parent = None
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot and snapshot != wintypes.HANDLE(-1).value:
        try:
            entry = Entry()
            entry.dwSize = ctypes.sizeof(Entry)
            more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                if entry.th32ProcessID == pid:
                    parent = entry.th32ParentProcessID
                    break
                more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel.CloseHandle(snapshot)
    image = None
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if handle:
        try:
            size = wintypes.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                image = buffer.value
        finally:
            kernel.CloseHandle(handle)
    return parent, image


def previous_copy(parent, platform=sys.platform, describe=None, executable=sys.executable):
    """The process to wait for. On Windows a virtual environment's python.exe is a small launcher that starts the real
    interpreter as its child, so this process's parent can be its own launcher: then the copy that started it (the old
    app) is the launcher's parent."""
    if platform != "win32" or not parent:
        return parent
    describe = describe or _windows_process
    try:
        grandparent, image = describe(parent)
    except Exception:
        return parent
    if image and grandparent and os.path.normcase(os.path.abspath(image)) == os.path.normcase(
            os.path.abspath(executable)):
        return grandparent
    return parent


def wait_for_parent(parent, seconds=PARENT_WAIT_SECONDS, platform=sys.platform, getppid=os.getppid):
    """Wait until the process that started this one (the copy that updated) has exited. Returns seconds waited.
    Raises Failed on timeout. On POSIX the parent link changes when the parent exits, so a reused pid can't fool it."""
    started = time.monotonic()
    if not parent or parent <= 1:
        return 0.0
    if platform == "win32":
        if not _windows_wait(parent, seconds):
            raise Failed("The previous Pathfinder window did not close within two minutes.")
        return round(time.monotonic() - started, 2)
    while getppid() == parent:
        if time.monotonic() - started > seconds:
            raise Failed("The previous Pathfinder window did not close within two minutes.")
        time.sleep(0.1)
    return round(time.monotonic() - started, 2)


# ---------------------------------------------------------------- locks (the same files and OS locks as base.RunLock)
class FileLock:
    def __init__(self, path):
        self.path, self.handle = Path(path), None

    def acquire(self, seconds=0.0):
        deadline = time.monotonic() + seconds
        while True:
            _regular(self.path)
            handle = open(self.path, "a+")
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.handle = handle
                return True
            except OSError:
                handle.close()
                if time.monotonic() >= deadline:
                    return False
                time.sleep(0.25)

    def release(self):
        if not self.handle:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_UN)
        except OSError:
            pass
        self.handle.close()
        self.handle = None


# ---------------------------------------------------------------- the steps
def database_paths(base):
    """postings.db, or the file named by postings_db in my_settings.toml (read without third-party code)."""
    name = "postings.db"
    for settings in (base / "my_settings.toml", base / "config.toml"):
        try:
            text = settings.read_text(encoding="utf-8")
        except OSError:
            continue
        try:
            import tomllib
            value = tomllib.loads(text).get("postings_db")
        except ImportError:
            match = re.search(r'(?m)^\s*postings_db\s*=\s*"([^"\n]+)"', text)
            value = match.group(1) if match else None
        except Exception:
            value = None
        if isinstance(value, str) and value.strip():
            name = value.strip()
            break
    path = base / name
    return [path] if path.is_file() else []


def back_up_database(base, log, stamp=None, keep=KEEP_BACKUPS, disk_usage=shutil.disk_usage):
    """A consistent, checked copy of postings.db in <data folder>/backups, made with SQLite's backup API (it includes
    what is still in the -wal file). Returns a summary; raises Failed if no checked backup could be made."""
    paths = database_paths(base)
    if not paths:
        return {"status": "not_needed"}
    source = _regular(paths[0])
    folder = base / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    if os.name == "posix":
        os.chmod(folder, 0o700)
    size = sum((source.with_name(source.name + s).stat().st_size if source.with_name(source.name + s).exists() else 0)
               for s in ("", "-wal"))
    free = disk_usage(folder).free
    if free < size * 1.2 + SPARE_BYTES:
        raise Failed(f"Not enough free disk space to back up your job database first "
                     f"(needs about {int((size * 1.2 + SPARE_BYTES) / 1e6)} MB, {int(free / 1e6)} MB free).")
    stamp = stamp or now().strftime("%Y%m%d-%H%M%S")
    target = _regular(folder / f"postings-before-update-{stamp}.db")
    partial = target.with_name(target.name + ".partial")
    try:
        src = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
        try:
            dst = sqlite3.connect(partial)
            try:
                src.backup(dst)
                ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
                rows = dst.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]
            finally:
                dst.close()
        finally:
            src.close()
        if ok != "ok":
            raise Failed("The backup of your job database did not pass SQLite's integrity check.")
        os.replace(partial, target)
        if os.name == "posix":
            os.chmod(target, 0o600)
    except sqlite3.Error as exc:
        raise Failed(f"Couldn't back up your job database ({exc.__class__.__name__}).") from exc
    finally:
        try:
            partial.unlink()
        except OSError:
            pass
    old = sorted(folder.glob("postings-before-update-*.db"))
    for extra in old[:-keep] if keep else []:
        try:
            extra.unlink()
        except OSError:
            pass
    log(f"Backed up the job database ({rows} schema objects, {int(target.stat().st_size / 1e6)} MB) "
        f"to backups/{target.name}.")
    return {"status": "done", "file": f"backups/{target.name}"}


def install_extras(root):
    try:
        if json.loads((Path(sys.prefix) / MANIFEST).read_text(encoding="utf-8")).get("minimal") is True:
            return "app"
    except (OSError, ValueError, AttributeError):
        pass
    return "app,extras"


def run(cmd, seconds, env=None):
    child_env = {**os.environ, **(env or {}), CHILD: "child", "PYTHONIOENCODING": "utf-8"}
    child_env.pop("JOBWATCHER_AFTER_UPDATE", None)
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=seconds, env=child_env,
                              stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, close_fds=True)
    except subprocess.TimeoutExpired as exc:
        raise Failed(f"{Path(cmd[0]).name} {' '.join(cmd[1:4])} took longer than {seconds} s.") from exc
    except OSError as exc:
        raise Failed(f"Couldn't start {Path(cmd[0]).name} ({exc.__class__.__name__}).") from exc


def install_packages(root, log, python=None, tries=2):
    """pip install -e <root>[extras] with Pathfinder's own interpreter. One retry after a pause for a file Windows
    still had open."""
    extras = install_extras(root)
    cmd = [*(python or [sys.executable]), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-q",
           "-e", f"{root}[{extras}]"]
    env = {"PIP_CACHE_DIR": str(Path(sys.prefix) / "pip-cache")}
    for attempt in range(1, tries + 1):
        done = run(cmd, PIP_SECONDS, env)
        if done.returncode == 0:
            log(f"Installed the packages this version needs ({extras}).")
            return {"status": "done", "extras": extras}
        tail = (done.stderr or done.stdout or "").strip()[-600:]
        log(f"pip install failed (exit {done.returncode}, try {attempt}): {tail}")
        if attempt < tries:
            time.sleep(3)
    raise Failed("Couldn't install the packages the new version needs. Pathfinder tries again the next time it "
                 "starts; check your internet connection.")


def remove_retired(root, log, python=None):
    """Run retired.py by path (it imports nothing from Pathfinder) and report what it decided."""
    done = run([*(python or [sys.executable]), "-I", str(Path(root) / "jobwatcher" / "retired.py"), "--json"],
               CHECK_SECONDS)
    report = None
    for line in reversed((done.stdout or "").splitlines()):
        if line.startswith("{"):
            try:
                report = json.loads(line)
                break
            except ValueError:
                continue
    if not isinstance(report, dict):
        log(f"Old-package cleanup gave no result (exit {done.returncode}).")
        return {"status": "failed", "message": "The old-package cleanup gave no result."}
    remaining = report.get("still_installed") or []
    if report.get("removed") is not None and set(report.get("removed") or []) & set(remaining):
        log(f"pip could not remove {', '.join(sorted(set(report['removed']) & set(remaining)))} yet.")
        return {"status": "deferred", "message": "Some old packages were still in use; Pathfinder tries again later.",
                "remaining": sorted(remaining)}
    if report.get("removed"):
        log(f"Removed packages Pathfinder no longer uses: {', '.join(report['removed'])}.")
    if report.get("note"):
        log(report["note"])
    if report.get("skipped") or report.get("kept"):
        return {"status": "retained", "message": report.get("note", ""), "remaining": sorted(remaining)}
    return {"status": "done" if report.get("removed") else "not_needed", "remaining": sorted(remaining)}


def verify(root, log, python=None):
    """pip check (reported), then the same imports the installer checks, in a separate process (blocking)."""
    python = python or [sys.executable]
    check = run([*python, "-m", "pip", "check", "--disable-pip-version-check"], CHECK_SECONDS)
    problems = (check.stdout or "").strip()
    if check.returncode != 0:
        log(f"pip check reported: {problems[-600:]}")
    smoke = run([*python, "-c", "import jobwatcher.server, jobwatcher.desktop; import webview, tomlkit, keyring"],
                CHECK_SECONDS)
    if smoke.returncode != 0:
        log(f"The updated app could not load: {(smoke.stderr or '').strip()[-600:]}")
        raise Failed("The updated Pathfinder could not load its packages. It tries to repair them the next time it "
                     "starts.")
    return {"status": "done", "pip_check": "ok" if check.returncode == 0 else "problems"}


# ---------------------------------------------------------------- progress window (a separate process)
class Progress:
    """Shows a small "Updating Pathfinder" window from a separate Python process, so this one never loads Tk or a
    window toolkit next to the app's own. Best effort: without a display it does nothing."""

    def __init__(self, root):
        self.file = None
        self.process = None
        if os.environ.get("PATHFINDER_NO_PROGRESS_WINDOW") or (sys.platform.startswith("linux")
                                                               and not os.environ.get("DISPLAY")):
            return
        try:
            fd, name = tempfile.mkstemp(prefix="pathfinder-update-", suffix=".txt")
            os.close(fd)
            self.file = Path(name)
            self.say("Finishing the update…")
            python = Path(sys.executable)
            if sys.platform == "win32" and (python.parent / "pythonw.exe").exists():
                python = python.parent / "pythonw.exe"
            self.process = subprocess.Popen([str(python), "-I", str(Path(__file__).resolve()), "--progress",
                                             str(self.file)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, close_fds=True,
                                            env={**os.environ, CHILD: "child"})
        except OSError:
            self.process = None

    def say(self, text):
        if self.file:
            try:
                self.file.write_text(text, encoding="utf-8")
            except OSError:
                pass

    def close(self):
        self.say("")
        if self.process:
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()  # our own child window, never anything else
        if self.file:
            try:
                self.file.unlink()
            except OSError:
                pass


def progress_window(path):
    try:
        import tkinter as tk
    except ImportError:
        return 0
    path = Path(path)
    try:
        window = tk.Tk()
    except Exception:
        return 0
    window.title(channel.APP_NAME)
    window.resizable(False, False)
    window.attributes("-topmost", True)
    label = tk.Label(window, text="Finishing the update…", padx=28, pady=20, font=("Segoe UI", 11))
    label.pack()

    def tick():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            text = ""
        if not text:
            window.destroy()
            return
        label.config(text=text)
        window.after(300, tick)

    window.after(300, tick)
    window.mainloop()
    return 0


# ---------------------------------------------------------------- the whole thing
def maintain(root=ROOT, base=None, parent=None, log=None, progress=None, python=None, disk_usage=shutil.disk_usage):
    """Finish a pending update. Returns the state dict. Never raises for an ordinary failure: the failing step and its
    message are recorded, the markers stay, and the next start tries again."""
    root = Path(root)
    base = Path(base) if base else data_dir(root=root)
    log = log or Log(base)
    progress = progress or Progress(root)
    state = State(root, base)
    locks = []
    current = "start"
    try:
        state.data.update({"started": now().isoformat(timespec="seconds"), "result": "running"})
        state.data["attempts"] = int(state.data.get("attempts", 0)) + 1
        state.save()
        current = "previous_copy"
        if parent:
            progress.say("Waiting for the previous Pathfinder window to close…")
            waited = wait_for_parent(parent)
            state.step("previous_copy", "exited", seconds=waited)
        current = "lock"
        lock = FileLock(root / LOCK)
        if not lock.acquire(LOCK_WAIT_SECONDS):
            raise Failed("Another start of Pathfinder is already finishing the update.")
        locks.append(lock)
        if not pending(root, base):
            state.data["result"] = "already_done"
            return state.data
        for name, path in (("update", root / UPDATE_LOCK), ("run", base / "job_watcher.lock")):
            other = FileLock(path)
            if not other.acquire(BUSY_WAIT_SECONDS):
                raise Failed(f"A {'scan' if name == 'run' else 'Pathfinder update'} is still running. "
                             "Pathfinder finishes the update the next time it starts.")
            locks.append(other)
        found = markers(root, base)
        updating = bool(found)
        current = "backup"
        if updating:
            progress.say("Backing up your job database…")
            try:
                state.step("backup", **_status(back_up_database(base, log, disk_usage=disk_usage)))
            except Failed as exc:
                state.step("backup", "failed", message=str(exc))
                log(f"Backup failed: {exc}")
                raise
        needs_packages = any(p.name in (PACKAGES_FLAG, "update-packages") for p in found)
        current = "packages"
        if needs_packages:
            progress.say("Installing what the new version needs…")
            state.step("packages", **_status(install_packages(root, log, python)))
        current = "cleanup"
        cleanup = (state.data.get("steps") or {}).get("cleanup") or {}
        if updating or cleanup_due(state):
            progress.say("Removing packages Pathfinder no longer uses…")
            result = remove_retired(root, log, python)
            tries = int(cleanup.get("tries", 0)) + 1 if result["status"] in ("deferred", "failed") else 0
            if tries:
                result["tries"] = tries
                result["next_try"] = (now() + dt.timedelta(hours=2 ** (tries - 1))).isoformat(timespec="seconds")
            state.step("cleanup", **_status(result))
        current = "verify"
        if updating:
            progress.say("Checking the new version…")
            state.step("verify", **_status(verify(root, log, python)))
        for marker in found:
            marker.unlink(missing_ok=True)
        state.data["result"] = "done"
        state.data.pop("message", None)
        state.data.pop("failed_step", None)
        state.data["attempts"] = 0
        log("Update finished." if updating else "Retried the old-package cleanup.")
    except Failed as exc:
        state.data["result"] = "failed"
        state.data["failed_step"] = current
        state.data["message"] = str(exc)
        if current in ("packages", "verify"):
            state.step(current, "failed", message=str(exc))
        log(f"Update not finished: {exc}")
    except Exception as exc:  # unexpected: recorded, never hidden as success
        state.data["result"] = "failed"
        state.data["failed_step"] = current
        state.data["message"] = f"Unexpected problem while finishing the update ({exc.__class__.__name__})."
        log(state.data["message"])
    finally:
        for lock in reversed(locks):
            lock.release()
        state.data["finished"] = now().isoformat(timespec="seconds")
        try:
            state.save()
        except (OSError, Failed):
            pass
        progress.close()
    return state.data


def _status(result):
    result = dict(result)
    return {"status": result.pop("status"), **result}


def _windows_entry_launcher():
    """Started from a pip launcher .exe (the `pathfinder` command): pip can't replace that .exe while it runs."""
    if sys.platform != "win32":
        return False
    import ntpath
    first = ntpath.splitext(sys.argv[0] if sys.argv else "")[1].lower()
    return first != ".py" and ntpath.basename(sys.executable).lower() in ("python.exe", "pythonw.exe")


def _command_line_tool():
    args = sys.argv[1:2] if sys.argv else []
    first = Path(sys.argv[0]).name if sys.argv else ""
    return bool(args and args[0] in ("run", "outreach", "folder")) or first in ("job_watcher.py", "outreach.py")


def before_import():
    """Called first by jobwatcher/__init__.py. Usually returns at once."""
    if os.environ.get(CHILD) in ("child", "off") or getattr(sys, "frozen", False) or "pytest" in sys.modules:
        return
    after_update = os.environ.pop("JOBWATCHER_AFTER_UPDATE", None) or os.environ.pop("PATHFINDER_WAIT_PARENT", None)
    parent = previous_copy(os.getppid()) if after_update else None
    managed = sys.prefix != sys.base_prefix
    if not pending() or not managed or _command_line_tool():
        # Nothing to finish here (or not Pathfinder's own environment, or a terminal or scheduled run: the app finishes
        # it). After an update, still let the copy that updated close first.
        if parent:
            try:
                wait_for_parent(parent)
            except Failed:
                pass
            os.environ["PATHFINDER_PARENT_WAITED"] = "1"
        return
    if _windows_entry_launcher() and not parent:
        _hand_over_to_python()
    state = maintain(parent=parent)
    os.environ["PATHFINDER_PARENT_WAITED"] = "1"
    os.environ["PATHFINDER_MAINTENANCE_RAN"] = "1"
    ok = state.get("result") in ("done", "already_done")
    if os.environ.get("PATHFINDER_EXIT_AFTER_MAINTENANCE") == "1":  # validation scripts only
        raise SystemExit(0 if ok else 1)
    if ok:
        return
    message = state.get("message") or "Pathfinder couldn't finish the update."
    if state.get("failed_step") == "packages" and _loads_with_what_is_installed():
        return  # the new version runs with what is installed; the packages are retried at the next start
    show_problem(f"{message}\n\nYour data is unchanged. Open Pathfinder again to try again. The details are in "
                 f"{LOG} in the Pathfinder folder.")
    raise SystemExit(1)


def _loads_with_what_is_installed():
    try:
        return run([sys.executable, "-c", "import jobwatcher.server, jobwatcher.desktop; import webview"],
                   CHECK_SECONDS).returncode == 0
    except Failed:
        return False


def show_problem(text):
    """A message box with no third-party code: Windows' own, or macOS's dialog through osascript (the text is passed as
    an argument, never as script). Elsewhere, standard error."""
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, channel.APP_NAME, 0x10)
            return
        if sys.platform == "darwin":
            subprocess.run(["osascript", "-e", "on run argv", "-e",
                            f'display dialog (item 1 of argv) with title "{channel.APP_NAME}" buttons {{"OK"}} '
                            'default button "OK" with icon caution', "-e", "end run", text],
                           timeout=600, stdin=subprocess.DEVNULL, capture_output=True)
            return
    except Exception:
        pass
    try:
        sys.stderr.write(text + "\n")
    except Exception:
        pass


def _hand_over_to_python():
    """The `pathfinder` command's .exe stays open while Python runs, and pip has to rewrite it. Start python.exe with
    app.py instead (an ordinary launch path), let it wait for this process to end, and end."""
    scripts = Path(sys.executable).parent
    python, app = scripts / "python.exe", ROOT / "app.py"
    if not python.exists() or not app.exists():
        return
    try:
        subprocess.Popen([str(python), str(app), *sys.argv[1:]], cwd=str(data_dir()),
                         env={**os.environ, "PATHFINDER_WAIT_PARENT": "1"}, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                         creationflags=CREATE_NO_WINDOW_GROUP)
    except OSError:
        return
    os._exit(0)  # nothing of Pathfinder's has loaded yet, so there is nothing to save



def status_summary(root=ROOT):
    """For the app's log once it is open: the last maintenance result and anything that needs attention."""
    data = State(root).data
    if not data:
        return ""
    steps = data.get("steps") or {}
    parts = [f"Last update maintenance: {data.get('result', 'unknown')}"]
    for name in ("backup", "packages", "cleanup", "verify"):
        if name in steps:
            parts.append(f"{name} {steps[name].get('status')}")
    if data.get("message"):
        parts.append(data["message"])
    if (steps.get("cleanup") or {}).get("status") == "retained" and steps["cleanup"].get("message"):
        parts.append(steps["cleanup"]["message"])
    return "; ".join(parts)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--progress":
        raise SystemExit(progress_window(sys.argv[2]))
    raise SystemExit(2)
