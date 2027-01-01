"""The packaged Windows app updating itself for real: a real installer, a real portable ZIP, the app's own window and update
address, and a release server on this computer. Windows only, on a throwaway computer: it installs and removes Pathfinder.
Run by .github/workflows/packaged-update.yml.

    python packaging/check_packaged_update.py key WORK      before building: a key for this check only, and an app that trusts it
    python packaging/check_packaged_update.py break         before building the last version: make the app end with an error
    python packaging/check_packaged_update.py run WORK      WORK/9.9.1, 9.9.2 and 9.9.3 each have the installer and the portable
                                                            ZIP (on a beta branch with build 1: WORK/9.9.1.1 and so on)

The key is made here, used once and never published. The app trusts it only because this check rewrites update_trust.json
before building, with the channel "test", which reads from 127.0.0.1 and nothing else."""
import base64
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]
from jobwatcher import packaged  # noqa: E402  its names are this branch's: Pathfinder, or Pathfinder Beta

SETUP, ZIPPED, FOLDER, EXE = packaged.FILES["installer"], packaged.FILES["portable"], packaged.ZIP_ROOT, packaged.APP
OLD, NEW, BROKEN, PORT = "9.9.1", "9.9.2", "9.9.3", 8977  # 9.9.3 closes with an error when it opens
if packaged.BETA:  # a beta's version ends in its build number; the workflow builds all of these as build 1
    OLD, NEW, BROKEN = f"{OLD}.1", f"{NEW}.1", f"{BROKEN}.1"
QUIET = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def tag(version):
    """The release that has this version."""
    return f"beta-v{version.rsplit('.', 1)[0]}-1" if packaged.BETA else f"v{version}"


def say(text):
    print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)


def make_key(work):
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    import sign_update
    from jobwatcher.packaged import key_id
    key = Ed25519PrivateKey.generate()
    (work / "test-key").write_bytes(key.private_bytes(s.Encoding.Raw, s.PrivateFormat.Raw, s.NoEncryption()))
    public = sign_update.public_of(key)
    (ROOT / "jobwatcher/assets" / packaged.TRUST_FILE).write_text(json.dumps({
        "channel": "test", "source": f"http://127.0.0.1:{PORT}", "keys": {key_id(public): base64.b64encode(public).decode()}, "revoked": []}))


class App:
    """One copy of the app with its own data folder, used through the address its window uses."""

    def __init__(self, exe, home):
        self.exe, self.home = Path(exe), Path(home)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))} | {"JOBWATCHER_HOME": str(home)}

    def open(self):
        (self.home / ".app_window" / "instance.json").unlink(missing_ok=True)
        subprocess.Popen([str(self.exe)], env=self.env, cwd=str(self.home))
        return self.wait_open()

    def info(self):
        try:
            return json.loads((self.home / ".app_window" / "instance.json").read_text())
        except (OSError, ValueError):
            return {}

    def call(self, path, body=None, timeout=60):
        info = self.info()
        request = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/{path}", headers={"X-Token": info["token"], "Content-Type": "application/json"},
                                         data=None if body is None else json.dumps(body).encode(), method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null")

    def wait_open(self, version=None, seconds=180, not_pid=None):
        ends = time.monotonic() + seconds
        while time.monotonic() < ends:
            info = self.info()
            if info.get("pid") and info["pid"] != not_pid:
                try:
                    got = self.call("update?target_echo=true")[1]
                    if version is None or got.get("current") == version:
                        return got
                except (OSError, KeyError, ValueError):
                    pass
            time.sleep(1)
        raise SystemExit(f"The app didn't open{' as ' + version if version else ''}. Log:\n{self.log()}")

    def log(self):
        out = []
        for name in ("job_watcher.log", ".app_window/packaged-update.json", ".app_window/packaged-update/setup.log"):
            path = self.home / name
            if path.exists():
                out.append(f"--- {name}\n" + "\n".join(path.read_text("utf-8", "replace").splitlines()[-40:]))
        return "\n".join(out)

    def close(self):
        pid = self.info().get("pid")
        if pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
            time.sleep(3)

    def wait_healthy(self, seconds=60):
        ends = time.monotonic() + seconds
        while time.monotonic() < ends:
            try:
                if json.loads((self.home / ".app_window" / "packaged-update.json").read_text())["state"] == "healthy":
                    time.sleep(2)  # the helper looks twice a second
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.5)
        raise SystemExit(f"The new version never said that it works. Log:\n{self.log()}")

    def review(self):
        status, got = self.call("update?force=true&target_echo=true")
        assert status == 200, got
        return got

    def update(self, review, seconds=60):
        """The app answers a moment before its window is there, and it only updates with one. Nobody can click that early."""
        ends = time.monotonic() + seconds
        while True:
            status, got = self.call("update/apply", {"review_id": review["review_id"]}, timeout=600)
            if status != 400 or "in its own window" not in str(got) or time.monotonic() > ends:
                return status, got
            time.sleep(1)


def seed(app):
    """Representative data: a setting changed in the app, a tracked job with notes, and a file of your own."""
    request = {"changes": {"jobs": {"years_experience": 7}}}
    info = app.info()
    r = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/settings", method="PUT", data=json.dumps(request).encode(),
                               headers={"X-Token": info["token"], "Content-Type": "application/json"})
    urllib.request.urlopen(r, timeout=60).read()
    db = sqlite3.connect(app.home / "postings.db", timeout=30)
    with db:
        db.execute("INSERT INTO jobs (key, data) VALUES (?, ?)", ("check:1", json.dumps({
            "key": "check:1", "title": "Check", "company": "Example", "status": "Applied", "notes": "my note \u00e9", "open": True, "found": "2026-12-30T00:00:00+00:00",
            "locations": ["Toronto"], "url": "https://example.invalid", "provider": "greenhouse"})))
    db.close()
    (app.home / "resume").mkdir(exist_ok=True)
    (app.home / "resume" / "mine.txt").write_text("mine")


def data_is_intact(app, backup=True):
    text = (app.home / "my_settings.toml").read_text("utf-8")
    assert "years_experience = 7" in text, "the setting changed"
    db = sqlite3.connect(app.home / "postings.db", timeout=30)
    row = db.execute("SELECT data FROM jobs WHERE key='check:1'").fetchone()
    ok = db.execute("PRAGMA integrity_check").fetchone()[0]
    db.close()
    assert row and json.loads(row[0])["notes"] == "my note \u00e9" and ok == "ok", "the tracked job changed"
    assert (app.home / "resume" / "mine.txt").read_text() == "mine"
    assert not backup or list((app.home / "backups").glob("postings-before-update-*.db")), "no backup was made"


def serve(work):
    site = work / "site"
    for folder in (site / "latest/download", *(site / f"download/{tag(v)}" for v in (NEW, BROKEN))):
        folder.mkdir(parents=True, exist_ok=True)

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return site


def publish(work, site, tamper=False, version=NEW):
    import sign_update
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    key = Ed25519PrivateKey.from_private_bytes((work / "test-key").read_bytes())
    files = site / f"download/{tag(version)}"
    for name in (SETUP, ZIPPED):
        shutil.copy2(work / version / name, files / name)
    manifest = sign_update.describe(files, version, "test")
    described = files if packaged.BETA else site / "latest/download"  # a beta is found through the list of releases
    (described / "update.json").write_bytes(manifest)
    (described / "update.json.sig").write_bytes(sign_update.sign(manifest, key))
    if packaged.BETA:
        (site / "releases.json").write_text(json.dumps([{"tag_name": tag(version), "draft": False, "prerelease": True,
                                                         "assets": [{"name": "update.json"}, {"name": "update.json.sig"}]}]))
    if tamper:
        for name in (SETUP, ZIPPED):
            body = bytearray((files / name).read_bytes())
            body[len(body) // 2] ^= 1
            (files / name).write_bytes(body)


def hold(folder):
    """Another program that has one of the app's files open."""
    held = subprocess.Popen([sys.executable, "-c", "import sys,time; f=open(sys.argv[1]); print('held',flush=True); time.sleep(1200)", str(folder / "_internal/base_library.zip")],
                            stdout=subprocess.PIPE)
    held.stdout.readline()
    return held


def let_go(held):
    held.kill()
    held.wait()


def refuses_tampering(app, work, site, folder):
    publish(work, site, tamper=True)
    review = app.review()
    assert review["can_update"] and review["latest"] == f"v{NEW}", review
    before = sorted(p.name for p in folder.parent.iterdir())
    status, got = app.update(review)
    assert status == 400 and "doesn't match its signed description" in got["detail"], (status, got)
    assert app.call("ping")[0] == 200 and sorted(p.name for p in folder.parent.iterdir()) == before
    publish(work, site)


def comes_back_from_a_broken_version(app, work, site, folder):
    """A genuine, signed update whose app ends with an error as soon as it opens."""
    ours = {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file() and not p.name.startswith("unins")}
    publish(work, site, version=BROKEN)
    pid = app.info()["pid"]
    status, got = app.update(app.review())
    assert status == 200 and got["restart"], (status, got)
    now = app.wait_open(NEW, 600, not_pid=pid)
    assert "closed with an error when it first opened" in (now.get("problem") or ""), now
    assert all((folder / name).read_bytes() == data for name, data in ours.items()), "a file of the version before is different"
    data_is_intact(app)


def installed(work, site):
    folder, home = work / "My apps \u00e9 \u65e5\u672c" / FOLDER, work / "home installed"
    home.mkdir()
    app = App(folder / EXE, home)
    done = subprocess.run([str(work / OLD / SETUP), *QUIET, "/CURRENTUSER", f"/DIR={folder}"], env=app.env, timeout=600)
    assert done.returncode == 0, f"setup ended with {done.returncode}"
    if packaged.BETA:  # the beta's installer has never opened the app after a silent setup, and doesn't need to: the helper does
        assert app.open()["current"] == OLD
    else:
        assert app.wait_open()["current"] == OLD  # a silent setup opens the app by itself
    seed(app)
    say("installed: a changed installer is refused and the app carries on")
    refuses_tampering(app, work, site, folder)
    say("installed: another program holds a file, so setup can't finish and the version you had stays complete")
    before = {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file() and not p.name.startswith("unins")}
    held = hold(folder)
    pid = app.info()["pid"]
    status, got = app.update(app.review())
    assert status == 200 and got["restart"], (status, got)
    now = app.wait_open(OLD, 600, not_pid=pid)
    assert "couldn't be put in place" in (now.get("problem") or ""), now
    let_go(held)
    assert all((folder / name).read_bytes() == data for name, data in before.items()), "a file of the old version changed"
    data_is_intact(app)
    app.close()
    assert app.open()["current"] == OLD
    say("installed: updating")
    pid = app.info()["pid"]
    status, got = app.update(app.review())
    assert status == 200 and got["restart"], (status, got)
    app.wait_open(NEW, 300, not_pid=pid)
    app.wait_healthy()
    data_is_intact(app)
    assert not (Path(os.environ["LOCALAPPDATA"]) / "Programs" / FOLDER).exists(), "it was installed somewhere else"
    app.close()
    assert app.open()["current"] == NEW
    say("installed: a new version that ends with an error is taken out again")
    comes_back_from_a_broken_version(app, work, site, folder)
    app.close()
    gone = subprocess.run([str(folder / "unins000.exe"), *QUIET], timeout=300)
    assert gone.returncode == 0
    data_is_intact(app)
    say(f"installed: updated from {OLD} to {NEW} in its own folder, reopened, data intact, uninstall keeps data")


def portable(work, site):
    home = work / "home portable"
    home.mkdir()
    parent = work / "Portable apps \u00e9"
    with zipfile.ZipFile(work / OLD / ZIPPED) as z:
        z.extractall(parent)
    folder = parent / FOLDER
    app = App(folder / EXE, home)
    publish(work, site)  # the app looks as it opens: after the broken version of the check before, it would rightly refuse this one
    assert app.open()["current"] == OLD
    seed(app)
    say("portable: a changed ZIP is refused and the app carries on")
    refuses_tampering(app, work, site, folder)
    say("portable: another program holds a file, so the update can't finish and the old version comes back")
    held = hold(folder)
    pid = app.info()["pid"]
    status, got = app.update(app.review())
    assert status == 200 and got["restart"], (status, got)
    now = app.wait_open(OLD, 300, not_pid=pid)
    assert "was kept" in (now.get("problem") or ""), now
    data_is_intact(app)
    let_go(held)
    say("portable: updating")
    pid = app.info()["pid"]
    status, got = app.update(app.review())
    assert status == 200 and got["restart"], (status, got)
    app.wait_open(NEW, 300, not_pid=pid)
    app.wait_healthy()
    data_is_intact(app)
    kept = list(parent.glob(f".pathfinder-update-*/previous/{EXE}"))
    assert len(kept) == 1, "the previous version wasn't kept"
    say("portable: the app's folder is gone, as after a power cut between the two renames; the file beside it puts the old one back")
    app.close()
    for _ in range(30):
        try:
            os.rename(folder, work / "taken away")
            break
        except OSError:
            time.sleep(1)
    subprocess.run(["cmd", "/c", str(kept[0].parent.parent / "Put Pathfinder back.cmd")], env=app.env | {"PATHFINDER_NO_PAUSE": "1"}, timeout=60, check=True)
    now = app.wait_open(OLD, 180, not_pid=app.info().get("pid"))
    assert "stopped before it was finished" in (now.get("problem") or ""), now
    data_is_intact(app)
    say("portable: updating once more")
    pid = app.info()["pid"]
    status, got = app.update(app.review())
    assert status == 200 and got["restart"], (status, got)
    app.wait_open(NEW, 300, not_pid=pid)
    app.wait_healthy()
    app.close()
    assert app.open()["current"] == NEW
    ends = time.monotonic() + 60
    while (left := sorted(p.name for p in parent.iterdir())) != [FOLDER] and time.monotonic() < ends:
        time.sleep(2)
    assert left == [FOLDER], f"left behind: {left}"
    say("portable: a new version that ends with an error is taken out again")
    comes_back_from_a_broken_version(app, work, site, folder)
    app.close()
    say(f"portable: failed safely, then updated from {OLD} to {NEW}, reopened, data intact, nothing left behind")


def main():
    if sys.platform != "win32":
        raise SystemExit("This check needs Windows.")
    if sys.argv[1] == "break":  # not for the update's own helper, which has to do its work first
        launch = ROOT / "packaging" / "launch.py"
        launch.write_text(launch.read_text(encoding="utf-8").replace("    main()", '    import sys\n    sys.exit(1) if sys.argv[1:2] != ["finish-update"] else main()'), encoding="utf-8")
        return
    todo, work = sys.argv[1], Path(sys.argv[2]).resolve()
    work.mkdir(parents=True, exist_ok=True)
    if todo == "key":
        return make_key(work)
    site = serve(work)
    which = sys.argv[3:] or ["installed", "portable"]
    for name in which:
        try:
            {"installed": installed, "portable": portable}[name](work, site)
        except BaseException:
            for home in work.glob("home *"):
                print(App("", home).log(), flush=True)
            raise


if __name__ == "__main__":
    main()
