"""Choose which jobs of tests.yml a change needs, and on which systems.

    push to main, or started by hand with "full"   everything: every system and Python. A release needs this run
    push to prod-beta, or by hand without "full"   everything that runs on Linux
    pull request                                   what RULES says for each changed file, added together
    anything else                                  everything

The Windows installer is built for pull requests into main only. Secrets, dependencies and beta-stays-out always run, and so do the
Python tests on Linux with Python 3.12.

The first rule that matches a file counts. A file without a rule, or a pull request without files, gets everything. If Git can't
say what changed, this stops with an error and the `all-checks` gate fails: nothing is ever skipped on a guess.

    python .github/scripts/choose_jobs.py --files jobwatcher/desktop.py docs/GUIDE.md   # what would these two run?
"""
import json
import os
import re
import subprocess
import sys

TESTS = {name: {"os": f"{name.split('-')[0]}-latest", "python": name.split("-")[1]}
         for name in ("ubuntu-3.10", "ubuntu-3.12", "windows-3.10", "windows-3.12", "macos-3.10", "macos-3.12")}
UPGRADES = {f"upgrade-{system}-{variant}": {"os": f"{system}-latest", "variant": variant}
            for system in ("windows", "macos", "ubuntu") for variant in ("git", "download")}
INSTALLS = {f"install-{system}": {"os": f"{system}-latest"} for system in ("ubuntu", "windows", "macos")}

QUICK = {"ubuntu-3.12"}
LINUX = {"ubuntu-3.10", "ubuntu-3.12"}
WINDOWS = {"windows-3.10", "windows-3.12"}
# A real update on ordinary changes to the app: both ways of updating, and Windows, where files in use can't be replaced.
UPGRADE_SAMPLE = {"upgrade-windows-git", "upgrade-ubuntu-download"}
APP = LINUX | WINDOWS | UPGRADE_SAMPLE | {"browser"}
UPDATER = APP | set(UPGRADES)
PACKAGES = UPDATER | set(INSTALLS) | {"tray"}
INSTALLER = {"package"}  # PathfinderSetup.exe and the portable ZIP, built and tried on Windows
EVERYTHING = set(TESTS) | set(UPGRADES) | set(INSTALLS) | {"frontend", "browser", "tray"}
LEAN = {name for name in EVERYTHING if "windows" not in name and "macos" not in name} - {"tray"}
UNKNOWN = EVERYTHING | INSTALLER

RULES = (  # a folder ends with /
    # The checks. Only tests.yml and this file decide what a pull request runs. The others are read by tests that run on Linux.
    (".github/workflows/tests.yml", UNKNOWN),
    (".github/scripts/choose_jobs.py", UNKNOWN),
    (".github/workflows/windows-candidates.yml", QUICK | INSTALLER),
    (".github/", QUICK),
    # Words and pictures. Tests read the changelog, the README and docs/design, whose checksums once failed on Windows alone.
    ("docs/design/", LINUX | WINDOWS),
    ("docs/", QUICK),
    ("CHANGELOG.md", QUICK),
    ("CONTRIBUTING.md", QUICK),
    ("LICENSE", QUICK),
    ("README.md", QUICK),
    ("SECURITY.md", QUICK),
    (".gitignore", QUICK),
    # What gets installed, and the version. The Windows installer reads pyproject.toml; a test keeps the other lists the same.
    ("requirements-dev.txt", LINUX | WINDOWS | {"browser"}),
    ("requirements.txt", PACKAGES),
    ("requirements-app.txt", PACKAGES),
    ("requirements-extras.txt", PACKAGES),
    ("pyproject.toml", PACKAGES | INSTALLER),
    ("jobwatcher/__init__.py", PACKAGES | INSTALLER),
    # The installer
    ("install/validation/upgrade_from_published.py", LINUX | set(UPGRADES)),
    ("install/validation/", LINUX),
    ("install/", PACKAGES),
    ("install.sh", PACKAGES),
    ("Install Pathfinder.bat", PACKAGES),
    ("Uninstall Pathfinder.bat", PACKAGES),
    # Starting, updating and the database that an update has to keep
    ("app.py", PACKAGES),
    ("job_watcher.py", PACKAGES | INSTALLER),
    ("jobwatcher/assets/", PACKAGES | INSTALLER),
    ("jobwatcher/cli.py", PACKAGES | INSTALLER),
    ("jobwatcher/desktop.py", PACKAGES | INSTALLER),
    ("jobwatcher/launch_escape.py", PACKAGES),
    ("jobwatcher/tray/", PACKAGES | INSTALLER),
    ("jobwatcher/maintenance.py", UPDATER),
    ("jobwatcher/retired.py", UPDATER),
    ("jobwatcher/store.py", UPDATER),
    ("jobwatcher/tracked.py", UPDATER),
    ("jobwatcher/update_archive.py", UPDATER),
    ("jobwatcher/updates.py", UPDATER),
    # The interface: its source, and what is built from it. Python tests read both, the same way in every Python.
    ("jobwatcher/ui_dist/", QUICK | {"frontend", "browser"}),
    ("ui/", QUICK | {"frontend", "browser"}),
    # The rest of the app, and the files a new copy starts with. The first three find their place inside the packaged app.
    ("jobwatcher/base.py", APP | INSTALLER),
    ("jobwatcher/system.py", APP | INSTALLER),
    ("outreach.py", APP | INSTALLER),
    ("jobwatcher/", APP),
    ("companies.csv", APP),
    ("config.toml", APP),
    (".env.example", APP),
    ("about_me.example.md", APP),
    ("resume_rules.example.md", APP),
    ("packaging/", LINUX | WINDOWS | INSTALLER),
    # Tests
    ("tests/conftest.py", LINUX | WINDOWS | {"browser", "tray"}),
    ("tests/fixture_isolation.py", LINUX | WINDOWS | {"browser", "tray"}),
    ("tests/test_tray.py", LINUX | WINDOWS | {"tray"}),
    ("tests/test_tray_native.py", LINUX | WINDOWS | {"tray"}),
    ("tests/browser_fixture.py", LINUX | {"browser"}),
    ("tests/browser_gate.py", LINUX | {"browser"}),
    ("tests/ui_gates.py", LINUX | WINDOWS | {"browser"}),
    ("tests/", LINUX | WINDOWS),
)


def needs(path):
    for rule, wanted in RULES:
        if path == rule or (rule.endswith("/") and path.startswith(rule)):
            return wanted
    return UNKNOWN


def choose(event, ref="", full=False, files=(), target=""):
    """The names of everything that has to run."""
    if event == "pull_request":
        chosen = set().union(*map(needs, files)) if files else set(UNKNOWN)
        return chosen if target == "main" else chosen - INSTALLER
    if (event == "push" and ref == "refs/heads/prod-beta") or (event == "workflow_dispatch" and not full):
        return set(LEAN)
    return set(EVERYTHING)


def outputs(chosen):
    """What tests.yml reads. The gate accepts a skipped job only where this says "false"."""
    pick = lambda table: [row for name, row in table.items() if name in chosen]  # noqa: E731
    said = {name: name in chosen for name in ("frontend", "browser", "tray", "package")}
    said |= {"upgrade": bool(pick(UPGRADES)), "install": bool(pick(INSTALLS))}
    return {**{name: json.dumps(value) for name, value in said.items()}, "test_matrix": json.dumps(pick(TESTS)),
            "upgrade_matrix": json.dumps(pick(UPGRADES)), "install_matrix": json.dumps(pick(INSTALLS))}


def changed(base, head):
    """Every path that differs, with both names of a moved file. Compared with where the pull request left its target, so
    changes that are already on the target don't count."""
    for sha in (base, head):
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise SystemExit("GitHub didn't say which commits to compare, so the jobs can't be chosen.")
    done = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}"], capture_output=True)
    if done.returncode:
        raise SystemExit(f"Git can't compare these commits, so the jobs can't be chosen. {done.stderr.decode(errors='replace').strip()}")
    return [os.fsdecode(path) for path in done.stdout.split(b"\0") if path]


def main(args):
    env = os.environ.get
    event, files = ("pull_request", args[1:]) if args[:1] == ["--files"] else (env("EVENT", ""), [])
    if event == "pull_request" and not args:
        files = changed(env("BASE", ""), env("HEAD", ""))
    chosen = choose(event, env("REF", ""), env("FULL", "") == "true", files, "main" if args else env("TARGET", ""))
    for path in files[:300]:  # repr: a file name can't start a workflow command or a new line
        print(f"{path!r}: {', '.join(sorted(needs(path)))}")
    print(f"\n{len(files)} changed file(s). To run: {', '.join(sorted(chosen))}")
    if env("GITHUB_OUTPUT"):
        with open(env("GITHUB_OUTPUT"), "a", encoding="utf-8") as f:
            f.writelines(f"{name}={value}\n" for name, value in outputs(chosen).items())


if __name__ == "__main__":
    main(sys.argv[1:])
