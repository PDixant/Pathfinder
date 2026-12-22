"""The next update is applied by the updater users already have, not by this version's code. Every tracked file must
pass the published v1.10.0 updater's checks, or both its Git and ZIP update paths refuse the whole update ("The
reviewed Git revision contains unsupported or private paths" / "The source manifest lists an unsupported file").
tests/published/update_archive_v1_10_0.py is that version's update_archive.py, unchanged."""
import importlib.util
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


def test_the_published_updater_copy_is_unchanged():
    text = (ROOT / "tests" / "published" / "update_archive_v1_10_0.py").read_text(encoding="utf-8")
    assert "ROOT_FILES = frozenset({" in text and '"requirements-extras.txt",\n})' in text
    assert '".gitleaksignore"' not in text
