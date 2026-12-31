"""Signed updates for the packaged Windows app (#123). Every key here is made for one test and thrown away. The real files, a
real installer and a real Windows computer are in packaging/check_packaged_update.py."""
import base64
import datetime as dt
import importlib.util
import io
import json
import stat
import threading
import zipfile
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
            z.writestr(info, data)
    return out.getvalue()


class Release:
    """A release on a server on this computer, and an app that trusts its key."""

    def __init__(self, folder, monkeypatch, version="2.0.0"):
        self.dir, self.key, self.answers, self.asked = folder / "release", Ed25519PrivateKey.generate(), {}, []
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
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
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
    made = Release(tmp_path, monkeypatch)
    yield made
    made.server.shutdown()
    made.server.server_close()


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
        assert packaged.download(found).read_bytes() == (release.dir / name).read_bytes()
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
            packaged.download(found)
        assert list(packaged.folder().iterdir()) == []


def test_redirects_leave_neither_github_nor_https(release):
    found = packaged.offer("1.0.0", "installer")
    for where in ("http://169.254.169.254/latest", "https://evil.example/x.exe", "file:///c:/x.exe", "https://user:pw@github.com/x"):
        release.answers["PathfinderSetup.exe"] = (302, b"", {"Location": where})
        with pytest.raises(Refused, match="doesn't use"):
            packaged.download(found)
    release.answers["PathfinderSetup.exe"] = (302, b"", {"Location": found["url"]})
    with pytest.raises(Refused, match="too many times"):
        packaged.download(found)
    real = {"local": False}
    for bad in ("http://github.com/x", "https://github.com:8443/x", "https://github.com.evil.example/x", "http://127.0.0.1/x"):
        with pytest.raises(Refused, match="doesn't use"):
            packaged._open(bad, real)


def test_no_room_and_stopping_leave_nothing_behind(release):
    found = packaged.offer("1.0.0", "installer")
    with pytest.raises(Refused, match="free disk space"):
        packaged.download(found, disk_usage=lambda p: type("D", (), {"free": 10})())
    with pytest.raises(Refused, match="was stopped"):
        packaged.download(found, cancelled=lambda: True)
    assert list(packaged.folder().iterdir()) == []


# ------------------------------------------------------------------ the ZIP
@pytest.mark.parametrize("name,mode", [
    ("Pathfinder/../evil.exe", 0), ("../evil.exe", 0), ("/Pathfinder/x", 0), ("C:/Pathfinder/x", 0), ("Pathfinder/a:b", 0), ("Pathfinder\\..\\x", 0),
    ("Other/x", 0), ("Pathfinder/NUL.txt", 0), ("Pathfinder/x. ", 0), ("Pathfinder//x", 0), ("Pathfinder/PATHFINDER.EXE", 0),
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
def run_portable(release, monkeypatch, current="1.0.0"):
    """The three steps in order: prepare in the old app, finish as it closes, then the new copy's helper."""
    plan = packaged.prepare(packaged.offer(current, "portable"), "portable", current)
    started = []
    assert packaged.finish(plan, start=lambda cmd, **kw: started.append(cmd))
    assert started[0][0] == str(Path(plan["staged"]) / "jobwatcher.exe") and started[0][1] == "finish-update"
    monkeypatch.setattr(packaged, "app_folder", lambda: Path(plan["staged"]).resolve())
    return plan, started


def test_the_portable_folder_is_replaced_and_the_previous_one_kept_until_the_second_start(release, monkeypatch):
    (release.home / "my_settings.toml").write_text("mine")
    plan, started = run_portable(release, monkeypatch)
    assert (release.app / "Pathfinder.exe").read_text() == "old Pathfinder.exe"  # untouched until the app has closed
    assert packaged.finish_portable(1, wait=lambda pid: None, start=lambda cmd, **kw: started.append(cmd), seconds=0)
    assert (release.app / "Pathfinder.exe").read_text() == "new Pathfinder/Pathfinder.exe" and started[-1] == [str(release.app / "Pathfinder.exe")]
    previous = release.app.with_name("Pathfinder.previous")
    assert (previous / "Pathfinder.exe").read_text() == "old Pathfinder.exe"
    monkeypatch.setattr(packaged, "app_folder", lambda: release.app)
    assert packaged.after_start("2.0.0") is None and previous.exists()
    assert packaged.after_start("2.0.0") is None and not previous.exists()
    assert [p.name for p in release.app.parent.iterdir()] == ["Pathfinder"] and not packaged.pending_path().exists()
    assert (release.home / "my_settings.toml").read_text() == "mine"


@pytest.mark.parametrize("fails_at", ["copy", "first rename", "second rename", "wait"])
def test_a_portable_update_that_fails_puts_the_old_version_back_and_opens_it(release, monkeypatch, fails_at):
    plan, started = run_portable(release, monkeypatch)
    real, calls = packaged.os.rename, []

    def rename(old, new):
        calls.append(new)
        if (fails_at, len(calls)) in (("first rename", 1), ("second rename", 2)):
            raise PermissionError("held open")
        real(old, new)
    monkeypatch.setattr(packaged.os, "rename", rename)
    if fails_at == "copy":
        monkeypatch.setattr(packaged.shutil, "copytree", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    wait = (lambda pid: packaged._fail("still open")) if fails_at == "wait" else (lambda pid: None)
    assert packaged.finish_portable(1, wait=wait, start=lambda cmd, **kw: started.append(cmd), seconds=0) is False
    assert (release.app / "Pathfinder.exe").read_text() == "old Pathfinder.exe" and started[-1] == [str(release.app / "Pathfinder.exe")]
    monkeypatch.setattr(packaged, "app_folder", lambda: release.app)
    assert "version you had was kept" in packaged.after_start("1.0.0")
    assert packaged.offer("1.0.0", "portable")  # and it can be tried again


def test_the_installer_is_checked_again_and_run_for_this_user_in_the_same_folder(release):
    plan = packaged.prepare(packaged.offer("1.0.0", "installer"), "installed", "1.0.0")
    started = []
    assert packaged.finish(plan, start=lambda cmd, **kw: started.append((cmd, kw)))
    command = started[0][0]
    assert command[0] == plan["file"] and f"/DIR={release.app}" in command and "/CURRENTUSER" in command and "/ALLUSERS" not in command
    assert "didn't finish" in packaged.after_start("1.0.0") and packaged.after_start("2.0.0") is None
    # swapped on disk between the check and the run
    plan = packaged.prepare(packaged.offer("1.0.0", "installer"), "installed", "1.0.0")
    Path(plan["file"]).write_bytes(b"something else")
    started.clear()
    assert packaged.finish(plan, start=lambda cmd, **kw: started.append(cmd)) is False and not started
    assert "is unchanged" in packaged.after_start("1.0.0")


def test_a_failed_backup_or_a_folder_that_is_not_yours_stops_before_anything_changes(release, monkeypatch):
    found = packaged.offer("1.0.0", "portable")
    monkeypatch.setattr(packaged.maintenance, "back_up_database", lambda *a: (_ for _ in ()).throw(packaged.maintenance.Failed("No room.")))
    with pytest.raises(Refused, match="No room. Nothing changed"):
        packaged.prepare(found, "portable", "1.0.0")
    assert [p.name for p in release.app.parent.iterdir()] == ["Pathfinder"] and not packaged.pending_path().exists()
    monkeypatch.setattr(packaged, "_writable", lambda place: False)
    with pytest.raises(Refused, match="never asks for administrator rights"):
        packaged.prepare(found, "installed", "1.0.0")


def test_cleaning_up_never_leaves_its_own_folders(release, tmp_path):
    keep = tmp_path / "Documents"
    keep.mkdir()
    for plan in ({"staged": str(keep)}, {"previous": str(keep)}, {"previous": str(release.app)}, {"staged": str(release.app.parent)}):
        packaged._write(packaged.pending_path(), plan)
        packaged.clean_up()
        assert keep.exists() and release.app.exists()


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


def test_an_update_replaced_after_you_reviewed_it_is_not_installed(packaged_app):
    review = updates.ReviewedUpdate()
    info = review.check("1.0.0", True, True)
    packaged_app.sign("2.1.0")
    with pytest.raises(updates.UpdateProblem, match="changed since you reviewed"):
        updates.apply(reviewed=review.target(info["review_id"]))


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
