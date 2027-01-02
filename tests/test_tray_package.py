"""Guard the wheel manifest independently of imports from a source checkout."""
from pathlib import Path

from jobwatcher.base import tomllib


def test_desktop_tray_is_in_wheel_package_list():
    root = Path(__file__).resolve().parents[1]
    with (root / "pyproject.toml").open("rb") as manifest:
        packages = tomllib.load(manifest)["tool"]["setuptools"]["packages"]
    # Desktop imports this subpackage lazily, so --help works even if the wheel omits it.
    assert "jobwatcher.tray" in packages
