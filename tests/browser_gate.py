"""Required browser gate, separate from the core suite: pytest -q tests/browser_gate.py."""
import re
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

pytest.register_assert_rewrite("browser_fixture")
from browser_fixture import CLOSED, KEY, OLDER, TITLE
pytest_plugins = ("browser_fixture",)
SIZES = {"phone": (390, 844), "desktop": (1366, 800)}
SCREENS = ("Today", "Jobs", "Companies", "Pipeline", "Outreach", "Analytics", "Activity", "Settings")


def _nav(page, name):
    return page.get_by_role("navigation", name="Screens").get_by_role("button", name=re.compile(rf"^{name}(?:\b|$)"))


def _tab(page, name):
    return page.get_by_role("navigation", name="Jobs views").get_by_role("button", name=re.compile(rf"^{name}"))


def _response(path, method="GET"):
    return lambda r: urlsplit(r.url).path == f"/api/{path}" and r.request.method == method


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", SIZES)
def test_screens_fit_without_script_errors(apps, pages, size, theme):
    app = apps()
    app.api("appearance", "PUT", json={"theme": theme})
    page = pages(app, SIZES[size])
    app.open(page)
    expect(page.get_by_text("No runs yet. Press Run now to check every company.", exact=True)).to_be_visible()
    expect(page.locator("html")).to_have_attribute("data-theme", theme)
    loaded = {
        "Companies": page.get_by_role("table", name="Companies", exact=True),
        "Pipeline": page.get_by_role("list", name="Applications by status"),
        "Outreach": page.get_by_text("Nothing to write yet", exact=True),
        "Analytics": page.get_by_role("heading", name="What you did", exact=True),
        "Activity": page.get_by_role("main").get_by_text("No runs yet", exact=True),
        "Settings": page.get_by_role("textbox", name="Add to Job titles", exact=True),
    }

    def check_width(label):
        wide = page.evaluate("""async () => {
            await document.fonts.ready;
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            return [...document.querySelectorAll('.page *')].filter(e => {
                if (e.closest('.board, .table-wrap, .tabs, pre, .week-bars')) return false;
                const r = e.getBoundingClientRect();
                return r.width > 0 && r.right > innerWidth + 1;
            }).map(e => `${e.tagName}.${e.className}`).slice(0, 5);
        }""")
        assert not wide, f"{label} overflow at {size} width in {theme}: {wide}"

    for screen in SCREENS:
        nav = _nav(page, screen)
        nav.click()
        expect(nav).to_have_attribute("aria-current", "page")
        if screen != "Today":
            expect(page.get_by_role("heading", level=1, name=screen)).to_be_visible()
        if screen in loaded:
            expect(loaded[screen]).to_be_visible()
        if screen == "Jobs":
            for name, table in (("Your matches", "Your matches"), ("Applied", "Applied jobs"),
                                ("All saved postings", "All saved postings"), ("Found on Google", None)):
                _tab(page, name).click()
                if table:
                    expect(page.get_by_role("table", name=table)).to_be_visible()
                else:
                    expect(page.get_by_text("No Google results yet", exact=True)).to_be_visible()
                check_width(name)
        check_width(screen)

    tops = page.locator(".tabs .tab").evaluate_all("(tabs) => tabs.map(t => Math.round(t.getBoundingClientRect().top))")
    assert tops and len(set(tops)) == 1, f"Settings tabs wrap at {size} width"


def test_first_launch_and_persisted_setup(apps, pages):
    app = apps(fresh=True)
    page = pages(app)
    app.open(page)
    welcome = page.get_by_role("dialog", name="Set up Pathfinder")
    expect(welcome).to_be_visible()
    expect(welcome.get_by_text("Find fresh jobs before everyone else")).to_be_visible()
    welcome.get_by_role("button", name="Get started").click()
    expect(welcome.get_by_role("heading", name="Which jobs?")).to_be_visible()
    welcome.get_by_role("button", name="Back").click()
    expect(welcome.get_by_role("heading", name="Find fresh jobs before everyone else")).to_be_visible()
    welcome.get_by_role("button", name="Skip setup").click()
    expect(welcome).not_to_be_visible()
    assert not app.api("setup").json()["needed"]
    # First launch must not require a scan to initialize the read-side tables.
    for route in ("postings", "found-on-google", "analytics"):
        app.api(route)
    page.reload()
    expect(page.get_by_text("Open matches", exact=True)).to_be_visible()
    expect(welcome).not_to_be_visible()


def test_invalid_personal_settings_are_visible_without_erasing_file(apps, pages):
    app = apps(invalid=True)
    page = pages(app)
    app.open(page)
    alert = page.get_by_role("alert").filter(has_text="Your settings have a problem")
    expect(alert).to_be_visible()
    alert.get_by_role("button", name="Open Settings").click()
    expect(page.get_by_role("heading", name="Settings", level=1)).to_be_visible()
    assert (app.home / "my_settings.toml").read_text(encoding="utf-8") == "[jobs\n"


def test_setup_can_retry_a_failed_save(apps, pages):
    app = apps(fresh=True)
    page = pages(app)
    app.open(page)
    welcome = page.get_by_role("dialog", name="Set up Pathfinder")
    welcome.get_by_role("button", name="Get started").click()
    for heading in ("Where?", "Your skills", "Keys, if you have them", "When should it check?"):
        welcome.get_by_role("button", name="Next", exact=True).click()
        expect(welcome.get_by_role("heading", name=heading, exact=True)).to_be_visible()
    welcome.get_by_role("checkbox", name=re.compile("Open Pathfinder when I sign in")).uncheck()
    save = welcome.get_by_role("button", name="Save and run the first check")
    endpoint = f"{app.origin}/api/settings"

    def reject_save(route):
        assert route.request.method == "PUT"
        route.fulfill(status=503, json={"detail": "Fixture settings write failed"})

    page.route(endpoint, reject_save, times=1)
    save.click()
    expect(page.get_by_role("alert").filter(has_text="Fixture settings write failed")).to_be_visible()
    expect(welcome).to_be_visible()
    assert app.api("setup").json()["needed"]
    assert app.api("runs/current").json() is None

    save.click()
    expect(welcome).not_to_be_visible()
    cancel = page.get_by_role("button", name="Cancel run")
    expect(cancel).to_be_visible()
    expect(page.locator(".run-box")).to_contain_text("1 of 2", timeout=15000)
    assert not app.api("setup").json()["needed"]
    cancel.click()
    expect(page.get_by_text("Run stopped. Boards not read yet are read next run.")).to_be_visible()


def test_edit_and_apply_during_scan_then_cancel_and_reconnect(apps, pages):
    app = apps()
    page = pages(app)
    app.open(page)
    offline = page.get_by_text("Reconnecting to the app")
    expect(offline).to_be_hidden(timeout=15000)
    _nav(page, "Jobs").click()
    matches = page.get_by_role("table", name="Your matches")
    expect(matches.get_by_text(TITLE, exact=True)).to_be_visible()
    expect(matches.get_by_text(OLDER, exact=True)).to_have_count(0)
    page.locator(".run-box").get_by_role("button", name="Run now").click()
    cancel = page.get_by_role("button", name="Cancel run")
    expect(cancel).to_be_visible()
    expect(page.locator(".run-box")).to_contain_text("1 of 2", timeout=15000)
    match_row = matches.get_by_role("row").filter(has_text=TITLE)
    match_row.press("Enter")
    drawer = page.get_by_role("complementary", name="Details").filter(has_text=TITLE)
    notes = drawer.get_by_role("textbox", name="Your notes")
    notes.fill("Edited while the fixture scan was running")
    with page.expect_response(_response("jobs", "PATCH")) as edit:
        notes.press("Tab")
    assert edit.value.ok
    page.keyboard.press("Escape")
    expect(drawer).not_to_be_visible()

    with page.expect_response(_response("jobs", "PATCH")) as apply:
        matches.get_by_role("button", name=f"Mark {TITLE} as applied").click()
    assert apply.value.ok
    expect(matches.get_by_text(TITLE, exact=True)).to_have_count(1)
    expect(matches.get_by_role("button", name=f"Mark {TITLE} as not applied", pressed=True)).to_be_visible()
    expect(matches.get_by_role("button", name=f"Change status for {TITLE} (currently Applied)")).to_be_visible()
    _tab(page, "Applied").click()
    applied = page.get_by_role("table", name="Applied jobs")
    expect(applied.get_by_text(CLOSED, exact=True)).to_be_visible()
    trigger = applied.get_by_role("button", name=f"Change status for {TITLE} (currently Applied)")
    trigger.press("Enter")
    choices = page.get_by_role("group", name=f"Status choices for {TITLE}")
    # New is only via the Applied toggle; the menu starts at the next pipeline stage.
    expect(choices.get_by_role("button", name="Interviewing")).to_be_focused()
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    expect(choices).not_to_be_visible()
    trigger.press("Enter")
    expect(choices.get_by_role("button", name="Interviewing")).to_be_focused()
    with page.expect_response(_response("jobs", "PATCH")) as status:
        page.keyboard.press("Enter")
    assert status.value.ok
    expect(applied.get_by_role("button", name=f"Change status for {TITLE} (currently Interviewing)")).to_be_visible()

    cancel.click()
    expect(page.get_by_text("Run stopped. Boards not read yet are read next run.")).to_be_visible()
    assert app.api("runs/current").json()["status"] == "cancelled"
    app.stop()
    expect(offline).to_be_visible()
    app.start()
    expect(offline).to_be_hidden(timeout=15000)
    page.reload()
    expect(applied.get_by_role("button", name=f"Change status for {TITLE} (currently Interviewing)")).to_be_visible()
    applied.get_by_role("row").filter(has_text=TITLE).press("Enter")
    expect(notes).to_have_value("Edited while the fixture scan was running")
    job = next(item for item in app.api("jobs").json() if item["key"] == KEY)
    assert job["applied"] and job["status"] == "Interviewing"


def test_settings_import_preview_save_and_reload(apps, pages):
    app = apps()
    page = pages(app)
    app.open(page)
    _nav(page, "Settings").click()
    upload = page.get_by_label("Resume file", exact=True)
    expect(page.get_by_text("No resume yet")).to_be_visible()
    with page.expect_response(_response("resume", "POST")) as imported:
        upload.set_input_files({
            "name": "fixture.tex", "mimeType": "application/x-tex",
            "buffer": b"\\documentclass{article}\\begin{document}Fixture resume\\end{document}",
        })
    assert imported.value.ok
    expect(page.get_by_text(re.compile(r"resume\.tex for tailored resumes"))).to_be_visible()
    titles = page.get_by_role("textbox", name="Add to Job titles", exact=True)
    with page.expect_response(_response("settings/preview", "POST")) as preview:
        titles.fill("Fixture developer")
        titles.press("Enter")
    assert preview.value.ok
    expect(page.get_by_role("heading", name="In plain words")).to_be_visible()
    with page.expect_response(_response("settings", "PUT")) as save:
        page.get_by_role("button", name=re.compile(r"^Save changes")).click()
    assert save.value.ok
    expect(page.get_by_text("Saved. Your matches update on the next run", exact=False)).to_be_visible()
    page.reload()
    expect(page.get_by_role("button", name="Remove Fixture developer", exact=True)).to_be_visible()
    expect(page.get_by_text(re.compile(r"resume\.tex for tailored resumes"))).to_be_visible()


def test_settings_load_keeps_skills_quiet_and_unsaved_work(apps, pages):
    """Which jobs shows the core skill dozen, one Copy TOML, and the save bar blocks leaving."""
    import io

    from pypdf import PdfWriter

    from jobwatcher.skills import SKILLS

    app = apps()
    app.api("settings", "PUT", json={"changes": {"resume": {"skills": list(SKILLS)}}})
    page = pages(app)
    app.open(page)
    _nav(page, "Settings").click()
    expect(page.locator(".skill-pill")).to_have_count(12)
    expect(page.get_by_role("button", name="Java", exact=True)).to_have_count(0)
    page.get_by_role("button", name=re.compile(r"^Languages")).click()
    expect(page.get_by_role("button", name="Java", exact=True)).to_be_visible()
    assert page.locator(".skill-pill").count() < 40
    expect(page.get_by_role("button", name=re.compile(r"Copy"))).to_have_count(1)
    expect(page.get_by_role("button", name="Copy TOML")).to_be_visible()
    for switch in page.locator(".settings-forms .switch").all():
        assert switch.inner_text().strip() == ""

    typescript = page.get_by_role("button", name="TypeScript", exact=True)
    expect(typescript).to_have_attribute("aria-pressed", "true")
    typescript.click()
    expect(page.get_by_role("status").filter(has_text="Removed TypeScript.")).to_be_visible()
    page.get_by_role("button", name="Undo").click()
    expect(typescript).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("region", name="Unsaved changes")).to_have_count(0)

    folder = app.api("meta").json()["folder"]
    opener = page.get_by_role("button", name="Open folder")
    expect(opener).to_have_attribute("title", folder)
    expect(page.get_by_text(folder, exact=False)).to_have_count(0)

    pdf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(72, 72)
    writer.write(pdf)
    with page.expect_response(_response("resume", "POST")) as uploaded:
        page.get_by_label("Resume file", exact=True).set_input_files({
            "name": "fixture.pdf", "mimeType": "application/pdf", "buffer": pdf.getvalue(),
        })
    assert uploaded.value.ok
    replace = page.get_by_role("button", name="Replace resume")
    expect(replace).to_be_visible()
    assert "primary" not in (replace.get_attribute("class") or "")

    with page.expect_response(_response("settings/preview", "POST")) as copied:
        page.get_by_role("button", name="Copy TOML").click()
    assert copied.value.ok and "skills" in copied.value.json()["toml"]
    expect(page.get_by_text("Copied settings as TOML.")).to_be_visible()

    page.get_by_role("navigation", name="Settings").get_by_role("button", name="Finding companies").click()
    sites = page.locator(".site-grid-wrap").first
    expect(sites.get_by_role("checkbox", name="Ashby")).to_be_checked()
    expect(sites.get_by_role("checkbox", name="Workday")).not_to_be_checked()
    sites.get_by_role("button", name="Select all").click()
    expect(sites.get_by_role("checkbox", name="Workday")).to_be_checked()
    expect(page.get_by_role("region", name="Unsaved changes")).to_be_visible()
    page.get_by_role("navigation", name="Settings").get_by_role("button", name="Appearance").click()
    expect(page.get_by_role("heading", name="Appearance")).to_be_visible()
    expect(page.locator(".skill-pill")).to_have_count(0)

    blocked = []
    page.once("dialog", lambda dialog: blocked.append(dialog.message) or dialog.dismiss())
    _nav(page, "Jobs").click()
    assert blocked and "unsaved" in blocked[0].lower()
    expect(page.get_by_role("heading", name="Settings", level=1)).to_be_visible()
    with page.expect_response(_response("settings", "PUT")) as save:
        page.keyboard.press("Control+s")
    assert save.value.ok
    expect(page.get_by_role("region", name="Unsaved changes")).to_have_count(0)
    _nav(page, "Jobs").click()
    expect(page.get_by_role("heading", name="Jobs", level=1)).to_be_visible()
