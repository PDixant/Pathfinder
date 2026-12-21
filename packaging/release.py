"""The version this folder is, and its notes from CHANGELOG.md, for .github/workflows/release.yml.

    python packaging/release.py notes.md

Writes the notes and prints version=... and title=... Stops with an error when the version number and
the changelog don't agree, so a release never goes out with the wrong notes."""
import argparse
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _news():
    spec = importlib.util.spec_from_file_location("news", ROOT / "jobwatcher" / "news.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def release(root=ROOT):
    """(version, title, notes) of the newest version, checked."""
    code = re.search(r'^__version__ = "(\d+\.\d+\.\d+)"', (root / "jobwatcher" / "__init__.py").read_text(encoding="utf-8"), re.M)
    package = re.search(r'^version = "(\d+\.\d+\.\d+)"', (root / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    listed = _news().releases((root / "CHANGELOG.md").read_text(encoding="utf-8"))
    found = {"jobwatcher/__init__.py": code and code[1], "pyproject.toml": package and package[1],
             "CHANGELOG.md": listed and listed[0]["version"]}
    if len(set(found.values())) != 1 or not code:
        raise SystemExit("These should all be the same version: " + ", ".join(f"{k} {v or 'none'}" for k, v in found.items()))
    newest = listed[0]
    if not newest["items"]:
        raise SystemExit(f"CHANGELOG.md says nothing about {newest['version']}.")
    title = f"Pathfinder {newest['version']}" + (f": {newest['title']}" if newest["title"] else "")
    notes = newest["notes"] + ("\n\n**Already have Pathfinder?** Press **Update now** in the app."
                               "\n\n**New here?** Download the source code below, unzip it and open **Install Pathfinder**.\n")
    return newest["version"], title, notes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check the Pathfinder version and print release metadata.")
    parser.add_argument("output", nargs="?", type=Path, help="Optional file for the release notes")
    args = parser.parse_args()
    version, title, notes = release()
    if args.output is not None:
        args.output.write_text(notes, encoding="utf-8")
    print(f"version={version}\ntitle={title}")
