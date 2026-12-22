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
        self.commit("main", {"app.py": "one\ntwo\nthree\n", "shared.py": "x\n"})
        git(self.dev, "push", "-q", "origin", "main:prod-beta")
        self.pulls, self.issues, self.dispatched, self.calls, self.checks_start, self.during = [], [], [], [], True, None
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
    assert guard(world, "fix/copy") == ["file(s) that exist only on prod-beta: beta_only.py"]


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


def test_no_installer_is_built_from_prod_beta():
    text = workflow("windows-candidates.yml")
    assert "pull_request:\n    branches: [main]" in text and "if: github.ref_name != 'prod-beta'" in text


def test_the_sync_can_only_go_one_way():
    sync, script = workflow("sync-prod-beta.yml"), (SCRIPTS / "sync_prod_beta.py").read_text(encoding="utf-8")
    assert "github.ref == 'refs/heads/main'" in sync and "cancel-in-progress: false" in sync and "\npermissions: {}\n" in sync
    assert 'SOURCE, TARGET = "main", "prod-beta"' in script
    assert re.findall(r'git\("push"[^)]*\)', script) == ['git("push", "origin", f"{commit}:refs/heads/{BRANCH}", check=False)']
    assert not re.search(r"--force\b(?!\", tree)|force-with-lease|/merge\"|auto.?merge\(|release create|git tag", script)


def test_actions_are_pinned():
    for path in WORKFLOWS.glob("*.yml"):
        for use in re.findall(r"uses: (\S+)", path.read_text(encoding="utf-8")):
            assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", use), (path.name, use)


@pytest.mark.parametrize("kind", ["git", "zip"])
def test_an_update_check_never_offers_the_beta(tmp_path, monkeypatch, kind):
    """Copies that people have today follow main. A prod-beta far ahead of it is not offered to them."""
    monkeypatch.syspath_prepend(str(ROOT))
    from jobwatcher import updates
    assert "JOBWATCHER_UPDATE_BRANCH" in os.environ or updates.BRANCH == "main"
    world, mine = World(tmp_path, monkeypatch), tmp_path / "mine"
    subprocess.run(["git", "clone", "-q", str(world.hub), str(mine)], check=True, capture_output=True)
    beta = world.commit("prod-beta", {"beta_only.py": "beta\n"})
    monkeypatch.setattr(updates, "ROOT", mine)
    monkeypatch.setattr(updates, "BRANCH", "main")
    if kind == "git":
        monkeypatch.setattr(updates, "_official_origin", lambda url: url == str(world.hub))
        info = updates._check_git()
        assert info["newer"] is False and info["target"] is None
        main = world.commit("main", {"shared.py": "2\n"})
        assert updates._check_git()["target"] == main
    else:
        main, asked = world.head("main"), []

        def github(path, **kw):
            asked.append(path)
            return {"sha": main, "commit": {"tree": {"sha": "a" * 40}, "committer": {"date": "2026-12-22T00:00:00Z"}}}
        monkeypatch.setattr(updates, "_github", github)
        monkeypatch.setattr(updates, "_local_version", lambda: {"commit": main})
        info = updates._check_download()
        assert info["newer"] is False and asked == [f"repos/{updates.REPO}/commits/main"]
    assert beta[:7] not in json.dumps(info)
