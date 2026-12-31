"""Updating the packaged Windows app (PathfinderSetup.exe and the portable ZIP) from inside the app. Issue #123.

What makes an update genuine is a signature, not where it came from: each release carries update.json, which names the version,
channel, system and the exact size and SHA-256 of each file, and update.json.sig, an Ed25519 signature of those bytes. This
app trusts only the public keys in assets/update_trust.json that it was built with. That list is empty in the repository, so
nothing here runs until the owner adds a key (docs/architecture/packaged-updates.md).

Order, always: signature, then what it says, then download, then size and digest, and only then is anything unpacked or run.
This does not make Windows trust the publisher: that needs an Authenticode certificate, and SmartScreen may still warn."""
from __future__ import annotations

import base64
import contextlib
import platform
import secrets
import stat
import subprocess
import zipfile

from .base import *  # noqa: F401,F403
from . import maintenance

CONTEXT = b"pathfinder-update-v1\n"  # signed together with the manifest, so a signature can't be used for anything else
MANIFEST, SIGNATURE = "update.json", "update.json.sig"
FILES = {"installer": "PathfinderSetup.exe", "portable": "PathfinderPortable.zip"}
MAX_MANIFEST, MAX_ARTIFACT, MAX_UNPACKED, MAX_MEMBERS = 64_000, 400_000_000, 1_500_000_000, 20_000
SPARE_BYTES = 300_000_000
DOWNLOAD_SECONDS = 30 * 60
VERSION = re.compile(r"(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})\Z", re.ASCII)
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
# Where GitHub sends a release download. Anything else is refused, although the signature would catch a wrong file anyway.
GITHUB = ("github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
QUIET = 0x08000000 | 0x00000200 if sys.platform == "win32" else 0  # no console window, a process group of its own


class Refused(Exception):
    """The update can't be trusted or can't be installed; the message says why and what to do."""


def version_tuple(text):
    if not isinstance(text, str) or not VERSION.fullmatch(text):
        raise Refused("The update names a version Pathfinder can't read.")
    return tuple(map(int, text.split(".")))


# ------------------------------------------------------------------ whom this app trusts
def trust(path=None):
    """The keys this build trusts, or None when there are none: then it doesn't update itself."""
    try:
        data = json.loads((path or Path(__file__).resolve().parent / "assets" / "update_trust.json").read_text(encoding="utf-8"))
        keys = {k: base64.b64decode(v, validate=True) for k, v in data["keys"].items() if k not in data["revoked"]}
        channel, source = data["channel"], str(data["source"]).rstrip("/")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if not keys or any(len(k) != 32 or key_id(k) != name for name, k in keys.items()):
        return None
    parts = urlparse(source)
    # A test build reads from this computer and says so in its channel. Every other build reads from GitHub over https.
    local = channel == "test" and parts.scheme == "http" and parts.hostname == "127.0.0.1"
    if not local and not (channel in ("stable", "beta") and parts.scheme == "https" and parts.netloc == "github.com"):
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
def _open(url, trusted, limit_redirects=4):
    """The answer for this address, following redirects only within GitHub's own hosts and only over https."""
    alone = requests.Session()
    alone.trust_env = False  # no saved logins; Windows' own proxy settings aren't used either
    for _ in range(limit_redirects + 1):
        parts = urlparse(url)
        fine = (parts.scheme == "http" and parts.hostname == "127.0.0.1") if trusted["local"] else (
            parts.scheme == "https" and parts.hostname in GITHUB and parts.port in (None, 443))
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


def _small(url, trusted):
    try:
        with _open(url, trusted) as answer:
            body = bytearray()
            for block in answer.iter_content(8192):
                body.extend(block)
                if len(body) > MAX_MANIFEST:
                    raise Refused("The update's description is too large.")
            return bytes(body)
    except requests.RequestException as exc:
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
    tmp.write_text(json.dumps(data), encoding="utf-8")
    replace_file(tmp, path)


def offer(current, how):
    """The verified update for this copy. Downloads only the small signed description. Raises Refused."""
    trusted = trust()
    if not trusted or not ready():
        raise Refused("This copy of Pathfinder can't check updates by itself. Download the new version from its release page.")
    base = f"{trusted['source']}/latest/download"
    manifest = _small(f"{base}/{MANIFEST}", trusted)
    data = verify(manifest, _small(f"{base}/{SIGNATURE}", trusted), trusted)
    found = choose(data, how, current, trusted, _seen(trusted["channel"]))
    _write(_seen_path(), {**(load_json(_seen_path(), {}) or {}), trusted["channel"]: {"version": found["version"], "issued": found["issued"]}})
    return {**found, "manifest": hashlib.sha256(manifest).hexdigest(), "url": f"{trusted['source']}/download/v{found['version']}/{found['name']}"}


def digest_of(path):
    done = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            done.update(block)
    return done.hexdigest()


def download(found, step=lambda text: None, cancelled=lambda: False, disk_usage=shutil.disk_usage):
    """The update's file in a new private folder, with its size and digest checked. Nothing is left behind on failure."""
    root = folder()
    root.mkdir(parents=True, exist_ok=True)
    need = found["size"] * 4 + SPARE_BYTES
    if disk_usage(root).free < need:
        raise Refused(f"There isn't enough free disk space for this update. It needs about {need // 1_000_000} MB.")
    place = root / secrets.token_hex(8)
    place.mkdir(mode=0o700)
    target, done, got, ends = place / found["name"], hashlib.sha256(), 0, time.monotonic() + DOWNLOAD_SECONDS
    try:
        with _open(found["url"], trust()) as answer, target.open("xb") as file:
            shown = -1
            for block in answer.iter_content(1 << 18):
                got += len(block)
                if cancelled():
                    raise Refused("The update was stopped. Nothing changed.")
                if got > found["size"]:
                    raise Refused("The download is larger than the signed description says, so it was thrown away.")
                if time.monotonic() > ends:
                    raise Refused("The download took too long. Nothing changed. Try again later.")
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
    except requests.RequestException as exc:
        shutil.rmtree(place, ignore_errors=True)
        raise Refused(f"The download didn't finish ({exc.__class__.__name__}). Nothing changed. Try again.") from None
    except BaseException:
        shutil.rmtree(place, ignore_errors=True)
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
    bad = ("\\" in name or ":" in name or "\0" in name or name.startswith("/") or not parts or parts[0] != "Pathfinder"
           or any(p in ("", ".", "..") or p != p.rstrip(". ") or p.split(".")[0].lower() in RESERVED or any(ord(c) < 32 or c in '<>"|?*' for c in p) for p in parts))
    if bad:
        raise Refused("The update's ZIP has a file name that isn't safe, so nothing was unpacked.")
    return Path(*parts[1:]) if kind and len(parts) > 1 else None


def unpack(archive, target):
    """Pathfinder/ from the checked ZIP into target, a folder that doesn't exist yet."""
    try:
        with zipfile.ZipFile(archive) as zipped:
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
            if not {"pathfinder.exe", "jobwatcher.exe"} <= names:
                raise Refused("The update's ZIP doesn't have the Pathfinder app in it.")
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
    except (zipfile.BadZipFile, NotImplementedError, EOFError, zlib.error):
        shutil.rmtree(target, ignore_errors=True)
        raise Refused("The update's ZIP is damaged. Nothing changed.") from None
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


# ------------------------------------------------------------------ installing
def pending_path():
    return BASE / ".app_window" / "packaged-update.json"


def app_folder():
    return Path(sys.executable).resolve().parent


def _writable(place):
    probe = place / f".pathfinder-{secrets.token_hex(4)}"
    try:
        probe.mkdir()
        probe.rmdir()
        return True
    except OSError:
        return False


def prepare(found, how, current, step=lambda text: None, cancelled=lambda: False):
    """Everything that can be done while the app is open: download, check, unpack, back up the job database. Returns what
    finish(plan) needs once the app has closed. The app you have is not touched."""
    app = app_folder()
    if not _writable(app if how == "installed" else app.parent):
        raise Refused("Pathfinder can't change its own folder. It never asks for administrator rights: download the new version "
                      "from its release page, or move Pathfinder to a folder you own.")
    if how == "portable" and not (app / "Pathfinder.exe").exists():
        raise Refused("This portable copy is missing Pathfinder.exe. Download the new version from its release page.")
    clean_up()
    file = download(found, step, cancelled)
    plan = {"kind": how, "from": current, "to": found["version"], "app": str(app), "file": str(file), "sha256": found["sha256"],
            "log": str(folder() / "setup.log"), "state": "prepared", "at": dt.datetime.now(dt.timezone.utc).isoformat()}
    try:
        if how == "portable":
            step("Unpacking the new version")
            staged = app.parent / f".pathfinder-update-{secrets.token_hex(6)}"
            unpack(file, staged)
            plan["staged"] = str(staged)
        step("Backing up your jobs")
        try:
            backup = maintenance.back_up_database(BASE, log.info)
        except maintenance.Failed as exc:
            raise Refused(f"{exc} Nothing changed.") from None
        plan["backup"] = backup.get("file")
        _write(pending_path(), plan)
    except BaseException:
        shutil.rmtree(file.parent, ignore_errors=True)
        if plan.get("staged"):
            shutil.rmtree(plan["staged"], ignore_errors=True)
        raise
    return plan


def _launch(command, where, start):
    """Start a program that outlives this one and takes nothing from it: a packaged app otherwise passes on its own
    library folder and its unpacking notes."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    start(command, cwd=where, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
          stderr=subprocess.DEVNULL, close_fds=True, creationflags=QUIET)


def finish(plan, start=subprocess.Popen):
    """Called as the app's last act, when its window, server and runs have ended. Starts the checked installer, or the new
    portable copy's own helper. The file's digest is checked again here, right before it is used."""
    try:
        file = Path(plan["file"])
        if not secrets.compare_digest(digest_of(file), plan["sha256"]):
            raise Refused("the downloaded file changed after it was checked")
        if plan["kind"] == "installed":
            # For this user only and in the folder it is already in; Windows is never asked for administrator rights.
            command = [str(file), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/CURRENTUSER", f"/DIR={plan['app']}", f"/LOG={plan['log']}"]
            where = str(file.parent)
        else:
            helper = Path(plan["staged"]) / "jobwatcher.exe"
            command, where = [str(helper), "finish-update", str(os.getpid())], plan["staged"]
        _write(pending_path(), {**plan, "state": "started"})
        _launch(command, where, start)
        return True
    except (OSError, Refused) as exc:
        log.warning("The update to %s didn't start (%s). This version is unchanged.", plan.get("to"), exc)
        with contextlib.suppress(OSError):
            _write(pending_path(), {**plan, "state": "failed", "why": "The update didn't start. This version is unchanged."})
        return False


def _rename(old, new, seconds=30):
    """Windows can hold a folder for a moment after a program in it ends."""
    ends = time.monotonic() + seconds
    while True:
        try:
            os.rename(old, new)
            return
        except OSError:
            if time.monotonic() >= ends:
                raise
            time.sleep(0.5)


def finish_portable(parent, wait=None, start=subprocess.Popen, seconds=30):
    """Run by the new version, from its own unpacked folder, after the old one closed. The new files are copied next to the
    old folder first; then two renames put them in its place. If anything fails, the old folder goes back and opens."""
    plan = load_json(pending_path(), {})
    here = app_folder()
    if plan.get("state") != "started" or plan.get("kind") != "portable" or Path(plan.get("staged") or "x").resolve() != here:
        raise Refused("There is no update waiting for this copy.")
    app = Path(plan["app"])
    fresh, previous = app.with_name(app.name + ".new"), app.with_name(app.name + ".previous")
    moved = False
    try:
        (wait or (lambda pid: maintenance._windows_wait(pid, 120) or _fail("The previous window didn't close.")))(parent)
        for leftover in (fresh, previous):
            if leftover.exists():
                shutil.rmtree(leftover)
        shutil.copytree(here, fresh)
        _rename(app, previous, seconds)
        moved = True
        _rename(fresh, app, seconds)
        plan.update(state="installed", previous=str(previous))
    except (OSError, shutil.Error, Refused) as exc:
        why = "The new version couldn't be put in place, so the version you had was kept."
        log.warning("%s (%s)", why, exc.__class__.__name__)
        if moved and not app.exists():
            try:
                _rename(previous, app, seconds)
            except OSError:
                why = f"The new version couldn't be put in place. Your previous version is in {previous}: rename that folder to {app.name} to use it."
        shutil.rmtree(fresh, ignore_errors=True)
        plan.update(state="failed", why=why)
    _write(pending_path(), plan)
    program = app / "Pathfinder.exe"
    if program.exists():
        _launch([str(program)], str(app), start)
    return plan["state"] == "installed"


def _fail(why):
    raise Refused(why)


def after_start(current):
    """When the app opens: did the last update work? Returns a sentence for the Updates page when it didn't. The previous
    portable folder is kept until the new version has opened twice."""
    plan = load_json(pending_path(), {})
    if not isinstance(plan, dict) or not plan.get("to"):
        return None
    if current == plan["to"]:
        if plan.get("state") == "opened":
            clean_up()
        else:
            log.info("Pathfinder was updated from %s to %s.", plan.get("from"), current)
            _write(pending_path(), {**plan, "state": "opened"})
        return None
    if plan.get("state") == "started" and plan["kind"] == "installed":
        return f"The update to {plan['to']} didn't finish, and you still have {current}. Your jobs and settings are unchanged. The installer's log is {plan['log']}."
    return plan.get("why") or (f"The update to {plan['to']} didn't finish, and you still have {current}." if plan.get("state") == "started" else None)


def clean_up():
    """Remove what earlier updates left: downloads, the unpacked copy and the previous portable folder. Only paths this
    module made are touched, by the exact names it gives them."""
    plan = load_json(pending_path(), {})
    plan = plan if isinstance(plan, dict) else {}
    app = app_folder()
    for name, fine in ((plan.get("staged"), lambda p: p.name.startswith(".pathfinder-update-")), (plan.get("previous"), lambda p: p.name == app.name + ".previous")):
        path = Path(name) if name else None
        if path and path.parent == app.parent and fine(path) and not path.is_symlink() and path != app:
            shutil.rmtree(path, ignore_errors=True)
    if folder().is_dir() and not folder().is_symlink():
        for path in folder().iterdir():
            if re.fullmatch(r"[0-9a-f]{16}", path.name) and path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
    with contextlib.suppress(OSError):
        pending_path().unlink(missing_ok=True)
