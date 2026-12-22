# Verbatim copy of jobwatcher/update_archive.py as published in v1.10.0 (tag v1.10.0, commit 345e2a1). Do not edit:
# tests/test_published_updater.py checks that every file of this version is accepted by the updater users already have.
"""Verify and install GitHub source archives using bounded, on-disk staging."""
from __future__ import annotations

import hashlib
import errno
import json
import os
import re
import shutil
import stat
import tempfile
import time
import unicodedata
import zipfile
from pathlib import Path

CHUNK = 128 * 1024
MAX_MEMBERS = 4096
MAX_MEMBER = 64_000_000
MAX_EXPANDED = 240_000_000
TRANSACTION = ".jobwatcher-update"
VERSION = ".jobwatcher-version"
ROOT_FILES = frozenset({
    ".env.example", ".gitignore", "CHANGELOG.md", "CONTRIBUTING.md", "Install Pathfinder.bat",
    "Uninstall Pathfinder.bat", "LICENSE", "README.md", "SECURITY.md", "about_me.example.md",
    "resume_rules.example.md", "app.py", "companies.csv", "config.toml", "install.sh",
    "job_watcher.py", "outreach.py", "pyproject.toml", "requirements.txt", "requirements-app.txt",
    "requirements-dev.txt", "requirements-extras.txt",
})
SOURCE_DIRS = frozenset({".github", "docs", "install", "jobwatcher", "packaging", "tests", "ui"})
PRIVATE = frozenset({
    ".venv", ".git", ".app_window", "node_modules", "__pycache__", "build", "dist", "output",
    "resume", "resumes", "outreach", "my_settings.toml", "my_companies.csv", "config.json",
    "about_me.md", "resume_rules.md", "companies_removed.csv", "companies_without_a_board.csv",
    "all_postings.csv", "open_company_list.json", "resume.pdf", "resume.tex", "job_watcher.lock",
})


class ArchiveProblem(Exception):
    pass


def replace_file(source, target):
    deadline = time.monotonic() + 3
    while True:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.2)


def _key(part):
    return unicodedata.normalize("NFC", part).casefold()


def safe_name(name):
    if not isinstance(name, str) or len(name) > 1024:
        raise ArchiveProblem("The source manifest has an invalid path.")
    parts = name.split("/")
    if any(not p or p in (".", "..") or len(p) > 255 or p[-1] in ". "
           or any(ord(c) < 32 or c in '\\:<>|?*"' for c in p)
           or re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])", p.split(".")[0])
           for p in parts):
        raise ArchiveProblem("The source manifest has an unsafe path.")
    return parts


def source_file(name):
    parts = safe_name(name)
    if len(parts) == 1:
        return name in ROOT_FILES
    return parts[0] in SOURCE_DIRS and not any(
        p in PRIVATE or p.startswith((".", "~$")) or "saving." in p
        or p.endswith((".key", ".pem", ".log", ".db", ".db-wal", ".db-shm", ".db-journal",
                       ".your-edits", ".updating", ".tmp", ".egg-info", ".resume.tex", ".xlsx"))
        or (p.startswith("connections") and p.endswith(".csv"))
        for p in map(_key, parts[1:])
    )


def manifest(tree):
    """Return the exact Git blobs expected in the downloaded ZIP."""
    if not isinstance(tree, dict) or tree.get("truncated") is not False or not isinstance(tree.get("tree"), list):
        raise ArchiveProblem("GitHub didn't supply a complete source manifest.")
    result, seen = {}, set()
    entries = tree["tree"]
    if len(entries) > MAX_MEMBERS:
        raise ArchiveProblem("The source manifest lists too many files.")
    total = 0
    for item in entries:
        if not isinstance(item, dict):
            raise ArchiveProblem("The source manifest has an invalid entry.")
        name, digest, size = item.get("path"), item.get("sha"), item.get("size")
        key = tuple(map(_key, safe_name(name)))
        if key in seen:
            raise ArchiveProblem("The source manifest has colliding paths.")
        seen.add(key)
        if item.get("type") == "tree" and item.get("mode") == "040000":
            continue
        mode = item.get("mode")
        if (item.get("type") != "blob" or mode not in ("100644", "100755") or not source_file(name)
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{40}", digest)
                or type(size) is not int or not 0 <= size <= MAX_MEMBER):
            raise ArchiveProblem("The source manifest lists an unsupported file.")
        total += size
        if total > MAX_EXPANDED:
            raise ArchiveProblem("The source manifest expands beyond the update size limit.")
        result[name] = (digest, size, mode)
    if not result:
        raise ArchiveProblem("The source manifest contains no files.")
    return result


def _blob(size):
    return hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False)


def _digest(path):
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        hasher = _blob(size)
        for block in iter(lambda: stream.read(CHUNK), b""):
            hasher.update(block)
    return hasher.hexdigest()


def extract(archive_path, stage, sha, expected):
    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            if len(members) > MAX_MEMBERS:
                raise ArchiveProblem("The ZIP has too many members.")
            if archive.comment != sha.encode():
                raise ArchiveProblem("The download wasn't the version GitHub named.")
            top, files, seen = None, set(), set()
            for entry in members:
                name = entry.orig_filename.removesuffix("/")
                parts = safe_name(name)
                top = top or parts[0]
                key = tuple(map(_key, parts))
                if top != parts[0] or key in seen:
                    raise ArchiveProblem("The ZIP has colliding or unexpected paths.")
                seen.add(key)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if entry.is_dir():
                    if mode not in (0, stat.S_IFDIR) or entry.file_size:
                        raise ArchiveProblem("The ZIP contains an invalid directory.")
                    continue
                rel = "/".join(parts[1:])
                if rel not in expected or mode not in (0, stat.S_IFREG):
                    raise ArchiveProblem("The ZIP doesn't match the source manifest.")
                digest, size, executable = expected[rel]
                if entry.file_size != size:
                    raise ArchiveProblem("A ZIP member has the wrong size.")
                out = stage / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                hasher, remaining = _blob(size), size
                with archive.open(entry) as src, out.open("xb") as dst:
                    for block in iter(lambda: src.read(CHUNK), b""):
                        remaining -= len(block)
                        if remaining < 0:
                            raise ArchiveProblem("A ZIP member exceeded its declared size.")
                        hasher.update(block)
                        dst.write(block)
                    dst.flush()
                    _fsync_fd(dst.fileno())
                if remaining or hasher.hexdigest() != digest:
                    raise ArchiveProblem("A ZIP member doesn't match the source manifest.")
                out.chmod(0o755 if executable == "100755" else 0o644)
                files.add(rel)
            if files != expected.keys():
                raise ArchiveProblem("The ZIP is missing files from the source manifest.")
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as exc:
        raise ArchiveProblem("The download wasn't a complete, supported ZIP.") from exc


def regular_target(root, rel):
    target = root
    for part in safe_name(rel):
        target /= part
        try:
            meta = target.lstat()
        except FileNotFoundError:
            continue
        # A Windows junction is a reparse point even where is_symlink() is false.
        if stat.S_ISLNK(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & 0x400:
            raise ArchiveProblem(f"Update stopped at a linked path: {rel}.")
        if target != root / rel and not stat.S_ISDIR(meta.st_mode):
            raise ArchiveProblem(f"Update stopped at a conflicting path: {rel}.")
        if target == root / rel and not stat.S_ISREG(meta.st_mode):
            raise ArchiveProblem(f"Update stopped at a conflicting path: {rel}.")
    return target


def _fsync_fd(fd):
    """Flush file data to disk when the OS allows it."""
    try:
        os.fsync(fd)
    except OSError as exc:
        # Windows may reject fsync on some handles (e.g. read-only opens); EINVAL/ENOTSUP vary by OS.
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EBADF):
            raise


def _sync_dir(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY)
        try:
            _fsync_fd(fd)
        finally:
            os.close(fd)


def _json_file(path, data):
    with path.open("x", encoding="utf-8") as file:
        json.dump(data, file, separators=(",", ":"))
        file.flush()
        _fsync_fd(file.fileno())


def _copy_durable(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    with target.open("rb") as file:
        _fsync_fd(file.fileno())
    _sync_dir(target.parent)


def _discard(root, work):
    # Rename is the commit boundary: until then every backup and the journal are retained.
    cleanup = Path(tempfile.mkdtemp(prefix=".jobwatcher-update-clean-", dir=root))
    try:
        replace_file(work, cleanup / "transaction")
        _sync_dir(root)
    finally:
        shutil.rmtree(cleanup, ignore_errors=True)


def recover(root):
    work = root / TRANSACTION
    if not work.exists() and not work.is_symlink():
        return
    if work.is_symlink() or not work.is_dir() or getattr(work.lstat(), "st_file_attributes", 0) & 0x400:
        raise ArchiveProblem(f"Pathfinder's update directory needs manual attention: {work}.")
    journal = work / "journal.json"
    if not journal.exists():
        _discard(root, work)  # interrupted staging, before any file changed
        return
    try:
        entries = json.loads(journal.read_text(encoding="utf-8"))
        for rel, existed in reversed(entries):
            if rel != VERSION and not source_file(rel):
                raise ValueError("unexpected recovery path")
            target = regular_target(root, rel)
            if existed:
                old = work / "old" / rel
                if (target.exists() and target.stat().st_mode == old.stat().st_mode
                        and target.stat().st_mtime_ns == old.stat().st_mtime_ns
                        and _digest(target) == _digest(old)):
                    continue
                # Do not consume the backup; recovery can be interrupted and started again.
                copy = work / "restore"
                _copy_durable(old, copy)
                replace_file(copy, target)
            elif target.exists():
                target.unlink()
            if target.parent.exists():
                _sync_dir(target.parent)
    except (OSError, ValueError, TypeError, ArchiveProblem) as exc:
        raise ArchiveProblem(f"Can't finish restoring the interrupted update. Backups are retained in {work}.") from exc
    _discard(root, work)


def _source_root():
    """The app root, including when this file is launched from its update backup."""
    here = Path(__file__).resolve()
    if here.parents[1].name == "old" and here.parents[2].name == TRANSACTION:
        return here.parents[3]
    return here.parents[1]


def _manual_recover():
    # This file deliberately uses only the standard library, so `python jobwatcher/update_archive.py`
    # also works when the package and its dependencies can't import. Do not run it with -m.
    import argparse
    from contextlib import ExitStack

    parser = argparse.ArgumentParser(description="Restore an interrupted Pathfinder source ZIP update.")
    parser.add_argument("--root", type=Path, help="Pathfinder source directory")
    parser.add_argument("--home", type=Path, help="Pathfinder data directory (defaults to JOBWATCHER_HOME or the source root)")
    args = parser.parse_args()
    root = args.root.resolve() if args.root else _source_root()
    home = (args.home or Path(os.environ.get("JOBWATCHER_HOME") or root)).resolve()
    with ExitStack() as stack:
        try:
            for path in (regular_target(root, ".jobwatcher-update.lock"), regular_target(home, "job_watcher.lock")):
                file = stack.enter_context(path.open("a+"))
                if os.name == "nt":
                    import msvcrt
                    file.seek(0)
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            recover(root)
        except (OSError, ArchiveProblem) as exc:
            parser.exit(1, f"Could not recover Pathfinder: {exc}\n")
    print("No interrupted Pathfinder source update remains.")


if __name__ == "__main__":
    _manual_recover()


def plan(root, expected, previous):
    """Change only verified source paths. Remove tracked obsolete files only if unchanged."""
    changes, edits = [], []
    previous = previous if isinstance(previous, dict) else {}
    for rel in sorted(expected.keys() | previous.keys()):
        if not source_file(rel):
            continue
        target = regular_target(root, rel)
        digest = _digest(target) if target.exists() else None
        new = expected.get(rel)
        if new and digest != new[0]:
            changes.append((rel, True))
            if digest is not None and rel in previous and digest != previous[rel]:
                edits.append(rel)
        elif not new and digest is not None and digest == previous.get(rel):
            changes.append((rel, False))
    return changes, edits


def install(root, work, changes, edits, version):
    stage = work / "new"
    _json_file(stage / VERSION, version)
    entries = []
    for rel, _ in [*changes, (VERSION, True)]:
        target = regular_target(root, rel)
        entries.append((rel, target.exists()))
        if target.exists():
            _copy_durable(target, work / "old" / rel)
    if edits:
        folder = Path(tempfile.mkdtemp(suffix=".your-edits", prefix="pathfinder-", dir=root))
        for rel in edits:
            _copy_durable(work / "old" / rel, folder / rel)
    _json_file(work / "journal.part", entries)
    replace_file(work / "journal.part", work / "journal.json")
    _sync_dir(work)
    _sync_dir(root)
    try:
        for rel, install_file in [*changes, (VERSION, True)]:
            target = regular_target(root, rel)
            if install_file:
                target.parent.mkdir(parents=True, exist_ok=True)
                replace_file(stage / rel, target)
            else:
                target.unlink()
            _sync_dir(target.parent)
    except (OSError, ArchiveProblem) as exc:
        recover(root)
        raise ArchiveProblem("The update couldn't write a file; Pathfinder's files were put back as they were.") from exc
    _discard(root, work)
