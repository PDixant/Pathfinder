"""Choose which jobs of tests.yml a change needs, and on which systems.

    push to main, or started by hand with "full"   everything: every system and Python. A release needs this run
    each week, on main                             everything. No release, no sync: those need a push
    started by hand without "full"                 everything that runs on Linux
    pull request                                   what RULES says for each changed file, added together
    pull request that brings main into prod-beta   everything, whatever changed, whoever opened it, and whatever its branch is called
    push to prod-beta                              everything
    anything else                                  everything

The last two do only what runs on Linux when exactly these files already passed everything a moment ago (proof.py). The Windows
installer is built for pull requests into main only. A change to what the packaged app's own update is made of (SELF_UPDATE)
also builds two versions on Windows and updates one to the other, for pull requests into main only: prod-beta refuses that
build. Secrets, dependencies and beta-stays-out always run, and so do the Python
tests on Linux with Python 3.12.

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
PACKAGED_UPDATE = {"update-windows"}  # .github/workflows/packaged-update.yml
EVERYTHING = set(TESTS) | set(UPGRADES) | set(INSTALLS) | {"frontend", "browser", "tray"}
LEAN = {name for name in EVERYTHING if "windows" not in name and "macos" not in name} - {"tray"}
UNKNOWN = EVERYTHING | INSTALLER | PACKAGED_UPDATE  # both of these are only for pull requests into main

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


# What the packaged app's own update is made of, and what packaged-update.yml reads. Added to whatever a file's rule says.
SELF_UPDATE = ("packaging/", "jobwatcher/__init__.py", "jobwatcher/packaged.py", "jobwatcher/updates.py", "jobwatcher/api_system.py",
               "jobwatcher/desktop.py", "jobwatcher/maintenance.py", "jobwatcher/base.py", "jobwatcher/assets/update_trust", "pyproject.toml",
               ".github/workflows/packaged-update.yml")


def needs(path):
    for rule, wanted in RULES:
        if path == rule or (rule.endswith("/") and path.startswith(rule)):
            return wanted | PACKAGED_UPDATE if path.startswith(SELF_UPDATE) else wanted
    return UNKNOWN


def choose(event, ref="", full=False, files=(), target="", brings_main=False, proven=False):
    """The names of everything that has to run. Pure, so that every case is tested."""
    if event == "workflow_dispatch" and not full:
        return set(LEAN)
    if event == "pull_request":
        if target == "prod-beta" and brings_main:
            return set(LEAN if proven else EVERYTHING)
        chosen = set().union(*map(needs, files)) if files else set(UNKNOWN)
        return chosen if target == "main" else chosen - INSTALLER - PACKAGED_UPDATE
    if event == "push" and ref == "refs/heads/prod-beta" and proven:
        return set(LEAN)
    return set(EVERYTHING)


def names(chosen):
    """The jobs as GitHub lists them, always with the ones that every run has."""
    return ["changes", "secrets", "dependencies", "beta-stays-out", "all-checks",
            *(f"test ({row['os']}, {row['python']})" for name, row in TESTS.items() if name in chosen),
            *(f"upgrade-from-published ({row['os']}, {row['variant']})" for name, row in UPGRADES.items() if name in chosen),
            *(f"source-install ({row['os']})" for name, row in INSTALLS.items() if name in chosen),
            *(f"tray-native ({system}-latest, {python})" for system in ("windows", "macos") for python in ("3.10", "3.12") if "tray" in chosen),
            *(name for name in ("frontend", "browser") if name in chosen),
            *(["windows-candidate / candidate"] if "package" in chosen else []),
            *(["packaged-update / windows"] if PACKAGED_UPDATE & chosen else [])]


def outputs(chosen):
    """What tests.yml reads. The gate accepts a skipped job only where this says "false"."""
    pick = lambda table: [row for name, row in table.items() if name in chosen]  # noqa: E731
    said = {name: name in chosen for name in ("frontend", "browser", "tray", "package")}
    said |= {"update": bool(PACKAGED_UPDATE & chosen), "upgrade": bool(pick(UPGRADES)), "install": bool(pick(INSTALLS))}
    return {**{name: json.dumps(value) for name, value in said.items()}, "test_matrix": json.dumps(pick(TESTS)),
            "upgrade_matrix": json.dumps(pick(UPGRADES)), "install_matrix": json.dumps(pick(INSTALLS))}


def changed(base, head):
    """Every path that differs, with both names of a moved file. Compared with where the pull request left its target, so
    changes that are already on the target don't count."""
    for sha in (base, head):
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise SystemExit("GitHub didn't say which commits to compare, so the jobs can't be chosen.")
    return [os.fsdecode(path) for path in git("diff", "--name-only", "--no-renames", "-z", f"{base}...{head}").split(b"\0") if path]


def git(*args):
    done = subprocess.run(["git", *args], capture_output=True)
    if done.returncode:
        raise SystemExit(f"Git can't compare these commits, so the jobs can't be chosen. {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def contains(newer, older):
    return subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], capture_output=True).returncode == 0


def carries_main(base, head):
    """Whether the branch has commits of main that its target doesn't have yet. That is what makes it a sync, not its name."""
    new = git("rev-list", "--count", head, f"^{base}")
    return new != git("rev-list", "--count", head, f"^{base}", "^refs/remotes/origin/main")


def for_pull(target, base, head, proven=lambda: False):
    """What a pull request needs. trusted_gate.py asks the same question from outside."""
    files = changed(base, head)
    sync = target == "prod-beta" and carries_main(base, head)
    return choose("pull_request", files=files, target=target, brings_main=sync, proven=sync and contains(head, base) and proven()), files


def merged_unchanged(sha):
    """The branch that a merge commit brought in, if the merge changed nothing: it had the target already, and has the same files."""
    commits = git("rev-list", "--parents", "-n1", sha).decode().split()
    if len(commits) != 3 or not contains(commits[2], commits[1]):
        return None
    same = git("rev-parse", f"{sha}^{{tree}}") == git("rev-parse", f"{commits[2]}^{{tree}}")
    return commits[2] if same else None


def proven(sha):
    """Whether everything passed on exactly this commit. If GitHub doesn't answer, no: then everything runs."""
    import proof
    try:
        state, why = proof.tested(proof.gh, sha, EVERYTHING, "prod-beta", exact=True)
    except Exception as problem:  # noqa: BLE001
        state, why = "unknown", f"{type(problem).__name__}: {problem}"
    print(f"Everything on {sha[:12]} before this: {state}. {why!r}")
    return state == "success"


def main(args):
    env = os.environ.get
    event, ref, files = env("EVENT", ""), env("REF", ""), []
    if args[:1] == ["--files"]:
        files = args[1:]
        chosen = choose("pull_request", files=files, target="main")
    elif event == "pull_request":
        chosen, files = for_pull(env("TARGET", ""), env("BASE", ""), env("HEAD", ""), lambda: proven(env("HEAD", "")))
    else:
        came = merged_unchanged("HEAD") if event == "push" and ref == "refs/heads/prod-beta" else None
        chosen = choose(event, ref, env("FULL", "") == "true", proven=bool(came) and proven(came))
    for path in files[:300]:  # repr: a file name can't start a workflow command or a new line
        print(f"{path!r}: {', '.join(sorted(needs(path)))}")
    print(f"\n{len(files)} changed file(s). To run: {', '.join(sorted(chosen))}")
    if env("GITHUB_OUTPUT"):
        with open(env("GITHUB_OUTPUT"), "a", encoding="utf-8") as f:
            f.writelines(f"{name}={value}\n" for name, value in outputs(chosen).items())


if __name__ == "__main__":
    main(sys.argv[1:])
