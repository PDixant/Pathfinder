"""The tray icon on the real platform frameworks: Windows Forms through Python.NET on Windows, AppKit through PyObjC
on macOS. Nothing here is mocked. Elsewhere these tests skip; set PATHFINDER_REQUIRE_NATIVE_TRAY=1 (CI's native tray
jobs do) to make a missing framework a failure instead of a skip.

They drive the real menu objects: every entry is clicked through the framework, the check mark is refreshed as the
menu would be on opening, a notification is asked for, and stopping removes the icon and ends its thread."""
import os
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from jobwatcher import desktop, tray

REQUIRED = os.environ.get("PATHFINDER_REQUIRE_NATIVE_TRAY") == "1"


def _backend_or_skip(platform):
    if sys.platform != platform:
        pytest.skip(f"needs {platform}")
    cls = tray.backend_class()
    if cls is None:
        if REQUIRED:
            pytest.fail("the native tray framework did not load")
        pytest.skip("the native tray framework is not installed (pywebview brings it)")
    return cls


class Scheduler:
    def __init__(self):
        self.is_paused = False

    def paused(self, cfg):
        return self.is_paused

    def set_paused(self, cfg, value):
        self.is_paused = value


def _controller():
    calls, done = [], threading.Event()

    def note(what):
        calls.append(what)
        done.set()
    app = SimpleNamespace(state=SimpleNamespace(scheduler=Scheduler()))
    runs = SimpleNamespace(start=lambda kind, source: note(("run", kind, source)), notify=None)
    controller = desktop.Tray(app, runs)
    window = SimpleNamespace(destroy=lambda: note("destroy"))
    return controller, app, runs, window, calls, done, note


def _wait(done, timeout=10):
    assert done.wait(timeout), "the menu action never ran"
    done.clear()


def test_windows_notifyicon_runs_the_shared_menu_and_cleans_up():
    _backend_or_skip("win32")
    controller, app, runs, window, calls, done, note = _controller()
    controller.start(lambda: note("show"), window)
    assert app.state.tray is True and runs.notify == controller.notify
    backend = controller.backend
    assert backend.thread is not None and backend.thread.IsAlive
    assert backend.icon is not None and backend.icon.Visible and backend.icon.Text == "Pathfinder"
    labels = [str(i.Text) for i in backend.menu.Items]
    assert labels == ["Open Pathfinder", "Run now", "Pause automatic runs", "", "Quit"]
    assert backend.menu.Items[0].Font.Bold  # the double-click entry
    by_label = {str(i.Text): i for i in backend.menu.Items}
    for label, expected in (("Open Pathfinder", "show"), ("Run now", ("run", "full", "tray"))):
        assert backend.run_on_tray(by_label[label].PerformClick)
        _wait(done)
        assert calls[-1] == expected
    pause = by_label["Pause automatic runs"]
    ran = threading.Event()
    assert backend.run_on_tray(lambda: (pause.PerformClick(), backend._refresh(), ran.set()))
    assert ran.wait(10) and app.state.scheduler.is_paused and pause.Checked
    assert controller.backend.notify("Pathfinder", "native tray test") is True
    assert backend.run_on_tray(by_label["Quit"].PerformClick)
    _wait(done)
    assert calls[-1] == "destroy" and controller.quitting
    thread = backend.thread
    controller.stop()
    deadline = time.monotonic() + 10
    while thread.IsAlive and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not thread.IsAlive and backend.icon is None and backend.menu is None and backend.invoker is None
    assert app.state.tray is False and runs.notify is None
    assert backend.run_on_tray(lambda: None) is False  # nothing left to hand work to


def test_windows_a_second_icon_after_the_first_stops():
    """Start, stop, start again in one process (Pathfinder restarts its window after an update)."""
    _backend_or_skip("win32")
    for _ in range(2):
        controller, app, *_ = _controller()
        controller.start(lambda: None, SimpleNamespace(destroy=lambda: None))
        assert app.state.tray is True
        controller.stop()
        assert app.state.tray is False


def test_macos_status_item_runs_the_shared_menu_and_cleans_up():
    _backend_or_skip("darwin")
    import AppKit
    controller, app, runs, window, calls, done, note = _controller()
    controller.start(lambda: note("show"), window)
    assert app.state.tray is True
    backend = controller.backend
    item, menu = backend.status_item, backend.menu
    assert item is not None and item.menu() is menu and item.button().toolTip() == "Pathfinder"
    assert item.button().image() is not None  # the bundled icon.png loaded
    titles = [menu.itemAtIndex_(i).title() for i in range(menu.numberOfItems())]
    assert titles == ["Open Pathfinder", "Run now", "Pause automatic runs", "", "Quit"]
    assert menu.itemAtIndex_(3).isSeparatorItem()
    menu.performActionForItemAtIndex_(0)
    assert calls[-1] == "show"
    menu.performActionForItemAtIndex_(1)
    assert calls[-1] == ("run", "full", "tray")
    menu.performActionForItemAtIndex_(2)
    assert app.state.scheduler.is_paused
    menu.delegate().menuNeedsUpdate_(menu)
    assert menu.itemAtIndex_(2).state() == AppKit.NSControlStateValueOn
    controller.notify("Pathfinder is still running", "native tray test")  # macOS: shown as the tooltip
    assert "native tray test" in str(item.button().toolTip())
    menu.performActionForItemAtIndex_(4)
    assert calls[-1] == "destroy" and controller.quitting
    controller.stop()
    assert backend.status_item is None and backend.target is None and app.state.tray is False


def test_macos_a_second_status_item_after_the_first_is_removed():
    _backend_or_skip("darwin")
    for _ in range(2):
        controller, app, *_ = _controller()
        controller.start(lambda: None, SimpleNamespace(destroy=lambda: None))
        assert app.state.tray is True
        controller.stop()
        assert app.state.tray is False
