"""Windows notification-area icon: System.Windows.Forms.NotifyIcon through Python.NET.

The icon lives on its own single-threaded-apartment (STA) thread with its own WinForms message loop, the same way
pywebview's window lives on the main thread with another. Everything that touches the icon or its menu runs on that
thread: other threads hand work to it through a hidden Control's BeginInvoke. Stopping ends that loop and disposes
the icon, its menu and the Control, so no ghost icon stays by the clock.
"""
from __future__ import annotations

import threading

from ..channel import APP_NAME
from . import TrayMenu, icon_path

_WINFORMS = None


def _winforms():
    """The .NET types, loaded once. pywebview's Windows backend loads the same assemblies."""
    global _WINFORMS
    if _WINFORMS is None:
        import clr  # pythonnet, installed with pywebview on Windows
        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        import System
        import System.Drawing as Drawing
        import System.Threading as Threading
        import System.Windows.Forms as Forms
        _WINFORMS = (System, Drawing, Threading, Forms)
    return _WINFORMS


class WindowsTray:
    TOOLTIP_LIMIT = 63  # NotifyIcon.Text throws past 63 characters

    @staticmethod
    def loadable():
        try:
            _winforms()
            return True
        except Exception:
            return False

    def __init__(self):
        self.icon = self.menu = self.invoker = self.thread = None
        self._items = []
        self._ready = threading.Event()
        self._error = None
        self._on_error = None
        self._spec = None

    # ---- runs on the tray thread
    def _safe(self, call):
        try:
            call()
        except BaseException as exc:  # an exception escaping into a .NET event would end the message loop
            if self._on_error:
                try:
                    self._on_error(exc)
                except Exception:
                    pass

    def _refresh(self):
        for item, entry in self._items:
            if entry.checked is not None:
                item.Checked = bool(entry.checked())

    def _loop(self):
        System, Drawing, _, Forms = _winforms()
        try:
            self.icon = Forms.NotifyIcon()
            self.icon.Icon = Drawing.Icon(str(icon_path("win32")))
            self.icon.Text = self._spec.tooltip[:self.TOOLTIP_LIMIT]
            self.menu = Forms.ContextMenuStrip()
            default = None
            for entry in self._spec.items:
                if entry.separator:
                    self.menu.Items.Add(Forms.ToolStripSeparator())
                    continue
                item = Forms.ToolStripMenuItem(entry.label)
                item.Click += (lambda action: (lambda sender, args: self._safe(action)))(entry.action)
                if entry.default:
                    item.Font = Drawing.Font(item.Font, Drawing.FontStyle.Bold)
                    default = entry.action
                self.menu.Items.Add(item)
                self._items.append((item, entry))
            self.menu.Opening += lambda sender, args: self._safe(self._refresh)
            self.icon.ContextMenuStrip = self.menu
            if default is not None:
                self.icon.DoubleClick += lambda sender, args: self._safe(default)
            self.invoker = Forms.Control()
            _ = self.invoker.Handle  # creates the window handle on this thread, so BeginInvoke lands here
            self._refresh()
            self.icon.Visible = True
        except BaseException as exc:
            self._error = exc
            self._dispose()
            self._ready.set()
            return
        self._ready.set()
        try:
            Forms.Application.Run()  # this thread's message loop, until stop() calls ExitThread here
        finally:
            self._dispose()

    def _dispose(self):
        for name in ("icon", "menu", "invoker"):
            thing = getattr(self, name)
            if thing is None:
                continue
            try:
                if name == "icon":
                    thing.Visible = False
                thing.Dispose()
            except Exception:
                pass
            setattr(self, name, None)

    # ---- any thread
    def start(self, menu: TrayMenu, on_error=None):
        _, _, Threading, _ = _winforms()
        self._spec, self._on_error = menu, on_error
        self.thread = Threading.Thread(Threading.ThreadStart(self._loop))
        self.thread.SetApartmentState(Threading.ApartmentState.STA)  # WinForms menus need a single-threaded apartment
        self.thread.IsBackground = True  # never keeps the process alive on its own
        self.thread.Name = "pathfinder-tray"
        self.thread.Start()
        if not self._ready.wait(15):
            raise TimeoutError("The tray icon did not start")
        if self._error is not None:
            raise self._error

    def run_on_tray(self, call):
        """Hand `call` to the tray thread. False when the icon is gone."""
        System = _winforms()[0]
        invoker = self.invoker
        if invoker is None:
            return False
        try:
            invoker.BeginInvoke(System.Action(lambda: self._safe(call)))
            return True
        except Exception:
            return False

    def notify(self, title, message=""):
        Forms = _winforms()[3]

        def show():
            if self.icon is not None:
                self.icon.ShowBalloonTip(5000, title or APP_NAME, message or title or " ", Forms.ToolTipIcon.Info)
        return self.run_on_tray(show)

    def stop(self):
        Forms = _winforms()[3]
        thread = self.thread
        if thread is None:
            return
        self.run_on_tray(Forms.Application.ExitThread)
        if thread.IsAlive and not thread.Join(5000):
            return  # still busy; it is a background thread, so it ends with the process
        self.thread = None
