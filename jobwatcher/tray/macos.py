"""macOS menu-bar icon: an NSStatusItem in the system NSStatusBar, through PyObjC.

AppKit objects belong to the main thread. Pathfinder starts the icon on the main thread just before pywebview runs
the Cocoa event loop there, menu actions arrive on the main thread, and anything another thread asks for (stopping)
is handed to it with PyObjCTools.AppHelper.callAfter. The icon is the bundled icon.png at menu-bar size (in colour,
not as a template image, so the mark keeps its paper and ink in light and dark menu bars).
"""
from __future__ import annotations

import threading

from ..channel import APP_NAME
from . import TrayMenu, icon_path

_TARGET = None
MENU_BAR_POINTS = 18  # the height macOS expects for a menu-bar image


def _appkit():
    import AppKit  # pyobjc-framework-Cocoa, installed with pywebview on macOS
    import objc
    from Foundation import NSObject
    from PyObjCTools import AppHelper
    return AppKit, objc, NSObject, AppHelper


def _target_class():
    """The Objective-C object the menu items send their action to. An Objective-C class can be registered only once
    per process, so it is defined on first use and kept."""
    global _TARGET
    if _TARGET is None:
        AppKit, objc, NSObject, _ = _appkit()

        class PathfinderTrayTarget(NSObject):
            def activate_(self, sender):
                owner = getattr(self, "owner", None)
                if owner is not None:
                    owner._activate(int(sender.tag()))

            def menuNeedsUpdate_(self, menu):  # NSMenuDelegate: refresh the check mark as the menu opens
                owner = getattr(self, "owner", None)
                if owner is not None:
                    owner._safe(owner._refresh)

        _TARGET = PathfinderTrayTarget
    return _TARGET


class MacTray:
    @staticmethod
    def loadable():
        try:
            _appkit()
            return True
        except Exception:
            return False

    def __init__(self):
        self.status_item = self.menu = self.target = None
        self._spec = None
        self._on_error = None
        self._items = {}

    def _safe(self, call):
        try:
            call()
        except BaseException as exc:  # an exception escaping into AppKit would end the event loop
            if self._on_error:
                try:
                    self._on_error(exc)
                except Exception:
                    pass

    def _activate(self, index):
        entry = self._spec.entry(index) if self._spec else None
        if entry is not None and entry.action is not None:
            self._safe(entry.action)
            self._safe(self._refresh)

    def _refresh(self):
        AppKit = _appkit()[0]
        for index, item in self._items.items():
            entry = self._spec.entry(index)
            if entry is not None and entry.checked is not None:
                item.setState_(AppKit.NSControlStateValueOn if entry.checked() else AppKit.NSControlStateValueOff)

    def _image(self):
        AppKit = _appkit()[0]
        image = AppKit.NSImage.alloc().initWithContentsOfFile_(str(icon_path("darwin")))
        if image is None:
            return None
        image.setSize_((MENU_BAR_POINTS, MENU_BAR_POINTS))
        return image

    def start(self, menu: TrayMenu, on_error=None):
        """Call on the main thread (Pathfinder does, before the window's event loop starts)."""
        AppKit, _, _, _ = _appkit()
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("The macOS menu-bar icon has to be created on the main thread")
        self._spec, self._on_error = menu, on_error
        AppKit.NSApplication.sharedApplication()  # the same application object pywebview then runs
        bar = AppKit.NSStatusBar.systemStatusBar()
        self.status_item = bar.statusItemWithLength_(AppKit.NSVariableStatusItemLength)
        button = self.status_item.button()
        image = self._image()
        if image is not None:
            button.setImage_(image)
        else:
            button.setTitle_(APP_NAME)
        button.setToolTip_(menu.tooltip)
        self.target = _target_class().alloc().init()
        self.target.owner = self
        self.menu = AppKit.NSMenu.alloc().initWithTitle_(menu.title)
        self.menu.setAutoenablesItems_(False)
        for index, entry in enumerate(menu.items):
            if entry.separator:
                self.menu.addItem_(AppKit.NSMenuItem.separatorItem())
                continue
            item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(entry.label, "activate:", "")
            item.setTarget_(self.target)
            item.setTag_(index)
            item.setEnabled_(True)
            self.menu.addItem_(item)
            self._items[index] = item
        self.menu.setDelegate_(self.target)
        self.status_item.setMenu_(self.menu)
        self._refresh()

    def notify(self, title, message=""):
        """No notification banner: macOS only shows one from an app with a bundle identifier and the user's
        permission (UserNotifications), which a source install does not have. The status item's tooltip carries it."""
        item = self.status_item
        if item is None:
            return False
        text = f"{title}: {message}" if message else title

        def show():
            if self.status_item is not None:
                self.status_item.button().setToolTip_(text)
        self._on_main(show)
        return False

    def _on_main(self, call):
        _, _, _, AppHelper = _appkit()
        if threading.current_thread() is threading.main_thread():
            self._safe(call)
        else:
            AppHelper.callAfter(lambda: self._safe(call))

    def stop(self):
        def remove():
            AppKit = _appkit()[0]
            if self.status_item is not None:
                AppKit.NSStatusBar.systemStatusBar().removeStatusItem_(self.status_item)
            if self.target is not None:
                self.target.owner = None
            self.status_item = self.menu = self.target = None
            self._items = {}
        self._on_main(remove)
