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
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="these scripts only run on GitHub's Linux machines")


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True).stdout.strip()


class World:
    """A GitHub repository (bare), a maintainer's copy, and the copy the workflow checks out."""
    def __init__(self, tmp, monkeypatch):
        self.hub, self.dev, self.runner = tmp / "hub.git", tmp / "dev", tmp / "runner"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.hub)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.hub), str(self.dev)], check=True, capture_output=True)
        self.identity(self.dev)
        self.commit("main", {"app.py": "one\ntwo\nthree\n", "shared.py": "x\n", ".github/workflows/tests.yml": "name: tests\n"})
        git(self.dev, "push", "-q", "origin", "main:prod-beta")
        self.pulls, self.issues, self.dispatched, self.calls, self.checks_start, self.during, self.started = [], [], [], [], True, None, []
        self.sync = load("sync_prod_beta")
        monkeypatch.setenv("GITHUB_REPOSITORY", "PDixant/Pathfinder")
        monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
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

    def run(self, **kw):
        self.monkeypatch.chdir(self.hub)
        shutil.rmtree(self.runner, ignore_errors=True)
        subprocess.run(["git", "clone", "-q", str(self.hub), str(self.runner)], check=True, capture_output=True)
        self.identity(self.runner)
        self.monkeypatch.chdir(self.runner)
        self.sync.sync(**kw)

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
        if path.startswith("pulls/"):
            self.pulls[int(path.split("/")[1]) - 1].update(body)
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
        if "/runs?" in path:
            sha = path.split("head_sha=")[1]
            return {"workflow_runs": [{"html_url": "https://example.invalid/run"}] if self.checks_start and any(s == sha for _, s in self.dispatched) else []}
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


def test_every_set_of_checks_that_beta_has_is_started(world):
    world.commit("prod-beta", {".github/workflows/extension.yml": "name: extension\n"})
    world.commit("main", {"shared.py": "2\n"})
    world.run()
    assert world.started == ["tests.yml", "extension.yml"]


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


# ---------------------------------------------------------------- the way back is closed
def guard(world, head, base="main"):
    git(world.dev, "fetch", "-q", "origin")
    world.monkeypatch.chdir(world.dev)
    git(world.dev, "fetch", "-q", "--prune", "origin")
    return load("keep_beta_out").check(git(world.hub, "rev-parse", base), git(world.hub, "rev-parse", head))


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
def judged(run=None, check=None, gate=(), beta=(), pull="a"):
    sys.path.insert(0, str(SCRIPTS))
    try:
        gate_script = load("trusted_gate")
    finally:
        sys.path.remove(str(SCRIPTS))
    run = {"head_sha": "a", "path": ".github/workflows/tests.yml", "conclusion": "success", "check_suite_id": 7, **(run or {})}
    good = {"name": "all-checks", "conclusion": "success", "app": {"slug": "github-actions"}, "check_suite": {"id": 7}}
    checks = [good] if check is None else [{**good, **c} for c in check]
    out = gate_script.verdict(run, {"head": {"sha": pull}}, checks, list(gate), list(beta))
    return out and out[0]


def test_the_judge():
    assert judged() == "success"
    assert judged(pull="b") is None, "an older commit is not judged"
    assert judged(run={"conclusion": "cancelled"}) == judged(run={"conclusion": "failure"}) == judged(run={"conclusion": None}) == "failure"
    assert judged(run={"path": ".github/workflows/fake.yml"}) == "failure", "another workflow with the same name"
    assert judged(check=[]) == "failure", "all-checks never ran"
    assert judged(check=[{"conclusion": "skipped"}]) == "failure"
    assert judged(check=[{"check_suite": {"id": 8}}]) == "failure", "a check from another run"
    assert judged(check=[{"app": {"slug": "someone-else"}}]) == "failure"
    assert judged(gate=[".github/workflows/tests.yml"]) == judged(beta=["x"]) == "failure"


def test_a_change_to_the_checks_is_noticed_and_a_sync_is_not(world, monkeypatch):
    sys.path.insert(0, str(SCRIPTS))
    gate_script = load("trusted_gate")
    sys.path.remove(str(SCRIPTS))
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
        assert bool(writes) is (path.name in ("release.yml", "sync-prod-beta.yml")), path.name
        assert "pull_request_target" not in text, path.name


def test_a_release_is_never_stopped_halfway():
    """Stopped between the tag and its release, it would need repair by hand. A run without anything to publish isn't in the queue."""
    head, job = workflow("release.yml").split("\njobs:\n")
    assert "concurrency:" not in head and "    concurrency:\n      group: release\n      cancel-in-progress: false\n" in job


def test_a_run_by_hand_cannot_cancel_the_run_a_release_waits_for():
    assert "\n  group: tests-${{ github.event_name }}-" in workflow("tests.yml")


def test_no_installer_is_built_from_prod_beta():
    text = workflow("windows-candidates.yml")
    assert "\non:\n  workflow_call:\n  workflow_dispatch:\n" in text and "if: github.ref_name != 'prod-beta'" in text
    jobs = load("choose_jobs")
    for target in ("prod-beta", "commercial/account"):  # tests.yml calls it, and only for main
        assert "package" not in jobs.choose("pull_request", files=["packaging/pathfinder.spec"], target=target)
        assert "package" not in jobs.choose("pull_request", files=["something-new"], target=target)
    for event, ref, full in (("push", "refs/heads/main", False), ("push", "refs/heads/prod-beta", False), ("workflow_dispatch", f"refs/heads/{SYNC}", True)):
        assert "package" not in jobs.choose(event, ref, full)


def test_the_judge_runs_from_main_with_few_rights():
    text = workflow("trusted-gate.yml")
    assert "workflow_run:" in text and "\npermissions: {}\n" in text and "ref: main" in text and "contents: read" in text
    assert "head_sha" not in text and "head_ref" not in text and "secrets." not in text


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
