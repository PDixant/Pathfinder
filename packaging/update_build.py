"""Writes jobwatcher/update_build.json before a beta build: the public half of the update key and the build number.
Without PATHFINDER_UPDATE_PUBLIC_KEY the file is removed and the build can't update itself.

    python packaging/update_build.py        (reads PATHFINDER_UPDATE_PUBLIC_KEY and PATHFINDER_BUILD_NUMBER)
"""
import base64
import json
import os
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "jobwatcher" / "update_build.json"


def main():
    key = os.environ.get("PATHFINDER_UPDATE_PUBLIC_KEY", "").strip()
    if not key:
        TARGET.unlink(missing_ok=True)
        print("No update key: this build links to releases and doesn't update itself.")
        return 0
    number = os.environ.get("PATHFINDER_BUILD_NUMBER", "").strip()
    try:
        good = len(base64.b64decode(key, validate=True)) == 32 and number.isdigit()
    except ValueError:
        good = False
    if not good:
        print("Not written. PATHFINDER_UPDATE_PUBLIC_KEY or PATHFINDER_BUILD_NUMBER is not valid.", file=sys.stderr)
        return 1
    TARGET.write_text(json.dumps({"public_key": key, "build": int(number)}) + "\n", encoding="utf-8")
    print(f"Updates on, build {int(number)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
