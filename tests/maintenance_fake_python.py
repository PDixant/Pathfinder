"""A stand-in for Pathfinder's interpreter in tests/test_maintenance.py: answers pip install, pip check, the
old-package cleanup (retired.py --json) and the import check as the test's JSON file says, and records each call."""
import json
import os
import sys
from pathlib import Path

script = Path(os.environ["PATHFINDER_FAKE_PYTHON"])
answers = json.loads(script.read_text(encoding="utf-8"))
args = sys.argv[1:]
if args[:3] == ["-m", "pip", "install"]:
    what = "pip install"
elif args[:3] == ["-m", "pip", "check"]:
    what = "pip check"
elif len(args) >= 2 and args[0] == "-I" and args[1].endswith("retired.py"):
    what = "retired"
elif args[:1] == ["-c"]:
    what = "import check"
else:
    what = "other"
with open(script.with_suffix(".calls"), "a", encoding="utf-8") as calls:
    calls.write(json.dumps({"what": what, "args": args}) + "\n")
if what == "retired":
    report = answers.get("retired")
    if report is not None:
        print(json.dumps(report))
    raise SystemExit(0)
codes = {"pip install": "pip_install", "pip check": "pip_check", "import check": "import_check"}
raise SystemExit(int(answers.get(codes.get(what, ""), 0)))
