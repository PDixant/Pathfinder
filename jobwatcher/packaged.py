"""Updating the packaged Windows app (PathfinderSetup.exe and the portable ZIP) from inside the app. Issue #123.

What makes an update genuine is a signature, not where it came from: each release carries update.json, which names the version,
channel, system and the exact size and SHA-256 of each file, and update.json.sig, an Ed25519 signature of those bytes. This
app trusts only the public keys in assets/update_trust.json that it was built with. That list is empty in the repository, so
nothing here runs until the owner adds a key (docs/architecture/packaged-updates.md).

Order, always: signature, then what it says, then download, then size and digest, and only then is anything unpacked or run.
Installing is done by a helper that runs from outside the app's folder once the app has closed, and a journal in the data folder
says how far it got, so an update that stops anywhere can be understood and undone the next time (see "installing" below).
This does not make Windows trust the publisher: that needs an Authenticode certificate, and SmartScreen may still warn."""
from __future__ import annotations

import base64
import contextlib
import platform
import secrets
import stat
import subprocess
import zipfile

import urllib3

from .base import *  # noqa: F401,F403
from . import channel, maintenance

CONTEXT = b"pathfinder-update-v1\n"  # signed together with the manifest, so a signature can't be used for anything else
MANIFEST, SIGNATURE = "update.json", "update.json.sig"
MAX_MANIFEST, MAX_ARTIFACT, MAX_UNPACKED, MAX_MEMBERS = 64_000, 400_000_000, 1_500_000_000, 20_000
SPARE_BYTES = 300_000_000
DOWNLOAD_SECONDS, SMALL_SECONDS, INSTALL_SECONDS, HEALTH_SECONDS = 30 * 60, 60, 20 * 60, 10 * 60
MAX_LISTING = 4_000_000
TAGGED = re.compile(r"beta-v(\d{1,6}\.\d{1,6}\.\d{1,6})-(\d{1,9})\Z", re.ASCII)
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
# Where GitHub sends a release download. Anything else is refused, although the signature would catch a wrong file anyway.
GITHUB = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
QUIET = 0x08000000 | 0x00000200 if sys.platform == "win32" else 0  # no console window, a process group of its own


class Refused(Exception):
    """The update can't be trusted or can't be installed; the message says why and what to do."""


def flavour(beta):
    """The names of this copy: Pathfinder, or the separate Pathfinder Beta. Files, trusted keys and releases are never shared."""
    global BETA, FILES, APP, CONSOLE, PROGRAMS, ZIP_ROOT, TRUST_FILE, VERSION
    BETA = beta
    FILES = ({"installer": "PathfinderBetaSetup-unsigned.exe", "portable": "PathfinderBetaPortable.zip"} if beta
             else {"installer": "PathfinderSetup.exe", "portable": "PathfinderPortable.zip"})
    APP, CONSOLE = ("Pathfinder Beta.exe", "pathfinder-beta.exe") if beta else ("Pathfinder.exe", "jobwatcher.exe")
    PROGRAMS = (APP, CONSOLE)
    ZIP_ROOT = "Pathfinder Beta" if beta else "Pathfinder"
    TRUST_FILE = "update_trust_beta.json" if beta else "update_trust.json"
    n = r"(?:0|[1-9]\d{0,5})"  # a beta version has a fourth number: the build
    VERSION = re.compile(rf"{n}\.{n}\.{n}" + (r"(?:\.(?:0|[1-9]\d{0,8}))?" if beta else "") + r"\Z", re.ASCII)


flavour(channel.BETA)


def current_version(text):
    """The version updates are compared with. A beta adds its build number: 1.10.0, build 57, is 1.10.0.57."""
    if not BETA or text.count(".") != 2:
        return text
    try:
        build = json.loads((Path(__file__).resolve().parent / "assets" / "build.json").read_text(encoding="utf-8"))["build"]
    except (OSError, ValueError, KeyError, TypeError):
        build = 0  # not built by the installer workflow
    return f"{text}.{build if type(build) is int and build > 0 else 0}"


def version_tuple(text):
    if not isinstance(text, str) or not VERSION.fullmatch(text):
        raise Refused("The update names a version Pathfinder can't read.")
    return tuple(map(int, text.split(".")))


# ------------------------------------------------------------------ whom this app trusts
def trust(path=None):
    """The keys this build trusts, or None when there are none: then it doesn't update itself."""
    try:
        data = json.loads((path or Path(__file__).resolve().parent / "assets" / TRUST_FILE).read_text(encoding="utf-8"))
        keys = {k: base64.b64decode(v, validate=True) for k, v in data["keys"].items() if k not in data["revoked"]}
        channel, source = data["channel"], str(data["source"]).rstrip("/")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if not keys or any(len(k) != 32 or key_id(k) != name for name, k in keys.items()):
        return None
    parts = urlparse(source)
    # A test build reads from this computer and says so in its channel. Every other build reads from GitHub over https.
    local = channel == "test" and parts.scheme == "http" and parts.hostname == "127.0.0.1"
    if not local and not (channel == ("beta" if BETA else "stable") and parts.scheme == "https" and parts.netloc == "github.com"):
        return None
    return {"channel": channel, "source": source, "keys": keys, "local": local}


def key_id(public):
    return hashlib.sha256(public).hexdigest()[:16]


def ready():
    """Whether this copy can check a signature at all."""
    if not trust():
        return False
    try:
        import cryptography  # noqa: F401  (only the packaged app has it)
        return True
    except ImportError:
        return False


def machine():
    return {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine().lower(), "other")


# ------------------------------------------------------------------ the signed manifest
def verify(manifest, signature, trusted):
    """The manifest's contents, once one trusted key has signed exactly these bytes."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        listed = [(s["key"], base64.b64decode(s["sig"], validate=True)) for s in json.loads(signature)["signatures"]][:8]
    except (ValueError, KeyError, TypeError):
        raise Refused("The update's signature can't be read, so it wasn't used.") from None
    for name, sig in listed:
        public = trusted["keys"].get(name) if isinstance(name, str) else None
        if public is None:
            continue
        try:
            Ed25519PublicKey.from_public_bytes(public).verify(sig, CONTEXT + manifest)
            break
        except InvalidSignature:
            continue
    else:
        raise Refused("The update isn't signed with a key this copy of Pathfinder trusts, so it wasn't used.")
    try:
        data = json.loads(manifest)
    except ValueError:
        raise Refused("The update's description can't be read.") from None
    if not isinstance(data, dict):
        raise Refused("The update's description can't be read.")
    return data


def choose(data, how, current, trusted, seen=None, now=None):
    """The one file for this copy, after checking that the signed description is about this app, channel and computer, is
    newer than what is installed and than any description seen before, and hasn't expired."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if data.get("schema") != 1 or data.get("app") != "pathfinder":
        raise Refused("This update is not for this version of Pathfinder. Download the new version from its release page.")
    if data.get("channel") != trusted["channel"]:
        raise Refused("This update belongs to another release channel, so it wasn't used.")
    if data.get("platform") != "windows" or data.get("arch") != machine():
        raise Refused("This update is for another kind of computer.")
    version = version_tuple(data.get("version"))
    issued, expires = parse_date(data.get("issued")), parse_date(data.get("expires"))
    if not issued or not expires or issued > now + dt.timedelta(days=1):
        raise Refused("The update has no usable date. Check that this computer's clock is right.")
    if now >= expires:
        raise Refused("The update information is too old to trust. Download the new version from its release page.")
    if version <= version_tuple(current):
        raise Refused("This update is not newer than the version you have.")
    if seen and (version, issued) < (version_tuple(seen["version"]), parse_date(seen["issued"])):
        raise Refused("The update site offered something older than it did before, so it wasn't used. Try again later.")
    matches = [a for a in data.get("artifacts") or [] if isinstance(a, dict) and a.get("type") == how]
    if len(matches) != 1:
        raise Refused("This release has no file for this kind of copy.")
    found = matches[0]
    size, digest = found.get("size"), found.get("sha256")
    if found.get("name") != FILES[how] or type(size) is not int or not 0 < size <= MAX_ARTIFACT or not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        raise Refused("The update's description of its file doesn't make sense.")
    return {"version": data["version"], "issued": data["issued"], "name": found["name"], "size": size, "sha256": digest, "type": how}


# ------------------------------------------------------------------ downloading
def _open(url, trusted, limit_redirects=4, hosts=GITHUB):
    """The answer for this address, following redirects only within GitHub's own hosts and only over https."""
    alone = requests.Session()
    alone.trust_env = False  # no saved logins; Windows' own proxy settings aren't used either
    for _ in range(limit_redirects + 1):
        parts = urlparse(url)
        fine = (parts.scheme == "http" and parts.hostname == "127.0.0.1") if trusted["local"] else (
            parts.scheme == "https" and parts.hostname in hosts and parts.port in (None, 443))
        if not fine or parts.username or parts.password:
            raise Refused("The download was sent to an address Pathfinder doesn't use, so it stopped.")
        answer = alone.get(url, timeout=(10, 30), stream=True, allow_redirects=False, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
        if answer.status_code in (301, 302, 303, 307, 308):
            url = urljoin(url, answer.headers.get("Location") or "")
            answer.close()
            continue
        if answer.status_code != 200:
            answer.close()
            raise Refused(f"The update couldn't be downloaded (HTTP {answer.status_code}). Try again later.")
        return answer
    raise Refused("The download was redirected too many times.")


def _blocks(answer, size, seconds):
    """The body as it arrives. A read returns what is there instead of waiting for a full block, so a server that sends one byte
    at a time can't stretch the time limit: it is checked after every read, and one read waits 30 seconds at most."""
    ends = time.monotonic() + seconds
    while block := answer.raw.read1(size):
        yield block
        if time.monotonic() > ends:
            raise Refused("The download took too long. Nothing changed. Try again later.")


# What a broken connection raises: requests' own errors while connecting, urllib3's and plain OSErrors while reading
BROKEN = (requests.RequestException, urllib3.exceptions.HTTPError, OSError)


def _small(url, trusted, limit=MAX_MANIFEST, hosts=GITHUB):
    try:
        with _open(url, trusted, hosts=hosts) as answer:
            body = bytearray()
            for block in _blocks(answer, 8192, SMALL_SECONDS):
                body.extend(block)
                if len(body) > limit:
                    raise Refused("The update's description is too large.")
            return bytes(body)
    except BROKEN as exc:
        raise Refused(f"Couldn't reach the update site ({exc.__class__.__name__}). Try again later.") from None


def folder():
    return BASE / ".app_window" / "packaged-update"


def _seen_path():
    return BASE / ".app_window" / "update-seen.json"


def _seen(channel):
    entry = (load_json(_seen_path(), {}) or {}).get(channel)
    try:
        version_tuple(entry["version"])
        return entry if parse_date(entry["issued"]) else None
    except (Refused, KeyError, TypeError):
        return None


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".saving")
    with tmp.open("w", encoding="utf-8") as file:
        file.write(json.dumps(data))
        file.flush()
        os.fsync(file.fileno())  # on the disk before it replaces the old one, or a power cut could leave neither
    replace_file(tmp, path)


def newest_beta(trusted):
    """(tag, version) of the newest published beta prerelease that has a signed description, or (None, None). The list only
    says where to look: what is trusted is the signed description, and its version has to be the tag's."""
    if trusted["local"]:
        url, hosts = f"{trusted['source']}/releases.json", GITHUB
    else:
        repo = urlparse(trusted["source"]).path.strip("/").removesuffix("/releases")
        url, hosts = f"https://api.github.com/repos/{repo}/releases?per_page=50", ("api.github.com",)
    try:
        releases = json.loads(_small(url, trusted, MAX_LISTING, hosts))
    except ValueError:
        raise Refused("The list of releases can't be read. Try again later.") from None
    found = []
    for r in releases if isinstance(releases, list) else []:
        if not isinstance(r, dict) or r.get("draft") is not False or r.get("prerelease") is not True:
            continue
        match = TAGGED.fullmatch(str(r.get("tag_name")))
        assets = {a.get("name") for a in r.get("assets") or [] if isinstance(a, dict)}
        if match and {MANIFEST, SIGNATURE} <= assets:
            version = f"{match[1]}.{match[2]}"
            found.append((tuple(map(int, version.split("."))), version, match[0]))
    if not found:
        return None, None
    _, version, tag = max(found)
    return tag, version


def offer(current, how):
    """The verified update for this copy. Downloads only the small signed description. Raises Refused."""
    trusted = trust()
    if not trusted or not ready():
        raise Refused("This copy of Pathfinder can't check updates by itself. Download the new version from its release page.")
    current, tag, named = current_version(current), None, None
    if BETA:
        tag, named = newest_beta(trusted)
        if not tag:
            raise Refused("There is no signed beta release yet.")
    base = f"{trusted['source']}/download/{tag}" if tag else f"{trusted['source']}/latest/download"
    manifest = _small(f"{base}/{MANIFEST}", trusted)
    signature = _small(f"{base}/{SIGNATURE}", trusted)
    data = verify(manifest, signature, trusted)
    found = choose(data, how, current, trusted, _seen(trusted["channel"]))
    if tag and found["version"] != named:
        raise Refused("The signed update and its release don't agree. Try again later.")
    _write(_seen_path(), {**(load_json(_seen_path(), {}) or {}), trusted["channel"]: {"version": found["version"], "issued": found["issued"]}})
    signed = {"manifest": base64.b64encode(manifest).decode(), "signature": base64.b64encode(signature).decode()}
    return {**found, "manifest": hashlib.sha256(manifest).hexdigest(), "signed": signed, "url": f"{trusted['source']}/download/{tag or 'v' + found['version']}/{found['name']}"}


def digest_of(path):
    done = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            done.update(block)
    return done.hexdigest()


def _room(place, need, disk_usage=shutil.disk_usage):
    if disk_usage(place).free < need + SPARE_BYTES:
        raise Refused(f"There isn't enough free disk space for this update. It needs about {(need + SPARE_BYTES) // 1_000_000} MB on {place.anchor or place}.")


def download(found, place, step=lambda text: None, cancelled=lambda: False, disk_usage=shutil.disk_usage):
    """The update's file in this folder, with its size and digest checked. No part of it is left on failure."""
    _room(place, found["size"], disk_usage)
    target, done, got = place / found["name"], hashlib.sha256(), 0
    try:
        with _open(found["url"], trust()) as answer, target.open("xb") as file:
            shown = -1
            for block in _blocks(answer, 1 << 18, DOWNLOAD_SECONDS):
                got += len(block)
                if cancelled():
                    raise Refused("The update was stopped. Nothing changed.")
                if got > found["size"]:
                    raise Refused("The download is larger than the signed description says, so it was thrown away.")
                done.update(block)
                file.write(block)
                part = got * 10 // found["size"]
                if part != shown:
                    shown = part
                    step(f"Downloading Pathfinder {found['version']}: {part * 10}%")
            file.flush()
            os.fsync(file.fileno())
        if got != found["size"]:
            raise Refused("The download stopped early. Nothing changed. Try again.")
        if not secrets.compare_digest(done.hexdigest(), found["sha256"]):
            raise Refused("The download doesn't match its signed description, so it was thrown away. Nothing changed.")
        return target
    except BaseException as exc:
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
        if isinstance(exc, BROKEN):
            raise Refused(f"The download didn't finish ({exc.__class__.__name__}). Nothing changed. Try again.") from None
        raise


# ------------------------------------------------------------------ the portable ZIP
def _member(name):
    """The safe path inside Pathfinder/ for a ZIP entry, or None for a folder entry. Raises Refused for anything odd."""
    parts = name.split("/")
    if parts[-1] == "":
        parts.pop()
        kind = None
    else:
        kind = "file"
    bad = ("\\" in name or ":" in name or "\0" in name or name.startswith("/") or not parts or parts[0] != ZIP_ROOT
           or any(p in ("", ".", "..") or p != p.rstrip(". ") or p.split(".")[0].lower() in RESERVED or any(ord(c) < 32 or c in '<>"|?*' for c in p) for p in parts))
    if bad:
        raise Refused("The update's ZIP has a file name that isn't safe, so nothing was unpacked.")
    return Path(*parts[1:]) if kind and len(parts) > 1 else None


def _contents(zipped):
    """[(entry, safe path)] of the app in an open ZIP, after checking every entry. Raises Refused."""
    infos = zipped.infolist()
    if len(infos) > MAX_MEMBERS or sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise Refused("The update's ZIP is too large to unpack.")
    plan, names = [], set()
    for info in infos:
        mode = info.external_attr >> 16
        if info.flag_bits & 1 or (mode and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_IFMT(mode) == 0)):
            raise Refused("The update's ZIP has a link or a locked file, so nothing was unpacked.")
        inside = _member(info.filename.replace("\\", "/") if "\\" in info.filename and "/" not in info.filename else info.filename)
        if inside is None:
            continue
        if str(inside).lower() in names:
            raise Refused("The update's ZIP has the same file twice, so nothing was unpacked.")
        names.add(str(inside).lower())
        plan.append((info, inside))
    if any(str(parent).lower() in names for _, inside in plan for parent in inside.parents):
        raise Refused("The update's ZIP uses one name for a file and a folder, so nothing was unpacked.")
    if not {APP.lower(), CONSOLE.lower()} <= names:
        raise Refused("The update's ZIP doesn't have the Pathfinder app in it.")
    return plan


DAMAGED = (zipfile.BadZipFile, NotImplementedError, EOFError, zlib.error)


def unpacked_size(archive):
    try:
        with zipfile.ZipFile(archive) as zipped:
            return sum(info.file_size for info, _ in _contents(zipped))
    except DAMAGED:
        raise Refused("The update's ZIP is damaged. Nothing changed.") from None


def unpack(archive, target):
    """Pathfinder/ from the checked ZIP into target, a folder that doesn't exist yet."""
    try:
        with zipfile.ZipFile(archive) as zipped:
            plan = _contents(zipped)
            target.mkdir()
            for info, inside in plan:
                out = target / inside
                out.parent.mkdir(parents=True, exist_ok=True)
                with zipped.open(info) as source, out.open("xb") as file:
                    left = info.file_size
                    for block in iter(lambda: source.read(1 << 18), b""):
                        left -= len(block)
                        if left < 0:
                            raise Refused("The update's ZIP is damaged.")
                        file.write(block)
    except DAMAGED:
        shutil.rmtree(target, ignore_errors=True)
        raise Refused("The update's ZIP is damaged. Nothing changed.") from None
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


# ------------------------------------------------------------------ installing
# The app prepares everything while it is open, then closes. A helper that runs from outside the app's folder does the rest:
#
#   portable   the new version's own jobwatcher.exe, unpacked in <parent>/.pathfinder-update-<id>/new. It moves the old folder to
#              .../previous and the new one into its place.
#   installed  a copy of the version you have, in <data>/.app_window/packaged-update/<id>/previous. It runs the checked installer.
#
# Every folder is made for one update, has a random id in its name and a marker file inside with that id. Nothing without the marker
# is ever removed, and nothing with a name of its own is ever replaced. The journal's states:
#
#   preparing > prepared > started > swapping or installing > installed > healthy        failed at any point, with "why"
#
# The previous version stays until the new one has opened its data once, been closed, and opened it again.
MARKER, RECOVERY = "pathfinder-update.json", "Put Pathfinder back.cmd"
ID = re.compile(r"[0-9a-f]{16}\Z")
def pending_path():
    return BASE / ".app_window" / "packaged-update.json"


def lock():
    """Held while an update is prepared, and by the helper for as long as it works."""
    return RunLock(BASE / ".app_window" / "packaged-update.lock")


def app_folder():
    return Path(sys.executable).resolve().parent


def _journal():
    """What the last update got to, or {} when there is none or it can't be understood: then nothing is done about it."""
    for _ in range(20):
        try:
            plan = load_json(pending_path(), {})
            break
        except (OSError, UnicodeDecodeError):  # on Windows, for a moment, while the other program replaces it
            plan = {}
            time.sleep(0.1)
    try:
        fine = isinstance(plan, dict) and plan["kind"] in ("installed", "portable") and ID.fullmatch(plan["id"]) and isinstance(plan["state"], str) \
            and Path(plan["app"]).is_absolute() and version_tuple(plan["to"]) and version_tuple(plan["from"])
    except (KeyError, TypeError, Refused):
        fine = False
    return plan if fine else {}


def _save(plan, **changes):
    plan.update(changes)
    _write(pending_path(), plan)


def _places(plan):
    """(work, place) of an update, worked out from its id and never read from the journal: the download's folder in the data
    folder, and the folder the helper runs from, which for the portable app has to be beside the app so that moving is a rename."""
    work = folder() / plan["id"]
    return work, (work if plan["kind"] == "installed" else Path(plan["app"]).parent / f".pathfinder-update-{plan['id']}")


def _linked(path):
    """A symlink, or on Windows a junction or any other reparse point."""
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _ours(place, plan):
    """Whether this module made that folder for this update."""
    if not place.is_dir() or _linked(place) or _linked(place / MARKER):
        return False
    marker = load_json(place / MARKER, {})
    return isinstance(marker, dict) and marker.get("id") == plan["id"]


def _make(place, plan):
    place.mkdir(mode=0o700)  # fails when the name is taken
    _write(place / MARKER, {"id": plan["id"], "about": "Pathfinder is updating or has just updated. It removes this folder by itself."})


def _writable(place):
    probe = place / f".pathfinder-{secrets.token_hex(4)}"
    try:
        probe.mkdir()
        probe.rmdir()
        return True
    except OSError:
        return False


def tree(root):
    """relative path -> SHA-256 of every file in a folder. Refuses links, which could point anywhere."""
    found = {}
    for here, folders, files in os.walk(root):
        for name in (*folders, *files):
            if _linked(Path(here, name)):
                raise Refused("There is a link inside Pathfinder's folder, so this copy can't update itself.")
        for name in files:
            found[Path(here, name).relative_to(root).as_posix()] = digest_of(Path(here, name))
    return found


def _is_exactly(root, expected):
    if tree(root) != expected:
        raise Refused("the unpacked files aren't the ones that were checked")


def _genuine(plan, file):
    """Check the downloaded file from the start again: the signature in the journal, that it is for this file, and the file. For
    the portable ZIP, also returns what every unpacked file has to be, read from the same open file that was just checked."""
    signed = {k: base64.b64decode(plan["signed"][k], validate=True) for k in ("manifest", "signature")}
    data = verify(signed["manifest"], signed["signature"], trust() or {"keys": {}})
    name = FILES["installer" if plan["kind"] == "installed" else "portable"]
    digests = [a["sha256"] for a in data["artifacts"] if a["name"] == name]
    if data["version"] != plan["to"] or len(digests) != 1 or _linked(file):
        raise Refused("the downloaded file isn't the one that was signed")
    with file.open("rb") as opened:
        done = hashlib.sha256()
        for block in iter(lambda: opened.read(1 << 20), b""):
            done.update(block)
        if not secrets.compare_digest(done.hexdigest(), digests[0]):
            raise Refused("the downloaded file changed after it was checked")
        if plan["kind"] == "installed":
            return None
        opened.seek(0)
        with zipfile.ZipFile(opened) as zipped:
            expected = {}
            for info, inside in _contents(zipped):
                with zipped.open(info) as source:
                    one = hashlib.sha256()
                    for block in iter(lambda: source.read(1 << 18), b""):
                        one.update(block)
                expected[inside.as_posix()] = one.hexdigest()
            return expected


def _recovery(plan, place):
    """A file to double-click that puts the previous version back without needing any part of Pathfinder to work."""
    app = str(Path(plan["app"])).replace("%", "%%")
    if plan["kind"] == "portable":
        back = f'move "%~dp0previous" "{app}" >nul'
        check = f'if exist "{app}" goto there'
    else:
        back = f'robocopy "%~dp0previous" "{app}" /E /R:5 /W:2 /NFL /NDL /NJH /NJS >nul & if errorlevel 8 (exit /b 1) else (ver >nul)'
        check = "rem"
    lines = ["@echo off", "setlocal DisableDelayedExpansion", "chcp 65001 >nul", f"rem Puts back Pathfinder {plan['from']} after an update that stopped partway.",
             f'if not exist "%~dp0previous\\{APP}" goto nothing', check, "call :back", "if errorlevel 1 goto failed", f'start "" "{app}\\{APP}"', "exit /b 0",
             ":back", back, "exit /b %errorlevel%",
             ":there", f'echo Pathfinder is already in "{app}". Nothing was changed.', "goto end",
             ":nothing", "echo The previous version isn't here, so there is nothing to put back.", "goto end",
             ":failed", "echo It couldn't be put back. Close Pathfinder and anything using its folder, then try again.",
             ":end", "if not defined PATHFINDER_NO_PAUSE pause", "exit /b 1"]
    (place / RECOVERY).write_bytes("\r\n".join([*lines, ""]).encode("utf-8"))


def _layout(app, how):
    """Refuse a copy that can't be updated without risk to something that isn't Pathfinder's own."""
    data = BASE.resolve()
    if app == app.parent or data == app or app in data.parents or data in app.parents:
        raise Refused("Your Pathfinder data folder and the app's own folder are one inside the other, so updating could damage your data. "
                      "Download the new version from its release page and unpack it somewhere else.")
    if not _writable(app) or (how == "portable" and not _writable(app.parent)):
        raise Refused("Pathfinder can't change its own folder. It never asks for administrator rights: download the new version "
                      "from its release page, or move Pathfinder to a folder you own.")
    if not all((app / name).is_file() for name in PROGRAMS):
        raise Refused("This copy is missing part of Pathfinder. Download the new version from its release page.")


def prepare(found, how, current, step=lambda text: None, cancelled=lambda: False, disk_usage=shutil.disk_usage):
    """Everything that can be done while the app is open: download, check, unpack or copy, back up the job database. Returns what
    finish(plan) needs once the app has closed. The app you have is not touched. The caller holds lock()."""
    app, current = app_folder(), current_version(current)
    _layout(app, how)
    old = _journal()
    if old.get("stuck"):
        raise Refused(old["why"])  # what an earlier update kept is still needed
    if old and not clean_up(old):
        raise Refused("An earlier update left files that couldn't be removed yet. Close and open Pathfinder, then try again.")
    plan = {"id": secrets.token_hex(8), "kind": how, "from": current, "to": found["version"], "app": str(app), "signed": found["signed"],
            "at": dt.datetime.now(dt.timezone.utc).isoformat(), "state": "preparing"}
    work, place = _places(plan)
    try:
        _save(plan)  # before the folders, so that whatever is left after a crash is known
        folder().mkdir(parents=True, exist_ok=True)
        _make(work, plan)
        file = download(found, work, step, cancelled, disk_usage)
        if how == "portable":
            size = unpacked_size(file)
            _room(app.parent, size * 2, disk_usage)  # the helper's copy, and the one that becomes the app
            _make(place, plan)
            step("Unpacking the new version")
            unpack(file, place / "new")
            known = {n.lower() for n in (*PROGRAMS, "_internal")} | {p.name.lower() for p in (place / "new").iterdir()}
            if extra := sorted(p.name for p in app.iterdir() if p.name.lower() not in known):
                raise Refused(f"There are files in Pathfinder's folder that aren't part of it ({', '.join(extra[:3])}{' and more' if len(extra) > 3 else ''}). "
                              "Updating replaces that folder, so move them somewhere else first, then try again.")
        else:
            step("Copying the version you have, in case it is needed again")
            size = sum(p.stat().st_size for p in app.rglob("*") if p.is_file())
            _room(work, size, disk_usage)
            _room(app, size, disk_usage)
            before = tree(app)
            shutil.copytree(app, work / "previous")
            _is_exactly(work / "previous", before)
            _write(work / "previous.json", before)
        _recovery(plan, place)
        if cancelled():
            raise Refused("The update was stopped. Nothing changed.")
        step("Backing up your jobs")
        try:
            plan["backup"] = maintenance.back_up_database(BASE, log.info).get("file")
        except maintenance.Failed as exc:
            raise Refused(f"{exc} Nothing changed.") from None
        _save(plan, state="prepared")
    except BaseException as exc:
        clean_up(plan)
        if isinstance(exc, (shutil.Error, zipfile.BadZipFile)):
            raise Refused("The new version's files couldn't be written. Nothing changed.") from None
        raise
    return plan


def _launch(command, where, start):
    """Start a program that outlives this one and takes nothing from it: a packaged app otherwise passes on its own
    library folder and its unpacking notes."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    return start(command, cwd=where, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, close_fds=True, creationflags=QUIET)


def finish(plan, start=subprocess.Popen):
    """The app's last act, when its window, server and runs have ended: check everything the helper is made of once more, against
    the signed file for the new version or the digests taken from the running one, and start it."""
    try:
        work, place = _places(plan)
        expected = _genuine(plan, work / FILES["installer" if plan["kind"] == "installed" else "portable"])
        helper = place / ("previous" if plan["kind"] == "installed" else "new")
        _is_exactly(helper, expected or load_json(work / "previous.json", {}))
        _save(plan, state="started")
        _launch([str(helper / CONSOLE), "finish-update", str(os.getpid())], str(helper), start)
        return True
    except (OSError, ValueError, KeyError, TypeError, Refused, *DAMAGED) as exc:
        log.warning("The update to %s didn't start (%s).", plan.get("to"), exc)
        with contextlib.suppress(OSError):
            _save(plan, state="failed", why=f"The update to {plan['to']} didn't start, and you still have {plan['from']}.")
        return False


def _rename(old, new, seconds=30):
    """Windows can hold a folder for a moment after a program in it ends. Never onto something that exists."""
    ends = time.monotonic() + seconds
    while True:
        try:
            if os.path.lexists(new):
                raise Refused("there is already something with that name")
            os.rename(old, new)
            return
        except OSError:
            if time.monotonic() >= ends:
                raise
            time.sleep(0.5)


def _fail(why):
    raise Refused(why)


class Helper:
    """The part of an update that happens while the app is closed. `start`, `wait` and `seconds` are only changed by tests."""

    def __init__(self, start=subprocess.Popen, wait=None, seconds=30):
        self.start, self.seconds = start, seconds
        self.wait = wait or (lambda pid: maintenance._windows_wait(pid, 120) or _fail("the previous window didn't close"))

    def run(self, parent):
        """Returns whether the new version is in place. Raises Refused when there is nothing to do for this helper."""
        held = lock()
        ends = time.monotonic() + 10
        while not held.acquire():
            if time.monotonic() > ends:
                raise Refused("Another update is being finished.")
            time.sleep(0.2)
        try:
            plan = _journal()
            if plan.get("state") != "started":
                raise Refused("There is no update waiting for this copy.")
            work, place = _places(plan)
            here = place / ("previous" if plan["kind"] == "installed" else "new")
            if not _ours(work, plan) or not _ours(place, plan) or here.resolve() != app_folder():
                raise Refused("There is no update waiting for this copy.")
            app = Path(plan["app"])
            try:
                self.wait(parent)
                (self.install if plan["kind"] == "installed" else self.swap)(plan, app, work, place)
                _save(plan, state="installed")
                done = True
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, Refused, *DAMAGED) as exc:
                log.warning("The update to %s couldn't be installed (%s: %s).", plan["to"], exc.__class__.__name__, exc)
                self.undo(plan, app, work, place, "The new version couldn't be put in place")
                done = False
            if not (app / APP).is_file():
                return done
            opened = _launch([str(app / APP)], str(app), self.start)
            if done and self.stopped_early(opened):
                self.undo(plan, app, work, place, f"Version {plan['to']} closed with an error when it first opened")
                if (app / APP).is_file():
                    _launch([str(app / APP)], str(app), self.start)
                return False
            return done
        finally:
            held.release()

    def swap(self, plan, app, work, place):
        """Portable: a copy of the checked files (this helper is running from the originals, which Windows won't move), then two renames."""
        expected = _genuine(plan, work / FILES["portable"])
        shutil.copytree(place / "new", place / "ready")
        _is_exactly(place / "ready", expected)
        _save(plan, state="swapping")
        _rename(app, place / "previous", self.seconds)
        _rename(place / "ready", app, self.seconds)

    def install(self, plan, app, work, place):
        """Installed: for this user only and in the folder it is already in. Windows is never asked for administrator rights."""
        file = work / FILES["installer"]
        _genuine(plan, file)
        _save(plan, state="installing")
        running = _launch([str(file), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/CURRENTUSER", "/PATHFINDERUPDATE=yes",
                           f"/DIR={app}", f"/LOG={folder() / 'setup.log'}"], str(work), self.start)
        try:
            code = running.wait(timeout=INSTALL_SECONDS)
        except subprocess.TimeoutExpired:
            if sys.platform == "win32":  # setup runs a second program that does the work; both are this helper's own
                subprocess.run(["taskkill", "/PID", str(running.pid), "/T", "/F"], capture_output=True, creationflags=QUIET, timeout=60)
            raise Refused("the installer took too long") from None
        if code:
            raise Refused(f"the installer ended with code {code}")

    def undo(self, plan, app, work, place, why):
        """Make sure the previous version is what is in the app's folder, and say what is true about it. Safe to repeat."""
        kept = f"{why}, so version {plan['from']} was kept."
        try:
            if plan["kind"] == "portable":
                if (place / "previous" / APP).is_file():
                    if os.path.lexists(app):
                        _rename(app, place / f"unused-{secrets.token_hex(3)}", self.seconds)
                    _rename(place / "previous", app, self.seconds)
            else:
                before = load_json(work / "previous.json", {})
                if _changed(app, before):
                    _is_exactly(work / "previous", before)
                    _copy_back(work / "previous", app, before, self.seconds)
                    kept = f"{why}, so version {plan['from']} was put back."
                    if _changed(app, before):
                        raise Refused("the previous files couldn't all be put back")
        except (OSError, shutil.Error, Refused) as exc:
            log.warning("The previous version couldn't be put back (%s: %s).", exc.__class__.__name__, exc)
            kept = f"{why}, and version {plan['from']} couldn't be put back. Close Pathfinder and open \"{place / RECOVERY}\" to try that again."
            _save(plan, state="failed", why=kept, stuck=True)
            return
        _save(plan, state="failed", why=kept)

    def stopped_early(self, opened):
        """Watch the new version until it says its data opened. True only if it closed with an error before that. A window that
        is still open, or was closed normally, is left alone: the previous version stays until a later start is healthy."""
        ends = time.monotonic() + HEALTH_SECONDS
        while time.monotonic() < ends:
            if _journal().get("state") == "healthy":
                return False
            code = opened.poll()
            if code is not None:
                return code != 0 and _journal().get("state") != "healthy"
            time.sleep(0.5)
        return False


def _changed(app, before):
    """Whether any file of the previous version is missing from the app's folder or different there."""
    return not before or any(not (app / name).is_file() or digest_of(app / name) != digest for name, digest in before.items())


def _copy_back(source, app, before, seconds):
    ends = time.monotonic() + seconds
    for name, digest in before.items():
        target = app / name
        if target.is_file() and digest_of(target) == digest:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + f".{secrets.token_hex(4)}")
        shutil.copy2(source / name, part)
        while True:
            try:
                os.replace(part, target)
                break
            except OSError:
                if time.monotonic() >= ends:
                    part.unlink(missing_ok=True)
                    raise
                time.sleep(0.5)


def _helper_is_working():
    held = lock()
    if held.acquire():
        held.release()
        return False
    return True


def after_start(current):
    """As the app opens, before anything else: what became of the last update? Returns a sentence for the Updates page when it
    didn't work. Removes nothing: only confirm_healthy does, once this version has shown that it works."""
    plan, current = _journal(), current_version(current)
    if not plan:
        return None
    if current == plan["to"]:
        if plan["state"] not in ("installed", "healthy") and not _helper_is_working():
            _save(plan, state="installed")  # it stopped between putting the new version in place and writing that down
        return None
    if plan["state"] != "failed":
        if _helper_is_working():
            return None
        what = f"The update to {plan['to']} stopped before it was finished, and you have version {current}."
        mixed = False
        if plan["kind"] == "installed" and plan["state"] in ("installing", "installed"):
            before = load_json(_places(plan)[0] / "previous.json", {})
            mixed = current != plan["from"] or _changed(app_folder(), before)
        if mixed:
            what += f" Some of Pathfinder's own files may be from the other version: download {FILES['installer']} from the release page and run it."
        _save(plan, state="failed", why=what, stuck=mixed)
    elif plan.get("stuck") and not (plan["kind"] == "installed" and current == plan["from"]
                                    and _changed(app_folder(), load_json(_places(plan)[0] / "previous.json", {}))):
        _save(plan, stuck=False)  # you put the previous version back, or installed one yourself
    if current != plan["from"]:
        return None  # you installed another version yourself since then
    return " ".join(x for x in (plan["why"], f"A copy of your jobs from before the update is {plan['backup']}." if plan.get("backup") else "") if x)


def confirm_healthy(current, answers=lambda: True):
    """Once the app's server is up: does this version work with your data? Only then is anything of an update removed. After an
    update that worked, the previous version is kept for one more start."""
    plan, current = _journal(), current_version(current)
    if not plan or Path(plan["app"]) != app_folder():
        return False
    if not answers() or not _database_opens():
        return False
    if current == plan["to"] and plan["state"] == "installed":
        log.info("Pathfinder was updated from %s to %s.", plan["from"], current)
        _save(plan, state="healthy")
        return True
    if plan["state"] not in ("healthy", "failed") or plan.get("stuck"):
        return True
    held = lock()
    if not held.acquire():
        return True  # the helper is still closing; the next start does it
    try:
        clean_up(plan)
    finally:
        held.release()
    return True


def _database_opens():
    path = BASE / "postings.db"
    if not path.exists():
        return True
    try:
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
        try:
            db.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
            return db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            db.close()
    except sqlite3.Error as exc:
        log.warning("The job database didn't open after an update (%s).", exc.__class__.__name__)
        return False


def clean_up(plan):
    """Remove what one update made: only its own two folders, only with its marker inside, and never while the app itself is
    missing from its place. Returns whether nothing is left. A failed update keeps its reason, for the Updates page."""
    app = Path(plan["app"])
    if not (app / APP).is_file():
        return False
    left = False
    for place in dict.fromkeys(_places(plan)):
        if _ours(place, plan):
            marker = place / MARKER
            for path in [p for p in place.iterdir() if p != marker]:  # the marker last, so a half-removed folder is still known
                if path.is_dir() and not _linked(path):
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    with contextlib.suppress(OSError):
                        path.unlink()
            if [p for p in place.iterdir()] == [marker]:
                shutil.rmtree(place, ignore_errors=True)
        elif place.is_dir() and not any(place.iterdir()):
            with contextlib.suppress(OSError):
                place.rmdir()  # it stopped between making the folder and marking it
        left = left or place.exists()
    with contextlib.suppress(OSError):
        if left or (plan["state"] == "failed" and plan.get("why")):
            _save(plan)
        else:
            pending_path().unlink(missing_ok=True)
    return not left
