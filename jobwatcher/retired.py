"""Packages earlier Pathfinder versions installed and this one no longer uses: pystray and Pillow (replaced by the
native tray in jobwatcher/tray). pip never removes a dependency that was dropped, so an installed copy would stay in
Pathfinder's environment. After an install or update, `python -m jobwatcher.retired` removes them, but only from an
environment it can positively identify as Pathfinder's own and only when nothing else there needs them.

The environment counts as Pathfinder's own only if every one of these holds; otherwise nothing is removed and the
reason, with the command to remove them by hand, is printed:
  1. it is a virtual environment, and it is the .venv folder inside the Pathfinder source folder this code is in;
  2. it does not see the system's packages (include-system-site-packages is not true);
  3. Pathfinder's installer made it: jobwatcher-install.json is in it;
  4. Pathfinder is installed in it from this source folder, as Install Pathfinder does (an editable install);
  5. every installed package is Pathfinder's, one of its dependencies (with the extras actually requested), pip,
     setuptools or wheel, or a retired package and its own dependencies: nothing else shares the environment;
  6. nothing in it except Pathfinder was installed by name (pip's REQUESTED mark): no package was added by hand;
  7. environment markers can be evaluated (packaging, or the copy inside pip).
Each retired package is then removed only if pip installed it, it was not installed by name, and no other installed
package still requires it (markers and extras evaluated). Set PATHFINDER_KEEP_RETIRED_PACKAGES=1 to skip all of this.
The step never fails an install or update.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

RETIRED = ("pystray", "Pillow")
OWNER = "jobwatcher"  # Pathfinder's distribution name (pyproject.toml)
OWN_EXTRAS = ("app", "extras")  # what Install Pathfinder and the updater install
INFRASTRUCTURE = ("pip", "setuptools", "wheel")
MANIFEST = "jobwatcher-install.json"
SOURCE_ROOT = Path(__file__).resolve().parent.parent
_REQ = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?[^;]*(?:;(.*))?$")


class Unsafe(Exception):
    """Ownership or need could not be established: remove nothing."""


@dataclass
class Decision:
    remove: list = field(default_factory=list)
    keep: dict = field(default_factory=dict)  # retired package -> why it stays
    skipped: str = ""  # why nothing at all is removed


def key(name):
    return re.sub(r"[-_.]+", "-", name or "").lower()


def _marker_class():
    for module in ("packaging.markers", "pip._vendor.packaging.markers"):
        try:
            return importlib.import_module(module).Marker
        except Exception:
            continue
    return None


def _active(marker_text, extras, marker_class):
    if not marker_text or not marker_text.strip():
        return True
    if marker_class is None:
        raise Unsafe("Python packaging markers could not be read")
    try:
        marker = marker_class(marker_text)
        return any(marker.evaluate({"extra": extra}) for extra in (sorted(extras) or [""]) + [""])
    except Exception as exc:
        raise Unsafe(f"a package requirement could not be evaluated ({marker_text.strip()})") from exc


def _text(dist, name):
    try:
        return dist.read_text(name)
    except Exception:
        return None


def _requested(dist):
    return _text(dist, "REQUESTED") is not None


def _editable_from(dist, root):
    try:
        info = json.loads(_text(dist, "direct_url.json") or "")
    except ValueError:
        return False
    if not isinstance(info, dict) or not (info.get("dir_info") or {}).get("editable"):
        return False
    url = urlparse(info.get("url") or "")
    if url.scheme != "file":
        return False
    path = url2pathname(unquote(url.path)) if os.name == "nt" else unquote(url.path)
    try:
        return os.path.normcase(str(Path(path).resolve())) == os.path.normcase(str(Path(root).resolve()))
    except OSError:
        return False


def _location(dist):
    path = getattr(dist, "_path", None)  # importlib.metadata.PathDistribution's metadata folder
    try:
        return Path(path).resolve() if path is not None else None
    except OSError:
        return None


def _within(path, folder):
    try:
        folder = os.path.normcase(str(Path(folder).resolve()))
    except OSError:
        return False
    path = os.path.normcase(str(path))
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _owned(prefix, base_prefix, root):
    """Checks 1 to 3: the folder itself."""
    if os.path.normcase(str(prefix)) == os.path.normcase(str(base_prefix)):
        return "it is not running in a virtual environment"
    venv = Path(prefix)
    try:
        if os.path.normcase(str(venv.resolve())) != os.path.normcase(str((Path(root) / ".venv").resolve())):
            return "this environment is not the .venv folder of this Pathfinder folder"
    except OSError:
        return "the environment's folder could not be checked"
    try:
        cfg = (venv / "pyvenv.cfg").read_text(encoding="utf-8")
    except OSError:
        return "the environment has no readable pyvenv.cfg"
    if re.search(r"^\s*include-system-site-packages\s*=\s*true\s*$", cfg, re.I | re.M):
        return "the environment also uses the system's packages"
    try:
        made = json.loads((venv / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        made = None
    if not isinstance(made, dict):
        return ("this environment has no Pathfinder install record (an older or hand-made install); running "
                "Install Pathfinder once writes it")
    return ""


def decide(prefix=None, base_prefix=None, root=SOURCE_ROOT, dists=None, marker_class=...):
    """What may be removed, and why anything stays."""
    prefix = sys.prefix if prefix is None else prefix
    base_prefix = sys.base_prefix if base_prefix is None else base_prefix
    dists = list(metadata.distributions()) if dists is None else list(dists)
    marker_class = _marker_class() if marker_class is ... else marker_class
    installed, outside = {}, []
    for dist in dists:
        name = key(dist.metadata["Name"])
        where = _location(dist)
        if where is None or _within(where, prefix):
            installed.setdefault(name, dist)
        elif not (name == OWNER and _within(where, root) and not _within(where, Path(root) / ".venv")):
            outside.append(name)  # Pathfinder's own build record in its source folder is not another package
    retired = [key(n) for n in RETIRED if key(n) in installed]
    if not retired:
        return Decision()
    if os.environ.get("PATHFINDER_KEEP_RETIRED_PACKAGES") == "1":
        return Decision(skipped="PATHFINDER_KEEP_RETIRED_PACKAGES=1 is set")
    reason = _owned(prefix, base_prefix, root)
    if reason:
        return Decision(skipped=reason)
    if outside:
        return Decision(skipped="packages from outside the environment are on Python's path ("
                        + ", ".join(sorted(set(outside))[:5]) + ")")
    owner = installed.get(OWNER)
    if owner is None or not _editable_from(owner, root):
        return Decision(skipped="Pathfinder is not installed in this environment from this folder")
    try:
        # Walk the requirements from Pathfinder (with its extras) and from each retired package.
        extras = {OWNER: set(OWN_EXTRAS), **{name: set() for name in retired}}
        queue, seen, needed = [OWNER, *retired], set(), set()
        while queue:
            name = queue.pop()
            seen.add(name)
            for req in installed[name].requires or []:
                match = _REQ.match(req)
                if not match:
                    raise Unsafe(f"a package requirement could not be read ({req})")
                dep = key(match.group(1))
                if dep not in installed or not _active(match.group(3), extras[name], marker_class):
                    continue
                if dep in retired and name not in retired:
                    needed.add(dep)
                wanted = {key(e) for e in (match.group(2) or "").split(",") if e.strip()}
                if dep not in seen or not wanted <= extras.setdefault(dep, set()):
                    extras.setdefault(dep, set()).update(wanted)
                    queue.append(dep)
    except Unsafe as exc:
        return Decision(skipped=str(exc))
    others = sorted(n for n in installed if n not in seen and n not in INFRASTRUCTURE)
    if others:
        return Decision(skipped="other packages share this environment (" + ", ".join(others[:5])
                        + (", ..." if len(others) > 5 else "") + ")")
    by_hand = sorted(n for n in installed if n not in retired and n != OWNER and n not in INFRASTRUCTURE
                     and _requested(installed[n]))
    if by_hand:
        return Decision(skipped="packages were installed into it by hand (" + ", ".join(by_hand[:5]) + ")")
    decision = Decision()
    for name in retired:
        dist = installed[name]
        if (_text(dist, "INSTALLER") or "").strip().lower() != "pip":
            decision.keep[name] = "it was not installed by pip"
        elif _requested(dist):
            decision.keep[name] = "it was installed by name, not as a Pathfinder dependency"
        elif name in needed:
            decision.keep[name] = "another installed package still requires it"
    # A retired package kept for its own reason keeps what it needs too (Pillow stays with a kept pystray).
    for name in list(decision.keep):
        for req in installed[name].requires or []:
            match = _REQ.match(req)
            dep = key(match.group(1)) if match else ""
            if dep in retired and dep not in decision.keep and _active(match.group(3), set(), marker_class):
                decision.keep[dep] = f"{name} is kept and requires it"
    decision.remove = [n for n in retired if n not in decision.keep]
    return decision


def guidance(decision, python=sys.executable):
    names = [n for n in (key(r) for r in RETIRED) if n in decision.keep] if not decision.skipped else None
    if decision.skipped:
        return (f"Pathfinder no longer uses pystray or Pillow, but left them installed because {decision.skipped}. "
                f"If nothing else you use needs them, remove them with:  \"{python}\" -m pip uninstall pystray Pillow")
    if names:
        why = "; ".join(f"{n}: {decision.keep[n]}" for n in names)
        return f"Kept {', '.join(names)}, which Pathfinder no longer uses ({why})."
    return ""


def still_installed():
    """Which retired packages are installed now, read again from the environment's metadata."""
    names = set()
    for dist in metadata.distributions():
        name = key(dist.metadata["Name"])
        if name in {key(n) for n in RETIRED}:
            names.add(name)
    return sorted(names)


def main(argv=None):
    """Remove what decide() allows. With --json, the last line printed is a machine-readable report:
    {"removed": [...], "kept": {...}, "skipped": "...", "note": "...", "still_installed": [...]}."""
    argv = sys.argv[1:] if argv is None else argv
    report = {"removed": [], "kept": {}, "skipped": "", "note": "", "still_installed": []}
    try:
        decision = decide()
    except Exception as exc:  # never fail an install or update over unused packages
        report["skipped"] = f"the check failed ({exc.__class__.__name__})"
        print(f"Skipped removing packages Pathfinder no longer uses ({exc.__class__.__name__}).")
        decision = None
    if decision is not None:
        report["kept"], report["skipped"] = dict(decision.keep), decision.skipped
        if decision.remove:
            done = subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "--disable-pip-version-check",
                                   *decision.remove], capture_output=True, text=True)
            report["removed"] = list(decision.remove)
            if done.returncode == 0:
                print(f"Removed packages Pathfinder no longer uses: {', '.join(decision.remove)}")
        report["note"] = guidance(decision)
        if report["note"]:
            print(report["note"])
    try:
        report["still_installed"] = still_installed()
    except Exception:
        report["still_installed"] = []
    if "--json" in argv:
        print(json.dumps(report, sort_keys=True))
    return 0  # best effort: a package left behind is unused, not a failure


if __name__ == "__main__":
    raise SystemExit(main())
