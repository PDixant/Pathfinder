"""An installed Windows copy runs an installer only when its signed description, channel, version and bytes all match."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

pytest.importorskip("cryptography")

from jobwatcher import channel, native_update, updates  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REPO = "PDixant/Pathfinder"
INSTALLER = b"MZ pretend installer " * 1000


def tool():
    spec = importlib.util.spec_from_file_location("update_manifest", ROOT / "packaging" / "update_manifest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Reply:
    def __init__(self, status, body=b"", headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i:i + size]


@pytest.fixture
def github(tmp_path, monkeypatch):
    """A beta build 5, with a signed prerelease for build 7 on a pretend GitHub."""
    for name, value in {"CHANNEL": "beta", "BETA": True, "APP_ID": "PDixant.Pathfinder.Beta"}.items():
        monkeypatch.setattr(channel, name, value)
    monkeypatch.setattr(native_update, "__version__", "1.10.0")
    monkeypatch.setattr(native_update.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(native_update.tempfile, "tempdir", str(tmp_path))
    signer = tool()
    public = signer.keygen(tmp_path / "key.pem", b"")
    build_file = tmp_path / "update_build.json"
    build_file.write_text(json.dumps({"public_key": public, "build": 5}))
    monkeypatch.setattr(native_update, "BUILD_FILE", build_file)
    out = tmp_path / "release"
    out.mkdir()
    (out / "Setup.exe").write_bytes(INSTALLER)

    def publish(tag="beta-v1.10.0-7", signed_channel="beta", key=tmp_path / "key.pem", installer=INSTALLER, **flags):
        signer.sign(out / "Setup.exe", signed_channel, tag, key, b"")
        base = f"https://github.com/{REPO}/releases/download/{tag}/"
        files = {name: (out / name).read_bytes() for name in ("update.json", "update.json.sig")}
        files["Setup.exe"] = installer
        release = {"tag_name": tag, "draft": False, "prerelease": True,
                   "assets": [{"name": n, "browser_download_url": base + n} for n in files], **flags}
        served = {base + n: Reply(302, headers={"Location": f"https://objects.githubusercontent.com/{n}"}) for n in files}
        served.update({f"https://objects.githubusercontent.com/{n}": Reply(200, b) for n, b in files.items()})
        served[f"https://api.github.com/repos/{REPO}/releases?per_page=30"] = Reply(200, json.dumps([release]).encode())
        monkeypatch.setattr(native_update.requests, "get", lambda url, **_: served.get(url, Reply(404)))
        return served

    publish.folder = tmp_path
    return publish


def left_behind(folder):
    return list(folder.glob(native_update.FOLDER_PREFIX + "*"))


def test_a_newer_signed_build_is_offered_downloaded_and_checked(github):
    github()
    found = native_update.check(REPO)
    assert found["newer"] and found["can_update"] and found["release"] == "beta-v1.10.0-7"
    assert found["tree"] == hashlib.sha256(INSTALLER).hexdigest()
    assert native_update.download(REPO, found).read_bytes() == INSTALLER


@pytest.mark.parametrize("tag", ["beta-v1.10.0-5", "beta-v1.10.0-4", "beta-v1.9.0-99"])
def test_the_same_or_an_older_build_is_never_offered(github, tag):
    github(tag=tag)
    assert native_update.check(REPO)["newer"] is False
    with pytest.raises(native_update.Refused):
        native_update.download(REPO, {"release": tag})


@pytest.mark.parametrize("flags", [{"draft": True}, {"prerelease": False}])
def test_drafts_and_stable_releases_are_not_beta_updates(github, flags):
    github(**flags)
    assert native_update.check(REPO)["newer"] is False


def test_another_key_is_refused(github):
    other = github.folder / "other.pem"
    tool().keygen(other, b"")
    github(key=other)
    with pytest.raises(native_update.Refused, match="signature is wrong"):
        native_update.check(REPO)


def test_a_changed_description_is_refused(github):
    served = github()
    url = "https://objects.githubusercontent.com/update.json"
    served[url] = Reply(200, served[url].body.replace(b"1.10.0", b"9.10.0"))
    with pytest.raises(native_update.Refused, match="signature is wrong"):
        native_update.check(REPO)


def test_a_description_signed_for_stable_is_refused(github):
    served = github()
    signer, out = tool(), github.folder / "release"
    signer.sign(out / "Setup.exe", "stable", "v1.11.0", github.folder / "key.pem", b"")
    for name in ("update.json", "update.json.sig"):
        served[f"https://objects.githubusercontent.com/{name}"] = Reply(200, (out / name).read_bytes())
    with pytest.raises(native_update.Refused, match="different app, channel or release"):
        native_update.check(REPO)


@pytest.mark.parametrize("sent", [INSTALLER[:-7], b"X" + INSTALLER[1:], INSTALLER + b"more"])
def test_a_broken_or_changed_download_is_removed(github, sent):
    github(installer=sent)
    github_found = {"release": "beta-v1.10.0-7", "tree": hashlib.sha256(INSTALLER).hexdigest()}
    with pytest.raises(native_update.Refused):
        native_update.download(REPO, github_found)
    assert left_behind(github.folder) == []


def test_a_redirect_away_from_github_is_refused(github):
    served = github()
    served[f"https://github.com/{REPO}/releases/download/beta-v1.10.0-7/update.json"] = Reply(
        302, headers={"Location": "https://example.com/update.json"})
    with pytest.raises(native_update.Refused, match="unexpected"):
        native_update.check(REPO)


def test_off_without_a_key_or_outside_an_installed_windows_copy(github, monkeypatch):
    assert not native_update.available()  # a source copy
    monkeypatch.setattr(native_update.sys, "platform", "win32")
    monkeypatch.setattr(native_update, "installed_copy", lambda: True)
    assert native_update.available()
    native_update.BUILD_FILE.write_text("{}")
    assert not native_update.available()


def test_the_installer_is_told_the_chosen_folder_and_to_reopen_the_app():
    command = native_update.installer_command("setup.exe", r"E:\My apps é 日本\Pathfinder Beta")
    assert r"/DIR=E:\My apps é 日本\Pathfinder Beta" in command
    assert "/RELAUNCH=1" in command and "/CLOSEAPPLICATIONS" in command
    assert "{param:RELAUNCH|0}" in (ROOT / "packaging" / "pathfinder-beta.iss").read_text(encoding="utf-8")


def test_the_updater_installs_only_after_everything_checks_out(github, monkeypatch):
    github()
    started, order = [], []
    monkeypatch.setattr(native_update, "available", lambda: True)
    monkeypatch.setattr(native_update, "launch", lambda path: (order.append("launch"), started.append(path.read_bytes())))
    monkeypatch.setattr(updates, "kind", lambda: "installed")
    monkeypatch.setattr(updates, "REPO", REPO)
    reviewed = {**native_update.check(REPO), "kind": "installed"}
    result = updates.apply(reviewed=reviewed, before_install=lambda: order.append("save"))
    assert result["installer"] and result["to"] == "beta-v1.10.0-7"
    assert started == [INSTALLER] and order == ["save", "launch"]

    github(installer=b"tampered")
    with pytest.raises(updates.UpdateProblem):
        updates.apply(reviewed=reviewed)
    assert len(started) == 1


def test_the_build_writes_the_key_only_when_both_values_are_good(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("update_build", ROOT / "packaging" / "update_build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    monkeypatch.setattr(build, "TARGET", tmp_path / "update_build.json")
    monkeypatch.setenv("PATHFINDER_UPDATE_PUBLIC_KEY", base64.b64encode(bytes(32)).decode())
    monkeypatch.setenv("PATHFINDER_BUILD_NUMBER", "12")
    assert build.main() == 0 and json.loads(build.TARGET.read_text())["build"] == 12
    monkeypatch.setenv("PATHFINDER_UPDATE_PUBLIC_KEY", "short")
    assert build.main() == 1
    monkeypatch.delenv("PATHFINDER_UPDATE_PUBLIC_KEY")
    assert build.main() == 0 and not build.TARGET.exists()
