"""Real upgrade check: a disposable install of the published v1.10.0, updated to a candidate commit by v1.10.0's own
Update code, then finished by the candidate's start-up maintenance. Synthetic data only; never touches a real install.

    python install/validation/upgrade_from_published.py --candidate <sha> --branch <branch> --variant git|download
        [--work DIR] [--report FILE]

What it does, in a fresh folder:
  1. Gets v1.10.0: a Git clone checked out at the tag on a branch that tracks --branch (variant git), or GitHub's
     source ZIP of the tag (variant download, like "Download ZIP").
  2. Installs it with v1.10.0's own Install Pathfinder (install/install.py): its .venv gets pystray and Pillow, and it
     makes its usual shortcuts.
  3. Writes synthetic data in a separate data folder (JOBWATCHER_HOME): settings, company list, a .env with a
     made-up key, and a postings.db with postings, a tracked job and a note, in WAL mode.
  4. Runs the old app's code in a process that has loaded pystray and Pillow and holds postings.db open with rows
     only in the -wal file, applies the update with v1.10.0's updates.apply() (the Update button's code), starts the
     new version with v1.10.0's desktop.relaunch() (the restart the Update button does), and exits 3 s later.
  5. Waits for the new version's maintenance and checks: it waited for the old process to exit; the database was
     backed up (integrity ok, same rows) before it changed; pystray and Pillow are gone; pip check passes; the app
     opens (its local server answers) and upgrades the database keeping every row and note; settings, company list
     and .env are byte-for-byte unchanged; the shortcuts are untouched; no log has the key or the note.
  6. A second update with no package change (marker only): maintenance runs, installs nothing, removes nothing.
Writes a JSON report and exits 0 only if every check passed.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

PUBLISHED = "v1.10.0"
PUBLISHED_SHA = "345e2a197c3d5001482bc01664125ca456372943"
REPO_URL = "https://github.com/PDixant/Pathfinder.git"
WINDOWS = sys.platform == "win32"


def sh(cmd, **kw):
    kw.setdefault("capture_output", True)
    kw.setdefault("text", True)
    kw.setdefault("timeout", 1800)
    done = subprocess.run([str(c) for c in cmd], **kw)
    return done


def must(cmd, **kw):
    done = sh(cmd, **kw)
    if done.returncode:
        raise SystemExit(f"FAILED ({done.returncode}): {' '.join(map(str, cmd))}\n{done.stdout[-2000:]}\n{done.stderr[-2000:]}")
    return done


def venv_python(root):
    return root / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def packages(python):
    out = must([python, "-m", "pip", "list", "--format=json", "--disable-pip-version-check"]).stdout
    return {p["name"].lower(): p["version"] for p in json.loads(out)}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() if Path(path).exists() else None


def get_published(variant, root, branch, origin):
    if variant == "git":
        must(["git", "clone", "--quiet", "--no-checkout", origin, root])
        must(["git", "-C", root, "fetch", "--quiet", "origin", f"refs/tags/{PUBLISHED}:refs/tags/{PUBLISHED}",
              f"+refs/heads/{branch}:refs/remotes/origin/{branch}"])
        must(["git", "-C", root, "checkout", "--quiet", "-B", branch, PUBLISHED])
        must(["git", "-C", root, "branch", "--quiet", f"--set-upstream-to=origin/{branch}"])
        return
    url = f"https://codeload.github.com/PDixant/Pathfinder/zip/{PUBLISHED_SHA}"
    with urllib.request.urlopen(url, timeout=120) as response:
        data = response.read()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        top = archive.namelist()[0].split("/")[0]
        archive.extractall(root.parent / "zip")
    shutil.move(str(root.parent / "zip" / top), str(root))


def synthetic_data(data, old_python, root):
    """Settings, companies, a made-up key, and a v1.10.0 postings.db with a tracked job and a note."""
    data.mkdir(parents=True)
    shutil.copy2(root / "config.toml", data / "my_settings.toml")
    with open(data / "my_settings.toml", "a", encoding="utf-8") as f:
        f.write("\n# synthetic upgrade check\n")
    shutil.copy2(root / "companies.csv", data / "my_companies.csv")
    key = "pf-test-" + secrets.token_hex(16)
    (data / ".env").write_text(f"HUNTER_API_KEY={key}\n", encoding="utf-8")
    note = "synthetic note " + secrets.token_hex(6)
    code = f"""
import sys, json
sys.path.insert(0, {str(root)!r})
from jobwatcher.store import PostingStore
from jobwatcher import tracked
store = PostingStore({str(data / 'postings.db')!r})
store.db.execute("PRAGMA journal_mode=WAL")
for i in range(40):
    store.db.execute("INSERT OR REPLACE INTO postings(key, board, company, provider, title, locations, url, first_seen,"
                     " last_seen, open) VALUES(?,?,?,?,?,?,?,?,?,1)",
                     (f"synthetic-{{i}}", "greenhouse:synthetic", "Fictional Co", "greenhouse", f"Role {{i}}", "[]",
                      f"https://example.invalid/{{i}}", "2026-12-01", "2026-12-01"))
store.db.commit()
db = tracked.connect({{"postings_db": "postings.db"}})
db.execute("INSERT OR REPLACE INTO jobs(key, data, edited) VALUES(?,?,?)",
           ("synthetic-0", json.dumps({{"status": "applied", "notes": {note!r}}}), "2026-12-02"))
db.commit()
print("ok")
"""
    must([old_python, "-c", code], env={**os.environ, "JOBWATCHER_HOME": str(data)}, cwd=root)
    return key, note


OLD_APP = r"""
import json, os, sys, time
root, data, candidate, kind_wanted, report = sys.argv[1:6]
sys.path.insert(0, root)
token = os.environ.get("GITHUB_TOKEN")
if token:  # CI only: the same GitHub API requests, authenticated so shared runners don't hit the anonymous rate limit
    import requests
    _get = requests.get
    def get(url, *a, **k):
        if str(url).startswith("https://api.github.com/"):
            k["headers"] = {**(k.get("headers") or {}), "Authorization": f"Bearer {token}"}
        return _get(url, *a, **k)
    requests.get = get
import PIL.Image  # noqa: F401  what v1.10.0's tray loads
try:
    import pystray  # noqa: F401  (needs a display on Linux)
except Exception:
    pass
import jobwatcher
from jobwatcher import updates, desktop
from jobwatcher.store import PostingStore
store = PostingStore(os.path.join(data, "postings.db"))  # held open, like the running app
store.db.execute("PRAGMA wal_autocheckpoint=0")
store.db.execute("INSERT INTO postings(key, board, company, title, open) VALUES('in-wal', 'b', 'Fictional Co', 'Only in WAL', 1)")
store.db.commit()
assert updates.kind() == kind_wanted, updates.kind()
if kind_wanted == "git":
    reviewed = updates._check_git()
    assert reviewed.get("target") == candidate, (reviewed.get("target"), candidate)
else:
    commit = updates._github(f"repos/{updates.REPO}/commits/{candidate}") or {}
    info = commit.get("commit") or {}
    reviewed = {"target": candidate, "tree": (info.get("tree") or {}).get("sha"), "base_commit": None,
                "target_date": (info.get("committer") or {}).get("date")}
reviewed.update({"kind": kind_wanted, "can_update": True})
result = updates.apply(reviewed=reviewed, step=lambda text: None)
os.environ["PATHFINDER_EXIT_AFTER_MAINTENANCE"] = "1"  # the relaunched copy reports and stops after maintenance
desktop.relaunch()
json.dump({"pid": os.getpid(), "result": result, "pil_loaded": "PIL" in sys.modules,
           "pystray_loaded": "pystray" in sys.modules, "exiting_at": time.time() + 3}, open(report, "w"))
time.sleep(3)  # a slow exit: the new copy must wait for it, not guess
"""


def wait_for(predicate, seconds, step=1.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(step)
    return None


def state_of(root):
    try:
        data = json.loads((root / ".jobwatcher-maintenance.json").read_text(encoding="utf-8"))
        return data if data.get("finished") and data.get("result") != "running" else None
    except (OSError, ValueError):
        return None


def open_app_once(python, root, data, seconds=240):
    """Start the updated app with its local server only (--dev: no window), wait until it answers, stop it."""
    env = {**os.environ, "JOBWATCHER_HOME": str(data), "PATHFINDER_NO_PROGRESS_WINDOW": "1"}
    port = 8765
    proc = subprocess.Popen([str(python), str(root / "app.py"), "--dev", "--new"], cwd=str(root), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        def answered():
            try:
                info = json.loads((data / ".app_window" / "instance.json").read_text(encoding="utf-8"))
                req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/ping",
                                             headers={"X-Token": info["token"]})
                with urllib.request.urlopen(req, timeout=3) as r:
                    if json.loads(r.read()).get("app") != "jobwatcher":
                        return False
                # The review page opens postings.db through the store, which upgrades it.
                req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/review-inventory?limit=5",
                                             headers={"X-Token": info["token"]})
                with urllib.request.urlopen(req, timeout=60) as r:
                    return r.status == 200
            except Exception:
                return False
        ok = bool(wait_for(answered, seconds))
        return ok, port
    finally:
        proc.terminate()  # our own child only
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--variant", choices=("git", "download"), required=True)
    parser.add_argument("--origin", default=REPO_URL)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--report", type=Path, default=Path("upgrade-report.json"))
    args = parser.parse_args()
    work = args.work or Path(tempfile.mkdtemp(prefix="pathfinder-upgrade-"))
    root, data = work / "Pathfinder", work / "data"
    checks, facts = {}, {"variant": args.variant, "platform": sys.platform, "candidate": args.candidate}

    def check(name, ok, detail=""):
        checks[name] = {"ok": bool(ok), "detail": detail}
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    get_published(args.variant, root, args.branch, args.origin)
    started = time.monotonic()
    install = sh([sys.executable, root / "install" / "install.py"], cwd=root)
    facts["old_install_seconds"] = round(time.monotonic() - started)
    check("v1.10.0 installs with its own installer", install.returncode == 0, install.stderr[-500:])
    python = venv_python(root)
    before = packages(python)
    check("v1.10.0 environment has pystray and Pillow", {"pystray", "pillow"} <= set(before))
    manifest = root / ".venv" / "jobwatcher-install.json"
    shortcuts = json.loads(manifest.read_text(encoding="utf-8")).get("shortcuts", [])
    shortcut_hashes = {s: digest(Path(s) / "Contents" / "MacOS" / "jobwatcher") if s.endswith(".app") else digest(s)
                       for s in shortcuts}
    key, note = synthetic_data(data, python, root)
    personal = {name: digest(data / name) for name in ("my_settings.toml", "my_companies.csv", ".env")}
    with sqlite3.connect(data / "postings.db") as db:
        rows_before = db.execute("SELECT COUNT(*) FROM postings").fetchone()[0]

    old_report = work / "old-app.json"
    env = {**os.environ, "JOBWATCHER_HOME": str(data), "PATHFINDER_NO_PROGRESS_WINDOW": "1",
           "JOBWATCHER_UPDATE_BRANCH": args.branch}
    env.pop("PATHFINDER_MAINTENANCE", None)
    old = sh([python, "-c", OLD_APP, root, data, args.candidate, args.variant, old_report], cwd=root, env=env)
    check("v1.10.0's own Update code applies the candidate", old.returncode == 0, (old.stderr or "")[-1500:])
    if old.returncode:
        return finish(args.report, checks, facts)
    old_info = json.loads(old_report.read_text(encoding="utf-8"))
    facts["old_app"] = {k: old_info[k] for k in ("pil_loaded", "pystray_loaded", "result")}
    check("the old process had Pillow (and on Windows and macOS pystray) loaded",
          old_info["pil_loaded"] and (old_info["pystray_loaded"] or sys.platform.startswith("linux")))

    state = wait_for(lambda: state_of(root), 1800, step=2)
    facts["maintenance"] = state
    check("start-up maintenance finished", state and state.get("result") == "done",
          json.dumps(state)[:1500] if state else "no result within 30 minutes")
    if not state:
        return finish(args.report, checks, facts)
    steps = state.get("steps") or {}
    waited = (steps.get("previous_copy") or {}).get("seconds", 0)
    check("it waited for the old process to exit", (steps.get("previous_copy") or {}).get("status") == "exited"
          and waited >= 1.5, f"waited {waited} s")
    after = packages(python)
    check("pystray and Pillow are gone", not ({"pystray", "pillow"} & set(after)),
          f"cleanup {steps.get('cleanup')}")
    added = sorted(set(after) - set(before))
    check("no new GUI or image packages", not [p for p in added if p in ("pillow", "pystray", "pyqt5", "pyside6")],
          f"added: {added}")
    pip_check = sh([python, "-m", "pip", "check", "--disable-pip-version-check"])
    check("pip check passes", pip_check.returncode == 0, pip_check.stdout[-500:])
    backup = data / ((steps.get("backup") or {}).get("file") or "missing")
    if backup.exists():
        with sqlite3.connect(backup) as db:
            ok = db.execute("PRAGMA integrity_check").fetchone()[0]
            rows = db.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
            columns = {r[1] for r in db.execute("PRAGMA table_info(postings)")}
        check("backup made before the database changed", ok == "ok" and rows == rows_before + 1
              and "availability" not in columns, f"integrity {ok}, rows {rows}/{rows_before + 1}")
    else:
        check("backup made before the database changed", False, "no backup file")

    opened, _ = open_app_once(python, root, data)
    check("the updated app opens (local server answers)", opened)
    with sqlite3.connect(data / "postings.db") as db:
        rows_after = db.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
        notes = [r[0] for r in db.execute("SELECT data FROM jobs")]
        upgraded = {r[1] for r in db.execute("PRAGMA table_info(postings)")}
    check("the database is upgraded and every posting and note is kept",
          rows_after == rows_before + 1 and any(note in n for n in notes) and "availability" in upgraded,
          f"rows {rows_after}/{rows_before + 1}")
    check("settings, company list and .env unchanged",
          {name: digest(data / name) for name in personal} == personal)
    check("shortcuts untouched", {s: digest(Path(s) / "Contents" / "MacOS" / "jobwatcher") if s.endswith(".app")
                                  else digest(s) for s in shortcuts} == shortcut_hashes, f"{len(shortcuts)} shortcuts")
    logs = "".join(p.read_text(encoding="utf-8", errors="replace") for p in (data / "update_maintenance.log",
                                                                           data / "job_watcher.log",
                                                                           root / "update_maintenance.log")
                   if p.exists())
    check("no key or note in the logs", key not in logs and note not in logs)

    # A later update that changes no packages: the marker only.
    (root / ".jobwatcher-update-pending").write_text("{}", encoding="utf-8")
    second = sh([python, root / "app.py"], cwd=root, env={**env, "PATHFINDER_EXIT_AFTER_MAINTENANCE": "1"},
                timeout=900)
    state2 = state_of(root) or {}
    steps2 = state2.get("steps") or {}
    check("an update without package changes finishes without installing anything",
          second.returncode == 0 and state2.get("result") == "done"
          and (steps2.get("cleanup") or {}).get("status") in ("not_needed", "done")
          and (steps2.get("packages") or {}).get("at") == (steps.get("packages") or {}).get("at"),
          json.dumps(state2)[:800])
    check("the environment is unchanged by it", packages(python) == after)
    return finish(args.report, checks, facts)


def finish(report, checks, facts):
    passed = all(c["ok"] for c in checks.values())
    report.write_text(json.dumps({"passed": passed, "checks": checks, "facts": facts}, indent=2, default=str),
                      encoding="utf-8")
    print(f"{'PASSED' if passed else 'FAILED'}: {sum(c['ok'] for c in checks.values())}/{len(checks)} checks. "
          f"Report: {report}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
