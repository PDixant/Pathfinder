"""The next update is applied by the updater users already have, not by this version's code. Every tracked file must
pass the published v1.10.0 updater's checks, or both its Git and ZIP update paths refuse the whole update ("The
reviewed Git revision contains unsupported or private paths" / "The source manifest lists an unsupported file").
tests/published/update_archive_v1_10_0.py is that version's update_archive.py, unchanged. The source revision
ee4793e (installed by users who hit the error) has a byte-identical update_archive.py, which the history test checks.
Parts of this file come from PR #125 (running the old manifest() on the whole tree, the history check)."""
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def published():
    spec = importlib.util.spec_from_file_location("published_update_archive_v1_10_0",
                                                  ROOT / "tests" / "published" / "update_archive_v1_10_0.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tracked():
    if not (ROOT / ".git").exists():
        pytest.skip("Requires a Git checkout")
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-s", "-z"], capture_output=True, check=True).stdout
    rows = []
    for entry in out.decode("utf-8").split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            rows.append((meta.split()[0], path))
    return rows


def test_every_tracked_file_is_accepted_by_the_published_updater():
    old = published()
    refused = [path for _, path in tracked() if not old.source_file(path)]
    assert refused == [], f"v1.10.0 copies would refuse this update because of: {refused}"


def test_the_published_manifest_limits_and_file_modes_hold():
    old = published()
    rows = tracked()
    assert len(rows) <= old.MAX_MEMBERS
    assert {mode for mode, _ in rows} <= {"100644", "100755"}  # no symlinks or submodules: the old manifest refuses them
    sizes = [(ROOT / path).stat().st_size for _, path in rows]
    assert max(sizes) <= old.MAX_MEMBER and sum(sizes) <= old.MAX_EXPANDED


def tree():
    """HEAD's tree in the shape GitHub's tree API returns, for the old updater's own manifest() (as in #125)."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "-r", "-t", "-l", "-z", "--full-tree", "HEAD"],
                         capture_output=True, check=True).stdout
    entries = []
    for record in out.decode("utf-8").split("\0"):
        if record:
            meta, name = record.split("\t", 1)
            mode, kind, sha, size = meta.split()
            entry = {"path": name, "mode": mode, "type": kind, "sha": sha}
            if size != "-":
                entry["size"] = int(size)
            entries.append(entry)
    return {"truncated": False, "tree": entries}


def test_the_published_zip_updater_accepts_the_whole_tree():
    if not (ROOT / ".git").exists():
        pytest.skip("Requires a Git checkout")
    target = tree()
    accepted = published().manifest(target)  # the old code itself: paths, modes, collisions, size limits
    assert len(accepted) == sum(e["type"] == "blob" for e in target["tree"])


def test_the_published_updater_still_refuses_unsafe_and_private_paths():
    old = published()
    for name in (".gitleaksignore", "my_settings.toml", "jobwatcher/.env", "docs/private.db", "ui/node_modules/x.js"):
        assert not old.source_file(name)
    assert old.source_file(".github/gitleaks/false-positives.gitleaksignore")
    with pytest.raises(old.ArchiveProblem):
        old.safe_name("../outside.txt")


INSTALLED_REVISIONS = {"345e2a197c3d5001482bc01664125ca456372943": "v1.10.0",
                       "ee4793ebf49c3b65dab6a2ac40d241fffe8367fa": "the source revision that hit the error"}


@pytest.mark.parametrize("revision", sorted(INSTALLED_REVISIONS))
def test_the_copy_matches_each_installed_revisions_updater(revision):
    """With full history (CI's secrets job requires it), the copy here must be exactly what those revisions run."""
    have = shutil.which("git") and (ROOT / ".git").exists()
    old = subprocess.run(["git", "-C", str(ROOT), "show", f"{revision}:jobwatcher/update_archive.py"],
                         capture_output=True) if have else None
    if not old or old.returncode:
        if os.environ.get("PATHFINDER_REQUIRE_UPGRADE_HISTORY") == "1":
            pytest.fail(f"{INSTALLED_REVISIONS[revision]} ({revision[:7]}) is not in this checkout's history")
        pytest.skip("needs the full Git history")
    copy = (ROOT / "tests" / "published" / "update_archive_v1_10_0.py").read_bytes().split(b"\n", 2)[2]
    assert copy.replace(b"\r\n", b"\n") == old.stdout.replace(b"\r\n", b"\n")


def test_the_published_updater_copy_is_unchanged():
    text = (ROOT / "tests" / "published" / "update_archive_v1_10_0.py").read_text(encoding="utf-8")
    assert "ROOT_FILES = frozenset({" in text and '"requirements-extras.txt",\n})' in text
    assert '".gitleaksignore"' not in text
