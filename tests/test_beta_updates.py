"""Pathfinder Beta on the shared updater: its own names, its own trusted keys, signed beta prereleases only."""
import base64
import itertools
import json
import os
import subprocess
import sys
import threading
from contextlib import ExitStack
from pathlib import Path

import pytest

pytest.importorskip("cryptography")

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from jobwatcher import channel, packaged, updates  # noqa: E402
from jobwatcher.packaged import Refused  # noqa: E402
from test_packaged_updates import Release, portable, signer, spot  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NAMES = ("Pathfinder Beta/Pathfinder Beta.exe", "Pathfinder Beta/pathfinder-beta.exe", "Pathfinder Beta/_internal/lib.dll")


@pytest.fixture
def beta(tmp_path, monkeypatch):
    with ExitStack() as stack:
        stack.callback(packaged.flavour, packaged.BETA)
        packaged.flavour(False)  # the shared harness makes a stable release first
        made = Release(tmp_path, monkeypatch, stack)
        packaged.flavour(True)
        (made.dir / "PathfinderBetaSetup-unsigned.exe").write_bytes(b"MZ beta setup" * 500)
        (made.dir / "PathfinderBetaPortable.zip").write_bytes(portable(names=NAMES))
        for name in ("Pathfinder Beta.exe", "pathfinder-beta.exe"):
            (made.app / name).write_text("old " + name)
        made.sign("2.0.0.7")
        publish(made, ("beta-v2.0.0-7", {}))
        worker = threading.Thread(target=made.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        stack.callback(worker.join)
        stack.callback(made.server.shutdown)
        yield made


def publish(release, *releases):
    assets = [{"name": "update.json"}, {"name": "update.json.sig"}]
    listed = [{"tag_name": tag, "draft": False, "prerelease": True, "assets": assets, **changes} for tag, changes in releases]
    (release.dir / "releases.json").write_text(json.dumps(listed))


def test_the_newest_published_beta_prerelease_is_offered_and_nothing_else(beta):
    publish(beta, ("v9.0.0", {"prerelease": False}), ("v9.0.0", {}), ("beta-v3.0.0-1", {"draft": True}), ("beta-v3.0.0-2", {"prerelease": False}),
            ("beta-v3.0.0-3", {"assets": [{"name": "update.json"}]}), ("beta-v2.0.0-6", {}), ("beta-v2.0.0-7", {}))
    found = packaged.offer("1.10.0.1", "portable")
    assert found["version"] == "2.0.0.7" and found["name"] == "PathfinderBetaPortable.zip"
    assert found["url"].endswith("/download/beta-v2.0.0-7/PathfinderBetaPortable.zip")
    assert "/download/beta-v2.0.0-7/update.json" in beta.asked and not any("latest" in path for path in beta.asked)
    assert packaged.download(found, spot(beta)).read_bytes() == (beta.dir / found["name"]).read_bytes()


def test_the_signed_version_has_to_be_the_releases_own(beta):
    publish(beta, ("beta-v2.0.0-8", {}))  # an old signed description put under a newer release
    with pytest.raises(Refused, match="don't agree"):
        packaged.offer("1.10.0.1", "installer")


@pytest.mark.parametrize("installed", ["2.0.0.7", "2.0.0.8", "2.0.1.0"])
def test_the_same_or_an_older_build_is_not_offered(beta, installed):
    with pytest.raises(Refused):
        packaged.offer(installed, "installer")


def test_a_later_build_of_the_same_version_is_newer(beta):
    assert packaged.offer("2.0.0.6", "installer")["version"] == "2.0.0.7"


def test_the_build_number_is_written_by_the_installer_workflow(beta, monkeypatch, tmp_path):
    assert packaged.current_version("1.10.0") == "1.10.0.0"  # not built by it
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "build.json").write_text('{"build": 57}')
    monkeypatch.setattr(packaged, "__file__", str(tmp_path / "packaged.py"))
    assert packaged.current_version("1.10.0") == "1.10.0.57" == packaged.current_version("1.10.0.57")
    packaged.flavour(False)
    assert packaged.current_version("1.10.0") == "1.10.0"
    packaged.flavour(True)


@pytest.mark.parametrize("made_for_beta, trust_channel", [(True, "stable"), (False, "beta")])
def test_neither_copy_takes_the_others_trust_file(beta, tmp_path, monkeypatch, made_for_beta, trust_channel):
    monkeypatch.undo()  # the real trust() again
    public = signer.public_of(Ed25519PrivateKey.generate())
    path = tmp_path / "t.json"
    data = {"channel": trust_channel, "source": "https://github.com/PDixant/Pathfinder/releases",
            "keys": {packaged.key_id(public): base64.b64encode(public).decode()}, "revoked": []}
    path.write_text(json.dumps(data))
    packaged.flavour(made_for_beta)
    assert packaged.trust(path) is None
    path.write_text(json.dumps({**data, "channel": "beta" if made_for_beta else "stable"}))
    assert packaged.trust(path) is not None


def test_this_repository_trusts_no_beta_key(beta, monkeypatch):
    monkeypatch.undo()
    data = json.loads((ROOT / "jobwatcher/assets/update_trust_beta.json").read_text())
    assert data["keys"] == {} and data["channel"] == "beta"
    assert packaged.trust() is None
    found = updates._check_release("1.10.0.1", "installed")
    assert found["problem"] == channel.NO_UPDATES and not found["newer"] and not found["can_update"]


def test_a_stable_portable_zip_is_refused(beta):
    (beta.dir / "PathfinderBetaPortable.zip").write_bytes(portable())  # Pathfinder/..., the stable layout
    beta.sign("2.0.0.7")
    found = packaged.offer("1.10.0.1", "portable")
    archive = packaged.download(found, spot(beta))
    with pytest.raises(Refused, match="isn't safe"):  # another app's folder name
        packaged.unpack(archive, beta.home / "unpacked")
    (beta.dir / "PathfinderBetaPortable.zip").write_bytes(portable(names=NAMES))
    beta.sign("2.0.0.7")
    packaged.unpack(packaged.download(packaged.offer("1.10.0.1", "portable"), spot(beta)), beta.home / "unpacked")
    assert (beta.home / "unpacked" / "Pathfinder Beta.exe").is_file()


def test_the_updates_page_offers_a_beta_only_from_beta_releases(beta):
    info = updates._check_release("1.10.0.1", "installed")
    assert info["newer"] and info["can_update"] and info["target"] == "2.0.0.7" and info["base_commit"] == "1.10.0.1"
    publish(beta)
    assert updates._check_release("1.10.0.1", "installed")["newer"] is False


# ---------------------------------------------------------------- beta-installers.yml: always there, and builds only when needed
FLOW = ROOT / ".github" / "workflows" / "beta-installers.yml"
on_linux = pytest.mark.skipif(sys.platform != "linux", reason="it runs on GitHub's Linux machines")


def step(after):
    """The program of the first `run: |` after this text."""
    lines = FLOW.read_text(encoding="utf-8").split(after, 1)[1].split("run: |\n", 1)[1].split("\n")
    indent = len(lines[0]) - len(lines[0].lstrip())
    return "\n".join(line[indent:] for line in itertools.takewhile(lambda x: not x.strip() or x.startswith(" " * indent), lines))


@on_linux
@pytest.mark.parametrize("build, results, fine", [
    ("true", {}, True), ("false", dict.fromkeys(("windows", "macos", "update"), "skipped"), True), ("true", {"windows": "skipped"}, False),
    ("true", {"update": "skipped"}, False), ("true", {"macos": "failure"}, False), ("true", {"update": "cancelled"}, False), ("false", {"update": "failure"}, False),
    (None, {}, False), (None, {**dict.fromkeys(("windows", "macos", "update"), "skipped"), "changes": "failure"}, False)])
def test_one_check_stands_for_all_beta_installers(build, results, fine):
    needs = {name: {"result": results.get(name, "success"), "outputs": {"build": build} if name == "changes" and build else {}} for name in ("changes", "windows", "macos", "update")}
    done = subprocess.run([sys.executable, "-c", step("Everything that this change needs has passed")], env={**os.environ, "NEEDS": json.dumps(needs)}, capture_output=True, text=True)
    assert (done.returncode == 0) is fine, done.stderr
    text = FLOW.read_text(encoding="utf-8")
    assert "  beta-installers:\n    needs: [changes, windows, macos, update]\n    if: always()\n" in text and "paths:" not in text, "a check that isn't always there can't be required"


@on_linux
@pytest.mark.parametrize("changed, ref, by_hand, build", [
    ("docs/GUIDE.md", "7/merge", False, "false"), ("packaging/pathfinder-beta.iss", "7/merge", False, "true"), ("jobwatcher/packaged.py", "7/merge", False, "true"),
    ("docs/GUIDE.md", "sync/main-to-prod-beta-auto", True, "false"), ("jobwatcher/updates.py", "sync/main-to-prod-beta-auto", True, "true"), ("docs/GUIDE.md", "prod-beta", True, "true")])
def test_the_beta_is_built_only_for_what_goes_into_it(tmp_path, changed, ref, by_hand, build):
    git = lambda *a: subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", *a], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    git("init", "-q"), git("commit", "-q", "--allow-empty", "-m", "beta"), git("update-ref", "refs/remotes/origin/prod-beta", "HEAD")
    base = git("rev-parse", "HEAD")
    (tmp_path / changed).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / changed).write_text("x")
    git("add", "-A"), git("commit", "-qm", "change")
    out = tmp_path / "out"
    env = {**os.environ, "GITHUB_REF_NAME": ref, "GITHUB_OUTPUT": str(out), "BASE": "" if by_hand else base, "HEAD": "" if by_hand else git("rev-parse", "HEAD")}
    assert subprocess.run(["bash", "-e", "-c", step("- id: files")], cwd=tmp_path, env=env, capture_output=True).returncode == 0
    assert out.read_text() == f"build={build}\n"
    if not by_hand:  # a question that Git can't answer is no "nothing changed"
        assert subprocess.run(["bash", "-e", "-c", step("- id: files")], cwd=tmp_path, env={**env, "BASE": "0" * 40}, capture_output=True).returncode != 0
