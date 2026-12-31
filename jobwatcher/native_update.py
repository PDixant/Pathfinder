"""Updating an installed Windows copy from a published release.

A release carries the installer, update.json (what the installer is) and update.json.sig (an Ed25519 signature of
update.json, made with a key that is never on GitHub). The app holds only the public half, written into the build.
Nothing is run unless the signature, channel, app, version, size and SHA-256 all match. Without a public key in the
build, this is off and the app only links to the release, as before.

The installer is not Authenticode signed, and Windows doesn't check a file the app downloads itself, so the
signature here is what protects the computer. See docs/NATIVE_UPDATES.md.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests

from . import __version__, channel

# Written by packaging/update_build.py while the app is built. Not in git.
BUILD_FILE = Path(__file__).with_name("update_build.json")
PLATFORM = "windows-x64"
TAGS = {"stable": re.compile(r"v(\d+)\.(\d+)\.(\d+)"), "beta": re.compile(r"beta-v(\d+)\.(\d+)\.(\d+)-(\d+)")}
MANIFEST, SIGNATURE = "update.json", "update.json.sig"
MAX_MANIFEST = 16 * 1024
MAX_LIST = 2 * 1024 * 1024
MAX_INSTALLER = 400 * 1024 * 1024
DOWNLOAD_HOSTS = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
FOLDER_PREFIX = "pathfinder-update-"


class Refused(Exception):
    """The reason a release can't be installed, in words for the window."""


def _build_info():
    """(public key bytes, build number), or (None, 0) when this build has no usable key."""
    try:
        data = json.loads(BUILD_FILE.read_text(encoding="utf-8"))
        key = base64.b64decode(data["public_key"], validate=True)
        build = data["build"]
    except (OSError, ValueError, KeyError, TypeError):
        return None, 0
    if len(key) != 32 or not isinstance(build, int) or build < 0:
        return None, 0
    return key, build


def installed_copy():
    # The installer leaves its uninstaller beside the app; a portable or source copy has none.
    return bool(getattr(sys, "frozen", False)) and (Path(sys.executable).parent / "unins000.exe").exists()


def available():
    return sys.platform == "win32" and installed_copy() and _build_info()[0] is not None


def current():
    numbers = tuple(int(x) for x in re.findall(r"\d+", __version__)[:3])
    return (*numbers, _build_info()[1] if channel.BETA else 0)


def current_tag():
    x, y, z, build = current()
    return f"beta-v{x}.{y}.{z}-{build}" if channel.BETA else f"v{x}.{y}.{z}"


def tag_version(tag):
    """The version a release tag names on this channel, or None for a tag of another channel or shape."""
    match = TAGS[channel.CHANNEL].fullmatch(tag) if isinstance(tag, str) else None
    if not match:
        return None
    numbers = tuple(int(x) for x in match.groups())
    return numbers if channel.BETA else (*numbers, 0)


def _get(url, limit, *, hosts, headers):
    """Yield the bytes at an https address on an expected host, following only redirects that stay on one."""
    for _ in range(5):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in hosts:
            raise Refused("The update pointed somewhere unexpected, so nothing was downloaded.")
        with requests.get(url, timeout=(10, 60), stream=True, allow_redirects=False, headers=headers) as response:
            if response.status_code in (301, 302, 303, 307, 308):
                url = urljoin(url, response.headers.get("Location", ""))
                continue
            if response.status_code != 200:
                raise Refused(f"GitHub returned HTTP {response.status_code}. Try again later.")
            total = 0
            for block in response.iter_content(64 * 1024):
                total += len(block)
                if total > limit:
                    raise Refused("The update was larger than it should be, so it was stopped.")
                yield block
            return
    raise Refused("GitHub redirected the update too many times.")


def _read(url, limit, hosts=DOWNLOAD_HOSTS, accept="application/octet-stream"):
    return b"".join(_get(url, limit, hosts=hosts, headers={"Accept": accept, "User-Agent": "Pathfinder"}))


def _api(repo, path):
    return json.loads(_read(f"https://api.github.com/repos/{repo}/{path}", MAX_LIST,
                            hosts=("api.github.com",), accept="application/vnd.github+json"))


def _latest_release(repo):
    """The newest published release of this channel. Stable never sees prereleases, and beta sees only its own."""
    if not channel.BETA:
        body = _api(repo, "releases/latest")
        releases = [body] if isinstance(body, dict) and not body.get("prerelease") else []
    else:
        body = _api(repo, "releases?per_page=30")
        releases = [r for r in body if isinstance(r, dict) and r.get("prerelease") is True] if isinstance(body, list) else []
    usable = [r for r in releases if r.get("draft") is False and tag_version(r.get("tag_name"))]
    return max(usable, key=lambda r: tag_version(r["tag_name"]), default=None)


def _asset(repo, release, name):
    """The download address of one file of this release."""
    prefix = f"https://github.com/{repo}/releases/download/{release['tag_name']}/"
    for asset in release.get("assets") or []:
        url = asset.get("browser_download_url") if isinstance(asset, dict) else None
        if asset.get("name") == name and isinstance(url, str) and url.startswith(prefix):
            return url
    raise Refused(f"Release {release['tag_name']} has no {name}, so it can't be installed from the app.")


def verify_manifest(raw, signature, tag):
    """The signed description of the installer, checked against this app and the release it came with."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key = _build_info()[0]
    if key is None:
        raise Refused("This copy has no update key.")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(base64.b64decode(signature.strip(), validate=True), raw)
    except (InvalidSignature, ValueError):
        raise Refused("The update's signature is wrong, so it was not installed.") from None
    try:
        info = json.loads(raw)
        wanted = {"schema": 1, "channel": channel.CHANNEL, "app_id": channel.APP_ID, "platform": PLATFORM, "tag": tag}
        if any(info[name] != value for name, value in wanted.items()):
            raise Refused("The update is for a different app, channel or release, so it was not installed.")
        version = (*(int(x) for x in info["version"].split(".")), info["build"] if channel.BETA else 0)
        ok = (version == tag_version(tag) and re.fullmatch(r"[A-Za-z0-9._-]+\.exe", info["file"])
              and re.fullmatch(r"[0-9a-f]{64}", info["sha256"])
              and isinstance(info["size"], int) and 0 < info["size"] <= MAX_INSTALLER)
    except (ValueError, KeyError, TypeError, AttributeError):
        ok = False
    if not ok:
        raise Refused("The update's description is not valid, so it was not installed.")
    return info


def _signed(repo, release):
    raw = _read(_asset(repo, release, MANIFEST), MAX_MANIFEST)
    signature = _read(_asset(repo, release, SIGNATURE), MAX_MANIFEST)
    info = verify_manifest(raw, signature, release["tag_name"])
    return info, _asset(repo, release, info["file"])


def check(repo):
    """What the updater shows: the same fields its other kinds of copy return."""
    try:
        release = _latest_release(repo)
        nothing = {"newer": False, "latest": current_tag(), "can_update": False, "signed": True}
        if release is None or tag_version(release["tag_name"]) <= current():
            return nothing
        info, _ = _signed(repo, release)
        tag = release["tag_name"]
        return {"newer": True, "latest": tag, "release": tag, "target": tag, "tree": info["sha256"], "can_update": True,
                "signed": True, "url": f"https://github.com/{repo}/releases/tag/{tag}"}
    except (requests.RequestException, json.JSONDecodeError, UnicodeError):
        raise Refused("Couldn't reach GitHub to check for updates. Check your connection and try again.") from None


def download(repo, reviewed):
    """The reviewed installer, on disk and verified. Raises Refused, leaving no file behind, otherwise."""
    folder = None
    try:
        release = _latest_release(repo)
        if release is None or release["tag_name"] != reviewed.get("release"):
            raise Refused("The latest release changed since you reviewed it. Check again before applying.")
        if tag_version(release["tag_name"]) <= current():
            raise Refused("This copy is already as new as that release.")
        info, url = _signed(repo, release)
        if info["sha256"] != reviewed.get("tree"):
            raise Refused("The release's installer changed since you reviewed it. Check again before applying.")
        folder = Path(tempfile.mkdtemp(prefix=FOLDER_PREFIX))
        target, digest, size = folder / info["file"], hashlib.sha256(), 0
        with open(target, "xb") as out:
            for block in _get(url, info["size"], hosts=DOWNLOAD_HOSTS, headers={"User-Agent": "Pathfinder"}):
                digest.update(block)
                size += len(block)
                out.write(block)
        if size != info["size"] or digest.hexdigest() != info["sha256"]:
            raise Refused("The download was incomplete or changed on the way, so it was not installed.")
        return target
    except BaseException as exc:
        if folder:
            _remove(folder)
        if isinstance(exc, (requests.RequestException, json.JSONDecodeError, UnicodeError)):
            raise Refused("The download stopped. Your copy is unchanged. Try again.") from None
        raise


def _remove(folder):
    for path in folder.glob("*"):
        path.unlink(missing_ok=True)
    folder.rmdir()


def clean_old_downloads():
    """Installers from earlier updates. One that is still running is left alone."""
    for folder in Path(tempfile.gettempdir()).glob(FOLDER_PREFIX + "*"):
        try:
            _remove(folder)
        except OSError:
            pass


def installer_command(installer, app_dir):
    # /DIR keeps a folder you chose, on any drive. /RELAUNCH is read by the .iss file, which opens the app again.
    return [str(installer), "/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS", "/RELAUNCH=1", f"/DIR={app_dir}"]


def launch(installer):
    """Start the installer on its own, so it carries on after the app closes."""
    # PyInstaller: the reopened app must start afresh, and other programs must not load DLLs from the app's folder.
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    flags = 0
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(installer_command(installer, Path(sys.executable).parent), cwd=str(Path(installer).parent),
                     env=env, close_fds=True, creationflags=flags)
