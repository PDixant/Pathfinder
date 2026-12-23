"""Only a published release reaches people. Work that is merged into main but not released stays there."""
import json

import pytest
from test_updates import _git, _publish, _tag, fake_github, github, github_zip, zip_update  # noqa: F401  (github is a fixture)

from jobwatcher import updates


def app(folder):
    return (folder / "jobwatcher" / "app.py").read_text()


def merge_only(maintainer, text, name="jobwatcher/app.py"):
    (maintainer / name).write_text(text)
    _git(maintainer, "add", "."), _git(maintainer, "commit", "-qm", "Not released"), _git(maintainer, "push", "-q", "origin", "HEAD:main")


def now(current="0.6.0"):
    return updates.check(current, force=True)


# ---------------------------------------------------------------- a clone
def test_work_on_main_is_not_offered_until_it_is_released(github):
    mine, maintainer = github
    merge_only(maintainer, "unfinished\n")
    u = now()
    assert not u["newer"] and u["problem"] is None and app(mine) == "v1\n"
    _tag(maintainer)
    u = now()
    assert u["can_update"] and u["latest"] == u["release"] == "v1.0.1"


def test_an_update_stops_at_the_release_and_brings_nothing_after_it(github):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="released\n")
    merge_only(maintainer, "unfinished\n")
    updates.apply(reviewed=now())
    assert app(mine) == "released\n" and not now()["newer"]


def test_a_copy_that_is_ahead_waits_and_then_joins_the_next_release(github):
    """Copies that followed main until now have work that isn't in the latest release. They are never taken back."""
    mine, maintainer = github
    merge_only(maintainer, "ahead\n")
    _git(mine, "pull", "-q", "--ff-only")
    u = now()
    assert not u["newer"] and u["problem"] is None and not u["can_update"] and app(mine) == "ahead\n"
    _publish(maintainer, jobwatcher__app_dot_py="next\n")
    updates.apply(reviewed=now())
    assert app(mine) == "next\n"


def test_an_older_release_is_never_an_update(github):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    assert now()["newer"]
    u = now("9.0.0")  # this copy says it is newer than any release
    assert not u["newer"] and not u["can_update"] and u["problem"] is None


def test_a_release_that_is_not_on_main_is_refused(github):
    mine, maintainer = github
    _git(maintainer, "checkout", "-q", "-b", "prod-beta")
    (maintainer / "jobwatcher" / "app.py").write_text("beta\n")
    _git(maintainer, "commit", "-qam", "Beta"), _tag(maintainer, "v2.0.0")
    u = now()
    assert "isn't on Pathfinder's main branch" in u["problem"] and not u["can_update"] and app(mine) == "v1\n"


@pytest.mark.parametrize("extra", [{"draft": True}, {"prerelease": True}, {"tag_name": "v2.0.0-beta.1"}, {"tag_name": "beta"}, {"tag_name": None}])
def test_a_draft_or_prerelease_is_refused(github, extra, monkeypatch):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    real = updates._github
    monkeypatch.setattr(updates, "_github", lambda path, **kw: {**real(path, **kw), **(extra if path.endswith("latest") else {})})
    u = now()
    assert "stable release" in u["problem"] and not u["newer"] and not u["can_update"]


def test_git_and_github_must_agree_on_the_release(github, monkeypatch):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    first = _git(maintainer, "rev-parse", "HEAD~1")
    real = updates._github
    monkeypatch.setattr(updates, "_github", lambda path, **kw: {**real(path, **kw), **({"sha": first} if "/commits/tags/" in path else {})})
    assert "don't agree" in now()["problem"]


def test_a_release_withdrawn_or_moved_after_you_saw_it_is_not_installed(github):
    mine, maintainer = github
    _publish(maintainer, jobwatcher__app_dot_py="bad release\n")
    seen = now()
    _git(maintainer, "push", "-q", "origin", ":refs/tags/v1.0.1")
    with pytest.raises(updates.UpdateProblem, match="latest release changed"):
        updates.apply(reviewed=seen)
    merge_only(maintainer, "other\n")
    _git(maintainer, "tag", "-f", "v1.0.1"), _git(maintainer, "push", "-q", "origin", "v1.0.1")
    with pytest.raises(updates.UpdateProblem, match="latest release changed"):
        updates.apply(reviewed=seen)
    assert app(mine) == "v1\n"


def test_your_own_tags_are_left_alone(github):
    mine, maintainer = github
    _git(mine, "tag", "v1.0.1"), _git(mine, "tag", "mine")
    before = _git(mine, "rev-parse", "v1.0.1")
    _publish(maintainer, jobwatcher__app_dot_py="v2\n")
    updates.apply(reviewed=now())
    assert app(mine) == "v2\n" and _git(mine, "rev-parse", "v1.0.1") == before


def test_a_clone_made_without_history(github, tmp_path, monkeypatch):
    _, maintainer = github
    merge_only(maintainer, "ahead\n")
    shallow = tmp_path / "shallow"
    hub = tmp_path / "github.git"
    updates.subprocess.run(["git", "clone", "-q", "--depth", "1", hub.as_uri(), str(shallow)], check=True, capture_output=True)
    monkeypatch.setattr(updates, "ROOT", shallow), monkeypatch.setattr(updates, "_official_origin", lambda url: True)
    u = now()
    assert not u["newer"] and u["problem"] is None, "ahead of the release"
    _publish(maintainer, jobwatcher__app_dot_py="next\n")
    updates.apply(reviewed=now())
    assert app(shallow) == "next\n"


def test_a_branch_can_still_be_followed_for_testing(github, monkeypatch):
    mine, maintainer = github
    monkeypatch.setattr(updates, "FOLLOW", "main")
    monkeypatch.setattr(updates, "_github", lambda *a, **k: pytest.fail("a followed branch needs no release"))
    merge_only(maintainer, "unfinished\n")
    updates.apply(reviewed=now())
    assert app(mine) == "unfinished\n"


# ---------------------------------------------------------------- a downloaded folder
@pytest.fixture
def folder(tmp_path, monkeypatch):
    root = tmp_path / "Pathfinder"
    (root / "jobwatcher").mkdir(parents=True)
    (root / "jobwatcher" / "app.py").write_text("v1\n")
    monkeypatch.setattr(updates, "ROOT", root), monkeypatch.setattr(updates, "make_my_copies", lambda: [])
    return root


NEW, HERE = "a" * 40, "b" * 40


def test_a_download_gets_the_release_not_the_branch(folder, monkeypatch):
    asked = []
    zip_update(monkeypatch, NEW, {"jobwatcher/app.py": "released\n"})
    real = updates.requests.get
    monkeypatch.setattr(updates.requests, "get", lambda url, **kw: asked.append(url) or real(url, **kw))
    updates.apply(reviewed=now())
    assert app(folder) == "released\n" and json.loads((folder / ".jobwatcher-version").read_text())["commit"] == NEW
    assert not [u for u in asked if "main" in u] and [u for u in asked if u.endswith(f"/zip/{NEW}")]


@pytest.mark.parametrize("status,newer,problem", [("ahead", True, None), ("behind", False, None), ("identical", False, "Couldn't verify"), ("diverged", False, "Couldn't verify")])
def test_a_download_ahead_of_the_release_waits(folder, monkeypatch, status, newer, problem):
    (folder / ".jobwatcher-version").write_text(json.dumps({"commit": HERE}))
    zip_update(monkeypatch, NEW, {"jobwatcher/app.py": "released\n"})
    real = updates._github
    monkeypatch.setattr(updates, "_github", lambda path, **kw: {"status": status, "ahead_by": 1, "commits": []} if "/compare/" in path else real(path, **kw))
    u = now()
    assert u["newer"] is newer and (problem in u["problem"] if problem else u["problem"] is None)


def test_a_download_is_never_taken_back_to_an_older_release(folder, monkeypatch):
    zip_update(monkeypatch, NEW, {"jobwatcher/app.py": "old release\n"})
    u = now("10.0.0")
    assert not u["newer"] and u["problem"] is None


def test_a_download_refuses_a_release_that_changed(folder, monkeypatch):
    zip_update(monkeypatch, NEW, {"jobwatcher/app.py": "seen\n"})
    seen = now()
    zip_update(monkeypatch, "c" * 40, {"jobwatcher/app.py": "moved\n"})
    with pytest.raises(updates.UpdateProblem, match="latest release changed"):
        updates.apply(reviewed=seen)
    assert app(folder) == "v1\n" and not (folder / ".jobwatcher-update").exists()


def test_an_old_answer_from_following_the_branch_is_not_reused(monkeypatch):
    releases = updates.cache_path()
    monkeypatch.setattr(updates, "FOLLOW", "main")
    assert updates.cache_path() != releases
