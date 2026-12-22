"""Packages earlier Pathfinder versions installed and this one no longer uses: pystray and Pillow (replaced by the
native tray in jobwatcher/tray). pip never removes a dependency that was dropped, so an installed copy would stay in
Pathfinder's own environment. After an install or update, `python -m jobwatcher.retired` removes each one that no
other installed package still requires. It only runs inside Pathfinder's own environment and never fails the install.
"""
from __future__ import annotations

import re
import subprocess
import sys
from importlib import metadata

RETIRED = ("pystray", "Pillow")


def _name(text):
    return re.split(r"[\s;<>=!~\[(]", text.strip(), maxsplit=1)[0].lower().replace("_", "-")


def removable(retired=RETIRED, dists=None):
    """The retired packages that are installed and that nothing else installed requires (ignoring extras and
    requirements whose environment marker does not apply here)."""
    dists = list(metadata.distributions()) if dists is None else dists
    installed = {(d.metadata["Name"] or "").lower().replace("_", "-"): d for d in dists}
    leaving = {n.lower() for n in retired if n.lower() in installed}
    changed = True
    while changed:  # a retired package needed only by another retired package can go too
        changed = False
        for name in list(leaving):
            for dist_name, dist in installed.items():
                if dist_name in leaving:
                    continue
                for req in dist.requires or []:
                    if _name(req) != name:
                        continue
                    marker = req.split(";", 1)[1] if ";" in req else ""
                    if "extra" in marker:
                        continue
                    try:
                        from packaging.markers import Marker
                        if marker.strip() and not Marker(marker).evaluate():
                            continue
                    except Exception:
                        pass  # without packaging, count it as required: keeping a package is the safe side
                    leaving.discard(name)
                    changed = True
                    break
                if name not in leaving:
                    break
    return sorted(n for n in (r.lower() for r in retired) if n in leaving)


def own_environment():
    return sys.prefix != sys.base_prefix  # Pathfinder's .venv, never a system or user Python


def main():
    if not own_environment():
        return 0
    names = removable()
    if not names:
        return 0
    done = subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "--disable-pip-version-check", *names],
                          capture_output=True, text=True)
    if done.returncode == 0:
        print(f"Removed packages Pathfinder no longer uses: {', '.join(names)}")
    return 0  # best effort: a package left behind is unused, not a failure


if __name__ == "__main__":
    raise SystemExit(main())
