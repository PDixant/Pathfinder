"""Which Pathfinder this is. Pathfinder Beta is a second app: it has its own name, folder, keys, shortcuts and startup entry,
so both can be installed and open at the same time and neither can touch what the other saved.

This file exists only on prod-beta. Standard library only: the installer and jobwatcher/maintenance.py load it by path.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

CHANNEL = "beta"


def _tested_as_stable():
    """The tests made for the stable app also run on this branch, unchanged, so nothing it does is lost by the time the work
    here is ready for everyone. Works only with a throwaway data folder or on GitHub's machines, never on real data."""
    if os.environ.get("PATHFINDER_TEST_AS_STABLE") != "1":
        return False
    home, temporary = os.environ.get("JOBWATCHER_HOME"), Path(tempfile.gettempdir()).resolve()
    return os.environ.get("GITHUB_ACTIONS") == "true" or bool(home and temporary in Path(home).resolve().parents)


def _is_the_normal_app(root):
    """Whether this folder is a copy of Pathfinder that people already use, which got this code through an update. That must
    not happen before the beta is ready. If it does, the copy stays Pathfinder: same name, same jobs, and it still gets the
    update that puts things right. As the beta it would open with an empty folder and never update again.

    A downloaded copy has the updater's version file. A clone that updates itself is on a branch that follows origin/main."""
    if (root / ".jobwatcher-version").exists():
        return True
    try:
        git = root / ".git"
        if git.is_file():  # a worktree
            git = (root / git.read_text(encoding="utf-8").removeprefix("gitdir:").strip()).resolve()
        branch = re.fullmatch(r"ref: refs/heads/(.+)", (git / "HEAD").read_text(encoding="utf-8").strip())
        shared = git / "commondir"
        config = (git / shared.read_text(encoding="utf-8").strip() if shared.exists() else git) / "config"
        lines = config.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return False
    section, wanted = "", f'[branch "{branch[1]}"]' if branch else None
    for line in map(str.strip, lines):
        section = line if line.startswith("[") else section
        if section == wanted and re.fullmatch(r"merge\s*=\s*refs/heads/main", line):
            return True
    return False


if _tested_as_stable() or _is_the_normal_app(Path(__file__).resolve().parent.parent):
    CHANNEL = "stable"
# stable: exactly what every copy uses today (several still carry the app's first name, Job Watcher).
_CHANNELS = {
    "stable": {
        "APP_NAME": "Pathfinder", "APP_ID": "PDixant.Pathfinder", "OLD_APP_NAMES": ("Job Watcher",),
        "KEY_SERVICE": "Job Watcher", "BUNDLE_ID": "io.github.jobwatcher", "DESKTOP_FILE": "jobwatcher.desktop",
        "COMMANDS": ("pathfinder", "jobwatcher"), "FOLDERS": {"win32": "JobWatcher", "darwin": "Job Watcher", "": "jobwatcher"},
        "HOME_VARIABLES": ("JOBWATCHER_HOME",), "DATA_IN_SOURCE": True, "DEV_PORT": 8765, "UPDATES": True},
    "beta": {
        "APP_NAME": "Pathfinder Beta", "APP_ID": "PDixant.Pathfinder.Beta", "OLD_APP_NAMES": (),
        "KEY_SERVICE": "Pathfinder Beta", "BUNDLE_ID": "io.github.jobwatcher.beta", "DESKTOP_FILE": "pathfinder-beta.desktop",
        "COMMANDS": ("pathfinder-beta",), "FOLDERS": {"win32": "PathfinderBeta", "darwin": "Pathfinder Beta", "": "pathfinder-beta"},
        "HOME_VARIABLES": ("PATHFINDER_BETA_HOME", "JOBWATCHER_HOME"), "DATA_IN_SOURCE": False, "DEV_PORT": 8766, "UPDATES": False},
}
BETA = CHANNEL == "beta"
globals().update(_CHANNELS[CHANNEL])
MARKER = ".pathfinder-beta"
NO_UPDATES = "Pathfinder Beta doesn't update itself. Get new versions with Git."


class WrongFolder(Exception):
    """The job database belongs to the other Pathfinder."""


def user_data_dir(platform=None):
    platform = platform or sys.platform
    if platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / FOLDERS["win32"]  # noqa: F821
    if platform == "darwin":
        return Path.home() / "Library" / "Application Support" / FOLDERS["darwin"]  # noqa: F821
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / FOLDERS[""]  # noqa: F821


def chosen_home():
    """The data folder someone set by hand, or an empty string."""
    return next((os.environ[name] for name in HOME_VARIABLES if os.environ.get(name)), "")  # noqa: F821


def program_folder(local_app_data):
    """Windows: the folder of the terminal command."""
    return Path(local_app_data) / FOLDERS["win32"] / "bin"  # noqa: F821


def claim(folder, names=("my_settings.toml", "postings.db")):
    """Called before settings or a job database are opened. The beta may change their layout, so it opens only its own."""
    if not BETA:
        return
    folder = Path(folder)
    marker = folder / MARKER
    if marker.exists():
        return
    if any((folder / name).exists() for name in names):
        raise WrongFolder(f"The folder {folder} belongs to Pathfinder, so Pathfinder Beta left it alone. "
                          "Set PATHFINDER_BETA_HOME to a new, empty folder.")
    folder.mkdir(parents=True, exist_ok=True)
    marker.write_text("This folder belongs to Pathfinder Beta.\n", encoding="utf-8")
