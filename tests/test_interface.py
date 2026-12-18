"""The interface in a real browser: every main screen at phone and desktop width, light and dark.

Catches what the server tests can't see: a script error, a page wider than the screen, Settings tabs
breaking onto two lines, column names sliding under the top bar. Needs Playwright and a Chromium
(pip install playwright && python -m playwright install chromium); skipped without them."""
import shutil
import datetime as dt
import socket
import threading
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")
uvicorn = pytest.importorskip("uvicorn")
pytest.importorskip("fastapi")

SCREENS = ["Today", "Jobs", "Companies", "Pipeline", "Settings"]
SIZES = {"phone": (390, 844), "desktop": (1366, 800)}
TOKEN = "interface-test"


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def app_url():
    from jobwatcher.server import create_app
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(TOKEN), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:
            exe = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
            if not exe:
                pytest.skip("no Chromium for Playwright")
            b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"])
        yield b
        b.close()


def _nav(page, screen):
    """A side-menu item by its name (the button also holds a count, such as Jobs 12)."""
    return page.locator(f'.nav-item:has(span:text-is("{screen}"))').first


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_every_screen_fits_and_runs_clean(app_url, browser, size, theme):
    import requests
    requests.put(f"{app_url}/api/appearance", json={"theme": theme}, headers={"X-Token": TOKEN}, timeout=5)
    requests.post(f"{app_url}/api/news/seen", headers={"X-Token": TOKEN}, timeout=5)  # the What's new note covers the app too
    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    # the first-run setup covers the app; these checks are about the screens behind it
    page.add_init_script("""new MutationObserver(() => document.querySelector('.welcome')?.remove())
        .observe(document, { childList: true, subtree: true });""")
    page.goto(f"{app_url}/#token={TOKEN}")
    page.wait_for_selector(".nav-item")
    for screen in SCREENS:
        _nav(page, screen).click()
        page.wait_for_timeout(400)
        # nothing sticks out past the side of the window (wide tables scroll inside themselves)
        wide = page.evaluate("""() => [...document.querySelectorAll('.page *')].filter((e) => {
            if (e.closest('.board, .table-wrap, .tabs, pre, .week-bars')) return false;
            const r = e.getBoundingClientRect();
            return r.width > 0 && r.right > window.innerWidth + 1;
        }).map((e) => e.className || e.tagName).slice(0, 3)""")
        assert not wide, f"{screen} at {size} width is wider than the window: {wide}"
    # Settings tabs stay on one line (they scroll sideways on a phone)
    _nav(page, "Settings").click()
    page.wait_for_timeout(300)
    tops = page.evaluate("[...document.querySelectorAll('.tabs .tab')].map((t) => Math.round(t.getBoundingClientRect().top))")
    assert tops and len(set(tops)) == 1, f"Settings tabs wrap at {size} width"
    assert page.evaluate("document.documentElement.dataset.theme") == theme
    assert not errors, f"script errors at {size} width, {theme}: {errors}"
    page.close()


def test_apply_pill_moves_job_to_applied_and_status_menu_has_keyboard_access(app_url, browser):
    import requests
    from jobwatcher.config import load_config
    from jobwatcher.tracked import add_job

    now = dt.datetime.now(dt.timezone.utc)
    title = "Fixture: Apply control"
    old_title = "Fixture: Older match"
    closed_title = "Fixture: Older application"
    cfg = load_config()
    for key, name, age, status, opened in (
        ("fixture:new", title, 0, "New", True),
        ("fixture:older", old_title, 6, "New", True),
        ("fixture:closed", closed_title, 30, "Applied", False),
    ):
        add_job(cfg, key, {"key": key, "title": name, "company": "Fixture", "status": status, "open": opened,
                           "found": (now - dt.timedelta(days=age)).isoformat()})
    requests.post(f"{app_url}/api/news/seen", headers={"X-Token": TOKEN}, timeout=5)

    page = browser.new_page(viewport={"width": 1366, "height": 800})
    try:
        page.add_init_script("""new MutationObserver(() => document.querySelector('.welcome')?.remove())
            .observe(document, { childList: true, subtree: true });""")
        page.goto(f"{app_url}/#token={TOKEN}")
        _nav(page, "Jobs").click()
        table = page.get_by_role("table", name="Your matches")
        apply = table.get_by_role("button", name=f"Mark {title} as applied")
        apply.wait_for()
        assert not table.get_by_text(old_title, exact=True).count()
        apply.click()
        table.get_by_text(title, exact=True).wait_for(state="hidden")
        page.get_by_role("navigation", name="Jobs views").get_by_role("button", name="Applied").click()
        applied = page.get_by_role("table", name="Applied jobs")
        applied.get_by_text(title, exact=True).wait_for()
        assert applied.get_by_text(closed_title, exact=True).count() == 1
        trigger = applied.get_by_role("button", name=f"Change status for {title} (currently Applied)")
        trigger.press("Enter")
        choices = page.get_by_role("group", name=f"Status choices for {title}")
        playwright.expect(choices.get_by_role("button", name="New")).to_be_focused()
        page.keyboard.press("Escape")
        playwright.expect(trigger).to_be_focused()
        playwright.expect(choices).not_to_be_visible()
        trigger.press("Enter")
        page.keyboard.press("ArrowDown")
        playwright.expect(choices.get_by_role("button", name="Interviewing")).to_be_focused()
        page.keyboard.press("Enter")
        applied.get_by_role("button", name=f"Change status for {title} (currently Interviewing)").wait_for()
    finally:
        page.close()
