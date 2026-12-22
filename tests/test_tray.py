"""The tray controller and backend selection, with fake platform frameworks. These are mocked tests: they prove the
shared menu, lifecycle and import boundaries, not that an icon appears. tests/test_tray_native.py does that on real
Windows and macOS."""
import importlib
import subprocess
import sys
import types
from types import SimpleNamespace

import pytest

from jobwatcher import desktop, tray


def test_importing_pathfinder_never_imports_a_platform_framework():
    """Another platform's framework must never be imported, and none is imported until a tray is asked for."""
    code = ("import sys, jobwatcher.desktop, jobwatcher.tray; "
            "print(sorted(m for m in ('clr', 'AppKit', 'objc', 'Foundation', 'pystray') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "[]"


def test_pathfinder_code_never_imports_an_image_library():
    """Pillow may still be on a computer that installed an older Pathfinder (and openpyxl uses it when present), but no
    Pathfinder module imports it or pystray. packaging/make_icons.py, a maintainer tool, is the one exception."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    pattern = re.compile(r"^\s*(?:from\s+(?:PIL|pystray)\b|import\s+(?:PIL|pystray)\b)", re.M)
    found = [str(p.relative_to(root)) for p in list((root / "jobwatcher").rglob("*.py")) + [root / "app.py", root / "outreach.py"]
             if pattern.search(p.read_text(encoding="utf-8"))]
    assert found == []


def test_no_image_library_in_the_runtime_dependencies():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for name in ("requirements.txt", "requirements-app.txt", "requirements-extras.txt", "pyproject.toml"):
        text = (root / name).read_text(encoding="utf-8").lower()
        lines = [l for l in text.splitlines() if not l.strip().startswith("#")]
        assert not any("pillow" in l or "pystray" in l for l in lines), name


@pytest.mark.parametrize("platform", ["linux", "freebsd14", "cygwin"])
def test_other_platforms_have_no_tray_and_do_not_fail(platform):
    assert tray.backend_class(platform) is None
    assert tray.platform_name(platform) == "other"


def test_a_framework_that_will_not_load_means_no_tray(monkeypatch):
    monkeypatch.setitem(sys.modules, "clr", None)  # import clr raises ImportError
    importlib.reload(importlib.import_module("jobwatcher.tray.windows"))
    assert tray.backend_class("win32") is None
    for name in ("AppKit", "objc", "Foundation", "PyObjCTools"):
        monkeypatch.setitem(sys.modules, name, None)
    assert tray.backend_class("darwin") is None


def test_icons_are_the_bundled_files():
    assert tray.icon_path("win32").name == "icon.ico" and tray.icon_path("win32").exists()
    assert tray.icon_path("darwin").name == "icon.png" and tray.icon_path("darwin").exists()


class Scheduler:
    def __init__(self):
        self.is_paused = False

    def paused(self, cfg):
        return self.is_paused

    def set_paused(self, cfg, value):
        self.is_paused = value


def _controller(starts=None):
    calls = []

    def start(kind, source):
        calls.append(("run", kind, source))
        if starts:
            raise starts
    app = SimpleNamespace(state=SimpleNamespace(scheduler=Scheduler()))
    runs = SimpleNamespace(start=start, notify=None)
    return desktop.Tray(app, runs), app, runs, calls


def test_the_shared_menu_does_what_each_entry_says():
    controller, app, runs, calls = _controller()
    window = SimpleNamespace(destroy=lambda: calls.append("destroy"))
    menu = controller.menu(lambda: calls.append("show"), window)
    assert [i.label for i in menu.items] == ["Open Pathfinder", "Run now", "Pause automatic runs", "", "Quit"]
    assert menu.items[0].default and menu.items[3].separator
    menu.items[0].action()
    menu.items[1].action()
    assert calls == ["show", ("run", "full", "tray")]
    pause = menu.items[2]
    assert pause.checked() is False
    pause.action()
    assert app.state.scheduler.is_paused and pause.checked() is True
    pause.action()
    assert not app.state.scheduler.is_paused
    menu.items[4].action()
    assert controller.quitting and calls[-1] == "destroy"


def test_run_now_while_a_run_is_going_says_why():
    controller, _, _, _ = _controller(starts=RuntimeError("A run is already going"))
    told = []
    controller.notify = lambda title, message="": told.append((title, message))
    controller.menu(lambda: None, SimpleNamespace(destroy=lambda: None)).items[1].action()
    assert told == [("Pathfinder", "A run is already going")]


class FakeBackend:
    started = []

    def __init__(self, fail=False):
        self.fail, self.notes, self.stopped = fail, [], False

    def start(self, menu, on_error):
        if self.fail:
            raise OSError("no notification area")
        FakeBackend.started.append(menu)

    def notify(self, title, message=""):
        self.notes.append((title, message))
        return True

    def stop(self):
        self.stopped = True


def test_lifecycle_start_notify_once_and_stop(monkeypatch):
    monkeypatch.setattr(tray, "backend_class", lambda platform=sys.platform: FakeBackend)
    controller, app, runs, _ = _controller()
    controller.start(lambda: None, SimpleNamespace(destroy=lambda: None))
    assert app.state.tray is True and runs.notify == controller.notify
    controller.hidden_once()
    controller.hidden_once()
    assert len(controller.backend.notes) == 1 and controller.backend.notes[0][0] == "Pathfinder is still running"
    backend = controller.backend
    controller.stop()
    assert backend.stopped and app.state.tray is False and runs.notify is None and controller.quitting


def test_a_tray_that_cannot_start_leaves_the_window_in_charge(monkeypatch):
    monkeypatch.setattr(tray, "backend_class", lambda platform=sys.platform: lambda: FakeBackend(fail=True))
    controller, app, runs, _ = _controller()
    controller.start(lambda: None, SimpleNamespace(destroy=lambda: None))  # never raises
    assert app.state.tray is False and controller.backend is None and runs.notify is None
    controller.stop()  # nothing to stop: still fine


@pytest.mark.parametrize(("platform", "where"), [("win32", "by the clock"), ("darwin", "menu bar"), ("linux", "")])
def test_the_still_running_note_names_the_right_place(platform, where):
    title, message = tray.hidden_message(platform)
    assert title == "Pathfinder is still running" and where in message


def test_a_hidden_start_opens_the_window_when_the_tray_could_not_start(monkeypatch, tmp_path):
    started = {}
    window = SimpleNamespace(events=SimpleNamespace(closing=None), show=lambda: None,
                             restore=lambda: None)

    class Closing:
        def __iadd__(self, handler):
            return self
    window.events.closing = Closing()
    webview = SimpleNamespace(create_window=lambda *a, **k: window, start=lambda **k: started.update(k))
    monkeypatch.setitem(desktop.sys.modules, "webview", webview)
    monkeypatch.setattr(desktop, "keep_in_tray", lambda: True)
    monkeypatch.setattr(desktop, "use_own_taskbar_icon", lambda: None)
    monkeypatch.setattr(desktop.Tray, "available", staticmethod(lambda: True))
    monkeypatch.setattr(tray, "backend_class", lambda platform=sys.platform: lambda: FakeBackend(fail=True))
    app = SimpleNamespace(state=SimpleNamespace(scheduler=Scheduler()))
    desktop.open_window("http://127.0.0.1", app, SimpleNamespace(active=lambda: False, notify=None), tmp_path, start_hidden=True)
    assert started["func"] is not None  # shown once the event loop runs


# ---- the macOS backend against a fake AppKit (structure only; real AppKit runs in tests/test_tray_native.py)
def _fake_appkit(monkeypatch):
    removed = []

    class Obj:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class Item(Obj):
        @classmethod
        def alloc(cls):
            return cls()

        def initWithTitle_action_keyEquivalent_(self, title, action, key):
            self.title, self.action, self.state = title, action, 0
            return self

        def setTarget_(self, t): self.target = t
        def setTag_(self, t): self._tag = t
        def tag(self): return self._tag
        def setEnabled_(self, e): self.enabled = e
        def setState_(self, s): self.state = s

        @classmethod
        def separatorItem(cls):
            return Obj(separator=True)

    class Menu(Obj):
        @classmethod
        def alloc(cls):
            return cls(items=[])

        def initWithTitle_(self, title): self.title = title; return self
        def setAutoenablesItems_(self, v): pass
        def addItem_(self, i): self.items.append(i)
        def setDelegate_(self, d): self.delegate = d

    button = Obj(setImage_=lambda i: None, setTitle_=lambda t: None, setToolTip_=lambda t: setattr(button, "tip", t))
    status = Obj(button=lambda: button, setMenu_=lambda m: setattr(status, "menu", m))
    bar = Obj(statusItemWithLength_=lambda n: status, removeStatusItem_=lambda s: removed.append(s))

    class NSObject:
        @classmethod
        def alloc(cls):
            return cls()

        def init(self):
            return self
    appkit = types.SimpleNamespace(
        NSApplication=Obj(sharedApplication=lambda: None), NSStatusBar=Obj(systemStatusBar=lambda: bar),
        NSVariableStatusItemLength=-1, NSMenu=Menu, NSMenuItem=Item,
        NSImage=Obj(alloc=lambda: Obj(initWithContentsOfFile_=lambda p: Obj(setSize_=lambda s: None))),
        NSControlStateValueOn=1, NSControlStateValueOff=0)
    monkeypatch.setitem(sys.modules, "AppKit", appkit)
    monkeypatch.setitem(sys.modules, "objc", types.SimpleNamespace())
    monkeypatch.setitem(sys.modules, "Foundation", types.SimpleNamespace(NSObject=NSObject))
    monkeypatch.setitem(sys.modules, "PyObjCTools", types.SimpleNamespace(AppHelper=types.SimpleNamespace(callAfter=lambda f: f())))
    monkeypatch.setitem(sys.modules, "PyObjCTools.AppHelper", sys.modules["PyObjCTools"].AppHelper)
    return status, button, removed


def test_macos_backend_builds_the_menu_bar_item_from_the_shared_menu(monkeypatch):
    from jobwatcher.tray import macos
    monkeypatch.setattr(macos, "_TARGET", None)
    status, button, removed = _fake_appkit(monkeypatch)
    controller, app, runs, calls = _controller()
    menu = controller.menu(lambda: calls.append("show"), SimpleNamespace(destroy=lambda: calls.append("destroy")))
    backend = macos.MacTray()
    backend.start(menu, None)
    items = status.menu.items
    assert [getattr(i, "title", None) for i in items] == ["Open Pathfinder", "Run now", "Pause automatic runs", None, "Quit"]
    assert all(i.action == "activate:" and i.target is backend.target for i in items if hasattr(i, "action"))
    assert status.menu.delegate is backend.target and button.tip == "Pathfinder"
    backend.target.activate_(items[2])  # Pause
    assert app.state.scheduler.is_paused and items[2].state == 1
    backend.target.activate_(items[0])
    assert calls[-1] == "show"
    backend.stop()
    assert removed == [status] and backend.status_item is None


def test_macos_backend_refuses_to_start_off_the_main_thread(monkeypatch):
    import threading
    from jobwatcher.tray import macos
    _fake_appkit(monkeypatch)
    errors = []
    t = threading.Thread(target=lambda: errors.append(pytest.raises(RuntimeError, macos.MacTray().start,
                                                                    tray.TrayMenu("P", "P", []), None)))
    t.start()
    t.join()
    assert errors


def test_closing_for_an_update_quits_instead_of_hiding_and_removes_the_icon_first(monkeypatch, tmp_path):
    """An update restarts Pathfinder: the window must really close (not hide to the tray), and the tray icon must be
    gone before open_window returns, which is when the caller relaunches the new version."""
    handlers, destroyed, order = [], [], []
    window = SimpleNamespace(show=lambda: None, restore=lambda: None, hide=lambda: order.append("hid"),
                             destroy=lambda: destroyed.append(True))

    class Closing:
        def __iadd__(self, handler):
            handlers.append(handler)
            return self
    window.events = SimpleNamespace(closing=Closing())
    app = SimpleNamespace(state=SimpleNamespace(scheduler=Scheduler()))

    def start(**kwargs):
        app.state.close_for_restart()  # what the update screen does
        order.append(("closing allowed", handlers[0]()))
    monkeypatch.setitem(desktop.sys.modules, "webview", SimpleNamespace(create_window=lambda *a, **k: window, start=start))
    monkeypatch.setattr(desktop, "keep_in_tray", lambda: True)
    monkeypatch.setattr(desktop, "use_own_taskbar_icon", lambda: None)
    monkeypatch.setattr(desktop.Tray, "available", staticmethod(lambda: True))
    backends = []
    monkeypatch.setattr(tray, "backend_class", lambda platform=sys.platform: lambda: backends.append(FakeBackend()) or backends[-1])
    desktop.open_window("http://127.0.0.1", app, SimpleNamespace(active=lambda: False, notify=None), tmp_path)
    assert destroyed and order == [("closing allowed", True)]  # closed, never hidden
    assert backends and backends[0].stopped and app.state.tray is False
