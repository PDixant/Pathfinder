"""The Update button: a clone pulls from GitHub, a downloaded folder copies GitHub's files over its own."""
import hashlib
import io
import json
import shutil
from pathlib import Path
import subprocess as sp
import sys
import zipfile

import pytest

from jobwatcher import updates
from jobwatcher.config import find_git


def apply_current(**kwargs):
    return updates.apply(reviewed=updates.check("0.6.0", force=True), **kwargs)


def release(monkeypatch, hub):
    """GitHub's API for the releases of this repository: its newest tag, unless a test says otherwise."""
    state = {"tag": None}

    def answer(path, *, required=False):
        tag = state["tag"] or sp.run(["git", "-C", str(hub), "tag", "--sort=-v:refname"], capture_output=True, text=True).stdout.split("\n")[0]
        if path.endswith("/releases/latest"):
            return {"tag_name": tag, "draft": False, "prerelease": False, **state.get("extra", {})}
        if "/commits/tags/" in path:
            sha = state.get("sha") or _git(hub, "rev-parse", path.rsplit("/", 1)[1] + "^{commit}")
            return {"sha": sha, "commit": {"tree": {"sha": _git(hub, "rev-parse", sha + "^{tree}")}}}
        if "/compare/" in path:
            a, b = path.rsplit("/", 1)[1].split("...")
            ahead, behind = (int(_git(hub, "rev-list", "--count", r)) for r in (f"{a}..{b}", f"{b}..{a}"))
            return {"status": "diverged" if ahead and behind else "ahead" if ahead else "behind" if behind else "identical"}
        return None
    monkeypatch.setattr(updates, "_github", answer)
    return state


def _tag(maintainer, name=None):
    """Publish what the maintainer has now as the next release."""
    n = len(_git(maintainer, "tag").split())
    _git(maintainer, "tag", "-a", name or f"v1.0.{n}", "-m", "release")
    _git(maintainer, "push", "-q", "origin", "--tags")


def _git(folder, *args):
    return sp.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A bare repository standing in for GitHub, the user's clone of it, and the maintainer's clone."""
    if not find_git():
        pytest.skip("git is not installed")
    remote, mine, maintainer = tmp_path / "github.git", tmp_path / "mine", tmp_path / "maintainer"
    sp.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    sp.run(["git", "clone", "-q", str(remote), str(maintainer)], check=True, capture_output=True)
    for who in (maintainer,):
        _git(who, "config", "user.email", "m@example.com")
        _git(who, "config", "user.name", "m")
    (maintainer / "jobwatcher").mkdir()
    (maintainer / "jobwatcher" / "app.py").write_text("v1\n")
    (maintainer / "config.toml").write_text("[jobs]\nmax_age_hours = 24\n")
    (maintainer / "pyproject.toml").write_text("deps = 1\n")
    _git(maintainer, "add", ".")
    _git(maintainer, "commit", "-qm", "First version")
    _git(maintainer, "push", "-q", "origin", "HEAD:main")
    _tag(maintainer)
    release(monkeypatch, remote)
    sp.run(["git", "clone", "-q", str(remote), str(mine)], check=True, capture_output=True)
    monkeypatch.setattr(updates, "ROOT", mine)
    monkeypatch.setattr(updates, "make_my_copies", lambda: [])
    monkeypatch.setattr(updates, "_official_origin", lambda url: url == str(remote))
    return mine, maintainer


def test_a_clone_sees_and_installs_new_versions(github):
    mine, maintainer = github
    assert updates.kind() == "git"
    u = updates.check("0.6.0", force=True)
    assert u["newer"] is False and u["behind"] == 0 and u["problem"] is None

    (maintainer / "jobwatcher" / "app.py").write_text("v2\n")
    (maintainer / "pyproject.toml").write_text("deps = 2\n")
    _git(maintainer, "commit", "-qam", "Years of experience filter")
    _git(maintainer, "push", "-q", "origin", "HEAD:main")
    _tag(maintainer)
    assert updates.check("0.6.0")["newer"] is False  # checked a moment ago: GitHub isn't asked again
    u = updates.check("0.6.0", force=True)
    assert u["newer"] and u["behind"] == 1 and u["can_update"]
    assert u["changes"][0]["message"] == "Years of experience filter"

    (mine / "config.toml").write_text("[jobs]\nmax_age_hours = 6\n")  # an old copy that edited the shared file
    result = apply_current()
    assert (mine / "jobwatcher" / "app.py").read_text() == "v2\n" and result["packages"] is True
    assert (mine / "config.toml").read_text() == "[jobs]\nmax_age_hours = 24\n"  # back to the shared one
    assert updates.packages_flag().exists()
    updates.packages_flag().unlink()
    assert updates.check("0.6.0")["newer"] is False  # the update cleared the remembered check


def _publish(maintainer, **files):
    for name, text in files.items():
        path = maintainer / name.replace("__", "/").replace("_dot_", ".")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    _git(maintainer, "add", ".")
    _git(maintainer, "commit", "-qm", "New")
    _git(maintainer, "push", "-q", "origin", "HEAD:main")
    _tag(maintainer)


def test_manual_pull_invalidates_cached_update_at_same_version(github):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    offered = updates.check("0.6.0", force=True)
    assert offered["can_update"]
    _git(mine, "pull", "--ff-only", "origin", "main")
    refreshed = updates.check("0.6.0")
    assert refreshed["base_commit"] == offered["target"]
    assert not refreshed["newer"] and not refreshed["can_update"]
    assert refreshed["problem"] is None


def test_switching_branches_at_same_commit_rechecks_tracking(github):
    mine, _ = github
    assert updates.check("0.6.0", force=True)["problem"] is None
    _git(mine, "checkout", "-qb", "feature")
    assert "does not track" in updates.check("0.6.0")["problem"]
    _git(mine, "checkout", "-q", "main")
    assert updates.check("0.6.0")["problem"] is None


def test_diverged_clone_never_links_to_a_local_commit(github):
    mine, maintainer = github
    _git(mine, "-c", "user.name=Local", "-c", "user.email=local@example.com",
         "commit", "--allow-empty", "-qm", "Local work")
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    info = updates.check("0.6.0", force=True)
    assert info["newer"] and not info["can_update"]
    assert info["url"] is None and info["target"] is None
    assert "each have new commits" in info["problem"]


def _kept(mine):
    return {str(p.relative_to(d)).replace("\\", "/"): p.read_text()
            for d in mine.glob("*.your-edits") for p in d.rglob("*") if p.is_file()}


def test_your_own_code_changes_wait_for_a_yes_then_are_kept(github):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    (mine / "jobwatcher" / "app.py").write_text("my experiment\n")
    with pytest.raises(updates.ChangedCode, match="jobwatcher/app.py"):
        apply_current()
    assert (mine / "jobwatcher" / "app.py").read_text() == "my experiment\n" and not _kept(mine)
    apply_current(save_changes=True)
    assert (mine / "jobwatcher" / "app.py").read_text() == "v2\n"
    assert _kept(mine) == {"jobwatcher/app.py": "my experiment\n"}


def test_update_declines_staged_changes_and_deletions_without_losing_either(github):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    (mine / "jobwatcher" / "app.py").write_text("staged\n")
    _git(mine, "add", "jobwatcher/app.py")
    (mine / "jobwatcher" / "app.py").write_text("unstaged\n")
    (mine / "pyproject.toml").unlink()
    with pytest.raises(updates.UpdateProblem, match="staged changes or deleted"):
        apply_current(save_changes=True)
    assert (mine / "jobwatcher" / "app.py").read_text() == "unstaged\n"
    assert _git(mine, "show", ":jobwatcher/app.py") == "staged"
    assert not (mine / "pyproject.toml").exists()
    assert not _kept(mine)


def test_update_does_not_run_during_a_scan(github):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    with updates.RunLock(), pytest.raises(updates.UpdateBusy):
        apply_current()
    assert (mine / "jobwatcher" / "app.py").read_text() == "v1\n"
    assert apply_current()["to"]


def test_documents_and_other_versions_files_never_stop_an_update(github):
    """Pictures a sync service touched, program files from another version, and new files already
    copied in all used to stop the update with a git message."""
    mine, maintainer = github
    _publish(maintainer, docs__cover_dot_png="picture", jobwatcher__app_dot_py="v2\n")
    apply_current()
    _publish(maintainer, jobwatcher__app_dot_py="v3\n", jobwatcher__new_dot_py="new\n", jobwatcher__extra_dot_py="extra\n")
    (mine / "docs" / "cover.png").write_text("picture, tagged")
    (mine / "jobwatcher" / "app.py").write_text("v1\n")
    (mine / "jobwatcher" / "new.py").write_text("new\n")
    (mine / "jobwatcher" / "extra.py").write_text("something of mine\n")
    apply_current()
    read = lambda name: (mine / name).read_text()  # noqa: E731
    assert (read("docs/cover.png"), read("jobwatcher/app.py"), read("jobwatcher/new.py"), read("jobwatcher/extra.py")) == (
        "picture", "v3\n", "new\n", "extra\n")
    assert _kept(mine) == {"docs/cover.png": "picture, tagged", "jobwatcher/extra.py": "something of mine\n"}


def test_nothing_is_touched_when_github_cant_be_reached(github):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    reviewed = updates.check("0.6.0", force=True)
    (mine / "pyproject.toml").write_text("mine\n")
    _git(mine, "remote", "set-url", "origin", str(mine / "nowhere"))
    with pytest.raises(updates.UpdateProblem, match="does not track"):
        updates.apply(save_changes=True, reviewed=reviewed)
    assert (mine / "pyproject.toml").read_text() == "mine\n" and not _kept(mine)


class Reply:
    def __init__(self, data=None, content=b""):
        self.status_code, self.content = 200, json.dumps(data).encode() if data is not None else content

    def raise_for_status(self):
        pass

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def close(self):
        pass


def fake_github(monkeypatch, answers):
    """requests.get answering from {piece of the address: JSON data or bytes}."""
    def get(url, **kw):
        for piece, answer in answers.items():
            if piece in url:
                return Reply(content=answer) if isinstance(answer, bytes) else Reply(answer)
        return Reply({"ahead_by": 0, "commits": []})
    monkeypatch.setattr(updates.requests, "get", get)


def github_zip(sha, files, comment=True, top=None):
    """A ZIP like GitHub's: one top folder named after the commit, and the commit as the comment."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(f"{top or 'Pathfinder-' + sha}/{name}", text)
        if comment:
            z.comment = sha.encode()
    return buf.getvalue()


def zip_update(monkeypatch, sha, files, *, contents=None, zipped=None, matching=True, branch_latest=True,
               metadata=None):
    tree = "f" * 40
    commit = {"sha": sha, "commit": {"message": "Update button\n\nDetails", "tree": {"sha": tree},
                                    "committer": {"date": "2099-01-01T00:00:00Z"}}}
    entries = []
    for path, data in files.items():
        data = data.encode() if isinstance(data, str) else data
        blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
        entries.append({"path": path, "type": "blob", "mode": "100644", "sha": blob, "size": len(data)})
    fake_github(monkeypatch, {
        f"/commits/{sha}": commit if matching else {"sha": "b" * 40},
        "/releases/latest": {"tag_name": "v9.0.0"},
        "/commits/tags/v9.0.0": commit if branch_latest else {},
        "/compare/": {"status": "ahead", "ahead_by": 1, "commits": []},
        f"/trees/{tree}": {"sha": tree, "truncated": False, "tree": entries, **(metadata or {})},
        "codeload": zipped if zipped is not None else github_zip(sha, files if contents is None else contents),
    })


def test_a_downloaded_folder_updates_from_github(tmp_path, monkeypatch):
    folder = tmp_path / "Pathfinder"
    (folder / "jobwatcher").mkdir(parents=True)
    (folder / "jobwatcher" / "app.py").write_text("v1\n")
    (folder / "my_settings.toml").write_text("mine\n")
    monkeypatch.setattr(updates, "ROOT", folder)
    monkeypatch.setattr(updates, "make_my_copies", lambda: [])
    sha = "abc1234def5678" + "0" * 26
    zip_update(monkeypatch, sha, {"jobwatcher/app.py": "v2\n", "jobwatcher/new_module.py": "new\n",
                                 "pyproject.toml": "deps = 2\n"})

    assert updates.kind() == "download"
    u = updates.check("0.6.0", force=True)
    assert u["newer"] and u["changes"][0]["message"] == "Update button"  # files older than GitHub's latest
    result = updates.apply(reviewed=u)
    assert result["to"] == "abc1234" and result["packages"] is True
    assert (folder / "jobwatcher" / "app.py").read_text() == "v2\n"
    assert (folder / "jobwatcher" / "new_module.py").exists() and not (folder / ".git").exists()
    assert (folder / "my_settings.toml").read_text() == "mine\n"
    assert json.loads((folder / ".jobwatcher-version").read_text())["commit"] == sha
    assert updates.check("0.6.0", force=True)["newer"] is False
    updates.packages_flag().unlink(missing_ok=True)


def test_packages_are_installed_on_the_next_start(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(updates, "ROOT", tmp_path)
    monkeypatch.setattr(updates.subprocess, "run", lambda cmd, **kw: ran.append(cmd) or sp.CompletedProcess(cmd, 0))
    monkeypatch.setattr(updates.sys, "prefix", "/venv")
    monkeypatch.setattr(updates.sys, "base_prefix", "/usr")
    assert updates.install_packages_if_needed() is False  # nothing to do
    updates.packages_flag().parent.mkdir(parents=True, exist_ok=True)
    updates.packages_flag().write_text("x")
    assert updates.install_packages_if_needed() is True
    assert ran and ran[0][1:4] == ["-m", "pip", "install"] and not updates.packages_flag().exists()


def test_failed_package_repair_keeps_pending_flag_and_install_mode(tmp_path, monkeypatch):
    env = tmp_path / "venv"
    env.mkdir()
    (env / "jobwatcher-install.json").write_text('{"minimal": true}', encoding="utf-8")
    flag = tmp_path / "update-packages"
    flag.write_text("pending", encoding="utf-8")
    monkeypatch.setattr(updates, "packages_flag", lambda: flag)
    monkeypatch.setattr(updates.sys, "prefix", updates.sys.base_prefix)
    assert updates.install_packages_if_needed() is False and flag.exists()
    monkeypatch.setattr(updates.sys, "prefix", str(env))

    cleanups = []

    def run(cmd, **kwargs):
        assert flag.exists()
        if cmd[-1].endswith("retired.py"):  # after a successful install: retired packages go
            cleanups.append(cmd)
            return sp.CompletedProcess(cmd, 0, stdout="", stderr="")
        assert cmd[-1].endswith("[app]") and kwargs["timeout"] > 0
        outcome = next(outcomes)
        if outcome is None:
            raise sp.TimeoutExpired(cmd, kwargs["timeout"])
        return sp.CompletedProcess(cmd, outcome, stdout="", stderr="test error")

    outcomes = iter((1, None, 0))
    monkeypatch.setattr(updates.subprocess, "run", run)
    assert updates.install_packages_if_needed() is False and flag.exists()
    assert updates.install_packages_if_needed() is False and flag.exists()
    assert cleanups == []  # never after a failed install
    assert updates.install_packages_if_needed() is True and not flag.exists()
    assert len(cleanups) == 1


def _download_folder(tmp_path, monkeypatch):
    folder = tmp_path / "Pathfinder"
    (folder / "jobwatcher").mkdir(parents=True)
    (folder / "jobwatcher" / "app.py").write_text("v1\n")
    (folder / "jobwatcher" / "boards.py").write_text("boards v1\n")
    monkeypatch.setattr(updates, "ROOT", folder)
    monkeypatch.setattr(updates, "make_my_copies", lambda: [])
    return folder


def test_a_download_that_isnt_the_named_commit_changes_nothing(tmp_path, monkeypatch):
    folder = _download_folder(tmp_path, monkeypatch)
    sha, other = "a" * 40, "b" * 40
    files = {"jobwatcher/app.py": "v2\n"}
    zip_update(monkeypatch, sha, files, zipped=github_zip(other, files))
    with pytest.raises(updates.UpdateProblem, match="wasn't the version GitHub named"):
        apply_current()
    assert (folder / "jobwatcher" / "app.py").read_text() == "v1\n"


def test_a_download_never_writes_outside_the_folder(tmp_path, monkeypatch):
    folder = _download_folder(tmp_path, monkeypatch)
    sha = "c" * 40
    zip_update(monkeypatch, sha, {"jobwatcher/app.py": "v2\n"},
               contents={"../outside.txt": "x", "jobwatcher/app.py": "v2\n"})
    with pytest.raises(updates.UpdateProblem, match="unsafe path"):
        apply_current()
    assert not (tmp_path / "outside.txt").exists() and (folder / "jobwatcher" / "app.py").read_text() == "v1\n"


def test_a_failed_update_puts_every_file_back(tmp_path, monkeypatch):
    folder = _download_folder(tmp_path, monkeypatch)
    sha = "d" * 40
    zip_update(monkeypatch, sha, {"jobwatcher/app.py": "v2\n", "jobwatcher/boards.py": "boards v2\n",
                                 "jobwatcher/new.py": "new\n"})
    real, swapped = updates.archive.replace_file, []

    def flaky(part, target):
        if target.name == "new.py":
            raise PermissionError(13, "in use", str(target))
        real(part, target)
        swapped.append(target.name)
    monkeypatch.setattr(updates.archive, "replace_file", flaky)
    with pytest.raises(updates.UpdateProblem, match="put back"):
        apply_current()
    assert swapped  # some files had already changed before the failure
    assert (folder / "jobwatcher" / "app.py").read_text() == "v1\n"
    assert (folder / "jobwatcher" / "boards.py").read_text() == "boards v1\n"
    assert not (folder / "jobwatcher" / "new.py").exists()
    assert not list(folder.rglob("*.updating")) and not (folder / ".jobwatcher-version").exists()


def _installed(monkeypatch, tmp_path):
    exe = tmp_path / "app" / "Pathfinder.exe"
    exe.parent.mkdir()
    (exe.parent / "unins000.exe").write_bytes(b"")
    monkeypatch.setattr(updates.sys, "frozen", True, raising=False)
    monkeypatch.setattr(updates.sys, "executable", str(exe))
    monkeypatch.setattr(updates.sys, "platform", "win32")
    base = f"https://github.com/{updates.REPO}/releases/download/v9.0.0"
    release = {"tag_name": "v9.0.0", "html_url": "https://github.com/x/releases/v9.0.0", "assets": [
        {"name": "PathfinderSetup.exe", "browser_download_url": f"{base}/PathfinderSetup.exe"},
        {"name": "SHA256SUMS.txt", "browser_download_url": f"{base}/SHA256SUMS.txt"}]}
    fake_github(monkeypatch, {"releases/latest": release})
    ran = []
    monkeypatch.setattr(updates.subprocess, "Popen", lambda cmd, **kw: ran.append(cmd))
    return ran


def test_unverified_installer_assets_are_never_downloaded_or_run(tmp_path, monkeypatch):
    ran = _installed(monkeypatch, tmp_path)
    assert updates.kind() == "installed"
    u = updates.check("1.0.0", force=True)
    assert u["newer"] and not u["can_update"] and u["installed"] and "not available" in u["problem"]
    monkeypatch.setattr(updates.requests, "get", lambda *a, **k: pytest.fail("unverified download"))
    with pytest.raises(updates.UpdateProblem, match="unavailable"):
        updates.apply(reviewed=u)
    assert not ran


def test_the_portable_app_points_to_the_release_page(tmp_path, monkeypatch):
    _installed(monkeypatch, tmp_path)
    (tmp_path / "app" / "unins000.exe").unlink()
    assert updates.kind() == "portable"
    assert updates.check("1.0.0", force=True)["can_update"] is False
    with pytest.raises(updates.UpdateProblem, match="unavailable"):
        updates.apply()
    updates.cache_path().unlink(missing_ok=True)


def test_the_installed_app_lists_every_change_since_its_version(tmp_path, monkeypatch):
    _installed(monkeypatch, tmp_path)
    commits = [{"sha": f"{i:040x}", "commit": {"message": f"Change {i}\n\nmore", "committer": {"date": f"2026-12-0{i}T00:00:00Z"}}}
               for i in (1, 2, 3)]
    answers = {"compare/v1.0.0...v9.0.0": {"ahead_by": 3, "commits": commits}}
    real_get = updates.requests.get
    monkeypatch.setattr(updates.requests, "get", lambda url, **kw: Reply(answers[next(k for k in answers if k in url)])
                        if any(k in url for k in answers) else real_get(url, **kw))
    u = updates.check("1.0.0", force=True)
    assert u["behind"] == 3 and [c["message"] for c in u["changes"]] == ["Change 3", "Change 2", "Change 1"]
    updates.cache_path().unlink(missing_ok=True)


OLD_LOG = "# Changelog\n\n## 1.0.0 (2026-11-25)\n\n- First.\n"
NEW_LOG = """# Changelog

## 1.10.0 (2027-01-02): Two things

**Added**

- **Maps of jobs**, with `pins` and a [guide](docs/x.md)
  over two lines.

**Fixed**

- A small thing.

## 1.9.0 (2027-01-01)

**Changed**

- Colours.

""" + OLD_LOG[len("# Changelog\n\n"):]


def test_the_changelog_reads_as_news():
    from jobwatcher import news
    got = news.since(NEW_LOG, "1.0.0")
    assert [(r["version"], r["title"]) for r in got] == [("1.10.0", "Two things"), ("1.9.0", "")]
    assert got[0]["items"] == [
        {"kind": "Added", "lead": "Maps of jobs", "text": "Maps of jobs, with pins and a guide over two lines."},
        {"kind": "Fixed", "lead": "", "text": "A small thing."}]
    assert [r["version"] for r in news.since(NEW_LOG, "v1.9.0")] == ["1.10.0"]  # 1.10 is newer than 1.9
    assert news.since(NEW_LOG, "1.10.0") == [] and news.since("", "1.0.0") == []


def test_an_update_says_whats_new_not_what_was_merged(github):
    mine, maintainer = github
    _publish(maintainer, CHANGELOG_dot_md=OLD_LOG)
    _git(mine, "pull", "-q")
    _git(maintainer, "checkout", "-q", "-b", "maps")
    (maintainer / "CHANGELOG.md").write_text(NEW_LOG)
    _git(maintainer, "commit", "-qam", "Maps")
    _git(maintainer, "checkout", "-q", "-")
    _git(maintainer, "merge", "-q", "--no-ff", "maps", "-m", "Merge pull request #12 from x/maps")
    _git(maintainer, "push", "-q", "origin", "HEAD:main")
    _tag(maintainer)
    u = updates.check("1.0.0", force=True)
    assert u["newer"] and u["version"] == "1.10.0" and [r["version"] for r in u["news"]] == ["1.10.0", "1.9.0"]
    assert [c["message"] for c in u["changes"]] == ["Maps"] and "changelog" not in u
    said = []
    result = updates.apply(step=said.append, reviewed=u)
    assert said[0].startswith("Making sure your settings") and any("Downloading" in s for s in said) and "in place" in said[-1]
    assert result["packages"] is False


def test_a_new_version_number_alone_installs_no_packages(github):
    mine, maintainer = github
    package = '[project]\nname = "x"\nversion = "{}"\ndependencies = [{}]\n'
    _publish(maintainer, pyproject_dot_toml=package.format("1.0.0", '"requests"'))
    _git(mine, "pull", "-q")
    _publish(maintainer, pyproject_dot_toml=package.format("1.1.0", '"requests"'))
    assert apply_current()["packages"] is False and not updates.packages_flag().exists()
    _publish(maintainer, pyproject_dot_toml=package.format("1.2.0", '"requests", "pypdf"'))
    assert apply_current()["packages"] is True
    updates.packages_flag().unlink()


def test_release_help_does_not_write_notes(tmp_path):
    script = Path(__file__).resolve().parents[1] / "packaging" / "release.py"
    result = sp.run([sys.executable, str(script), "--help"], cwd=tmp_path,
                    check=True, capture_output=True, text=True)
    assert "usage:" in result.stdout
    assert not (tmp_path / "--help").exists()


def test_tracked_files_are_supported_by_the_source_updater():
    root = Path(__file__).resolve().parents[1]
    if not (root / ".git").exists() or not find_git():
        pytest.skip("Requires a Git checkout")
    paths = sp.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    assert [path for path in paths if path and not updates.archive.source_file(path)] == []


def test_a_release_has_this_version_and_its_notes(tmp_path):
    """The release workflow runs this: the version number and the changelog always go up together."""
    import importlib.util
    from pathlib import Path
    import jobwatcher
    here = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("release", here / "packaging" / "release.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    version, title, notes = tool.release()
    assert version == jobwatcher.__version__ and title.startswith(f"Pathfinder {version}") and "- " in notes
    assert "## Unreleased" not in (here / "CHANGELOG.md").read_text(encoding="utf-8")
    (tmp_path / "jobwatcher").mkdir()
    (tmp_path / "jobwatcher" / "__init__.py").write_text('__version__ = "1.11.0"\n')
    (tmp_path / "pyproject.toml").write_text('version = "1.11.0"\n')
    (tmp_path / "CHANGELOG.md").write_text(NEW_LOG)
    with pytest.raises(SystemExit, match="CHANGELOG.md 1.10.0"):
        tool.release(tmp_path)


def test_a_zip_update_preserves_personal_files_and_local_edits(tmp_path, monkeypatch):
    folder = _download_folder(tmp_path, monkeypatch)
    (folder / "my_settings.toml").write_text("personal\n")
    first = "a" * 40
    zip_update(monkeypatch, first, {"jobwatcher/app.py": "v2\n", "jobwatcher/boards.py": "keep\n",
                                    "jobwatcher/old.py": "shipped\n"})
    apply_current()
    (folder / "jobwatcher" / "boards.py").write_text("local edit\n")
    (folder / "jobwatcher" / "old.py").write_text("keep mine\n")
    second = "b" * 40
    zip_update(monkeypatch, second, {"jobwatcher/app.py": "v3\n", "jobwatcher/boards.py": "upstream\n"})
    apply_current()
    assert (folder / "jobwatcher" / "app.py").read_text() == "v3\n"
    assert (folder / "jobwatcher" / "boards.py").read_text() == "upstream\n"
    assert (folder / "jobwatcher" / "old.py").read_text() == "keep mine\n"
    assert (folder / "my_settings.toml").read_text() == "personal\n"
    assert _kept(folder)["jobwatcher/boards.py"] == "local edit\n"
    assert not (folder / ".jobwatcher-update").exists()


def test_a_linked_path_is_not_replaced(tmp_path, monkeypatch):
    folder = _download_folder(tmp_path, monkeypatch)
    outside = tmp_path / "outside.py"
    outside.write_text("safe\n")
    (folder / "jobwatcher" / "app.py").unlink()
    try:
        (folder / "jobwatcher" / "app.py").symlink_to(outside)
    except OSError:
        pytest.skip("can't make symbolic links here")
    zip_update(monkeypatch, "e" * 40, {"jobwatcher/app.py": "v2\n"})
    with pytest.raises(updates.UpdateProblem, match="linked path"):
        apply_current()
    assert outside.read_text() == "safe\n" and (folder / "jobwatcher" / "app.py").is_symlink()


def test_manual_recovery_restores_an_interrupted_zip_without_the_package(tmp_path):
    root = tmp_path / "src"
    package = root / "jobwatcher"
    package.mkdir(parents=True)
    shutil.copy(Path(updates.archive.__file__), package / "update_archive.py")
    live = package / "app.py"
    live.write_text("partial\n")
    work = root / ".jobwatcher-update" / "old" / "jobwatcher"
    work.mkdir(parents=True)
    (work / "app.py").write_text("previous\n")
    (root / ".jobwatcher-update" / "journal.json").write_text(
        '[["jobwatcher/app.py", true], ["jobwatcher/new.py", false]]', encoding="utf-8")
    (package / "new.py").write_text("new\n")
    done = sp.run([__import__("sys").executable, str(package / "update_archive.py")],
                  check=True, capture_output=True, text=True)
    assert "No interrupted" in done.stdout
    assert live.read_text() == "previous\n" and not (package / "new.py").exists()
    assert not (root / ".jobwatcher-update").exists()
    # The same command must recover the app when launched from the retained backup copy.
    backup = root / ".jobwatcher-update" / "old" / "jobwatcher"
    backup.mkdir(parents=True)
    shutil.copy(Path(updates.archive.__file__), backup / "update_archive.py")
    live.write_text("partial again\n")
    (package / "new.py").write_text("new\n")
    (backup.parent.parent / "journal.json").write_text(
        '[["jobwatcher/app.py", true], ["jobwatcher/new.py", false]]', encoding="utf-8")
    (backup / "app.py").write_text("previous\n")
    done = sp.run([__import__("sys").executable, str(backup / "update_archive.py")],
                  check=True, capture_output=True, text=True)
    assert "No interrupted" in done.stdout
    assert live.read_text() == "previous\n" and not (package / "new.py").exists()


def test_an_older_window_cannot_apply_a_changed_target(monkeypatch):
    answers = iter((
        {"kind": "download", "can_update": True, "target": "a" * 40, "base_commit": None, "tree": "1" * 40},
        {"kind": "download", "can_update": True, "target": "c" * 40, "base_commit": None, "tree": "2" * 40},
    ))
    monkeypatch.setattr(updates, "check", lambda *args, **kwargs: next(answers))
    gate = updates.ReviewedUpdate()
    first = gate.check("1.8.1", True)
    second = gate.check("1.8.1", True)
    assert second["can_update"] is False and "changed" in second["problem"]
    assert gate.target(second["review_id"])["target"] == "c" * 40
    with pytest.raises(updates.UpdateProblem):
        gate.target(first["review_id"])
    with pytest.raises(updates.UpdateProblem):
        gate.target()


def test_release_publication_never_replaces_a_newer_version():
    import importlib.util
    spec = importlib.util.spec_from_file_location("publish", Path(__file__).resolve().parent.parent / "packaging" / "publish_release.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    sha, other = "a" * 40, "b" * 40
    assert tool.plan("v1.2.3", sha, sha, {}, {}) == "new-tag"
    assert tool.plan("v1.2.3", sha, sha, {"v1.2.3": sha}, {}) == "existing-tag"
    assert tool.plan("v1.2.3", sha, other, {}, {}) == "stale"
    assert tool.plan("v1.2.3", sha, sha, {"v1.3.0": other}, {}) == "older"
    released = {"v1.2.3": {"draft": False, "prerelease": False}}
    assert tool.plan("v1.2.3", sha, sha, {"v1.2.3": sha}, released) == "released"
    with pytest.raises(ValueError, match="different commit"):
        tool.plan("v1.2.3", sha, sha, {"v1.2.3": other}, {})
    assert tool.plan("v1.2.3", sha, sha, {"v1.2.3": sha}, {"v1.2.3": {"draft": True, "prerelease": False}}) == "manual"


def test_clones_from_before_the_repository_was_renamed_still_update(monkeypatch):
    for name in ("PDixant/Pathfinder", "PDixant/findJobApplications", "pdixant/findjobapplications"):
        for address in (f"https://github.com/{name}", f"https://github.com/{name}.git", f"git@github.com:{name}.git"):
            assert updates._official_origin(address), address
    for address in ("https://github.com/someone/Pathfinder", "https://github.com/PDixant/other",
                    "https://evil.example/PDixant/Pathfinder", ""):
        assert not updates._official_origin(address), address
    monkeypatch.setattr(updates, "REPO", "someone/fork")  # a fork under test accepts only itself
    assert updates._official_origin("https://github.com/someone/fork.git")
    assert not updates._official_origin("https://github.com/PDixant/findJobApplications")


def test_update_override_migrates_only_known_names():
    assert updates._update_repo(" pdixant/findjobapplications/ ") == "PDixant/Pathfinder"
    assert updates._update_repo("") == updates.OFFICIAL_REPO
    assert updates._update_repo("someone/fork") == "someone/fork"


@pytest.mark.parametrize("prefix", ["https://github.com/", "git@github.com:", "ssh://git@github.com/"])
def test_legacy_clone_fetches_current_repo_directly(monkeypatch, prefix):
    ref = f"refs/remotes/origin/{updates.BRANCH}"
    def git(*args):
        result = {"config": prefix + updates.FORMER_REPOS[0] + ".git", "rev-parse": ref}
        return sp.CompletedProcess(args, 0, result.get(args[0], ""))
    monkeypatch.setattr(updates, "git", git)
    assert updates._git_upstream() == (ref, prefix + updates.OFFICIAL_REPO + ".git")


@pytest.mark.parametrize("status,problem", [
    (301, "redirected"), (403, "rate limit"), (429, "rate limit"), (404, "HTTP 404"),
    (200, "stable release"),
])
def test_failed_release_check_is_not_up_to_date(tmp_path, monkeypatch, status, problem):
    monkeypatch.setattr(updates, "BASE", tmp_path)
    monkeypatch.setattr(updates, "kind", lambda: "portable")
    def get(url, **kwargs):
        assert url == "https://api.github.com/repos/PDixant/Pathfinder/releases/latest"
        assert kwargs["allow_redirects"] is False
        reply = Reply({"tag_name": "v1.10.0-beta"})
        reply.status_code = status
        reply.headers = {"X-RateLimit-Remaining": "0"}
        return reply
    monkeypatch.setattr(updates.requests, "get", get)
    result = updates.check("1.9.27", force=True)
    assert problem in result["problem"] and not result["can_update"]
    fake_github(monkeypatch, {"releases/latest": {"tag_name": "v1.10.0"}})
    assert updates.check("1.9.27", force=True)["newer"]


def test_everything_names_the_same_repository():
    """The install commands unzip GitHub's download, whose folder is named after the repository."""
    from jobwatcher.base import APP_REPO_URL

    root = Path(__file__).resolve().parent.parent
    name = updates.OFFICIAL_REPO.split("/")[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert APP_REPO_URL == f"https://github.com/{updates.OFFICIAL_REPO}"
    assert f'REPO_URL = "{APP_REPO_URL}"' in (root / "ui" / "src" / "brand.ts").read_text(encoding="utf-8")
    assert f'(Join-Path $root "{name}-main")' in readme and f"os.path.join(root,'{name}-main')" in readme
    assert readme.count(f"{APP_REPO_URL}/archive/refs/heads/main.zip") == 2
