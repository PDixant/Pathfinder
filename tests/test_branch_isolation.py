"""main flows into prod-beta through a pull request, and beta work never flows back. Real git, a pretend GitHub."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS, WORKFLOWS = ROOT / ".github" / "scripts", ROOT / ".github" / "workflows"
pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="these scripts only run on GitHub's Linux machines")


def load(name):
    sys.path.insert(0, str(SCRIPTS))  # they import each other
    try:
        spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(SCRIPTS))


jobs, proof = load("choose_jobs"), load("proof")


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True).stdout.strip()


class World:
    """A GitHub repository (bare), a maintainer's copy, and the copy the workflow checks out."""
    def __init__(self, tmp, monkeypatch):
        self.hub, self.dev, self.runner = tmp / "hub.git", tmp / "dev", tmp / "runner"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.hub)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.hub), str(self.dev)], check=True, capture_output=True)
        self.identity(self.dev)
        (self.hub / "hooks" / "post-receive").write_text("#!/bin/sh\ncat >> pushes\n"), (self.hub / "hooks" / "post-receive").chmod(0o755)
        self.towards = []  # pull requests as GitHub's records have them
        self.commit("main", {"app.py": "one\ntwo\nthree\n", "shared.py": "x\n", ".github/workflows/tests.yml": "name: tests\n"})
        git(self.dev, "push", "-q", "origin", "main:prod-beta")
        self.pulls, self.issues, self.dispatched, self.calls, self.checks_start, self.during, self.started = [], [], [], [], True, None, []
        self.runs, self.main_passes = [], True  # every push to main passes, unless a test says otherwise
        self.statuses = {}
        self.sync = load("sync_prod_beta")
        monkeypatch.setenv("GITHUB_REPOSITORY", "PDixant/Pathfinder")
        for name in ("GITHUB_STEP_SUMMARY", "GITHUB_EVENT_NAME", "SYNC_APP"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(self.sync, "gh", self.gh)
        monkeypatch.setattr(self.sync.time, "sleep", lambda s: None)
        self.monkeypatch = monkeypatch

    @staticmethod
    def identity(where):
        git(where, "config", "user.name", "Test"), git(where, "config", "user.email", "test@example.invalid")

    def commit(self, branch, files, message="work", start=None):
        git(self.dev, "fetch", "-q", "origin")
        known = git(self.dev, "ls-remote", "--heads", "origin", branch)
        git(self.dev, "checkout", "-q", "-B", branch, *([start or f"origin/{branch}"] if known or start else []))
        for name, text in files.items():
            (self.dev / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dev / name).write_text(text)
        git(self.dev, "add", "-A"), git(self.dev, "commit", "-qm", message)
        git(self.dev, "push", "-q", "origin", branch)
        return git(self.dev, "rev-parse", "HEAD")

    def head(self, branch):
        return git(self.hub, "rev-parse", branch)

    def has(self, newer, older):
        return subprocess.run(["git", "-C", str(self.hub), "merge-base", "--is-ancestor", older, newer]).returncode == 0

    def show(self, branch, name):
        return git(self.hub, "show", f"{branch}:{name}")

    def merge_pull(self):
        """What a person does with the green button: a real merge commit on prod-beta."""
        pull = self.pulls[-1]
        git(self.dev, "fetch", "-q", "origin"), git(self.dev, "checkout", "-q", "-B", "prod-beta", "origin/prod-beta")
        git(self.dev, "merge", "-q", "--no-ff", "-m", "Merge sync", f"origin/{pull['head']}"), git(self.dev, "push", "-q", "origin", "prod-beta")
        pull["state"] = "closed"

    def run(self, what="sync", *args, **kw):
        """One job of the workflow, in a fresh copy. Returns what it tells the next jobs."""
        self.monkeypatch.chdir(self.hub)
        shutil.rmtree(self.runner, ignore_errors=True)
        subprocess.run(["git", "clone", "-q", str(self.hub), str(self.runner)], check=True, capture_output=True)
        self.identity(self.runner)
        self.monkeypatch.chdir(self.runner)
        told = self.runner / ".git" / "told"
        told.write_text("")
        self.monkeypatch.setenv("GITHUB_OUTPUT", str(told))
        getattr(self.sync, what)(*args, **kw)
        return dict(line.split("=", 1) for line in told.read_text().splitlines())

    def ran(self, sha, event="push", branch="main", title="", chosen=jobs.EVERYTHING, conclusion="success", bad=(), workflow="tests.yml", **more):
        """A run of a workflow. `bad` jobs end like the run did, or didn't run at all if the run is green."""
        left = set(jobs.names(jobs.EVERYTHING)) - set(jobs.names(chosen))
        ended = {**dict.fromkeys(jobs.names(chosen), "success"), **dict.fromkeys(left, "skipped"), **dict.fromkeys(bad, conclusion)}
        self.runs.append({"id": len(self.runs) + 100, "event": event, "head_sha": sha, "head_branch": branch, "status": "completed" if conclusion else "in_progress",
                          "conclusion": conclusion, "display_title": title, "path": f".github/workflows/{workflow}", "head_repository": {"full_name": "PDixant/Pathfinder"},
                          "run_started_at": f"2027-01-01T00:{len(self.runs):02}:00Z", "html_url": f"https://example.invalid/run/{len(self.runs) + 100}", "jobs": ended, **more})
        return self.runs[-1]

    def clock(self, after=0):
        """GitHub's time: every push is one step, and `after` is a moment behind the last one."""
        n = 2 * len((self.hub / "pushes").read_text().splitlines()) + after
        return f"2027-01-01T{n // 3600:02}:{n // 60 % 60:02}:{n % 60:02}Z"

    def opens(self, branch, base="main", **more):
        """A pull request, opened now."""
        self.towards.append({"number": len(self.towards) + 500, "state": "open", "merged_at": None, "created_at": self.clock(1), "base": {"ref": base, "repo": {"id": 1}},
                             "head": {"ref": branch, "repo": {"id": 1}}, "events": [], **more})
        return self.towards[-1]

    def records(self, path):
        """What keep_beta_out.py asks GitHub: the log of pushes, a commit's pull requests, and what happened to one of them."""
        if path.startswith("activity"):
            log = []
            for n, line in enumerate((self.hub / "pushes").read_text().splitlines(), 1):
                before, after, ref = line.split(" ", 2)
                kind = "branch_creation" if not before.strip("0") else "push" if after.strip("0") else "branch_deletion"
                log.append({"timestamp": f"2027-01-01T{2 * n // 3600:02}:{2 * n // 60 % 60:02}:{2 * n % 60:02}Z", "activity_type": kind, "ref": ref, "before": before, "after": after})
            return log[::-1]
        if path.startswith("commits/"):
            pulls = [{**p, "head": {"sha": p.get("last") or self.head(p["head"]["ref"]), **p["head"]}} for p in self.towards]
            return [p for p in pulls if self.has(p["head"]["sha"], path.split("/")[1])]
        return next(p["events"] for p in self.towards if path.startswith(f"issues/{p['number']}/events"))

    def gh(self, method, path, body=None):
        self.calls.append((method, path))
        if self.during and path.startswith("pulls?"):  # someone pushes while the workflow is working
            act, self.during = self.during, None
            act()
        if path.startswith("pulls?"):
            return [p for p in self.pulls if p["state"] == "open"]
        if (method, path) == ("POST", "pulls"):
            self.pulls.append({"number": len(self.pulls) + 1, "state": "open", "html_url": "https://example.invalid/pull", **body})
            return self.pulls[-1]
        if path.startswith("pulls/") and method == "GET":
            pull = self.pulls[int(path.split("/")[1]) - 1]
            git(self.hub, "update-ref", f"refs/pull/{pull['number']}/head", self.head(pull["head"]))
            return {**pull, "head": {"sha": self.head(pull["head"])}, "base": {"ref": pull["base"]}}
        if path.startswith("pulls/"):
            self.pulls[int(path.split("/")[1]) - 1].update(body)
        if path.startswith("statuses/"):
            self.statuses[(path.split("/")[1], body["context"])] = body["state"], body["description"]
        if path.startswith("issues?"):
            return [i for i in self.issues if i["state"] == "open"]
        if (method, path) == ("POST", "issues"):
            self.issues.append({"number": len(self.issues) + 1, "state": "open", **body})
            return self.issues[-1]
        if path.startswith("issues/"):
            self.issues[int(path.split("/")[1]) - 1].update(body)
        if path.endswith("/dispatches"):
            self.dispatched.append((body["ref"], self.head(body["ref"])))
            self.started.append(path.split("/")[2])
            if self.checks_start:
                title = "Everything, started by hand" if (body.get("inputs") or {}).get("full") == "true" else "Only Linux, started by hand"
                self.ran(self.head(body["ref"]), "workflow_dispatch", body["ref"], title, conclusion=None, workflow=path.split("/")[2])
        if "/runs?" in path:
            sha, name = re.search(r"head_sha=(\w+)", path)[1], path.split("/")[2]
            if name == "tests.yml" and self.main_passes and self.has("main", sha) and not any(r["head_sha"] == sha for r in self.runs):
                self.ran(sha)
            return {"workflow_runs": [r for r in self.runs if r["head_sha"] == sha and r["path"].endswith("/" + name)]}
        if "/jobs?" in path:
            run = next(r for r in self.runs if r["id"] == int(path.split("/")[2]))
            return {"jobs": [{"name": name, "conclusion": ended} for name, ended in run["jobs"].items()]}
        return None


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


SYNC = "sync/main-to-prod-beta-auto"


def test_nothing_to_do(world):
    before = git(world.hub, "for-each-ref")
    world.run()
    assert git(world.hub, "for-each-ref") == before and world.pulls == [] and world.dispatched == []


def test_a_clean_change_becomes_one_pull_request_with_checks(world):
    world.commit("prod-beta", {"beta_only.py": "beta\n"})
    main, beta = world.commit("main", {"shared.py": "better\n"}), world.head("prod-beta")
    world.run()
    assert (world.head("main"), world.head("prod-beta")) == (main, beta), "neither branch is written to"
    assert [(p["head"], p["base"]) for p in world.pulls] == [(SYNC, "prod-beta")]
    assert world.has(SYNC, main) and world.has(SYNC, beta), "both histories are kept"
    assert (world.show(SYNC, "shared.py"), world.show(SYNC, "beta_only.py")) == ("better", "beta")
    assert world.dispatched == [(SYNC, world.head(SYNC))], "the tests run on exactly this commit"
    assert main in world.pulls[0]["body"] and beta in world.pulls[0]["body"]


def test_more_changes_update_the_same_pull_request(world):
    world.commit("main", {"shared.py": "2\n"})
    world.run()
    first = world.head(SYNC)
    newest = world.commit("main", {"shared.py": "3\n"})
    world.run()
    assert len(world.pulls) == 1 and world.has(SYNC, newest) and world.has(SYNC, first), "added to, never replaced"
    world.run()
    assert len(world.pulls) == 1 and len(world.dispatched) == 2, "an unchanged branch starts nothing"


def test_after_the_merge_beta_contains_main_and_the_next_round_works(world):
    main = world.commit("main", {"shared.py": "2\n"})
    world.run(), world.merge_pull()
    assert world.has("prod-beta", main)
    world.run()
    assert len(world.pulls) == 1
    again = world.commit("main", {"shared.py": "3\n"})
    world.run()
    assert len(world.pulls) == 2 and world.has(SYNC, again)


def test_a_conflict_pushes_nothing_and_opens_one_issue(world):
    world.commit("prod-beta", {"app.py": "one\nBETA\nthree\n"})
    main = world.commit("main", {"app.py": "one\nMAIN\nthree\n"})
    refs = git(world.hub, "for-each-ref")
    for _ in range(2):
        with pytest.raises(world.sync.Stop, match="1 file"):
            world.run()
    assert git(world.hub, "for-each-ref") == refs and world.pulls == [] and len(world.issues) == 1
    body = world.issues[0]["body"]
    assert "`app.py`" in body and main in body and "MAIN" not in body and "BETA" not in body, "names and commits, no content"


def test_a_persons_conflict_fix_is_kept(world):
    world.commit("prod-beta", {"app.py": "one\nBETA\nthree\n"})
    world.commit("main", {"app.py": "one\nMAIN\nthree\n"})
    with pytest.raises(world.sync.Stop):
        world.run()
    git(world.dev, "fetch", "-q", "origin"), git(world.dev, "checkout", "-q", "-B", SYNC, "origin/prod-beta")
    subprocess.run(["git", "-C", str(world.dev), "merge", "--no-ff", "origin/main"], capture_output=True)
    (world.dev / "app.py").write_text("one\nBOTH\nthree\n")
    git(world.dev, "commit", "-qam", "fix by hand"), git(world.dev, "push", "-q", "origin", SYNC)
    world.gh("POST", "pulls", {"head": SYNC, "base": "prod-beta", "title": "x", "body": "x"})
    main = world.commit("main", {"shared.py": "later\n"})
    world.run()
    assert world.show(SYNC, "app.py") == "one\nBOTH\nthree" and world.has(SYNC, main) and len(world.pulls) == 1
    assert world.issues[0]["state"] == "closed"


def test_loose_work_on_the_sync_branch_is_never_overwritten(world):
    loose = world.commit(SYNC, {"notes.py": "someone's work\n"}, start="origin/prod-beta")
    world.commit("main", {"shared.py": "2\n"})
    with pytest.raises(world.sync.Stop, match="no open pull request"):
        world.run()
    assert world.head(SYNC) == loose


@pytest.mark.parametrize("branch", ["main", "prod-beta"])
def test_a_push_during_the_run_is_included(world, branch):
    world.commit("main", {"shared.py": "2\n"})
    late = {}
    world.during = lambda: late.update(sha=world.commit(branch, {"late.py": "late\n"}))
    world.run()
    assert world.has(SYNC, late["sha"]) and len(world.pulls) == 1 and world.show(SYNC, "late.py") == "late"


def test_missing_checks_are_a_failure_not_a_pass(world):
    world.commit("main", {"shared.py": "2\n"})
    world.checks_start = False
    clock = iter(range(0, 10_000, 30))
    world.monkeypatch.setattr(world.sync.time, "monotonic", lambda: next(clock))
    with pytest.raises(world.sync.Stop, match="did not start"):
        world.run()


# ---------------------------------------------------------------- only a commit of main that passed
def quiet(world):
    """Nothing was written anywhere."""
    return world.pulls == [] and world.dispatched == [] and git(world.hub, "for-each-ref", "refs/heads/sync") == ""


@pytest.mark.parametrize("event, ended, words", [
    ("workflow_run", {"conclusion": None}, "still running"), ("workflow_run", {"conclusion": "failure"}, "ended with failure"), ("workflow_run", None, "never started"),
    ("schedule", {"conclusion": None}, "still running"), ("schedule", {"conclusion": "failure"}, "ended with failure"), ("schedule", {"conclusion": "cancelled"}, "cancelled"),
    ("workflow_dispatch", {"conclusion": "failure"}, "ended with failure"), ("workflow_dispatch", None, "never started")])
def test_main_moved_on_to_a_commit_that_has_not_passed(world, capsys, event, ended, words):
    """A passed, and that started this. main is at B by now: A's result says nothing about B, and an old A isn't offered either."""
    world.monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    world.main_passes = False
    world.ran(world.commit("main", {"shared.py": "A\n"}))
    b = world.commit("main", {"shared.py": "B\n"})
    if ended:
        world.ran(b, **ended)
    if event != "workflow_run" and words in ("cancelled", "never started"):  # nothing will start it later, so someone has to
        with pytest.raises(world.sync.Stop, match="re-run it"):
            world.run()
    else:
        world.run()
        assert words in capsys.readouterr().out
    assert quiet(world)
    world.ran(b)  # its own run, or a re-run, passes
    world.run()
    assert world.show(SYNC, "shared.py") == "B" and len(world.pulls) == 1


@pytest.mark.parametrize("other", [
    {"event": "workflow_dispatch", "title": "Everything, started by hand"}, {"event": "pull_request"}, {"event": "schedule"}, {"branch": "prod-beta"},
    {"head_repository": {"full_name": "someone/Pathfinder"}}, {"head_repository": None}, {"workflow": "fake.yml"},
    {"chosen": jobs.LEAN}, {"jobs": {}}, {"bad": ["all-checks"], "conclusion": "success", "jobs": {n: "success" for n in jobs.names(jobs.EVERYTHING) if n != "all-checks"}},
    {"jobs": {**dict.fromkeys(jobs.names(jobs.EVERYTHING), "success"), "test (macos-latest, 3.12)": "skipped"}}])
def test_no_other_run_stands_in_for_the_push_to_main(world, other):
    world.main_passes = False
    world.ran(world.commit("main", {"shared.py": "2\n"}), **other)
    world.monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_run")
    world.run()
    assert quiet(world)


def test_the_newest_attempt_decides(world):
    world.main_passes = False
    sha = world.commit("main", {"shared.py": "2\n"})
    world.ran(sha), world.ran(sha, conclusion="failure")
    world.run()
    assert quiet(world)


def test_main_moves_on_while_the_sync_works(world, capsys):
    """Passed when it was asked about, replaced before the push."""
    world.main_passes = False
    world.ran(world.commit("main", {"shared.py": "2\n"}))
    world.during = lambda: world.commit("main", {"shared.py": "not tested\n"})
    world.monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_run")
    world.run()
    assert quiet(world) and "never started" in capsys.readouterr().out


# ---------------------------------------------------------------- the sync's own checks
def synced(world, **run):
    """A sync that is there already, and how its tests ended. Then the sync runs again, with nothing new on main."""
    world.commit("main", {"shared.py": "2\n"})
    world.run()
    world.runs[-1].update({"status": "completed", **run})
    return world.head(SYNC)


def test_a_started_run_is_not_called_a_pass(world, capsys):
    world.commit("main", {"shared.py": "2\n"})
    world.run()
    out = capsys.readouterr().out
    assert "started, not finished" in out and "passed" not in out
    world.run()
    assert "running, not finished" in capsys.readouterr().out and len(world.dispatched) == 1


@pytest.mark.parametrize("run, says", [({"conclusion": "success"}, "passed."), ({"conclusion": "failure"}, "FAILED, and not started again")])
def test_finished_checks_of_an_unchanged_sync_are_reported_and_not_repeated(world, capsys, run, says):
    synced(world, **run)
    world.run()
    assert says in capsys.readouterr().out and len(world.dispatched) == 1


@pytest.mark.parametrize("run", [{"conclusion": "cancelled"}, None,
                                 {"conclusion": "success", "jobs": dict.fromkeys(jobs.names(jobs.LEAN), "success")}])
def test_missing_checks_of_an_unchanged_sync_are_started_again_but_not_forever(world, run):
    synced(world, **(run or {}))
    if run is None:
        world.runs.pop()
    for n in range(2, 4):
        world.run()
        assert len(world.dispatched) == n and len(world.pulls) == 1
        world.runs[-1].update({"status": "completed", **(run or {"conclusion": "cancelled"})})
    if run:
        with pytest.raises(world.sync.Stop, match="already started 3 times"):
            world.run()
        assert len(world.dispatched) == 3


def test_an_older_run_is_not_taken_for_the_new_one(world):
    synced(world, conclusion="cancelled")
    world.checks_start = False
    clock = iter(range(0, 10_000, 30))
    world.monkeypatch.setattr(world.sync.time, "monotonic", lambda: next(clock))
    with pytest.raises(world.sync.Stop, match="did not start"):
        world.run()


def test_only_the_linux_part_is_no_check_of_a_sync(world):
    sha = synced(world, conclusion="cancelled")
    world.ran(sha, "workflow_dispatch", SYNC, "Only Linux, started by hand", conclusion=None)
    world.run()
    assert len(world.dispatched) == 2


@pytest.mark.parametrize("conclusion", ["action_required", "failure"])  # GitHub calls it a failure if nobody ever approved it
def test_a_run_that_waits_for_approval_is_no_check(world, conclusion):
    sha = synced(world, conclusion="cancelled")
    world.ran(sha, "pull_request", SYNC, "#1 into prod-beta: Sync", conclusion=conclusion, jobs={})
    world.run()
    assert len(world.dispatched) == 2


def test_a_persons_push_to_the_sync_has_its_own_tests(world, capsys):
    synced(world, conclusion="cancelled")
    git(world.dev, "fetch", "-q", "origin")
    world.ran(world.commit(SYNC, {"fixed.py": "by hand\n"}), "pull_request", SYNC, "#1 into prod-beta: Sync")
    world.run()
    assert "passed." in capsys.readouterr().out.split("merge")[-1] and len(world.dispatched) == 1


def test_with_the_sync_app_the_pull_request_starts_the_tests(world, capsys):
    world.monkeypatch.setenv("SYNC_APP", "true")
    world.commit("main", {"shared.py": "2\n"})
    clock = iter(range(0, 100_000, 30))
    world.monkeypatch.setattr(world.sync.time, "monotonic", lambda: next(clock))
    with pytest.raises(world.sync.Stop, match="did not start"):
        world.run()  # and it is not taken on trust that they do
    assert "Approve" not in world.pulls[0]["body"]
    world.ran(world.head(SYNC), "pull_request", SYNC, "#1 into prod-beta: Sync", conclusion=None)
    world.run()
    assert world.dispatched == [] and "running, not finished" in capsys.readouterr().out


def test_every_set_of_checks_that_beta_has_is_started(world):
    world.commit("prod-beta", {".github/workflows/extension.yml": "name: extension\n"})
    world.commit("main", {"shared.py": "2\n"})
    world.run()
    assert world.started == ["tests.yml", "extension.yml"]


def test_the_beta_installers_are_checked_once_prod_beta_has_them(world):
    """It builds only what a sync changes, and says so by itself. A sync without it could never be merged where it is required."""
    world.commit("prod-beta", {".github/workflows/extension.yml": "name: extension\n", ".github/workflows/beta-installers.yml": "name: Beta installers\n"})
    world.commit("main", {"shared.py": "2\n"})
    world.run()
    assert world.started == ["tests.yml", "extension.yml", "beta-installers.yml"]


def test_a_branch_without_checks_is_a_failure(world):
    git(world.dev, "checkout", "-q", "main"), git(world.dev, "rm", "-q", ".github/workflows/tests.yml"), git(world.dev, "commit", "-qm", "gone")
    git(world.dev, "push", "-q", "origin", "main")
    with pytest.raises(world.sync.Stop, match="nothing would be checked"):
        world.run()


def test_a_missing_branch_is_explained(world):
    git(world.hub, "update-ref", "-d", "refs/heads/prod-beta")
    with pytest.raises(world.sync.Stop, match="prod-beta does not exist"):
        world.run()


def test_dry_run_changes_nothing(world, capsys):
    world.commit("main", {"shared.py": "2\n"})
    refs = git(world.hub, "for-each-ref")
    world.run(dry_run=True)
    assert "Clean merge" in capsys.readouterr().out and git(world.hub, "for-each-ref") == refs and world.calls == []


def test_file_names_cannot_break_out_of_the_report(world):
    text = world.sync.describe("a" * 40, "b" * 40, ["x`\n# @everyone"])
    assert "- `x??# @everyone`" in text


def test_a_conflict_in_the_built_interface_says_to_rebuild_it(world):
    assert "npm run build" in world.sync.describe("a" * 40, "b" * 40, ["jobwatcher/ui_dist/assets/app.js"])


# ---------------------------------------------------------------- the built interface
DIST = "jobwatcher/ui_dist"


def interface(source, name="1"):
    """ui/ and what a build makes of it, with a file whose name depends on what is in it, like the fonts."""
    return {"ui/src/app.tsx": source, **made_from(source, name)}


def made_from(source, name):
    return {f"{DIST}/index.html": "<app>", f"{DIST}/assets/app.js": f"built({source!r})", f"{DIST}/assets/app.css": "css", f"{DIST}/assets/font-{name}.woff2": name}


LINES = "".join(f"line {n}\n" for n in range(9))


@pytest.fixture
def both(world):
    """main and prod-beta each changed ui/ in another place, and each has its own build of it."""
    world.commit("main", interface(LINES))
    git(world.dev, "push", "-q", "origin", "origin/main:prod-beta")
    world.beta = world.commit("prod-beta", interface(LINES.replace("line 1", "BETA"), "beta"))
    git(world.dev, "rm", "-q", f"{DIST}/assets/font-1.woff2"), git(world.dev, "commit", "-qm", "old font"), git(world.dev, "push", "-q", "origin", "prod-beta")
    world.commit("main", interface(LINES.replace("line 7", "MAIN"), "main"))
    git(world.dev, "rm", "-q", f"{DIST}/assets/font-1.woff2"), git(world.dev, "commit", "-qm", "old font"), git(world.dev, "push", "-q", "origin", "main")
    return world


def build(world, tmp_path, **changed):
    """The job without rights: takes the merged ui/ and builds it."""
    said = world.run("interface", str(tmp_path / "merged"))
    source = (tmp_path / "merged" / "ui" / "src" / "app.tsx").read_text()
    for name, text in {**made_from(source, "both"), **changed}.items():
        file = tmp_path / "built" / name.removeprefix(DIST + "/")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    return source, (str(tmp_path / "built"), said["ui"])


def files(world, branch):
    return git(world.hub, "ls-tree", "-r", "--name-only", branch, f"{DIST}/").splitlines()


def test_an_interface_that_both_changed_is_built_again_and_not_merged(both, tmp_path):
    main, beta, refs = both.head("main"), both.head("prod-beta"), git(both.hub, "for-each-ref")
    assert both.run() == {"build": "true"}
    assert git(both.hub, "for-each-ref") == refs and both.pulls == both.issues == both.dispatched == [], "it waits for the build"
    source, built = build(both, tmp_path)
    assert source == LINES.replace("line 1", "BETA").replace("line 7", "MAIN") and git(both.hub, "for-each-ref") == refs
    assert both.run(built=built) == {"pull": "1"}
    assert both.show(SYNC, f"{DIST}/assets/app.js") == f"built({source!r})" and both.show(SYNC, "ui/src/app.tsx") == source.strip()
    assert files(both, SYNC) == [f"{DIST}/assets/app.css", f"{DIST}/assets/app.js", f"{DIST}/assets/font-both.woff2", f"{DIST}/index.html"], "no leftovers of either build"
    assert both.has(SYNC, main) and both.has(SYNC, beta) and len(git(both.hub, "rev-list", "--parents", "-n1", SYNC).split()) == 3, "one real merge commit"
    said = git(both.hub, "log", "-1", "--format=%B", SYNC)
    assert "built again" in said and "Conflicts" not in said and both.dispatched == [(SYNC, both.head(SYNC))]
    assert both.run() == {"pull": "1"} and len(both.dispatched) == 1, "and once is enough"


def test_two_builds_that_git_can_merge_are_not_trusted_either(world):
    """Minified lines that merge without a conflict are still not what a build makes."""
    world.commit("main", {**interface(LINES), f"{DIST}/assets/app.js": LINES})
    git(world.dev, "push", "-q", "origin", "origin/main:prod-beta")
    world.commit("prod-beta", {"ui/src/app.tsx": LINES.replace("line 1", "BETA"), f"{DIST}/assets/app.js": LINES.replace("line 1", "BETA")})
    world.commit("main", {"ui/src/app.tsx": LINES.replace("line 7", "MAIN"), f"{DIST}/assets/app.js": LINES.replace("line 7", "MAIN")})
    assert world.run() == {"build": "true"} and quiet(world)


def test_a_change_on_one_side_needs_no_build(world):
    world.commit("main", interface(LINES))
    git(world.dev, "push", "-q", "origin", "origin/main:prod-beta")
    world.commit("prod-beta", {"beta_only.py": "beta\n"})
    world.commit("main", interface(LINES.replace("line 7", "MAIN")))
    assert "build" not in world.run() and world.show(SYNC, f"{DIST}/assets/app.js") == world.show("main", f"{DIST}/assets/app.js")


def test_the_side_that_changed_the_source_brings_its_whole_build(world):
    """prod-beta's build has a line that no source explains. Merged, it would be in neither one's build."""
    world.commit("main", {**interface(LINES), f"{DIST}/assets/app.js": LINES})
    git(world.dev, "push", "-q", "origin", "origin/main:prod-beta")
    world.commit("prod-beta", {f"{DIST}/assets/app.js": LINES.replace("line 1", "STRAY")})
    world.commit("main", {"ui/src/app.tsx": LINES.replace("line 7", "MAIN"), f"{DIST}/assets/app.js": LINES.replace("line 7", "MAIN")})
    assert "build" not in world.run() and world.show(SYNC, f"{DIST}/assets/app.js") == world.show("main", f"{DIST}/assets/app.js")


def test_later_changes_outside_the_interface_need_no_new_build(both, tmp_path):
    both.run(built=build(both, tmp_path)[1])
    before = both.show(SYNC, f"{DIST}/assets/app.js")
    later = both.commit("main", {"shared.py": "later\n"})
    assert "build" not in both.run() and both.has(SYNC, later) and both.show(SYNC, f"{DIST}/assets/app.js") == before
    both.commit("main", interface(LINES.replace("line 7", "MAIN").replace("line 4", "MORE"), "main"))
    assert both.run() == {"build": "true"}, "but a new one in it does"


def test_a_conflict_in_the_source_is_still_for_a_person(both):
    both.commit("main", interface(LINES.replace("line 1", "MAIN TOO"), "main"))
    refs = git(both.hub, "for-each-ref")
    with pytest.raises(both.sync.Stop, match="conflict"):
        both.run()
    assert git(both.hub, "for-each-ref") == refs and both.pulls == [] and "`ui/src/app.tsx`" in both.issues[0]["body"]


def test_a_build_of_something_else_is_not_used(both, tmp_path):
    built = build(both, tmp_path)[1]
    both.commit("main", interface(LINES.replace("line 7", "MAIN").replace("line 4", "MEANWHILE"), "main"))
    with pytest.raises(both.sync.Stop, match="while it was built"):
        both.run(built=built)
    assert quiet(both)
    world_moved_back = both.commit("main", interface(LINES.replace("line 7", "MAIN"), "main"))
    both.run(built=built)
    assert both.has(SYNC, world_moved_back), "the same interface again, so the build fits, whichever commit it is"


@pytest.mark.parametrize("bad", ["link", "folder link", "strange name", "hidden", "deeper", "missing", "too large"])
def test_a_strange_build_is_refused(both, tmp_path, bad):
    built = build(both, tmp_path)[1]
    assets = tmp_path / "built" / "assets"
    if bad == "link":
        (assets / "app.js").unlink(), (assets / "app.js").symlink_to("/etc/passwd")
    if bad == "folder link":
        (tmp_path / "built" / "more").symlink_to(assets)
    if bad == "strange name":
        (assets / "a b.js").write_text("x")
    if bad == "hidden":
        (tmp_path / "built" / ".gitattributes").write_text("x")
    if bad == "deeper":
        (assets / "more").mkdir(), (assets / "more" / "x.js").write_text("x")
    if bad == "missing":
        (assets / "app.css").unlink()
    if bad == "too large":
        with (assets / "font.woff2").open("wb") as f:
            f.truncate(20_000_001)
    with pytest.raises(both.sync.Stop, match="doesn't belong there|not complete, or far too large"):
        both.run(built=built)
    assert quiet(both)


def test_a_dry_run_and_the_job_without_rights_change_nothing(both, tmp_path, capsys):
    refs = git(both.hub, "for-each-ref")
    assert both.run(dry_run=True) == {} and "built again" in capsys.readouterr().out
    build(both, tmp_path)
    assert git(both.hub, "for-each-ref") == refs and both.calls == [], "GitHub isn't even asked"


def test_a_refused_workflow_is_named(world):
    """What GitHub says to the built-in token when a merge makes a version of a workflow that no branch has."""
    world.commit("main", {".github/workflows/tests.yml": "name: tests\n" + LINES})
    git(world.dev, "push", "-q", "origin", "origin/main:prod-beta")
    world.commit("prod-beta", {".github/workflows/tests.yml": "name: tests\n" + LINES.replace("line 1", "BETA"), ".github/workflows/extension.yml": "name: extension\n"})
    world.commit("main", {".github/workflows/tests.yml": "name: tests\n" + LINES.replace("line 7", "MAIN")})
    hook = world.hub / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho refusing to allow a GitHub App to create or update workflow >&2\nexit 1\n"), hook.chmod(0o755)
    with pytest.raises(world.sync.Stop, match=r"a version of tests\.yml that neither branch has.*Sync by hand"):
        world.run()


# ---------------------------------------------------------------- the same for Dependabot
NPM = "dependabot/npm_and_yarn/ui/fonts-6.0.1"


@pytest.fixture
def updated(world, tmp_path, monkeypatch):
    """Dependabot raised a package. Returns what runs the script, in a fresh copy, for a commit of a branch."""
    world.commit("main", {**interface(LINES), "ui/package.json": "5", "ui/package-lock.json": "5"})
    world.commit(NPM, {"ui/package.json": "6", "ui/package-lock.json": "6"}, start="origin/main")
    for name, text in made_from("6", "new").items():
        file = tmp_path / "built" / name.removeprefix(DIST + "/")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    script = load("rebuild_interface")
    world.kept = [{"name": f"interface-{git(world.hub, 'rev-parse', f'{NPM}:ui')}", "expired": False, "workflow_run": {"head_sha": world.head(NPM)}}]
    monkeypatch.setattr(script, "gh", lambda method, path: {"artifacts": world.kept})

    def go(*args, branch=NPM, sha=None):
        world.run("heads")  # a fresh copy to work in
        world.monkeypatch.setenv("BRANCH", branch), world.monkeypatch.setenv("SHA", sha or world.head(branch)), world.monkeypatch.setenv("RUN", "7")
        script.main([*args] or [str(tmp_path / "built")])
        return dict(line.split("=", 1) for line in Path(os.environ["GITHUB_OUTPUT"]).read_text().splitlines())
    go.stop = script.Stop
    return go


def test_dependabot_gets_the_build_it_cannot_make(world, updated, capsys):
    before, main = world.head(NPM), world.head("main")
    assert updated("--ask") == {"ui": git(world.hub, "rev-parse", f"{NPM}:ui")} and world.head(NPM) == before, "asking changes nothing"
    updated()
    assert git(world.hub, "rev-parse", f"{NPM}~1") == before and world.head("main") == main, "one commit on top, nowhere else"
    changed = git(world.hub, "diff", "--name-only", before, NPM).splitlines()
    assert world.show(NPM, f"{DIST}/assets/app.js") == "built('6')" and all(name.startswith(DIST) for name in changed)
    assert f"{DIST}/assets/font-1.woff2" not in files(world, NPM) and f"{DIST}/assets/font-new.woff2" in files(world, NPM)
    assert "[dependabot skip]" in git(world.hub, "log", "-1", "--format=%B", NPM), "or Dependabot leaves the branch alone from now on"
    assert "Approve workflows to run" in capsys.readouterr().out


def test_nothing_happens_if_the_branch_moved_on(world, updated):
    old = world.head(NPM)
    world.commit(NPM, {"ui/package.json": "7"})
    newest = world.head(NPM)
    assert updated("--ask", sha=old) == {} and updated(sha=old) == {} and world.head(NPM) == newest


@pytest.mark.parametrize("kept", [None, {"expired": True}, {"name": "interface-" + "0" * 40}, {"workflow_run": {"head_sha": "0" * 40}}],
                         ids=["failed for another reason", "too old", "of another ui", "of another commit"])
def test_only_the_build_of_exactly_this_commit_is_taken(world, updated, capsys, kept):
    world.kept = [{**world.kept[0], **kept}] if kept else []
    assert updated("--ask") == {} and "failed for another reason" in capsys.readouterr().out


def test_a_push_in_the_last_moment_is_not_overwritten(world, updated, monkeypatch):
    """Dependabot brings its branch up to date while the build is added: it replaces the commit, so the new one isn't built on it."""
    script, before = load("rebuild_interface"), world.head(NPM)
    real = script.put_interface

    def meanwhile(tree, folder):
        real(tree, folder)
        git(world.dev, "checkout", "-q", "-B", "again", "origin/main"), (world.dev / "ui" / "package.json").write_text("7")
        git(world.dev, "commit", "-qam", "Bump again"), git(world.dev, "push", "-q", "-f", "origin", f"again:{NPM}")
    monkeypatch.setattr(script, "put_interface", meanwhile)
    world.run("heads"), monkeypatch.setenv("BRANCH", NPM), monkeypatch.setenv("SHA", before)
    with pytest.raises(script.Stop, match="git push failed"):
        script.main([str(Path(world.hub).parent / "built")])
    assert world.head(NPM) == git(world.dev, "rev-parse", "again")


@pytest.mark.parametrize("more", [{"ui/src/app.tsx": "x"}, {".github/workflows/tests.yml": "x"}, {"ui/package.json.sh": "x"}, {"ui/vite.config.ts": "x"}, {f"{DIST}/assets/app.js": "x"}])
def test_only_a_plain_update_of_packages_gets_one(world, updated, more):
    world.commit(NPM, more)
    for args in (("--ask",), ()):
        with pytest.raises(updated.stop, match="changes more than the packages"):
            updated(*args)
    assert "Rebuild" not in git(world.hub, "log", "-1", "--format=%B", NPM)


@pytest.mark.parametrize("branch", ["main", "prod-beta", "fix/mine", "dependabot/pip/x", "dependabot/npm_and_yarn/ui/../../../main", "x/dependabot/npm_and_yarn/ui/y"])
def test_only_dependabots_own_branches_are_written_to(world, updated, branch):
    refs = git(world.hub, "for-each-ref")
    with pytest.raises(updated.stop, match="not a branch that Dependabot made"):
        updated(branch=branch, sha=world.head("main"))
    assert git(world.hub, "for-each-ref") == refs


def test_a_strange_build_is_refused_here_too(world, updated, tmp_path):
    (tmp_path / "built" / "assets" / "app.js").unlink(), (tmp_path / "built" / "assets" / "app.js").symlink_to("/etc/passwd")
    before = world.head(NPM)
    with pytest.raises(updated.stop, match="doesn't belong there"):
        updated()
    assert world.head(NPM) == before


# ---------------------------------------------------------------- the way back is closed
def guard(world, head, base="main"):
    git(world.dev, "fetch", "-q", "origin")
    world.monkeypatch.chdir(world.dev)
    git(world.dev, "fetch", "-q", "--prune", "origin")
    return load("keep_beta_out").check(git(world.hub, "rev-parse", base), git(world.hub, "rev-parse", head), ask=world.records)


def test_a_stable_feature_goes_forward_and_beta_does_not_come_back(world):
    beta_work = world.commit("commercial/thing", {"beta_only.py": "beta\n"}, start="origin/prod-beta")
    git(world.dev, "push", "-q", "origin", f"{beta_work}:prod-beta")
    world.commit("feat/for-everyone", {"feature.py": "useful\n"}, start="origin/main")
    assert guard(world, "feat/for-everyone") == []
    git(world.dev, "push", "-q", "origin", "origin/feat/for-everyone:main")
    world.run(), world.merge_pull()
    assert world.show("prod-beta", "feature.py") == "useful" and world.show("prod-beta", "beta_only.py") == "beta"
    assert "beta_only.py" not in git(world.hub, "ls-tree", "--name-only", "main")
    assert not world.has("main", beta_work)


def test_the_whole_beta_is_refused(world):
    world.commit("prod-beta", {"beta_only.py": "beta\n"})
    assert len(guard(world, "prod-beta")) == 2


def test_a_branch_made_from_beta_is_refused(world):
    world.commit("prod-beta", {"beta_only.py": "beta\n"})
    world.commit("fix/small", {"shared.py": "fixed\n"}, start="origin/prod-beta")
    assert guard(world, "fix/small")


def test_a_copied_beta_file_is_refused_even_without_its_commit(world):
    world.commit("prod-beta", {"beta_only.py": "beta\n"})
    world.commit("fix/copy", {"beta_only.py": "beta, copied by hand\n"}, start="origin/main")
    assert guard(world, "fix/copy") == ["file(s) that exist only on the beta branches: beta_only.py"]


CODE = "".join(f"value_number_{n} = compute_the_total_for(customer={n})\n" for n in range(4))


def test_beta_code_copied_into_a_file_both_have_is_refused(world):
    world.commit("prod-beta", {"app.py": "one\ntwo\nthree\n" + CODE})
    world.commit("fix/copied", {"app.py": "one\ntwo\nthree\n# mine\n" + CODE}, start="origin/main")
    assert ["Shared-with-beta" in p for p in guard(world, "fix/copied")] == [True]
    world.commit("fix/both", {"app.py": "one\ntwo\nthree\n" + CODE}, "Fix the totals\n\nShared-with-beta: the normal app has the same bug", start="origin/main")
    assert guard(world, "fix/both") == [], "said on purpose, in the commit"


def test_a_cherry_pick_is_refused_too(world):
    picked = world.commit("prod-beta", {"app.py": "one\ntwo\nthree\n" + CODE})
    git(world.dev, "checkout", "-q", "-B", "fix/picked", "origin/main"), git(world.dev, "cherry-pick", picked), git(world.dev, "push", "-q", "origin", "fix/picked")
    assert guard(world, "fix/picked")


def test_commercial_branches_that_are_not_merged_yet_count_as_well(world):
    world.commit("commercial/open", {"unmerged.py": "beta\n"}, start="origin/prod-beta")
    world.commit("fix/from-open", {"x.py": "x\n"}, start="origin/commercial/open")
    world.commit("fix/copy-open", {"unmerged.py": "copied\n"}, start="origin/main")
    assert len(guard(world, "fix/from-open")) == 2 and guard(world, "fix/copy-open")


# --- a commercial branch that is built on a pull request into main
PLUGIN = "".join(f"shared_step_{n} = something_that_main_will_have(step={n})\n" for n in range(5))


def take(world, commit, branch="commercial/paid", text="use it"):
    """That branch merges the commit. A new branch starts from prod-beta."""
    git(world.dev, "fetch", "-q", "origin")
    known = git(world.dev, "ls-remote", "--heads", "origin", branch)
    git(world.dev, "checkout", "-q", "-B", branch, f"origin/{branch if known else 'prod-beta'}"), git(world.dev, "merge", "-q", "--no-ff", "-m", text, commit)
    git(world.dev, "push", "-q", "origin", branch)
    return git(world.dev, "rev-parse", "HEAD")


@pytest.fixture
def stacked(world):
    """feat/shared goes to main. commercial/paid starts from prod-beta, merges it, and adds its own work, also to the same file."""
    world.commit("prod-beta", {"beta_only.py": "beta\n"})
    world.shared = world.commit("feat/shared", {"plugin.py": PLUGIN}, start="origin/main")
    world.pull = world.opens("feat/shared")
    take(world, world.shared)
    world.commit("commercial/paid", {"paid.py": "paid\n", "plugin.py": PLUGIN + CODE})
    return world


def say(world, text, branch="commercial/paid"):
    git(world.dev, "fetch", "-q", "origin"), git(world.dev, "checkout", "-q", "-B", branch, f"origin/{branch}")
    git(world.dev, "commit", "-q", "--allow-empty", "-m", text), git(world.dev, "push", "-q", "origin", branch)


def beta(problems):
    """What is wrong, and why a claim didn't count."""
    return [p for p in problems if "says it is built on" not in p], " ".join(p for p in problems if "says it is built on" in p)


def test_work_that_a_commercial_branch_is_built_on_can_go_to_main(stacked):
    assert len(guard(stacked, "feat/shared")) == 2, "not without a word"
    say(stacked, f"Notes\n\nBuilt-on: {stacked.shared}")
    assert guard(stacked, "feat/shared") == []
    stacked.commit("feat/shared", {"plugin.py": PLUGIN + "more = 1\n"}, "goes on after the merge")
    assert guard(stacked, "feat/shared") == []


def test_a_newer_commit_of_the_same_pull_request_can_be_taken_later(stacked):
    newer = stacked.commit("feat/shared", {"later.py": "shared\n"})
    take(stacked, newer, text=f"Again\n\nBuilt-on: {newer}")
    assert guard(stacked, "feat/shared") == []


def test_what_the_commercial_branch_adds_itself_stays_out(stacked):
    say(stacked, f"Built-on: {stacked.shared}")
    assert len(guard(stacked, "commercial/paid")) == 2, "the branch itself"
    stacked.commit("fix/on-top", {"x.py": "x\n"}, start="origin/commercial/paid")
    assert guard(stacked, "fix/on-top")
    stacked.commit("fix/copy", {"paid.py": "copied\n"}, start="origin/main")
    assert guard(stacked, "fix/copy") == ["file(s) that exist only on the beta branches: paid.py"]
    stacked.commit("feat/shared", {"plugin.py": PLUGIN + CODE})
    assert ["Shared-with-beta" in p for p in guard(stacked, "feat/shared")] == [True], "its lines, brought back into the shared file"


@pytest.mark.parametrize("where", ["feat/shared", "main", "prod-beta"])
def test_only_the_commercial_branch_can_say_what_it_is_built_on(stacked, where):
    say(stacked, f"Built-on: {stacked.shared}", where)
    assert guard(stacked, "feat/shared"), "the pull request can't excuse itself, and nobody else can do it for the branch"


def test_a_word_that_came_with_the_merged_work_is_not_the_branchs_own(stacked):
    say(stacked, f"Built-on: {stacked.shared}", "feat/shared")
    take(stacked, stacked.head("feat/shared"))
    assert len(guard(stacked, "feat/shared")) == 2


def test_on_prod_beta_the_word_counts_for_nothing(stacked):
    """The work goes to main first, then prod-beta gets it from there."""
    say(stacked, f"Built-on: {stacked.shared}")
    git(stacked.dev, "push", "-q", "origin", "commercial/paid:prod-beta"), git(stacked.dev, "push", "-q", "origin", "--delete", "commercial/paid")
    assert len(guard(stacked, "feat/shared")) == 2


@pytest.mark.parametrize("text", ["Built-on: {short}", "Built-on: feat/shared", "It is Built-on: {full}", "Built-on: {full} or so", "Built-on: " + "0" * 40, "built-on: {full}"])
def test_a_half_said_word_counts_for_nothing(stacked, text):
    say(stacked, text.format(full=stacked.shared, short=stacked.shared[:12]))
    assert guard(stacked, "feat/shared")


# What GitHub's records have to show. Being merged in is no proof: a beta side branch is merged in as well.
@pytest.mark.parametrize("pull", [None, {"base": {"ref": "prod-beta", "repo": {"id": 1}}}, {"base": {"ref": "commercial/paid", "repo": {"id": 1}}}, {"state": "closed"},
                                  {"head": {"ref": "feat/shared", "repo": {"id": 2}}}, {"head": {"ref": "feat/shared", "repo": None}}],
                         ids=["none", "into beta", "into commercial", "closed", "from a fork", "from a deleted fork"])
def test_without_a_real_pull_request_into_main_the_word_proves_nothing(stacked, pull):
    stacked.pull.update(pull) if pull else stacked.towards.clear()
    say(stacked, f"Built-on: {stacked.shared}")
    problems, why = beta(guard(stacked, "feat/shared"))
    assert len(problems) == 2 and "no pull request into main has it" in why


def test_a_merged_pull_request_is_proof_too(stacked):
    """Squashed, so main has the work and not the commits, and the branch is gone. Only what is left of them counts as beta work."""
    say(stacked, f"Built-on: {stacked.shared}")
    stacked.commit("feat/next", {"next.py": "x\n"}, start=stacked.shared)
    stacked.pull.update(state="closed", merged_at=stacked.clock(1), last=stacked.shared)
    git(stacked.dev, "push", "-q", "origin", "--delete", "feat/shared")
    assert guard(stacked, "feat/next") == []


@pytest.mark.parametrize("event", [None, "base_ref_changed", "automatic_base_change_succeeded", "reopened"])
def test_a_pull_request_that_came_after_the_beta_is_no_origin(stacked, event):
    """A side branch with an ordinary name, made for the beta. Someone points it at main later, or by accident."""
    if event:
        stacked.pull["events"] = [{"event": "labeled", "created_at": stacked.clock(-3)}, {"event": event, "created_at": stacked.clock(1)}]
    else:
        stacked.pull["created_at"] = stacked.clock(1)
    say(stacked, f"Built-on: {stacked.shared}")
    problems, why = beta(guard(stacked, "feat/shared"))
    assert len(problems) == 2 and f"a beta branch had {stacked.shared[:12]} before #500" in why


def test_in_the_same_second_is_not_before(stacked):
    """GitHub's log has whole seconds, so nobody can tell which was first."""
    stacked.pull["created_at"] = next(p["timestamp"] for p in stacked.records("activity")[::-1] if p["ref"] == "refs/heads/commercial/paid")
    say(stacked, f"Built-on: {stacked.shared}")
    assert len(beta(guard(stacked, "feat/shared"))[0]) == 2


def test_a_beta_branchs_own_pull_request_into_main_is_none(stacked):
    early = stacked.commit("commercial/early", {"early.py": "beta\n"}, start="origin/main")
    stacked.opens("commercial/early")
    take(stacked, early, text=f"Take it\n\nBuilt-on: {early}")
    problems, why = beta(guard(stacked, "commercial/early"))
    assert len(problems) == 2 and "no pull request into main has it" in why


@pytest.mark.parametrize("home", ["commercial/early", "hold/early", "prod-beta"])
def test_work_that_was_beta_first_cannot_get_a_clean_name(stacked, home):
    """Pushed under a beta name once. The branch is gone since, the same commit has an ordinary name and a pull request, and the dates in
    a commit say what its author wants."""
    git(stacked.dev, "checkout", "-q", "--detach", "origin/main"), (stacked.dev / "secret.py").write_text("beta\n"), git(stacked.dev, "add", "-A")
    git(stacked.dev, "-c", "user.name=T", "commit", "-qm", "early", "--date=2020-01-01T00:00:00Z")
    early, before = git(stacked.dev, "rev-parse", "HEAD"), stacked.head("prod-beta")
    git(stacked.dev, "push", "-q", "-f", "origin", f"{early}:refs/heads/{home}")
    git(stacked.dev, "push", "-q", "-f", "origin", f"{before if home == 'prod-beta' else ''}:refs/heads/{home}")
    git(stacked.dev, "push", "-q", "origin", f"{early}:refs/heads/feat/clean"), stacked.opens("feat/clean")
    take(stacked, early, text=f"Take it\n\nBuilt-on: {early}")
    problems, why = beta(guard(stacked, "feat/clean"))
    assert len(problems) == 2 and "a beta branch had" in why


def test_beta_work_inside_the_named_commit_is_found(stacked):
    """The pull request is real and was there first, but it had merged another beta branch by mistake."""
    other = stacked.commit("commercial/other", {"other.py": "beta\n"}, start="origin/main")
    leak = take(stacked, other, "feat/shared")
    git(stacked.dev, "push", "-q", "origin", "--delete", "commercial/other")
    take(stacked, leak, text=f"Take it\n\nBuilt-on: {leak}")
    problems, why = beta(guard(stacked, "feat/shared"))
    assert problems and f"a beta branch had {other[:12]}" in why


def test_commits_made_on_the_commercial_branch_cannot_be_named(world):
    """Also not on one that started from main, where nothing of prod-beta gives it away."""
    own = world.commit("commercial/early", {"paid.py": "paid\n"}, start="origin/main")
    world.commit("fix/leak", {"x.py": "x\n"}, start=own), world.opens("fix/leak")
    say(world, f"Built-on: {own}", "commercial/early")
    problems, why = beta(guard(world, "fix/leak"))
    assert len(problems) == 2 and "not merged into this branch" in why


def test_beta_work_that_was_merged_in_cannot_be_excused(stacked):
    """Named on one branch, but another beta branch has it too, so it is that one's."""
    other = stacked.commit("commercial/other", {"other.py": "beta\n"}, start="origin/main")
    take(stacked, other, text=f"Take it\n\nBuilt-on: {other}")
    stacked.commit("fix/leak", {"x.py": "x\n"}, start=other), stacked.opens("fix/leak")
    assert len(beta(guard(stacked, "fix/leak"))[0]) == 2
    git(stacked.dev, "push", "-q", "origin", "--delete", "commercial/other")
    assert len(beta(guard(stacked, "fix/leak"))[0]) == 2, "the branch is gone, and what GitHub logged is not"
    git(stacked.dev, "push", "-q", "origin", f"{other}:prod-beta", "--force")
    assert len(beta(guard(stacked, "fix/leak"))[0]) == 2, "nor if it is on prod-beta by then"


def test_every_commercial_branch_speaks_for_itself(stacked):
    """commercial/more is built on commercial/paid."""
    say(stacked, f"Built-on: {stacked.shared}")
    paid = stacked.head("commercial/paid")
    take(stacked, paid, "commercial/more")
    assert len(guard(stacked, "feat/shared")) == 2, "it has the work too, and says nothing"
    say(stacked, f"Built-on: {stacked.shared}", "commercial/more")
    assert guard(stacked, "feat/shared") == []
    say(stacked, f"Built-on: {paid}", "commercial/more")
    stacked.commit("fix/leak", {"x.py": "x\n"}, start=paid), stacked.opens("fix/leak")
    problems, why = beta(guard(stacked, "fix/leak"))
    assert len(problems) == 2 and paid[:12] in why, "what the other commercial branch made is not main's"


def test_a_copy_is_not_excused_because_the_pull_request_was_merged_back(stacked):
    """Written on the commercial branch, copied into the pull request as a new commit, and that merged and named: a real origin, for a copy."""
    copy = stacked.commit("feat/shared", {"paid.py": "paid\n", "plugin.py": PLUGIN + CODE})
    take(stacked, copy, text=f"Again\n\nBuilt-on: {copy}")
    assert guard(stacked, "feat/shared") == ["file(s) that exist only on the beta branches: paid.py"]
    git(stacked.dev, "checkout", "-q", "-B", "feat/shared", "origin/feat/shared"), git(stacked.dev, "rm", "-q", "paid.py"), git(stacked.dev, "commit", "-qm", "only the lines")
    git(stacked.dev, "push", "-q", "origin", "feat/shared")
    take(stacked, stacked.head("feat/shared"), text=f"Again\n\nBuilt-on: {stacked.head('feat/shared')}")
    assert ["lines first written on the beta branches" in p for p in guard(stacked, "feat/shared")] == [True]


def test_moving_shared_lines_around_doesnt_make_them_beta_work(stacked):
    stacked.commit("commercial/paid", {"plugin.py": CODE, "moved.py": PLUGIN}, "another file for it")
    say(stacked, f"Built-on: {stacked.shared}")
    assert guard(stacked, "feat/shared") == []


@pytest.mark.parametrize("ask, word", [
    (lambda w, path: (_ for _ in ()).throw(subprocess.CalledProcessError(1, "gh")), "CalledProcessError"),
    (lambda w, path: (_ for _ in ()).throw(subprocess.TimeoutExpired("gh", 120)), "TimeoutExpired"),
    (lambda w, path: (_ for _ in ()).throw(FileNotFoundError("gh")), "FileNotFoundError"),
    (lambda w, path: [{"message": "something new"}], "KeyError"),
    (lambda w, path: [], "doesn't go back to the start"),
    (lambda w, path: w.records(path)[:-1] if path.startswith("activity") else w.records(path), "doesn't go back to the start"),
    (lambda w, path: [e for e in w.records(path) if not str(e.get("ref")).startswith("refs/heads/commercial/")], "a beta branch had"),
    (lambda w, path: [e for e in w.records(path) if e.get("ref") != "refs/heads/feat/shared"], "a beta branch had"),
], ids=["error", "no answer", "no gh", "another shape", "empty", "cut off", "beta push not logged yet", "own push not logged yet"])
def test_when_github_cannot_tell_nothing_is_excused(stacked, monkeypatch, ask, word):
    say(stacked, f"Built-on: {stacked.shared}")
    assert guard(stacked, "feat/shared") == []
    monkeypatch.setattr(stacked, "records", lambda path, w=stacked, real=stacked.records: ask(type("W", (), {"records": staticmethod(real)}), path))
    problems, why = beta(guard(stacked, "feat/shared"))
    assert len(problems) == 2 and word in why
    stacked.commit("feat/other", {"other.py": "x\n"}, start="origin/main")
    assert guard(stacked, "feat/other") == [], "and nobody else has to wait for it"


def test_a_beta_commit_that_is_gone_leaves_the_question_open(stacked, tmp_path):
    """Rewritten since, so nobody can look what it had. A fresh copy, because the maintainer's still has it."""
    lost = stacked.commit("commercial/redone", {"lost.py": "beta\n"}, start="origin/prod-beta")
    git(stacked.dev, "push", "-q", "origin", "--delete", "commercial/redone")
    newer = stacked.commit("feat/shared", {"later.py": "shared\n"})
    take(stacked, newer, text=f"Again\n\nBuilt-on: {newer}")
    assert guard(stacked, "feat/shared") == []
    git(stacked.hub, "config", "uploadpack.allowAnySHA1InWant", "true")
    for cleaned in (False, True):  # at first GitHub still gives it on request
        stacked.monkeypatch.chdir(tmp_path), shutil.rmtree(tmp_path / "fresh", ignore_errors=True)
        subprocess.run(["git", "clone", "-q", f"file://{stacked.hub}", str(tmp_path / "fresh")], check=True, capture_output=True)
        stacked.monkeypatch.chdir(tmp_path / "fresh")
        problems, why = beta(load("keep_beta_out").check(stacked.head("main"), stacked.head("feat/shared"), ask=stacked.records))
        assert len(problems) == (2 if cleaned else 0) and ("commercial/redone once had " + lost[:12] + ", which is gone" in why) is cleaned
        git(stacked.hub, "gc", "-q", "--prune=now")


def test_the_guard_asks_github_with_a_key_that_can_only_read():
    job = re.search(r"^  beta-stays-out:\n(?:    .*\n|\n)+", workflow("tests.yml"), re.M)[0]
    assert re.search(r"^    permissions:.*\n((?:      .*\n)+)", job, re.M)[1].split() == ["contents:", "read", "pull-requests:", "read"]
    assert "GH_TOKEN: ${{ github.token }}" in job and "persist-credentials: false" in job


def test_a_few_equal_lines_are_a_coincidence(world):
    world.commit("prod-beta", {"app.py": "one\ntwo\nthree\n" + CODE})
    world.commit("fix/chance", {"app.py": "one\ntwo\nthree\n" + "".join(CODE.splitlines(True)[:2])}, start="origin/main")
    assert guard(world, "fix/chance") == []


def test_lines_that_main_already_has_are_not_beta_work(world):
    world.commit("main", {"old.py": CODE})
    world.commit("prod-beta", {"app.py": "one\ntwo\nthree\n" + CODE})
    world.commit("fix/again", {"shared.py": "x\n" + CODE}, start="origin/main")
    assert guard(world, "fix/again") == []


def test_a_file_removed_from_main_is_not_beta_work(world):
    world.commit("prod-beta", {"beta_only.py": "beta\n"})
    git(world.dev, "checkout", "-q", "main"), git(world.dev, "rm", "-q", "shared.py"), git(world.dev, "commit", "-qm", "gone"), git(world.dev, "push", "-q", "origin", "main")
    world.commit("fix/back", {"shared.py": "back\n"}, start="origin/main")
    assert guard(world, "fix/back") == []


# ---------------------------------------------------------------- the judge that a pull request cannot change
@pytest.fixture
def judge(world):
    """Opens pull requests and asks the real script, with real Git, what it thinks. Returns the status for that target."""
    gate = load("trusted_gate")
    world.monkeypatch.setattr(gate.proof, "gh", world.gh)
    for name, value in {"GITHUB_SERVER_URL": "https://example.invalid", "GITHUB_RUN_ID": "1"}.items():
        world.monkeypatch.setenv(name, value)

    def ask(number):
        git(world.dev, "fetch", "-q", "--prune", "origin"), world.monkeypatch.chdir(world.dev)
        world.statuses.clear()
        gate.judge(number)
        pull = world.pulls[number - 1]
        assert set(world.statuses) == {(world.head(pull["head"]), gate.context(pull["base"]))}
        return world.statuses[(world.head(pull["head"]), gate.context(pull["base"]))]
    return ask


def opened(world, branch, files, base="main", start=None):
    world.commit(branch, files, start=start or f"origin/{base}")
    return world.gh("POST", "pulls", {"head": branch, "base": base, "title": "x", "body": "x"})["number"], world.head(branch)


APP_FILE = {"jobwatcher/ranking.py": "x = 1\n"}
APP_JOBS = jobs.needs("jobwatcher/ranking.py")


def test_the_judge_wants_what_main_says_this_change_needs(world, judge):
    number, sha = opened(world, "fix/app", APP_FILE)
    assert judge(number)[0] == "pending", "nothing ran yet"
    world.ran(sha, "pull_request", title="#1 into main: x", chosen=jobs.QUICK)
    assert judge(number) == ("failure", "Green, but 4 of the jobs that this needs did not pass, such as test (windows-latest, 3.12): skipped"), \
        "the pull request's own copy chose less"
    world.ran(sha, "pull_request", title="#1 into main: x", chosen=APP_JOBS)
    assert judge(number) == ("success", "Everything needed passed on exactly these files")
    world.ran(sha, "pull_request", title="#1 into main: x", chosen=APP_JOBS, conclusion="failure", bad=["browser"])
    assert judge(number) == ("failure", "The tests ended with: failure"), "the newest one decides"
    world.ran(sha, "pull_request", title="#1 into main: x", chosen=APP_JOBS, conclusion=None)
    assert judge(number)[0] == "pending", "a re-run is going"


@pytest.mark.parametrize("run", [
    {"event": "workflow_dispatch", "title": "Only Linux, started by hand", "chosen": jobs.LEAN},
    {"event": "pull_request", "title": "#2 into main: another pull request with the same commit"},
    {"event": "pull_request", "title": "#1 into prod-beta: before its target was changed"},
    {"event": "pull_request", "title": "a title (#1 into main: x)"}, {"event": "pull_request", "title": "#11 into main: x"},
    {"event": "push", "title": "#1 into main: x"}, {"event": "schedule"},
    {"event": "pull_request", "title": "#1 into main: x", "workflow": "fake.yml"},
    {"event": "pull_request", "title": "#1 into main: x", "conclusion": "action_required", "jobs": {}}])
def test_a_green_run_of_something_else_is_no_pass(world, judge, run):
    number, sha = opened(world, "fix/app", APP_FILE)
    world.ran(sha, **run)
    assert judge(number)[0] != "success"
    world.ran(sha, "pull_request", title="#1 into main: x", chosen=APP_JOBS, conclusion="failure", bad=["browser"], run_started_at="2026-01-01T00:00:00Z")
    assert judge(number)[0] == "failure", "and it doesn't cover up a red one"


def test_a_full_run_by_hand_counts_only_for_exactly_what_will_be_merged(world, judge):
    number, sha = opened(world, "fix/app", APP_FILE)
    world.ran(sha, "workflow_dispatch", title="Everything, started by hand")
    assert judge(number)[0] == "success"
    world.commit("main", {"shared.py": "newer\n"})
    assert judge(number)[0] == "pending", "it tested the branch by itself, and the merge would be something else now"
    world.ran(sha, "pull_request", title="#1 into main: x", chosen=APP_JOBS)
    assert judge(number) == ("success", "Everything needed passed, but its target has moved on since. Update the branch first")


def test_one_commit_for_two_targets_gets_two_answers(world, judge):
    first, sha = opened(world, "fix/both", APP_FILE)
    second = world.gh("POST", "pulls", {"head": "fix/both", "base": "prod-beta", "title": "x", "body": "x"})["number"]
    world.ran(sha, "pull_request", title=f"#{second} into prod-beta: x", chosen=APP_JOBS)
    assert judge(second)[0] == "success" and judge(first)[0] == "pending"
    gate = load("trusted_gate")
    assert (gate.context("main"), gate.context("prod-beta")) == ("trusted-gate", "trusted-gate (prod-beta)")


def test_beta_work_that_is_pointed_at_main_loses_its_pass(world, judge):
    world.commit("prod-beta", {"beta_only.py": "beta\n"})
    number, sha = opened(world, "commercial/thing", APP_FILE, base="prod-beta")
    world.ran(sha, "pull_request", title="#1 into prod-beta: x", chosen=APP_JOBS)
    assert judge(number)[0] == "success"
    world.pulls[0]["base"] = "main"
    assert judge(number) == ("failure", "Beta work in a pull request into main")


@pytest.mark.parametrize("files", [{"docs/a.md": "words\n"}, {"ui/src/App.tsx": "x\n"}])
def test_a_sync_has_to_have_run_everything(world, judge, files):
    world.commit("main", files)
    world.run()
    sha = world.head(SYNC)
    world.runs.clear()
    world.ran(sha, "pull_request", SYNC, "#1 into prod-beta: Sync", chosen=jobs.QUICK | {"frontend", "browser"})
    assert judge(1)[0] == "failure"
    world.ran(sha, "workflow_dispatch", SYNC, "Everything, started by hand")
    world.ran(sha, "pull_request", SYNC, "#1 into prod-beta: Sync", conclusion="failure", jobs={})
    assert judge(1)[0] == "success", "the newest one only waits for approval"
    world.ran(sha, "pull_request", SYNC, "#1 into prod-beta: Sync", chosen=jobs.LEAN)
    assert judge(1) == ("success", "Everything needed passed on exactly these files"), "approved after the full run: only the Linux part again"


def test_a_branch_from_before_a_change_to_the_checks_is_not_blamed_for_it(world, judge):
    number, sha = opened(world, "fix/app", APP_FILE)
    world.commit("main", {".github/workflows/tests.yml": "name: tests\n# better\n"})
    world.ran(sha, "pull_request", title="#1 into main: x", chosen=APP_JOBS)
    assert judge(number)[0] == "success"
    number, sha = opened(world, "fix/sneaky", {**APP_FILE, ".github/workflows/tests.yml": "name: tests\n# always green\n"})
    world.ran(sha, "pull_request", title="#2 into main: x")
    assert judge(number)[0] == "failure"


def test_a_conflict_is_not_a_pass(world, judge):
    number, sha = opened(world, "fix/app", {"app.py": "mine\n"})
    world.commit("main", {"app.py": "theirs\n"})
    world.ran(sha, "pull_request", title="#1 into main: x")
    assert judge(number) == ("failure", "It conflicts with its target")


@pytest.mark.parametrize("ends, says", [("success", "success"), ("failure", "failure"), (None, "pending")])
def test_a_sync_is_judged_when_its_tests_are_done(world, judge, ends, says):
    world.commit("main", {"shared.py": "2\n"})
    assert world.run() == {"pull": "1"}
    gate, clock, asked = load("trusted_gate"), iter(range(0, 100_000, 30)), []
    world.monkeypatch.setattr(gate.proof, "gh", world.gh)
    world.monkeypatch.setattr(gate.time, "monotonic", lambda: next(clock))

    def later(seconds):
        asked.append(seconds)
        if len(asked) == 5 and ends:
            world.runs[-1].update({"status": "completed", "conclusion": ends})
    world.monkeypatch.setattr(gate.time, "sleep", later)
    gate.wait("1", 40)
    assert len(asked) == (5 if ends else 79), "not longer than it takes, and not forever"
    assert world.statuses == {}, "waiting decides nothing"
    assert judge(1)[0] == says


def test_with_the_sync_app_nothing_has_to_wait(world):
    world.monkeypatch.setenv("SYNC_APP", "true")
    world.commit("main", {"shared.py": "2\n"})
    clock = iter(range(0, 100_000, 30))
    world.monkeypatch.setattr(world.sync.time, "monotonic", lambda: next(clock))
    with pytest.raises(world.sync.Stop):
        world.run()
    world.ran(world.head(SYNC), "pull_request", SYNC, "#1 into prod-beta: Sync", conclusion=None)
    assert "pull" not in world.run(), "trusted-gate.yml hears of those tests by itself"


def test_the_verdict_says_no_to_everything_but_a_clean_pass():
    verdict = load("trusted_gate").verdict
    green = ("success", "url")
    assert verdict(green, True, "tree", [], [])[0] == verdict(green, False, "tree", [], [])[0] == "success"
    assert verdict(("pending", "why"), True, "tree", [], ["beta"])[0] == "failure", "no need to wait for the tests"
    for state in ("failure", "pending"):
        assert verdict((state, "why"), True, "tree", [], []) == (state, "why")
    assert verdict(green, True, None, [], [])[0] == verdict(green, True, "tree", ["x.yml"], [])[0] == verdict(green, True, "tree", [], ["beta"])[0] == "failure"


def test_a_change_to_the_checks_is_noticed_and_a_sync_is_not(world, monkeypatch):
    gate_script = load("trusted_gate")
    monkeypatch.chdir(world.dev)
    world.commit("prod-beta", {".github/workflows/tests.yml": "name: tests\n# beta\n"})
    world.commit("fix/plain", {"x.py": "x\n"}, start="origin/main")
    world.commit("fix/sneaky", {".github/workflows/tests.yml": "name: tests\n# always green\n"}, start="origin/main")
    world.commit("fix/gone", {"y.py": "y\n"}, start="origin/main")
    git(world.dev, "rm", "-q", ".github/workflows/tests.yml"), git(world.dev, "commit", "-qm", "no tests"), git(world.dev, "push", "-q", "origin", "fix/gone")
    look = lambda head, base="main": gate_script.changed_gate(f"origin/{head}", f"origin/{base}", "origin/main")  # noqa: E731
    assert look("fix/plain") == [] and look("fix/sneaky") == look("fix/gone") == [".github/workflows/tests.yml"]
    world.commit("main", {".github/workflows/tests.yml": "name: tests\n# better\n"})
    git(world.dev, "fetch", "-q", "origin"), git(world.dev, "checkout", "-q", "-B", "sync/x", "origin/prod-beta")
    subprocess.run(["git", "-C", str(world.dev), "merge", "-q", "-X", "theirs", "-m", "sync", "origin/main"], check=True, capture_output=True)
    git(world.dev, "checkout", "-q", "origin/main", "--", ".github/workflows/tests.yml"), git(world.dev, "commit", "-q", "--amend", "--no-edit"), git(world.dev, "push", "-q", "origin", "sync/x")
    assert look("sync/x", "prod-beta") == [], "main's reviewed version arriving on beta"


def test_ordinary_work_passes_after_many_syncs(world):
    for n in range(3):
        world.commit("prod-beta", {f"beta{n}.py": "b\n"}), world.commit("main", {f"stable{n}.py": "s\n"})
        world.run(), world.merge_pull()
    world.commit("fix/next", {"stable0.py": "changed\n", "new.py": "n\n"}, start="origin/main")
    assert guard(world, "fix/next") == []


# ---------------------------------------------------------------- the workflows themselves
def workflow(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def test_only_main_can_publish_a_release():
    release = workflow("release.yml")
    assert "branches: [main]" in release and "github.event.workflow_run.head_branch == 'main'" in release and "event == 'push'" in release
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        writes = re.findall(r"^ *contents: write", text, re.M)
        assert bool(writes) is (path.name in ("release.yml", "sync-prod-beta.yml", "rebuild-interface.yml")), path.name
        assert "pull_request_target" not in text, path.name


def test_a_release_is_never_stopped_halfway():
    """Stopped between the tag and its release, it would need repair by hand. A run without anything to publish isn't in the queue."""
    head, job = workflow("release.yml").split("\njobs:\n")
    assert "concurrency:" not in head and "    concurrency:\n      group: release\n      cancel-in-progress: false\n" in job


def test_a_run_by_hand_cannot_cancel_the_run_a_release_waits_for():
    assert "\n  group: tests-${{ github.event_name }}-${{ inputs.full }}-" in workflow("tests.yml")


def test_the_workflow_of_the_tests_can_be_the_same_on_both_branches():
    """prod-beta runs the tests as the normal app. With that line only there, every sync of a changed tests.yml would be a version
    that no branch has, and GitHub refuses to let the built-in token push one. So main has the line too, word for word."""
    assert ('\nenv:\n  PATHFINDER_TEST_AS_STABLE: "1"  # prod-beta only: see jobwatcher/channel.py. '
            "tests/test_beta_identity.py tests the beta.\n\nconcurrency:\n") in workflow("tests.yml")
    readers = [p.name for p in (ROOT / "jobwatcher").glob("*.py") if "PATHFINDER_TEST_AS_STABLE" in p.read_text(encoding="utf-8")]
    assert readers in ([], ["channel.py"]), "and on main nothing reads it"


def test_no_installer_is_built_from_prod_beta():
    text = workflow("windows-candidates.yml")
    assert "\non:\n  workflow_call:\n  workflow_dispatch:\n" in text and "if: github.ref_name != 'prod-beta'" in text
    for target in ("prod-beta", "commercial/account"):  # tests.yml calls it, and only for main
        for file in ("packaging/pathfinder.spec", "something-new"):
            assert not {"package", "update-windows"} & jobs.choose("pull_request", files=[file], target=target)
    for event, ref, full in (("push", "refs/heads/main", False), ("push", "refs/heads/prod-beta", False), ("workflow_dispatch", f"refs/heads/{SYNC}", True)):
        assert not {"package", "update-windows"} & jobs.choose(event, ref, full)


def test_the_judge_runs_from_main_with_few_rights():
    text = workflow("trusted-gate.yml")
    assert "workflow_run:" in text and "\npermissions: {}\n" in text and "ref: main" in text and "contents: read" in text
    assert "github.ref == 'refs/heads/main'" in text, "also when it is started by hand"
    assert "head_sha" not in text and "head_ref" not in text and "secrets." not in text


def test_the_interface_is_built_where_nothing_can_be_written():
    sync = workflow("sync-prod-beta.yml")
    part = {name: text for name, text in re.findall(r"^  (\w+):\n((?:    .*\n|\n|  #.*\n)+)", sync.split("\njobs:\n")[1], re.M)}
    assert list(part) == ["sync", "build", "finish", "judge"]
    rights = {name: re.findall(r"^      ([\w-]+): (read|write)", text.split("permissions:\n")[1].split("steps:")[0], re.M) for name, text in part.items()}
    assert rights["build"] == [("contents", "read")] and "contents: write" not in part["judge"]
    assert rights["finish"] == rights["sync"] and [n for n, text in part.items() if "npm" in re.sub("#.*", "", text)] == ["build"]
    assert "persist-credentials: false" in part["build"] and "secrets." not in part["build"] and "package-manager-cache: false" in part["build"]
    assert "npm ci --ignore-scripts" in part["build"] and "cache:" not in part["build"].replace("package-manager-cache:", "")
    for name in ("sync", "finish"):  # the app's token gets no more than the work needs, and can't push a new version of a workflow
        assert re.findall(r"permission-([\w-]+): (\w+)", part[name]) == [("contents", "write"), ("pull-requests", "write"), ("issues", "write"), ("actions", "read")]
        assert "      group: sync-prod-beta\n      cancel-in-progress: false" in part[name]


def test_the_rebuild_for_dependabot_runs_nothing_it_was_given():
    text, tests = workflow("rebuild-interface.yml"), workflow("tests.yml")
    code = re.sub(r"#.*", "", text)
    assert "\npermissions: {}\n" in text and "ref: main" in text and "npm " not in code and "secrets." not in code
    assert re.findall(r"^      ([\w-]+): (read|write)", code, re.M) == [("contents", "write"), ("actions", "read")]
    for condition in ("event == 'pull_request'", "conclusion == 'failure'", "actor.login == 'dependabot[bot]'", "triggering_actor.login == 'dependabot[bot]'",
                      "head_repository.full_name == github.repository"):
        assert f"github.event.workflow_run.{condition}" in text, condition
    assert "startsWith(github.event.workflow_run.head_branch, 'dependabot/npm_and_yarn/ui/')" in text
    # The build comes from the job that only reads, and both sides call it by the ui/ it was made from.
    frontend = tests.split("\n  frontend:\n")[1].split("\n  browser:\n")[0]
    assert "name: interface-${{ steps.ui.outputs.hash }}" in frontend and "name: interface-${{ steps.ask.outputs.ui }}" in text and "HEAD:ui" in frontend
    assert "write" not in tests.split("\njobs:\n")[0].split("permissions:")[1].split("concurrency")[0] and "permissions:" not in frontend


def test_no_job_that_can_write_runs_packages_or_uses_a_cache():
    """In every workflow. A package can do what its job can do, and a cache could have been filled by one."""
    jobs_that_write = []
    for path in WORKFLOWS.glob("*.yml"):
        head, body = re.sub(r"(^|\s)#.*", "", path.read_text(encoding="utf-8")).split("\njobs:", 1)
        assert "write" not in head.partition("permissions:")[2], f"{path.name}: every job says for itself what it may do"
        for name, job in re.findall(r"^  ([\w-]+):\n((?:    .*\n|[ ]*\n)+)", body + "\n", re.M):
            if re.search(r"^      [\w-]+: write\b|write-all", job, re.M):
                jobs_that_write.append(f"{path.stem}/{name}")
                assert not re.search(r"\b(npm|npx|pip|pipx|uv|yarn|pnpm)\b|setup-node|cache", job), f"{path.name}, {name}"
    assert sorted(jobs_that_write) == ["rebuild-interface/rebuild", "release/release", "sync-prod-beta/finish", "sync-prod-beta/judge", "sync-prod-beta/sync", "trusted-gate/judge"]


def test_the_sync_can_only_go_one_way():
    sync, script = workflow("sync-prod-beta.yml"), (SCRIPTS / "sync_prod_beta.py").read_text(encoding="utf-8")
    assert "github.ref == 'refs/heads/main'" in sync and "cancel-in-progress: false" in sync and "\npermissions: {}\n" in sync
    # It can write, so it starts only after main's own push passed: not for a pull request, a fork's main, or a failed run
    assert "    workflows: [tests]\n    types: [completed]\n    branches: [main]\n" in sync and "\n  push:" not in sync
    for condition in ("conclusion == 'success'", "event == 'push'", "head_branch == 'main'", "head_repository.full_name == github.repository"):
        assert f"github.event.workflow_run.{condition}" in sync, condition
    assert 'SOURCE, TARGET = "main", "prod-beta"' in script
    assert re.findall(r'git\("push"[^)]*\)', script) == ['git("push", "origin", f"{commit}:refs/heads/{BRANCH}", check=False)']
    assert not re.search(r"--force\b(?!\", tree)|force-with-lease|/merge\"|auto.?merge\(|release create|git tag", script)


def test_actions_are_pinned():
    for path in WORKFLOWS.glob("*.yml"):
        for use in re.findall(r"\buses: (?!\./)(\S+)", path.read_text(encoding="utf-8")):  # ./ is this repository, at the same commit
            assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", use), (path.name, use)


@pytest.mark.parametrize("kind", ["git", "download"])
def test_an_update_check_never_offers_the_beta(tmp_path, monkeypatch, kind):
    """A prod-beta far ahead of main is not offered to the copies that people have, whether they follow main or its releases."""
    monkeypatch.syspath_prepend(str(ROOT))
    from jobwatcher import updates
    assert "JOBWATCHER_UPDATE_BRANCH" in os.environ or updates.BRANCH == "main"
    world, mine = World(tmp_path, monkeypatch), tmp_path / "mine"
    asked = []

    def github(path, **kw):
        asked.append(path)
        if path.endswith("/releases/latest"):
            return {"tag_name": "v9.0.0"}
        if "/compare/" in path:
            return {"status": "ahead", "ahead_by": 1, "commits": []}
        sha = world.head("main")
        return {"sha": sha, "commit": {"tree": {"sha": "a" * 40}, "committer": {"date": "2026-12-22T00:00:00Z"}}}

    def release():  # what is on main now is the newest release
        git(world.dev, "tag", "-f", "v9.0.0", world.head("main")), git(world.dev, "push", "-qf", "origin", "v9.0.0")
    if kind == "git":
        subprocess.run(["git", "clone", "-q", str(world.hub), str(mine)], check=True, capture_output=True)
        monkeypatch.setattr(updates, "_official_origin", lambda url: url == str(world.hub))
    else:
        mine.mkdir()
        (mine / ".jobwatcher-version").write_text(json.dumps({"commit": world.head("main")}))
    monkeypatch.setattr(updates, "ROOT", mine)
    monkeypatch.setattr(updates, "_github", github)
    release()
    beta = world.commit("prod-beta", {"beta_only.py": "beta\n"})
    info = updates.check("1.0.0", force=True)
    assert updates.kind() == kind and info["problem"] is None and info["newer"] is False
    main = world.commit("main", {"shared.py": "2\n"})
    release()
    info = updates.check("1.0.0", force=True)
    assert info["can_update"] and info["target"] == main
    assert beta[:7] not in json.dumps(info) and not [path for path in asked if "beta" in path]
