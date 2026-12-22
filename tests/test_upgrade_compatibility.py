"""Do not strand existing installations by shipping a path their updater cannot accept.

Read the real archive validators from the immutable published v1.10.0 commit and the
later source revision ee4793e. Check the complete prospective Git tree (not just the
diff or the current validator). The secrets job has a full checkout and requires
both historical revisions; shallow/local source distributions may skip this gate.
"""
import os
from pathlib import Path
import runpy
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
LEGACY_REVISIONS = (
    "345e2a197c3d5001482bc01664125ca456372943",  # v1.10.0
    "ee4793ebf49c3b65dab6a2ac40d241fffe8367fa",  # source installation reported by user
)


def unavailable(reason):
    if os.environ.get("PATHFINDER_REQUIRE_UPGRADE_HISTORY") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, timeout=60)


@pytest.fixture(params=LEGACY_REVISIONS)
def legacy(request, tmp_path):
    if not shutil.which("git"):
        unavailable("Git is required for the old-updater compatibility check")
    if git("rev-parse", "--is-inside-work-tree").returncode:
        unavailable("This is not a Git checkout")
    old = git("show", request.param + ":jobwatcher/update_archive.py")
    if old.returncode:
        unavailable("Historical updater is unavailable; fetch full Git history")
    script = tmp_path / "legacy_update_archive.py"
    script.write_bytes(old.stdout)
    return runpy.run_path(str(script))


@pytest.fixture
def target_tree():
    result = git("ls-tree", "-r", "-t", "-l", "-z", "--full-tree", "HEAD")
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    entries = []
    for record in result.stdout.decode("utf-8").split("\0"):
        if not record:
            continue
        metadata, name = record.split("\t", 1)
        mode, kind, sha, size = metadata.split()
        entry = {"path": name, "mode": mode, "type": kind, "sha": sha}
        if size != "-":
            entry["size"] = int(size)
        entries.append(entry)
    assert entries
    return {"truncated": False, "tree": entries}


def test_previous_git_updater_accepts_every_target_path(legacy, target_tree):
    # Same path, type, mode and case/Unicode collision checks that _apply_git uses
    # before it changes any files. Use the old functions rather than today's rules.
    rejected = []
    seen = set()
    for entry in target_tree["tree"]:
        if entry["type"] == "tree":
            continue
        name = entry["path"]
        try:
            key = tuple(map(legacy["_key"], legacy["safe_name"](name)))
            if (key in seen or not legacy["source_file"](name)
                    or entry["type"] != "blob" or entry["mode"] not in ("100644", "100755")):
                rejected.append(name)
            seen.add(key)
        except legacy["ArchiveProblem"]:
            rejected.append(name)
    assert not rejected, f"Existing Git installations cannot accept: {rejected}"


def test_previous_zip_updater_accepts_complete_target_manifest(legacy, target_tree):
    # Execute the actual historical ZIP manifest validator, including size limits.
    accepted = legacy["manifest"](target_tree)
    assert len(accepted) == sum(e["type"] == "blob" for e in target_tree["tree"])


def test_previous_updater_still_rejects_unsafe_or_private_paths(legacy):
    for name in (".gitleaksignore", "my_settings.toml", "jobwatcher/.env",
                 "docs/private.db", "ui/node_modules/example.js"):
        assert not legacy["source_file"](name)
    assert legacy["source_file"](".github/gitleaks/false-positives.gitleaksignore")
    with pytest.raises(legacy["ArchiveProblem"]):
        legacy["safe_name"]("../outside.txt")
