"""Signed updates for the packaged Windows app (#123). Every key here is made for one test and thrown away. The real files, a
real installer and a real Windows computer are in packaging/check_packaged_update.py."""
import base64
import datetime as dt
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import textwrap
import threading
import time
import zipfile
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytest.importorskip("cryptography")

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from jobwatcher import packaged, updates  # noqa: E402
from jobwatcher.packaged import Refused  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NOW = dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc)
spec = importlib.util.spec_from_file_location("sign_update", ROOT / "packaging" / "sign_update.py")
signer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(signer)


def portable(extra=(), names=("Pathfinder/Pathfinder.exe", "Pathfinder/jobwatcher.exe", "Pathfinder/_internal/lib.dll")):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.writestr(name, f"new {name}")
        for name, data, mode in extra:
            info = zipfile.ZipInfo(name)
            info.external_attr = mode << 16
            z.writestr(info, data, zipfile.ZIP_DEFLATED)
    return out.getvalue()


class Release:
    """A release on a server on this computer, and an app that trusts its key."""

    def __init__(self, folder, monkeypatch, stack, version="2.0.0"):
        self.dir, self.key, self.answers, self.asked = folder / "release", Ed25519PrivateKey.generate(), {}, []
        self.slow = set()
        self.dir.mkdir()
        (self.dir / "PathfinderSetup.exe").write_bytes(b"MZ setup" * 500)
        (self.dir / "PathfinderPortable.zip").write_bytes(portable())
        self.home, self.app = folder / "home", folder / "apps" / "Pathfinder"
        self.home.mkdir()
        self.app.mkdir(parents=True)
        for name in ("Pathfinder.exe", "jobwatcher.exe"):
            (self.app / name).write_text("old " + name)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.asked.append(self.path)
                name = self.path.rsplit("/", 1)[1]
                status, body, headers = outer.answers.get(name) or (200, (outer.dir / name).read_bytes(), {})
                self.send_response(status)
                for k, v in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                try:
                    if name in outer.slow:
                        for i in range(200):
                            self.wfile.write(body[i:i + 1])
                            self.wfile.flush()
                            time.sleep(0.05)
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *args):
                pass
        self.server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        self.source = f"http://127.0.0.1:{self.server.server_address[1]}"
        public = signer.public_of(self.key)
        self.trusted = {"channel": "test", "source": self.source, "keys": {packaged.key_id(public): public}, "local": True}
        monkeypatch.setattr(packaged, "trust", lambda path=None: self.trusted)
        monkeypatch.setattr(packaged, "BASE", self.home)
        monkeypatch.setattr(packaged, "machine", lambda: "x64")
        monkeypatch.setattr(packaged, "app_folder", lambda: self.app)
        self.sign(version)

    def sign(self, release_version, key=None, **changes):
        manifest = signer.describe(self.dir, release_version, "test")
        manifest = json.dumps({**json.loads(manifest), **changes}).encode()
        (self.dir / "update.json").write_bytes(manifest)
        (self.dir / "update.json.sig").write_bytes(signer.sign(manifest, key or self.key))


@pytest.fixture
def release(tmp_path, monkeypatch):
    with ExitStack() as stack:
        made = Release(tmp_path, monkeypatch, stack)
        # Poll for shutdown promptly without shortening any client or download timeout.
        worker = threading.Thread(target=made.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        stack.callback(worker.join)
        stack.callback(made.server.shutdown)
        yield made


def spot(release):
    place = release.home / "download"
    place.mkdir(exist_ok=True)
    for old in place.iterdir():
        old.unlink()
    return place


# ------------------------------------------------------------------ off until there is a key
def test_this_repository_trusts_no_key_so_the_packaged_app_does_not_update_itself():
    data = json.loads((ROOT / "jobwatcher/assets/update_trust.json").read_text())
    assert data["keys"] == {} and data["channel"] == "stable"  # adding one is the owner's decision
    assert packaged.trust() is None and packaged.ready() is False
    with pytest.raises(Refused, match="can't check updates by itself"):
        packaged.offer("1.0.0", "installer")


@pytest.mark.parametrize("change", [
    {"source": "http://github.com/x/releases"}, {"source": "https://evil.example/releases"}, {"channel": "test"},
    {"channel": "nightly"}, {"keys": {"0" * 16: base64.b64encode(b"x" * 32).decode()}}, {"keys": {"a": "?"}}, {"keys": []},
])
def test_a_trust_file_that_makes_no_sense_means_no_updates(tmp_path, change):
    public = signer.public_of(Ed25519PrivateKey.generate())
    good = {"channel": "stable", "source": "https://github.com/PDixant/Pathfinder/releases",
            "keys": {packaged.key_id(public): base64.b64encode(public).decode()}, "revoked": []}
    path = tmp_path / "t.json"
    path.write_text(json.dumps(good))
    assert packaged.trust(path)["local"] is False
    path.write_text(json.dumps({**good, "revoked": list(good["keys"])}))
    assert packaged.trust(path) is None
    path.write_text(json.dumps({**good, **change}))
    assert packaged.trust(path) is None


def test_no_private_key_is_in_the_repository_and_a_new_one_cannot_be_put_there(tmp_path):
    with pytest.raises(SystemExit, match="outside the Pathfinder folder"):
        signer.keygen(ROOT / "key.pem", b"password")
    made = signer.keygen(tmp_path / "key.pem", b"password")
    assert b"ENCRYPTED PRIVATE KEY" in (tmp_path / "key.pem").read_bytes()
    assert all(packaged.key_id(base64.b64decode(v)) == k for k, v in made.items())
    with pytest.raises(FileExistsError):
        signer.keygen(tmp_path / "key.pem", b"password")


# ------------------------------------------------------------------ the signature and what it covers
def test_a_good_update_is_offered_for_each_kind_of_copy(release):
    for how, name in (("installer", "PathfinderSetup.exe"), ("portable", "PathfinderPortable.zip")):
        found = packaged.offer("1.0.0", how)
        assert (found["version"], found["name"]) == ("2.0.0", name) and found["url"].endswith(f"/download/v2.0.0/{name}")
        assert packaged.download(found, spot(release)).read_bytes() == (release.dir / name).read_bytes()
    assert signer.check(release.dir, release.trusted)["version"] == "2.0.0"


def test_changed_unsigned_or_wrongly_signed_descriptions_are_refused(release):
    good, sig = (release.dir / "update.json").read_bytes(), (release.dir / "update.json.sig").read_bytes()

    def refused(match="isn't signed"):
        with pytest.raises(Refused, match=match):
            packaged.offer("1.0.0", "installer")
        assert not any("/download/v" in p for p in release.asked)  # no file was asked for
    (release.dir / "update.json").write_bytes(good.replace(b"2.0.0", b"2.0.1"))
    refused()
    release.sign("2.0.0", key=Ed25519PrivateKey.generate())
    refused()
    (release.dir / "update.json").write_bytes(good)
    for bad in (b"", b"{}", b'{"signatures": []}', b'{"signatures": [{"key": 1, "sig": "AA=="}]}'):
        (release.dir / "update.json.sig").write_bytes(bad)
        refused("signature can't be read|isn't signed")
    # a signature made for something else than an update description
    raw = base64.b64encode(release.key.sign(good)).decode()
    (release.dir / "update.json.sig").write_text(json.dumps({"signatures": [{"key": next(iter(release.trusted["keys"])), "sig": raw}]}))
    refused()
    (release.dir / "update.json.sig").write_bytes(sig)
    assert packaged.offer("1.0.0", "installer")["version"] == "2.0.0"


def test_changing_keys_works_and_a_withdrawn_key_does_not(release):
    new = Ed25519PrivateKey.generate()
    public = signer.public_of(new)
    manifest = (release.dir / "update.json").read_bytes()
    (release.dir / "update.json.sig").write_bytes(signer.sign(manifest, release.key, new))
    assert packaged.offer("1.0.0", "installer")  # copies that only know the old key
    release.trusted["keys"] = {packaged.key_id(public): public}
    assert packaged.offer("1.0.0", "installer")  # copies that only know the new one
    (release.dir / "update.json.sig").write_bytes(signer.sign(manifest, release.key))
    with pytest.raises(Refused, match="isn't signed"):
        packaged.offer("1.0.0", "installer")


@pytest.mark.parametrize("changes,match", [
    ({"channel": "beta"}, "another release channel"), ({"channel": "stable"}, "another release channel"), ({"app": "pathfinder-beta"}, "not for this version"),
    ({"schema": 2}, "not for this version"), ({"platform": "macos"}, "another kind"), ({"arch": "arm64"}, "another kind"),
    ({"version": "1.0.0"}, "not newer"), ({"version": "0.9.0"}, "not newer"), ({"version": "2.0.0-beta"}, "can't read"),
    ({"version": "../../2.0.0"}, "can't read"), ({"expires": "2026-01-01T00:00:00+00:00"}, "too old"), ({"expires": None}, "no usable date"),
    ({"issued": "2199-01-01T00:00:00+00:00"}, "no usable date"), ({"artifacts": []}, "no file"),
    ({"artifacts": [{"type": "installer", "name": "..\\evil.exe", "size": 5, "sha256": "0" * 64}]}, "doesn't make sense"),
    ({"artifacts": [{"type": "installer", "name": "PathfinderSetup.exe", "size": 10**12, "sha256": "0" * 64}]}, "doesn't make sense"),
    ({"artifacts": [{"type": "installer", "name": "PathfinderSetup.exe", "size": True, "sha256": "0" * 64}]}, "doesn't make sense"),
    ({"artifacts": [{"type": "installer", "name": "PathfinderSetup.exe", "size": 5, "sha256": "short"}]}, "doesn't make sense"),
])
def test_a_genuine_description_of_the_wrong_thing_is_refused(release, changes, match):
    release.sign("2.0.0", **changes)
    with pytest.raises(Refused, match=match):
        packaged.offer("1.0.0", "installer")


def test_an_older_release_cannot_be_offered_again_after_a_newer_one(release):
    assert packaged.offer("1.0.0", "installer")["version"] == "2.0.0"
    release.sign("1.5.0")  # genuine, newer than this copy, but older than what was offered
    with pytest.raises(Refused, match="something older"):
        packaged.offer("1.0.0", "installer")
    release.sign("2.0.0", issued=(NOW - dt.timedelta(days=90)).isoformat())  # an earlier description of the same version
    with pytest.raises(Refused, match="something older"):
        packaged.offer("1.0.0", "installer")


# ------------------------------------------------------------------ the download
def test_a_file_that_is_not_the_signed_one_is_thrown_away(release):
    real = (release.dir / "PathfinderSetup.exe").read_bytes()
    found = packaged.offer("1.0.0", "installer")
    for body, headers, match in (
            (real[:-1] + b"X", {}, "doesn't match"), (real + b"more", {}, "larger"), (real[:-10], {}, "stopped early"),
            (real[:100], {"Content-Length": str(len(real))}, "didn't finish")):
        release.answers["PathfinderSetup.exe"] = (200, body, headers)
        with pytest.raises(Refused, match=match):
            packaged.download(found, spot(release))
        assert list(spot(release).iterdir()) == []


def test_redirects_leave_neither_github_nor_https(release):
    found = packaged.offer("1.0.0", "installer")
    for where in ("http://169.254.169.254/latest", "https://evil.example/x.exe", "file:///c:/x.exe", "https://user:pw@github.com/x"):
        release.answers["PathfinderSetup.exe"] = (302, b"", {"Location": where})
        with pytest.raises(Refused, match="doesn't use"):
            packaged.download(found, spot(release))
    release.answers["PathfinderSetup.exe"] = (302, b"", {"Location": found["url"]})
    with pytest.raises(Refused, match="too many times"):
        packaged.download(found, spot(release))
    real = {"local": False}
    for bad in ("http://github.com/x", "https://github.com:8443/x", "https://github.com.evil.example/x", "http://127.0.0.1/x"):
        with pytest.raises(Refused, match="doesn't use"):
            packaged._open(bad, real)


def test_no_room_and_stopping_leave_nothing_behind(release):
    found = packaged.offer("1.0.0", "installer")
    with pytest.raises(Refused, match="free disk space"):
        packaged.download(found, spot(release), disk_usage=lambda p: type("D", (), {"free": 10})())
    with pytest.raises(Refused, match="was stopped"):
        packaged.download(found, spot(release), cancelled=lambda: True)
    assert list(spot(release).iterdir()) == []


def test_a_server_that_sends_one_byte_at_a_time_cannot_go_past_the_time_limit(release, monkeypatch):
    release.slow = {"update.json", "PathfinderSetup.exe"}
    monkeypatch.setattr(packaged, "SMALL_SECONDS", 0.3)
    begun = time.monotonic()
    with pytest.raises(Refused, match="took too long"):
        packaged.offer("1.0.0", "installer")
    release.slow.remove("update.json")
    monkeypatch.setattr(packaged, "SMALL_SECONDS", 60)
    monkeypatch.setattr(packaged, "DOWNLOAD_SECONDS", 0.3)
    with pytest.raises(Refused, match="took too long"):
        packaged.download(packaged.offer("1.0.0", "installer"), spot(release))
    assert time.monotonic() - begun < 5


# ------------------------------------------------------------------ the ZIP
@pytest.mark.parametrize("name,mode", [
    ("Pathfinder/../evil.exe", 0), ("../evil.exe", 0), ("/Pathfinder/x", 0), ("C:/Pathfinder/x", 0), ("Pathfinder/a:b", 0), ("Pathfinder\\..\\x", 0),
    ("Other/x", 0), ("Pathfinder/NUL.txt", 0), ("Pathfinder/x. ", 0), ("Pathfinder//x", 0), ("Pathfinder/PATHFINDER.EXE", 0), ("Pathfinder/_internal", 0),
    ("Pathfinder/link", stat.S_IFLNK | 0o777),
])
def test_unsafe_zip_entries_stop_the_whole_unpacking(tmp_path, name, mode):
    archive, target = tmp_path / "x.zip", tmp_path / "out"
    archive.write_bytes(portable([(name, "evil", mode)]))
    with pytest.raises(Refused):
        packaged.unpack(archive, target)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.zip"]


def test_damaged_huge_and_unrelated_zips_are_refused(tmp_path, monkeypatch):
    archive, target = tmp_path / "x.zip", tmp_path / "out"
    for body in (b"not a zip", portable()[:-40], portable(names=("Pathfinder/readme.txt",))):
        archive.write_bytes(body)
        with pytest.raises(Refused):
            packaged.unpack(archive, target)
        assert not target.exists()
    archive.write_bytes(portable())
    monkeypatch.setattr(packaged, "MAX_UNPACKED", 10)
    with pytest.raises(Refused, match="too large"):
        packaged.unpack(archive, target)


# ------------------------------------------------------------------ installing
class Program:
    """Stands in for a started program: what it does when started, and the code it ends with (None: still open)."""

    def __init__(self, code=None, wait=0):
        self.code, self.waits, self.pid = code, wait, 1

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        if self.waits is None:
            raise subprocess.TimeoutExpired("setup", timeout)
        return self.waits


class Computer:
    """Runs the steps of an update in order, with programs that only write files."""

    def __init__(self, release, monkeypatch, how, opens=None, setup=None):
        self.release, self.patch, self.how, self.opened, self.commands = release, monkeypatch, how, [], []
        self.opens = opens or (lambda: self.start("2.0.0") or Program())
        self.setup = setup or self.replace_files
        self.plan = packaged.prepare(packaged.offer("1.0.0", "installer" if how == "installed" else "portable"), how, "1.0.0")
        self.work, self.place = packaged._places(self.plan)

    def replace_files(self, count=2, code=0):
        for name in ("Pathfinder.exe", "jobwatcher.exe")[:count]:
            (self.release.app / name).write_text("new " + name)
        return Program(wait=code)

    def begin(self, command, **kw):
        self.commands.append(command)
        name = Path(command[0]).name
        if name == "PathfinderSetup.exe":
            return self.setup()
        if name == "Pathfinder.exe":
            self.opened.append((self.release.app / name).read_text())
            return self.opens() if self.opened[-1].startswith("new") else Program()
        return Program()

    def close(self):
        return packaged.finish(self.plan, start=self.begin)

    def help(self, seconds=0, wait=lambda pid: None):
        self.patch.setattr(packaged, "app_folder", lambda: (self.place / ("previous" if self.how == "installed" else "new")).resolve())
        try:
            return packaged.Helper(self.begin, wait, seconds).run(1)
        finally:
            self.patch.setattr(packaged, "app_folder", lambda: self.release.app)

    def start(self, version):
        """The app opens as this version: what it says about the last update."""
        self.patch.setattr(packaged, "app_folder", lambda: self.release.app)
        said = packaged.after_start(version)
        packaged.confirm_healthy(version)
        return said

    def old(self):
        return all((self.release.app / n).read_text() == "old " + n for n in packaged.PROGRAMS)

    def new(self):
        return all((self.release.app / n).read_text().startswith("new ") for n in packaged.PROGRAMS)

    def nothing_left(self):
        return [p.name for p in self.release.app.parent.iterdir()] == ["Pathfinder"] and [p.name for p in packaged.folder().iterdir()] == []


@pytest.mark.parametrize("how", ["portable", "installed"])
def test_an_update_installs_and_keeps_the_previous_version_until_a_second_good_start(release, monkeypatch, how):
    (release.home / "my_settings.toml").write_text("mine")
    pc = Computer(release, monkeypatch, how)
    assert pc.old() and pc.close() and pc.old()  # untouched until the app has closed
    helper = pc.commands[0]
    assert helper[1] == "finish-update" and release.app not in Path(helper[0]).parents
    assert pc.help() and pc.new() and pc.opened == ["new Pathfinder/Pathfinder.exe" if how == "portable" else "new Pathfinder.exe"]
    assert packaged._journal()["state"] == "healthy"
    assert (pc.place / "previous" / "Pathfinder.exe").read_text() == "old Pathfinder.exe"
    assert pc.start("2.0.0") is None and pc.nothing_left() and not packaged.pending_path().exists()
    assert pc.start("2.0.0") is None and pc.new() and (release.home / "my_settings.toml").read_text() == "mine"
    if how == "installed":
        setup = pc.commands[1]
        assert f"/DIR={release.app}" in setup and "/CURRENTUSER" in setup and "/ALLUSERS" not in setup


@pytest.mark.parametrize("how", ["portable", "installed"])
def test_a_new_version_that_closes_with_an_error_is_taken_out_again(release, monkeypatch, how):
    pc = Computer(release, monkeypatch, how, opens=lambda: Program(code=1))
    pc.close()
    assert pc.help() is False and pc.old() and [o[:3] for o in pc.opened] == ["new", "old"]
    assert "closed with an error" in pc.start("1.0.0") and pc.nothing_left()
    assert packaged.offer("1.0.0", "portable")  # and it can be tried again


def test_a_new_version_you_closed_yourself_or_that_is_still_open_stays(release, monkeypatch):
    monkeypatch.setattr(packaged, "HEALTH_SECONDS", 0.1)
    for program in (Program(code=0), Program()):
        pc = Computer(release, monkeypatch, "portable", opens=lambda p=program: p)
        pc.close()
        assert pc.help() and pc.new() and (pc.place / "previous" / "Pathfinder.exe").exists()
        pc.start("2.0.0")  # healthy now
        pc.start("2.0.0")
        for name in packaged.PROGRAMS:
            (release.app / name).write_text("old " + name)


def test_a_version_that_cannot_open_your_jobs_never_removes_the_previous_one(release, monkeypatch):
    pc = Computer(release, monkeypatch, "portable", opens=lambda: Program(code=0))
    pc.close()
    pc.help()
    (release.home / "postings.db").write_bytes(b"not a database" * 100)
    for _ in range(3):
        pc.start("2.0.0")
        assert (pc.place / "previous" / "Pathfinder.exe").exists() and packaged._journal()["state"] == "installed"
    assert not packaged.confirm_healthy("2.0.0", answers=lambda: False)


@pytest.mark.parametrize("fails_at", ["copy", "first rename", "second rename", "wait"])
def test_a_portable_update_that_fails_puts_the_old_version_back_and_opens_it(release, monkeypatch, fails_at):
    pc = Computer(release, monkeypatch, "portable")
    pc.close()
    real, calls = packaged.os.rename, []

    def rename(old, new):
        calls.append(new)
        if (fails_at, len(calls)) in (("first rename", 1), ("second rename", 2)):
            raise PermissionError("held open")
        real(old, new)
    monkeypatch.setattr(packaged.os, "rename", rename)
    if fails_at == "copy":
        monkeypatch.setattr(packaged.shutil, "copytree", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    assert pc.help(wait=(lambda pid: packaged._fail("still open")) if fails_at == "wait" else (lambda pid: None)) is False
    assert pc.old() and pc.opened == ["old Pathfinder.exe"]
    assert "version 1.0.0 was kept" in pc.start("1.0.0") and pc.nothing_left()


@pytest.mark.parametrize("count,code,says", [(0, 2, "was kept"), (1, 5, "was put back"), (2, 1, "was put back"), (1, None, "was put back")])
def test_an_installer_that_fails_is_stopped_or_times_out_is_undone_from_the_copy(release, monkeypatch, count, code, says):
    pc = Computer(release, monkeypatch, "installed")
    pc.setup = lambda: pc.replace_files(count, code)
    pc.close()
    assert pc.help() is False and pc.old() and pc.opened == ["old Pathfinder.exe"]
    assert says in pc.start("1.0.0") and pc.nothing_left()


def test_when_the_previous_version_cannot_be_put_back_its_copy_stays_and_no_update_starts(release, monkeypatch):
    pc = Computer(release, monkeypatch, "installed")
    pc.setup = lambda: pc.replace_files(1, 5)
    pc.close()
    real = packaged.os.replace
    monkeypatch.setattr(packaged.os, "replace", lambda a, b: real(a, b) if release.app not in Path(b).parents else (_ for _ in ()).throw(PermissionError()))
    assert pc.help() is False
    monkeypatch.setattr(packaged.os, "replace", real)
    assert packaged.RECOVERY in pc.start("1.0.0") and (pc.work / "previous" / "Pathfinder.exe").exists()
    with pytest.raises(Refused, match="couldn't be put back"):
        packaged.prepare(packaged.offer("1.0.0", "installer"), "installed", "1.0.0")
    for name in packaged.PROGRAMS:  # what the file to double-click does
        (release.app / name).write_bytes((pc.work / "previous" / name).read_bytes())
    pc.start("1.0.0")
    assert pc.nothing_left() and pc.old()


# Files changed between the check and the use
@pytest.mark.parametrize("how,change", [("portable", "helper"), ("portable", "library"), ("portable", "added"), ("portable", "gone"), ("portable", "archive"),
                                        ("installed", "helper"), ("installed", "archive"), ("installed", "signature"), ("portable", "signature")])
def test_nothing_is_run_when_a_prepared_file_changed(release, monkeypatch, how, change):
    pc = Computer(release, monkeypatch, how)
    root = pc.place / ("previous" if how == "installed" else "new")
    if change == "helper":
        (root / "jobwatcher.exe").write_text("swapped")
    elif change == "library":
        (root / "_internal" / "lib.dll").write_text("swapped")
    elif change == "added":
        (root / "_internal" / "version.dll").write_text("loaded before the real one")
    elif change == "gone":
        (root / "_internal" / "lib.dll").unlink()
    elif change == "archive":
        (pc.work / packaged.FILES["installer" if how == "installed" else "portable"]).write_bytes(b"swapped")
    else:
        pc.plan["signed"]["signature"] = base64.b64encode(signer.sign(base64.b64decode(pc.plan["signed"]["manifest"]), Ed25519PrivateKey.generate())).decode()
    assert pc.close() is False and pc.commands == [] and pc.old()
    assert "didn't start" in pc.start("1.0.0") and pc.nothing_left()


def test_the_helper_checks_again_before_it_changes_the_app(release, monkeypatch):
    pc = Computer(release, monkeypatch, "portable")
    pc.close()
    (pc.place / "new" / "_internal" / "lib.dll").write_text("swapped after the helper started")
    assert pc.help() is False and pc.old()
    pc.start("1.0.0")
    pc = Computer(release, monkeypatch, "installed")
    pc.close()
    (pc.work / "PathfinderSetup.exe").write_bytes(b"swapped")
    assert pc.help() is False and pc.old() and not any("PathfinderSetup" in c[0] for c in pc.commands)


# An update that stops dead at any point, and what the next start makes of it. The helper is another process that really ends.
DIES = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from jobwatcher import packaged
app, helper, stop, trust = Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], eval(sys.argv[5])
packaged.trust = lambda path=None: trust
packaged.app_folder = lambda: helper.resolve()
real = {"rename": os.rename, "save": packaged._write, "copy": packaged.shutil.copytree}
def rename(a, b):
    n = rename.n = rename.n + 1
    if stop == f"before rename {n}": os._exit(9)
    real["rename"](a, b)
    if stop == f"after rename {n}": os._exit(9)
rename.n = 0
def write(path, data):
    if stop == f"before saying {data.get('state')}": os._exit(9)
    real["save"](path, data)
    if stop == f"after saying {data.get('state')}": os._exit(9)
def copy(a, b, *rest, **more):
    real["copy"](a, b, *rest, **more)
    if Path(b).name != "ready": return
    if stop == "after copying": os._exit(9)
os.rename, packaged._write, packaged.shutil.copytree = rename, write, copy
class Setup:
    pid = 1
    def __init__(self, command, **kw): self.command = command
    def poll(self): return 0
    def wait(self, timeout=None):
        (app / "Pathfinder.exe").write_text("new Pathfinder.exe")
        if stop == "inside setup": os._exit(9)
        (app / "jobwatcher.exe").write_text("new jobwatcher.exe")
        return 0
packaged.Helper(Setup, lambda pid: None, 0).run(1)
"""


def helper_that_dies(release, pc, stop):
    where = pc.place / ("previous" if pc.how == "installed" else "new")
    done = subprocess.run([sys.executable, "-c", textwrap.dedent(DIES), str(ROOT), str(release.app), str(where), stop, repr(release.trusted)],
                          env={**os.environ, "JOBWATCHER_HOME": str(release.home)}, capture_output=True, text=True, timeout=60)
    assert done.returncode == 9, done.stderr


@pytest.mark.parametrize("stop,where", [
    ("after copying", "old"), ("before saying swapping", "old"), ("before rename 1", "old"), ("after rename 1", "missing"), ("before rename 2", "missing"),
    ("after rename 2", "new"), ("before saying installed", "new"), ("after saying installed", "new"),
])
def test_a_portable_update_that_stops_dead_can_always_be_finished_or_undone(release, monkeypatch, stop, where):
    pc = Computer(release, monkeypatch, "portable")
    pc.close()
    helper_that_dies(release, pc, stop)
    if where == "missing":
        assert not release.app.exists() and (pc.place / "previous" / "Pathfinder.exe").exists()
        text = (pc.place / packaged.RECOVERY).read_text(encoding="utf-8")
        assert f'move "%~dp0previous" "{release.app}"' in text
        assert packaged.clean_up(packaged._journal()) is False and (pc.place / "previous").exists()  # never the only copy left
        os.rename(pc.place / "previous", release.app)  # what that file does; the Windows check runs the file itself
        where = "old"
    if where == "old":
        assert pc.old() and "stopped before it was finished" in pc.start("1.0.0")
        assert pc.nothing_left()
        assert Computer(release, monkeypatch, "portable").close()  # and it can be tried again
    else:
        assert pc.new() and pc.start("2.0.0") is None and (pc.place / "previous").exists()
        assert pc.start("2.0.0") is None and pc.nothing_left()


@pytest.mark.parametrize("stop,where", [("after saying installing", "old"), ("inside setup", "mixed"), ("before saying installed", "new")])
def test_an_installer_update_that_stops_dead_is_told_apart(release, monkeypatch, stop, where):
    pc = Computer(release, monkeypatch, "installed")
    pc.close()
    helper_that_dies(release, pc, stop)
    if where == "new":
        assert pc.new() and pc.start("2.0.0") is None and pc.start("2.0.0") is None and pc.nothing_left()
        return
    said = pc.start("1.0.0")
    assert "stopped before it was finished" in said and ("download PathfinderSetup.exe" in said) == (where == "mixed")
    assert (pc.work / "previous").exists() == (where == "mixed")


# Whose folders are whose
def test_folders_that_only_look_like_an_updates_are_never_touched(release, monkeypatch):
    beside = release.app.parent
    for name in ("Pathfinder.new", "Pathfinder.previous", ".pathfinder-update-0123456789abcdef", ".pathfinder-update-mine"):
        (beside / name).mkdir()
        (beside / name / "mine.txt").write_text("mine")
    (packaged.folder() / "0123456789abcdef").mkdir(parents=True)
    (packaged.folder() / "0123456789abcdef" / "mine.txt").write_text("mine")
    packaged._write(packaged.pending_path(), {"id": "0123456789abcdef", "kind": "portable", "from": "1.0.0", "to": "2.0.0", "app": str(release.app), "state": "healthy"})
    with pytest.raises(Refused, match="couldn't be removed"):
        packaged.prepare(packaged.offer("1.0.0", "portable"), "portable", "1.0.0")
    packaged.pending_path().unlink()
    pc = Computer(release, monkeypatch, "portable")
    pc.close()
    assert pc.help() and pc.start("2.0.0") is None
    assert len(list(beside.glob("*/mine.txt"))) == 4 and (packaged.folder() / "0123456789abcdef" / "mine.txt").exists()


@pytest.mark.parametrize("change", [{"id": "../../../Documents"}, {"id": 5}, {"id": "0" * 15}, {"kind": "other"}, {"app": "relative"}, {"to": "latest"}, {"state": None}, None, []])
def test_a_journal_that_makes_no_sense_changes_nothing(release, monkeypatch, change):
    good = {"id": "0123456789abcdef", "kind": "portable", "from": "1.0.0", "to": "2.0.0", "app": str(release.app), "state": "started"}
    packaged._write(packaged.pending_path(), {**good, **change} if change else change)
    assert packaged._journal() == {} and packaged.after_start("1.0.0") is None and packaged.confirm_healthy("1.0.0") is False
    with pytest.raises(Refused, match="no update waiting"):
        packaged.Helper(None, lambda pid: None, 0).run(1)


@pytest.mark.skipif(os.name == "nt", reason="making links needs a right that ordinary Windows accounts don't have")
def test_links_are_neither_followed_nor_removed(release, monkeypatch, tmp_path):
    keep = tmp_path / "Documents"
    keep.mkdir()
    (keep / "mine.txt").write_text("mine")
    pc = Computer(release, monkeypatch, "portable")
    (pc.place / "new" / "_internal" / "docs").symlink_to(keep)
    assert pc.close() is False
    (pc.place / "link").symlink_to(keep)
    pc.start("1.0.0")
    assert (keep / "mine.txt").exists() and pc.nothing_left()
    plan = {**pc.plan, "state": "healthy"}
    pc.place.symlink_to(keep)
    (keep / packaged.MARKER).write_text(json.dumps({"id": plan["id"]}))
    assert packaged.clean_up(plan) is False and (keep / "mine.txt").exists()


@pytest.mark.skipif(os.name != "nt", reason="junctions are a Windows thing")
def test_junctions_are_neither_followed_nor_removed_on_windows(release, monkeypatch, tmp_path):
    """Unlike links, any Windows account can make these."""
    keep = tmp_path / "Documents"
    keep.mkdir()
    (keep / "mine.txt").write_text("mine")

    def junction(at):
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(keep)], check=True, capture_output=True)
        assert packaged._linked(at) and not at.is_symlink()
    pc = Computer(release, monkeypatch, "portable")
    junction(pc.place / "new" / "_internal" / "docs")
    assert pc.close() is False and pc.commands == []
    pc.start("1.0.0")
    assert (keep / "mine.txt").read_text() == "mine" and pc.old()
    junction(release.app.parent / f".pathfinder-update-{'0' * 16}")
    (keep / packaged.MARKER).write_text(json.dumps({"id": "0" * 16}))
    assert packaged.clean_up({**pc.plan, "id": "0" * 16, "state": "healthy"}) is False and (keep / "mine.txt").exists()


def test_undoing_twice_changes_nothing_more(release, monkeypatch):
    for how in ("portable", "installed"):
        pc = Computer(release, monkeypatch, how, opens=lambda: Program(code=1))
        pc.close()
        pc.help()
        said = packaged._journal()["why"]
        packaged.Helper(pc.begin, lambda pid: None, 0).undo(packaged._journal(), release.app, pc.work, pc.place, "Again")
        assert pc.old() and "version 1.0.0 was kept" in packaged._journal()["why"] and said
        pc.start("1.0.0")
        assert pc.nothing_left()


def test_your_own_files_in_the_apps_folder_stop_the_update(release, monkeypatch):
    (release.app / "resume.docx").write_text("mine")
    with pytest.raises(Refused, match="resume.docx"):
        packaged.prepare(packaged.offer("1.0.0", "portable"), "portable", "1.0.0")
    assert (release.app / "resume.docx").exists() and not packaged.pending_path().exists()
    (release.app / "resume.docx").unlink()
    for home in (release.app / "data", release.app, release.app.parent):
        home.mkdir(exist_ok=True)
        monkeypatch.setattr(packaged, "BASE", home)
        with pytest.raises(Refused, match="one inside the other"):
            packaged._layout(release.app, "portable")


def test_room_is_counted_from_what_the_zip_unpacks_to(release, monkeypatch):
    (release.dir / "PathfinderPortable.zip").write_bytes(portable([("Pathfinder/_internal/big", b"\0" * 5_000_000, 0)]))
    release.sign("2.0.0")
    found = packaged.offer("1.0.0", "portable")
    assert found["size"] < 100_000
    space = lambda p: type("D", (), {"free": packaged.SPARE_BYTES + 6_000_000})()  # noqa: E731  enough for one copy, not for two
    with pytest.raises(Refused, match="free disk space"):
        packaged.prepare(found, "portable", "1.0.0", disk_usage=space)
    assert not packaged.pending_path().exists() and [p.name for p in release.app.parent.iterdir()] == ["Pathfinder"]


def test_a_failed_backup_or_a_folder_that_is_not_yours_stops_before_anything_changes(release, monkeypatch):
    found = packaged.offer("1.0.0", "portable")
    monkeypatch.setattr(packaged.maintenance, "back_up_database", lambda *a: (_ for _ in ()).throw(packaged.maintenance.Failed("No room.")))
    with pytest.raises(Refused, match="No room. Nothing changed"):
        packaged.prepare(found, "portable", "1.0.0")
    assert [p.name for p in release.app.parent.iterdir()] == ["Pathfinder"] and not packaged.pending_path().exists()
    monkeypatch.setattr(packaged, "_writable", lambda place: False)
    with pytest.raises(Refused, match="never asks for administrator rights"):
        packaged.prepare(found, "installed", "1.0.0")


def test_a_second_helper_and_a_start_during_the_update_stay_out_of_the_way(release, monkeypatch):
    pc = Computer(release, monkeypatch, "portable")
    pc.close()
    with packaged.lock():
        assert pc.start("1.0.0") is None and packaged._journal()["state"] == "started" and pc.place.exists()
    assert pc.help()
    with pytest.raises(Refused, match="no update waiting"):
        pc.help()


# ------------------------------------------------------------------ through the app's own update code
@pytest.fixture
def packaged_app(release, monkeypatch):
    monkeypatch.setattr(updates, "kind", lambda: "portable")
    monkeypatch.setattr(updates, "BASE", release.home)
    monkeypatch.setitem(updates.LAST_UPDATE, "problem", None)
    updates.cache_path().unlink(missing_ok=True)
    return release


def test_check_review_and_apply_with_the_updater_the_window_uses(packaged_app):
    review = updates.ReviewedUpdate()
    info = review.check("1.0.0", True, True)
    assert info["can_update"] and info["latest"] == "v2.0.0" and not info["problem"]
    result = updates.apply(reviewed=review.target(info["review_id"]))
    assert result["installer"] and result["to"] == "2.0.0" and callable(result["finish"])


def test_a_prepared_update_goes_on_while_the_window_reads_the_last_check(packaged_app, monkeypatch):
    """Windows can't delete a file that is open. The window asks for updates when it opens, so that read and the update met."""
    reviewed = updates.ReviewedUpdate().check("1.0.0", True)
    assert reviewed["can_update"]
    unlink, refused = Path.unlink, []

    def in_use(path, *args, **kwargs):
        if path == updates.cache_path():
            refused.append(path)
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", in_use)
    assert callable(updates.apply(reviewed=reviewed)["finish"]) and refused


def test_an_update_replaced_after_you_reviewed_it_is_not_installed(packaged_app):
    review = updates.ReviewedUpdate()
    info = review.check("1.0.0", True, True)
    packaged_app.sign("2.1.0")
    with pytest.raises(updates.UpdateProblem, match="changed since you reviewed"):
        updates.apply(reviewed=review.target(info["review_id"]))


def test_an_update_the_app_could_not_close_for_leaves_nothing(packaged_app):
    review = updates.ReviewedUpdate()
    reviewed = review.target(review.check("1.0.0", True, True)["review_id"])
    with pytest.raises(updates.UpdateBusy):
        updates.apply(reviewed=reviewed, before_install=lambda: (_ for _ in ()).throw(updates.UpdateBusy("busy")))
    assert [p.name for p in packaged_app.app.parent.iterdir()] == ["Pathfinder"] and not packaged.pending_path().exists()


def test_two_updates_at_once_and_an_update_during_a_run_wait(packaged_app):
    review = updates.ReviewedUpdate()
    reviewed = review.target(review.check("1.0.0", True, True)["review_id"])
    with updates.RunLock(packaged_app.home / ".app_window" / "packaged-update.lock"):
        with pytest.raises(updates.UpdateBusy):
            updates.apply(reviewed=reviewed)


def test_a_refused_update_says_why_and_offers_nothing(packaged_app):
    packaged_app.sign("2.0.0", key=Ed25519PrivateKey.generate())
    info = updates.check("1.0.0", force=True)
    assert not info["can_update"] and "isn't signed" in info["problem"]
