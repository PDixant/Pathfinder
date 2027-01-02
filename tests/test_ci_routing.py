"""Which jobs a change starts: .github/scripts/choose_jobs.py, and that tests.yml and the rules still fit each other."""
import ast
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".github" / "scripts" / "choose_jobs.py"
WORKFLOW = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
SPEC = importlib.util.spec_from_file_location("choose_jobs", SCRIPT)
jobs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(jobs)
pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="this only runs on GitHub's Linux machines")


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True).stdout


def tracked():
    if not (ROOT / ".git").exists():
        pytest.skip("Requires a Git checkout")
    return [path for path in git(ROOT, "ls-files", "-z").split("\0") if path]


def pull(*files, target="main", **more):
    """What a pull request with these files starts, in a few words: systems for the Python tests, then the other jobs."""
    said = jobs.outputs(jobs.choose("pull_request", "refs/pull/1/merge", files=files, target=target, **more))
    rows = {name: json.loads(said[name]) for name in ("test_matrix", "upgrade_matrix", "install_matrix")}
    words = [f"{row['os'][0]}{row['python']}" for row in rows["test_matrix"]] + [name for name in ("frontend", "browser", "tray", "package", "update") if said[name] == "true"]
    for name in ("upgrade", "install"):
        count = len(rows[f"{name}_matrix"])
        assert said[name] == ("true" if count else "false")
        words += [f"{name}:{count}"] if count else []
    return " ".join(words)


LINUX, DESKTOP = "u3.10 u3.12", "u3.10 u3.12 w3.10 w3.12"
FULL = f"{DESKTOP} m3.10 m3.12 frontend browser tray package update upgrade:6 install:3"


@pytest.mark.parametrize("files, expected", [
    (["docs/GUIDE.md"], "u3.12"),
    (["README.md", "docs/screenshots/new.png"], "u3.12"),
    (["docs/design/ujas/tokens/ujas.resolved.json"], DESKTOP),  # run 50991682012: a checksum that only failed on Windows
    (["ui/src/App.tsx", "jobwatcher/ui_dist/assets/app.js"], "u3.12 frontend browser"),
    (["ui/package-lock.json"], "u3.12 frontend browser"),
    (["jobwatcher/ranking.py"], f"{DESKTOP} browser upgrade:2"),
    (["config.toml"], f"{DESKTOP} browser upgrade:2"),
    (["ui/src/App.tsx", "config.toml"], f"{DESKTOP} frontend browser upgrade:2"),  # used to skip the Python tests
    (["tests/test_units.py"], DESKTOP),
    (["tests/browser_gate.py"], f"{LINUX} browser"),
    (["jobwatcher/base.py"], f"{DESKTOP} browser package update upgrade:2"),
    (["jobwatcher/tray/windows.py"], f"{DESKTOP} browser tray package upgrade:6 install:3"),
    (["jobwatcher/updates.py"], f"{DESKTOP} browser update upgrade:6"),
    (["jobwatcher/store.py"], f"{DESKTOP} browser upgrade:6"),
    (["install/install.py"], f"{DESKTOP} browser tray upgrade:6 install:3"),
    (["Install Pathfinder.bat"], f"{DESKTOP} browser tray upgrade:6 install:3"),  # used to test only Linux, or nothing
    (["requirements-app.txt"], f"{DESKTOP} browser tray upgrade:6 install:3"),  # the Windows installer doesn't read it
    (["pyproject.toml", "requirements-app.txt"], f"{DESKTOP} browser tray package update upgrade:6 install:3"),
    (["jobwatcher/__init__.py", "CHANGELOG.md"], f"{DESKTOP} browser tray package update upgrade:6 install:3"),
    (["packaging/pathfinder.iss"], f"{DESKTOP} package update"),
    (["jobwatcher/assets/update_trust.json"], f"{DESKTOP} browser tray package update upgrade:6 install:3"),
    ([".github/workflows/packaged-update.yml"], "u3.12 update"),
    ([".github/workflows/windows-candidates.yml"], "u3.12 package"),
    ([".github/workflows/release.yml"], "u3.12"),
    ([".github/workflows/something-new.yml"], "u3.12"),
    ([".github/dependabot.yml"], "u3.12"),
    ([".github/workflows/tests.yml"], FULL),
    ([".github/scripts/choose_jobs.py"], FULL),
    (["something/new.txt"], FULL),
    (["docs/GUIDE.md", "something-new"], FULL),
    (["docsnew/x.md"], FULL),  # a folder's rule needs the whole name
    (["app.py.orig"], FULL),
    ([], FULL),
])
def test_what_a_pull_request_starts(files, expected):
    assert pull(*files) == expected


@pytest.mark.parametrize("files", [["docs/GUIDE.md"], ["ui/src/App.tsx"], ["docs/GUIDE.md", "jobwatcher/ranking.py"], []])
def test_a_sync_runs_everything_whatever_changed(files):
    stable_only = " package update"  # never an installer or a stable build from prod-beta
    everything = FULL.replace(stable_only, "")
    assert pull(*files, target="prod-beta", brings_main=True) == everything
    assert pull(*files, target="prod-beta") == pull(*files).replace(" package", "").replace(" update", "")
    assert pull(*files, brings_main=True) == pull(*files), "main into main is no sync"
    assert jobs.choose("pull_request", files=files, target="prod-beta", brings_main=True, proven=True) == jobs.LEAN


@pytest.mark.parametrize("event, ref, full, expected", [
    ("push", "refs/heads/main", False, jobs.EVERYTHING),
    ("push", "refs/heads/prod-beta", False, jobs.EVERYTHING),
    ("workflow_dispatch", "refs/heads/sync/main-to-prod-beta-auto", True, jobs.EVERYTHING),  # what the sync asks for
    ("workflow_dispatch", "refs/heads/prod-beta", True, jobs.EVERYTHING),
    ("workflow_dispatch", "refs/heads/main", False, jobs.LEAN),
    ("schedule", "refs/heads/main", False, jobs.EVERYTHING),
    ("merge_group", "refs/heads/gh-readonly-queue/main/pr-1", False, jobs.EVERYTHING),
    ("", "", False, jobs.EVERYTHING),
])
def test_what_other_runs_start(event, ref, full, expected):
    assert jobs.choose(event, ref, full) == expected


def test_the_packaged_update_is_tried_only_where_a_stable_copy_can_be_built():
    """prod-beta's spec refuses the stable build, so a run there would fail every sync."""
    assert "update" in pull("jobwatcher/packaged.py").split()
    for target in ("prod-beta", "commercial/account"):
        assert "update" not in pull("jobwatcher/packaged.py", target=target).split()
    for event, ref, full in (("push", "refs/heads/prod-beta", False), ("workflow_dispatch", "refs/heads/sync/main-to-prod-beta-auto", True)):
        assert jobs.outputs(jobs.choose(event, ref, full))["update"] == "false"


def test_lean_is_linux_and_everything_is_everything():
    said = jobs.outputs(jobs.LEAN)
    systems = {row["os"] for name in ("test_matrix", "upgrade_matrix", "install_matrix") for row in json.loads(said[name])}
    assert systems == {"ubuntu-latest"} and said["tray"] == "false" and said["browser"] == said["frontend"] == "true"
    said = jobs.outputs(jobs.EVERYTHING)
    assert [len(json.loads(said[name])) for name in ("test_matrix", "upgrade_matrix", "install_matrix")] == [6, 6, 3]
    assert {row["os"] for row in json.loads(said["test_matrix"])} == {"ubuntu-latest", "windows-latest", "macos-latest"}


# ---------------------------------------------------------------- the rules and the repository
def test_every_file_has_a_rule_and_every_rule_has_a_file():
    files = tracked()
    assert [path for path in files if jobs.needs(path) == jobs.UNKNOWN] == [".github/scripts/choose_jobs.py", ".github/workflows/tests.yml"]
    first = {next(rule for rule, _ in jobs.RULES if path == rule or (rule.endswith("/") and path.startswith(rule))) for path in files}
    assert [rule for rule, _ in jobs.RULES if rule not in first] == [], "a rule that never applies, or that an earlier one hides"


def test_every_rule_runs_the_python_tests_and_names_real_jobs():
    for rule, wanted in jobs.RULES:
        assert "ubuntu-3.12" in wanted and wanted <= jobs.UNKNOWN, rule


def blocks():
    parts = re.split(r"^  ([\w-]+):$", WORKFLOW.split("\njobs:\n", 1)[1], flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def test_the_names_are_the_ones_that_github_shows():
    """proof.py looks for jobs by name. GitHub makes the names from the job, and the values of its matrix in this order."""
    text, names = blocks(), jobs.names(jobs.UNKNOWN)
    assert {re.sub(r" [(/].*", "", name) for name in names} == set(text) and len(names) == len(set(names)) == 28
    assert not re.search(r"^    name:", "".join(text.values()), re.M), "a job with its own name"
    assert "upgrade-from-published (windows-latest, git)" in names and list(jobs.UPGRADES["upgrade-windows-git"]) == ["os", "variant"]
    assert "test (macos-latest, 3.10)" in names and list(jobs.TESTS["macos-3.10"]) == ["os", "python"]
    assert '        os: [windows-latest, macos-latest]\n        python: ["3.10", "3.12"]\n' in text["tray-native"]
    called = (ROOT / ".github" / "workflows" / "windows-candidates.yml").read_text(encoding="utf-8").split("\njobs:\n")[1]
    assert re.findall(r"^  ([\w-]+):$", called, re.M) == ["candidate"]
    called = (ROOT / ".github" / "workflows" / "packaged-update.yml").read_text(encoding="utf-8").split("\njobs:\n")[1]
    assert re.findall(r"^  ([\w-]+):$", called, re.M) == ["windows"] and "packaged-update / windows" in names


def test_the_name_of_a_run_starts_with_its_pull_request_and_target():
    """proof.py reads it from the start, because the end is a title that anyone can write."""
    assert "format('#{0} into {1}: {2}', github.event.pull_request.number, github.base_ref, github.event.pull_request.title)" in WORKFLOW
    assert "(inputs.full && 'Everything, started by hand' || 'Only Linux, started by hand')" in WORKFLOW


def test_a_change_to_a_file_that_a_job_uses_starts_that_job():
    """Read from tests.yml itself, so a job that starts using another file has to get a rule for it."""
    files, found = tracked(), {}
    for job, text in blocks().items():
        key = re.search(r"if: needs\.changes\.outputs\.(\w+) == 'true'", text)
        if key:
            for called in re.findall(r"^    uses: \./(\S+)$", text, re.M):  # the steps are in that file
                text += f" {called}\n" + (ROOT / called).read_text(encoding="utf-8")
            text = re.sub(r"^\s*#.*$", "", text, flags=re.M)
            used = [path for path in files if re.search(rf"(?<![\w./-]){re.escape(path)}(?![\w/-])", text)]
            found[job] = used
            for path in used:
                assert jobs.outputs(jobs.needs(path))[key[1]] == "true", (job, path)
    assert {job: bool(used) for job, used in found.items()} == dict.fromkeys(
        ("tray-native", "upgrade-from-published", "frontend", "browser", "source-install", "windows-candidate", "packaged-update"), True)


def test_what_the_native_tray_tests_use_starts_them():
    tree = ast.parse((ROOT / "tests" / "test_tray_native.py").read_text(encoding="utf-8"))
    used = {name.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module == "jobwatcher" for name in node.names}
    assert used == {"desktop", "tray"}
    for name in used:
        path = f"jobwatcher/{name}.py"
        assert "tray" in jobs.needs(path if (ROOT / path).exists() else f"jobwatcher/{name}/__init__.py")


def test_full_suite_and_minimum_python_compatibility():
    text = blocks()["test"]
    core, dev = text.split("- run: pip install -r requirements-dev.txt", 1)
    assert "if: matrix.os == 'ubuntu-latest' && matrix.python == '3.12'\n" in core
    suite = "python -m pytest -v --tb=short --durations=30 tests\n"
    assert suite in core and "pypdf" in (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    compat, full = dev.split("- name: Tests (full dev dependencies)", 1)
    assert "if: matrix.python != '3.10'\n" in full and suite in full
    assert "if: matrix.python == '3.10'\n" in compat
    assert "python -m compileall -q jobwatcher app.py outreach.py &&" in compat
    targets = {line.strip() for line in compat.splitlines() if line.strip().startswith("tests/")}
    assert "python -m pytest" in compat and {
        "tests/test_module_contracts.py", "tests/test_pipeline_integration.py",
        "tests/test_gap.py::test_empty_resume_pdf_state",
        "tests/test_units.py::test_a_resume_pdf_that_cant_be_read_says_so",
    } <= targets
    for target in targets:
        path, _, case = target.partition("::")
        assert (ROOT / path).is_file()
        if case:
            assert f"def {case}(" in (ROOT / path).read_text(encoding="utf-8")


def test_the_windows_candidate_packs_files_that_exist():
    """The installer is not built for every change to these, so a moved one has to be noticed here."""
    spec = (ROOT / "packaging" / "pathfinder.spec").read_text(encoding="utf-8")
    names = re.search(r'for name in \(([^)]+)\)', spec)[1]
    packed = re.findall(r'"([^"]+)"', names)
    assert len(packed) == 6 and all((ROOT / name).is_file() for name in packed)
    loose = [path for path in tracked() if path.startswith("jobwatcher/") and not path.endswith(".py") and not path.startswith(("jobwatcher/ui_dist/", "jobwatcher/assets/"))]
    assert loose == [], "the spec packs only these two folders and the Python files"
    for module in re.findall(r'"(outreach|job_watcher)"', spec):
        assert "package" in jobs.needs(f"{module}.py")
    assert "from jobwatcher.desktop import main" in (ROOT / "packaging" / "launch.py").read_text(encoding="utf-8") and "package" in jobs.needs("jobwatcher/desktop.py")


def test_the_lists_of_packages_are_the_same():
    """pyproject.toml is what the Windows installer, the source install and the updater read, and the tests install the other lists.
    A package that is only in one of them would be there in every test and missing in the app."""
    try:
        import tomllib
    except ImportError:
        pytest.skip("Python 3.12 checks this")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    same = lambda line: re.sub(r"[\s'\"]", "", line).lower()  # noqa: E731
    def listed(name):
        lines = [line.split("#")[0].strip() for line in (ROOT / name).read_text(encoding="utf-8").splitlines()]
        return {same(line) for line in lines if line and not line.startswith("-r")}
    assert listed("requirements.txt") == set(map(same, project["dependencies"]))
    groups = project["optional-dependencies"]
    for name in ("app", "extras"):
        assert listed(f"requirements-{name}.txt") == set(map(same, groups[name])), name
    declared = [same(p) for packages in (project["dependencies"], *groups.values()) for p in packages]
    # The tests may also need something that only one build of the app has. It is still declared, in that group.
    assert set(map(same, groups["dev"])) <= listed("requirements-dev.txt") <= set(declared), "development"
    limits = {}
    for package in declared:
        name = re.match(r"[\w-]+", package)[0]
        assert limits.setdefault(name, package) == package, "one limit for a package, wherever it is listed"
        # Dependabot leaves such a line alone in pyproject.toml, but not in requirements.txt, so its pull request could never pass.
        assert "<" not in package.partition(";")[2], f"{package}: write the marker without <"


# ---------------------------------------------------------------- asking Git what changed
@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "Test"), git(tmp_path, "config", "user.email", "test@example.invalid")
    for name, text in {"docs/a.md": "words\n" * 20, "jobwatcher/ranking.py": "x = 1\n" * 20, "ui/src/App.tsx": "x\n"}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    git(tmp_path, "add", "-A"), git(tmp_path, "commit", "-qm", "start")
    git(tmp_path, "switch", "-qc", "work")
    return tmp_path


def commit(repo):
    git(repo, "add", "-A"), git(repo, "commit", "-qm", "change", "--allow-empty")


@pytest.fixture
def beta(repo):
    """prod-beta with work of its own, and main that has moved on. origin/ is what the checkout in tests.yml has."""
    git(repo, "switch", "-qc", "prod-beta", "main"), (repo / "beta.md").write_text("beta\n"), commit(repo)
    git(repo, "switch", "-q", "main"), (repo / "docs" / "a.md").write_text("new words\n"), commit(repo)
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    return repo


def for_beta(repo, monkeypatch, proven=False):
    monkeypatch.chdir(repo)
    sha = lambda name: git(repo, "rev-parse", name).strip()  # noqa: E731
    return jobs.for_pull("prod-beta", sha("prod-beta"), sha("HEAD"), lambda: proven)[0]


@pytest.mark.parametrize("name", ["sync/main-to-prod-beta-auto", "someone/any-name"])
def test_a_sync_is_known_by_its_commits(beta, monkeypatch, name):
    git(beta, "switch", "-qc", name, "prod-beta"), git(beta, "merge", "-q", "--no-ff", "-m", "sync", "main")
    assert git(beta, "diff", "--name-only", "prod-beta", "HEAD").split() == ["docs/a.md"], "only words, and still everything"
    assert for_beta(beta, monkeypatch) == jobs.EVERYTHING
    assert for_beta(beta, monkeypatch, proven=True) == jobs.LEAN
    (beta / "ui" / "src" / "App.tsx").write_text("beta\n"), commit(beta)
    git(beta, "switch", "-q", "prod-beta"), (beta / "beta.md").write_text("more\n"), commit(beta), git(beta, "switch", "-q", name)
    assert for_beta(beta, monkeypatch, proven=True) == jobs.EVERYTHING, "prod-beta moved on: what passed isn't what would be merged"


def test_a_branch_that_is_only_called_sync_is_not_one(beta, monkeypatch):
    git(beta, "switch", "-qc", "sync/main-to-prod-beta-auto", "prod-beta"), (beta / "docs" / "a.md").write_text("x\n"), commit(beta)
    assert for_beta(beta, monkeypatch, proven=True) == jobs.QUICK


def test_beta_work_that_took_main_along_runs_everything_too(beta, monkeypatch):
    git(beta, "switch", "-qc", "commercial/x", "prod-beta"), (beta / "docs" / "b.md").write_text("x\n"), commit(beta)
    assert for_beta(beta, monkeypatch) == jobs.QUICK
    git(beta, "merge", "-q", "--no-ff", "-m", "main", "main")
    assert for_beta(beta, monkeypatch) == jobs.EVERYTHING


def test_without_main_to_compare_with_nothing_is_chosen(beta, monkeypatch):
    git(beta, "switch", "-qc", "sync/x", "prod-beta"), git(beta, "merge", "-q", "--no-ff", "-m", "sync", "main")
    git(beta, "update-ref", "-d", "refs/remotes/origin/main")
    with pytest.raises(SystemExit, match="can't be chosen"):
        for_beta(beta, monkeypatch)


def test_a_merge_into_beta_is_only_repeated_work_when_it_changed_nothing(beta, monkeypatch):
    monkeypatch.chdir(beta)
    sha = lambda name: git(beta, "rev-parse", name).strip()  # noqa: E731
    git(beta, "switch", "-qc", "sync/x", "prod-beta"), git(beta, "merge", "-q", "--no-ff", "-m", "sync", "main")
    git(beta, "switch", "-q", "prod-beta"), git(beta, "merge", "-q", "--no-ff", "-m", "Merge", "sync/x")
    assert jobs.merged_unchanged("HEAD") == sha("sync/x")
    git(beta, "switch", "-qc", "commercial/a"), (beta / "a.md").write_text("a\n"), commit(beta)
    git(beta, "switch", "-q", "prod-beta"), (beta / "b.md").write_text("b\n"), commit(beta)
    assert jobs.merged_unchanged("HEAD") is None, "a commit straight on the branch, or a squash"
    git(beta, "merge", "-q", "--no-ff", "-m", "Merge", "commercial/a")
    assert jobs.merged_unchanged("HEAD") is None, "prod-beta had moved on, so nobody tested this mix"
    git(beta, "switch", "-qc", "commercial/c"), (beta / "c.md").write_text("c\n"), commit(beta)
    git(beta, "switch", "-q", "prod-beta"), (beta / "c.md").write_text("c\n"), commit(beta), git(beta, "commit", "-q", "--amend", "-m", "the same by hand")
    git(beta, "merge", "-q", "--no-ff", "-m", "Merge", "commercial/c")
    assert len(git(beta, "rev-list", "--parents", "-n1", "HEAD").split()) == 3 and git(beta, "diff", "HEAD", "commercial/c") == ""
    assert jobs.merged_unchanged("HEAD") is None, "the same files, but its tests ran before they were"


@pytest.mark.parametrize("answer, expected", [(("success", "url"), "false"), (("failure", "why"), "true"), (("pending", "why"), "true"), (OSError("GitHub is down"), "true")])
def test_a_push_to_beta_runs_everything_without_proof(beta, monkeypatch, tmp_path, answer, expected):
    git(beta, "switch", "-qc", "sync/x", "prod-beta"), git(beta, "merge", "-q", "--no-ff", "-m", "sync", "main")
    git(beta, "switch", "-q", "prod-beta"), git(beta, "merge", "-q", "--no-ff", "-m", "Merge", "sync/x")
    asked, out = [], tmp_path / "said"

    class Proof:
        gh = None

        @staticmethod
        def tested(gh, sha, chosen, target, exact):
            asked.append((sha, chosen, target, exact))
            if isinstance(answer, Exception):
                raise answer
            return answer
    monkeypatch.setitem(sys.modules, "proof", Proof)
    monkeypatch.chdir(beta)
    for name, value in {"EVENT": "push", "REF": "refs/heads/prod-beta", "FULL": "", "GITHUB_OUTPUT": str(out)}.items():
        monkeypatch.setenv(name, value)
    jobs.main([])
    assert dict(line.split("=", 1) for line in out.read_text().splitlines())["tray"] == expected
    assert asked == [(git(beta, "rev-parse", "sync/x").strip(), jobs.EVERYTHING, "prod-beta", True)]


def ask(repo, base="main", head="HEAD", **env):
    out = repo.parent / "output"
    out.unlink(missing_ok=True)
    sha = lambda name: git(repo, "rev-parse", name).strip() if name in ("main", "HEAD") else name  # noqa: E731
    done = subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, capture_output=True, text=True, encoding="utf-8", env={
        **os.environ, "EVENT": "pull_request", "TARGET": "main", "REF": "refs/pull/1/merge", "FULL": "", "BASE": sha(base), "HEAD": sha(head), "GITHUB_OUTPUT": str(out), **env})
    return done, dict(line.split("=", 1) for line in out.read_text().splitlines()) if out.exists() else {}


def test_a_moved_file_counts_under_both_names(repo):
    git(repo, "mv", "jobwatcher/ranking.py", "docs/ranking.md"), commit(repo)
    done, said = ask(repo)
    assert "'jobwatcher/ranking.py'" in done.stdout and "'docs/ranking.md'" in done.stdout and said["browser"] == "true"


def test_a_deleted_file_counts(repo):
    git(repo, "rm", "-q", "ui/src/App.tsx"), commit(repo)
    assert ask(repo)[1]["frontend"] == "true"


def test_changes_that_are_already_on_the_target_do_not_count(repo):
    (repo / "docs" / "a.md").write_text("other words\n"), commit(repo)
    git(repo, "switch", "-q", "main"), (repo / "ui" / "src" / "App.tsx").write_text("y\n"), commit(repo)
    git(repo, "switch", "-q", "work")
    assert ask(repo)[1]["frontend"] == "false"
    git(repo, "merge", "-q", "-m", "merge", "main")
    assert ask(repo)[1]["frontend"] == "false", "also after the target was merged in"


def test_strange_file_names_stay_names(repo):
    """A line break can't add an output or start a workflow command, and the file still gets its rule."""
    (repo / "docs" / "x\nfrontend=true\n::error::é.md").write_text("x"), commit(repo)
    done, said = ask(repo)
    assert said["frontend"] == "false" and json.loads(said["test_matrix"]) == [{"os": "ubuntu-latest", "python": "3.12"}]
    assert not [line for line in done.stdout.splitlines() if line.startswith("::")]


def test_a_pull_request_without_changes_gets_everything(repo):
    commit(repo)
    assert len(json.loads(ask(repo)[1]["test_matrix"])) == 6


@pytest.mark.parametrize("commits", [{"base": ""}, {"head": ""}, {"base": "f" * 40}, {"head": "e" * 40}, {"base": "main; echo"}, {"base": "--help"}])
def test_when_git_cannot_say_nothing_is_chosen(repo, commits):
    done, said = ask(repo, **commits)
    assert done.returncode and said == {} and "can't be chosen" in done.stderr


def test_histories_without_a_common_start_are_an_error(repo):
    git(repo, "switch", "-q", "--orphan", "other"), (repo / "x").write_text("x"), commit(repo)
    done, said = ask(repo)
    assert done.returncode and said == {}


def test_a_run_by_hand_means_what_its_box_says(repo):
    said = {full: ask(repo, base="", head="", EVENT="workflow_dispatch", FULL=full)[1] for full in ("true", "false", "")}
    assert len(json.loads(said["true"]["test_matrix"])) == 6 and said["true"]["tray"] == "true"
    assert said["false"] == said[""] and "windows" not in json.dumps(said["false"]) and "macos" not in json.dumps(said["false"])
