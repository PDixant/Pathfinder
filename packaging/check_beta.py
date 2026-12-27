"""Opens a built Pathfinder Beta with an empty folder and looks at what it serves. Run: python packaging/check_beta.py PROGRAM"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def main(program):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        env = {**os.environ, "PATHFINDER_BETA_HOME": home, "PYTHONUTF8": "1", "BROWSER": "true"}
        env.pop("JOBWATCHER_HOME", None)
        built_with_accounts = bool(env.get("PATHFINDER_ACCOUNT_API"))
        for name in [k for k in env if k.startswith("PATHFINDER_ACCOUNT_")]:
            del env[name]  # the app must find what it was built with, wherever it was installed
        shown = subprocess.run([program, "run", "--show-config"], env=env, capture_output=True, timeout=180)
        if shown.returncode:
            raise SystemExit(f"run --show-config ended with {shown.returncode}: {shown.stderr[-800:]!r}")
        app = subprocess.Popen([program, "--browser", "--new", "--port", "8799"], env=env)
        try:
            for _ in range(120):
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8799/", timeout=3) as r:
                        page = r.read().decode()
                    break
                except OSError:
                    if app.poll() is not None:
                        raise SystemExit(f"the app closed by itself: {app.returncode}") from None
                    time.sleep(1)
            else:
                raise SystemExit("the app didn't answer within two minutes")
            with urllib.request.urlopen("http://127.0.0.1:8799/api/account", timeout=30) as r:
                available = json.loads(r.read()).get("available")
            if available != built_with_accounts:
                raise SystemExit(f"accounts available: {available}, but the build had a service address: {built_with_accounts}")
            if "Pathfinder Beta" not in page:
                raise SystemExit("this isn't Pathfinder Beta")
            if not (Path(home) / ".pathfinder-beta").exists():
                raise SystemExit("the app didn't use the folder it was given")
        finally:
            app.kill()
            app.wait(20)
    print("The built app opens, serves Pathfinder Beta and keeps to its own folder.")


if __name__ == "__main__":
    main(sys.argv[1])
