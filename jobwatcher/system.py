"""Starting with Windows, and finding the Task Scheduler task the app replaces."""
from __future__ import annotations

import subprocess

from . import channel
from .base import *  # noqa: F401,F403

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = APP_NAME
OLD_VALUES = OLD_APP_NAMES  # its name before; still counts, and goes when startup is set again


def launch_command(*, at_login=False):
    """How to start the app without a terminal: pythonw + app.py (avoids unsigned pip shims that
    Smart App Control blocks), then the frozen build, then the old jobwatcher-app shim."""
    extra = ["--startup"] if at_login else []
    if getattr(sys, "frozen", False):
        return [sys.executable, *extra]
    scripts = Path(sys.executable).parent
    app = SOURCE_DIR / "app.py"
    pythonw = scripts / "pythonw.exe"
    if app.exists() and (pythonw.exists() or (scripts / "python.exe").exists()):
        return [str(pythonw if pythonw.exists() else scripts / "python.exe"), str(app), *extra]
    for name in ("jobwatcher-app.exe", "jobwatcher-app"):
        if (scripts / name).exists():
            return [str(scripts / name), *extra]
    return [str(Path(sys.executable)), str(app), *extra]


def _quote(cmd):
    from .launch_escape import desktop_exec
    return desktop_exec(cmd)


def startup_supported():
    return sys.platform == "win32" or sys.platform.startswith("linux")


def _autostart_file():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / channel.DESKTOP_FILE


def startup_enabled():
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                for name in (VALUE, *OLD_VALUES):
                    try:
                        winreg.QueryValueEx(key, name)
                        return True
                    except OSError:
                        pass
                return False
        except OSError:
            return False
    if sys.platform.startswith("linux"):
        return _autostart_file().exists()
    return False


def set_startup(on):
    """Start Pathfinder at sign-in; the app chooses tray or window from current settings."""
    if sys.platform == "win32":
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if on:
                winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, subprocess.list2cmdline(launch_command(at_login=True)))
            for name in OLD_VALUES if on else (VALUE, *OLD_VALUES):
                try:
                    winreg.DeleteValue(key, name)
                except OSError:
                    pass
    elif sys.platform.startswith("linux"):
        path = _autostart_file()
        if on:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"[Desktop Entry]\nType=Application\nName={APP_NAME}\n"
                            f"Exec={_quote(launch_command(at_login=True))}\n", encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
    else:
        raise RuntimeError("Starting with your computer is not available here yet.")
    return startup_enabled()


def ps_quote(value):
    """A PowerShell single-quoted string. PowerShell reads curly single quotes as quotes too."""
    return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", str(value)) + "'"


def _powershell(script):
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                          capture_output=True, text=True, timeout=60,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def old_tasks():
    """Windows scheduled tasks that run job_watcher.py: the app's own schedule replaces them."""
    if sys.platform != "win32" or channel.BETA:  # those tasks run the other Pathfinder
        return []
    r = _powershell(
        "Get-ScheduledTask | Where-Object { $t = $_; ($t.Actions | Where-Object { "
        "(($_.Execute + ' ' + $_.Arguments) -match 'job_watcher|jobwatcher') -or ($_.WorkingDirectory -eq "
        + ps_quote(BASE) + ") }) } | Select-Object TaskName, TaskPath, @{n='State';e={[string]$_.State}} | ConvertTo-Json")
    if r.returncode != 0 or not r.stdout.strip():
        return []
    data = json.loads(r.stdout)
    return [{"name": t["TaskName"], "path": t["TaskPath"], "state": t["State"]}
            for t in (data if isinstance(data, list) else [data])]


def disable_task(name, path="\\"):
    if sys.platform != "win32":
        raise RuntimeError("Only Windows has scheduled tasks to turn off.")
    r = _powershell(f"Disable-ScheduledTask -TaskName {ps_quote(name)} -TaskPath {ps_quote(path)} | Out-Null")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "Windows refused.").strip().splitlines()[0])


__all__ = ["launch_command", "startup_supported", "startup_enabled", "set_startup", "old_tasks", "disable_task"]
