"""The icon that keeps Pathfinder running after its window closes: the notification area (tray) on Windows, the menu
bar on macOS.

One shared menu (Open Pathfinder, Run now, Pause automatic runs, Quit) and one lifecycle, drawn by a native backend:

- Windows: System.Windows.Forms.NotifyIcon through Python.NET (pythonnet), which pywebview already installs there.
- macOS: AppKit's NSStatusBar and NSStatusItem through PyObjC, which pywebview already installs there.
- Anything else, or a framework that will not load: no icon, and Pathfinder runs as before (closing the window quits).

No image library is involved: each backend loads the bundled icon file itself. Importing this package never imports
a platform framework; only `backend_for()` does, and only for the platform it is running on.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Protocol

from ..channel import APP_NAME

ASSETS = Path(__file__).resolve().parent.parent / "assets"


@dataclass
class MenuItem:
    """One menu entry. `checked` is asked again each time the menu opens; `default` is what a double click (Windows)
    or the highlighted entry stands for."""
    label: str
    action: Optional[Callable[[], None]] = None
    checked: Optional[Callable[[], bool]] = None
    default: bool = False
    separator: bool = False

    @staticmethod
    def divider():
        return MenuItem("", separator=True)


@dataclass
class TrayMenu:
    title: str
    tooltip: str
    items: list = field(default_factory=list)

    def entry(self, index):
        item = self.items[index]
        return None if item.separator else item


class Backend(Protocol):
    """What a native icon does. `start` returns once the icon exists (or raises); `notify` and `stop` may be called
    from any thread, and every callback in the menu runs on the backend's own UI thread."""

    def start(self, menu: TrayMenu, on_error: Callable[[BaseException], None]) -> None: ...

    def notify(self, title: str, message: str) -> bool: ...

    def stop(self) -> None: ...


def platform_name(platform: str = sys.platform) -> str:
    if platform == "win32":
        return "windows"
    if platform == "darwin":
        return "macos"
    return "other"


def icon_path(platform: str = sys.platform) -> Path:
    """The bundled icon each backend loads: the .ico for Windows (NotifyIcon needs an Icon), the .png for macOS."""
    return ASSETS / ("icon.ico" if platform == "win32" else "icon.png")


def backend_class(platform: str = sys.platform):
    """The native backend for this platform, or None when there is none or its framework does not load. The import
    happens here, so another platform's framework is never touched."""
    try:
        if platform == "win32":
            from .windows import WindowsTray
            return WindowsTray if WindowsTray.loadable() else None
        if platform == "darwin":
            from .macos import MacTray
            return MacTray if MacTray.loadable() else None
    except Exception:  # a broken framework install must never stop Pathfinder from opening
        return None
    return None


def hidden_message(platform: str = sys.platform):
    where = {"windows": "Right-click the icon by the clock to open or quit it.",
             "macos": f"Click the {APP_NAME} icon in the menu bar to open or quit it."}.get(platform_name(platform), "")
    return f"{APP_NAME} is still running", f"It keeps checking on schedule. {where}".strip()
