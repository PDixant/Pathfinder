"""Required browser gate, separate from the core suite: pytest -q tests/browser_gate.py."""
import re
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

pytest.register_assert_rewrite("browser_fixture")
from browser_fixture import CLOSED, KEY, OLDER, TITLE
from ui_gates import contrast_ratio, filter_contract, status_contract
pytest_plugins = ("browser_fixture",)
SIZES = {"phone": (390, 844), "desktop": (1366, 800)}
# Five places plus Settings and Help. Analytics is a place; Outreach is an Applications view; Found on Google
# is Companies › Searches and the run log Companies › Activity; All saved postings is a Jobs view.
SCREENS = ("Jobs", "Companies", "Applications", "Analytics", "Search setup", "Settings")


def _nav(page, name):
    return page.get_by_role("complementary", name="Sidebar").get_by_role("button", name=re.compile(rf"^{name}(?:\b|,|$)"))


def _companies_tab(page, name):
    return page.get_by_role("navigation", name="Companies views").get_by_role("button", name=re.compile(rf"^{name}"))


def _open(page, where):
    """Old places, reached the new way."""
    if where == "Stats":
        _nav(page, "Analytics").click()
        return
    place, view = {"Outreach": ("Applications", "Outreach"), "Run log": ("Companies", "Activity"), "Found on Google": ("Companies", "Searches"),
                   "All saved postings": ("Jobs", "Everything")}[where]
    _nav(page, place).click()
    if place == "Applications":
        _apps_tab(page, view).click()
    elif place == "Companies":
        _companies_tab(page, view).click()
    else:
        _tab(page, view).click()


def _tab(page, name):
    return page.get_by_role("navigation", name="Jobs views").get_by_role("button", name=re.compile(rf"^{name}"))


def _apps_tab(page, name):
    return page.get_by_role("navigation", name="Applications views").get_by_role("button", name=re.compile(rf"^{name}"))


def _open_applied(page):
    _nav(page, "Applications").click()
    _apps_tab(page, "List").click()


def _response(path, method="GET"):
    return lambda r: urlsplit(r.url).path == f"/api/{path}" and r.request.method == method


def test_updates_show_installed_release_and_history_link(apps, pages):
    app = apps()
    release = app.api("news/current").json()
    page = pages(app)
    app.open(page)
    _nav(page, "Settings").click()
    page.get_by_role("navigation", name="Settings").get_by_role("link", name=re.compile(r"^Updates")).click()
    history = page.get_by_role("region", name="Update history")
    expect(history).to_contain_text(release["version"])
    expect(history.get_by_role("listitem")).to_have_text([item["text"] for item in release["items"]])
    expect(history.get_by_role("link", name="View previous updates on GitHub")).to_have_attribute(
        "href", "https://github.com/PDixant/Pathfinder/releases")


def test_today_settings_and_activity_fill_the_window(apps, pages):
    """Those screens use the window like Jobs, and a narrower window does not overflow."""
    app = apps()
    page = pages(app, (1800, 1000))
    app.open(page)
    for name in ("Jobs", "Run log", "Settings"):
        _open(page, name) if name == "Run log" else _nav(page, name).click()
        box = page.locator(".page").bounding_box()
        assert box and box["width"] > 1400, (name, box)
        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, (name, overflow)
    page.set_viewport_size({"width": 900, "height": 800})
    for name in ("Jobs", "Run log", "Settings"):
        _open(page, name) if name == "Run log" else _nav(page, name).click()
        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, (name, overflow)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", SIZES)
def test_screens_fit_without_script_errors(apps, pages, size, theme):
    app = apps()
    app.api("appearance", "PUT", json={"theme": theme})
    page = pages(app, SIZES[size])
    app.open(page)
    expect(page.get_by_text("No runs yet. Check Search setup and your resume, then press Run now. The first check reads every watched company.", exact=True)).to_be_visible()
    nav = page.get_by_role("complementary", name="Sidebar")
    places = page.get_by_role("navigation", name="Places").get_by_role("button")
    expect(places).to_have_count(5)
    assert [b.inner_text().split("\n")[0].strip() for b in places.all()] == ["Jobs", "Applications", "Analytics", "Companies", "Search setup"]
    expect(page.get_by_role("navigation", name="System").get_by_role("button", name="Settings")).to_be_visible()
    expect(nav.get_by_role("button", name="Report a problem", exact=True)).to_have_count(0)
    help = page.get_by_role("button", name="Help")
    expect(help).to_be_visible()
    help.click()
    menu = page.get_by_role("menu", name="Help")
    expect(menu.get_by_role("menuitem", name="How Pathfinder works")).to_be_visible()
    expect(menu.get_by_role("menuitem", name="Report a problem")).to_be_visible()
    expect(menu.get_by_role("menuitem", name="Check for updates")).to_be_visible()
    # Suggest and Support are sidebar items of their own, not in the menu.
    expect(menu.get_by_role("menuitem", name=re.compile("Suggest a feature|Support Pathfinder"))).to_have_count(0)
    menu.get_by_role("menuitem", name="Report a problem").click()
    report = page.get_by_role("dialog", name="Report a problem")
    expect(report).to_be_visible()
    report.get_by_role("button", name="Cancel").click()
    expect(report).not_to_be_visible()
    help.click()
    expect(menu).to_be_visible()
    page.keyboard.press("Escape")
    expect(menu).not_to_be_visible()
    expect(page.locator("html")).to_have_attribute("data-theme", theme)
    loaded = {
        "Companies": page.get_by_role("table", name="Companies", exact=True),
        "Applications": page.get_by_role("navigation", name="Applications views"),
        "Analytics": page.get_by_role("heading", name="New matches", exact=True),
        "Search setup": page.get_by_role("textbox", name="Job titles", exact=True),
    }

    def check_width(label):
        wide = page.evaluate("""async () => {
            await document.fonts.ready;
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            return [...document.querySelectorAll('.page *')].filter(e => {
                // .sr-only content is clipped to 1 px for screen readers only: it can't widen the page.
                if (e.closest('.board, .table-wrap, .tabs, .settings-tabs, pre, .week-bars, .sr-only')) return false;
                const r = e.getBoundingClientRect();
                return r.width > 0 && r.right > innerWidth + 1;
            }).map(e => `${e.tagName}.${e.className}`).slice(0, 5);
        }""")
        assert not wide, f"{label} overflow at {size} width in {theme}: {wide}"

    for screen in SCREENS:
        nav = _nav(page, screen)
        nav.click()
        expect(nav).to_have_attribute("aria-current", "page")
        expect(page.get_by_role("heading", level=1, name=screen)).to_be_visible()
        if screen in loaded:
            expect(loaded[screen]).to_be_visible()
        if screen == "Jobs":
            for name, table in (("To review", "To review"), ("Close matches", None)):
                _tab(page, name).click()
                if table:
                    expect(page.get_by_role("table", name=table)).to_be_visible()
                check_width(name)
            _open(page, "All saved postings")
            expect(page.get_by_role("table", name="All saved postings")).to_be_visible()
            check_width("All saved postings")
            _open(page, "Found on Google")
            expect(page.get_by_role("heading", name="Check on Google")).to_be_visible()
            expect(page.get_by_text("Add a search key", exact=True).first).to_be_visible()
            check_width("Found on Google")
        if screen == "Applications":
            _open(page, "Outreach")
            expect(page.get_by_text("Nothing to write yet", exact=True)).to_be_visible()
            check_width("Outreach")
            _open(page, "Stats")
            expect(page.get_by_role("heading", name="What you did", exact=True)).to_be_visible()
            check_width("Stats")
        check_width(screen)

    # Phase 2 UX (Option B): one grouped list of Settings categories replaces the tab row.
    cats = page.locator(".settings-nav .settings-nav-cat").evaluate_all("""(cats) => cats.map(t => {
        const r = t.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + Math.min(r.width / 2, 16), r.top + r.height / 2);
        return {
            label: t.textContent.trim(),
            height: Math.round(r.height),
            inView: r.width > 0 && r.height >= 30 && r.left >= -1 && r.right <= innerWidth + 1,
            clickable: Boolean(hit && hit.closest(".settings-nav-cat")),
        };
    })""")
    assert len(cats) == 7, f"Settings categories missing at {size} width: {cats}"  # Search setup left; AI and Keys became Connections; Advanced added
    clipped = [t for t in cats if not t["inView"] or not t["clickable"]]
    assert not clipped, f"Settings categories clipped or not clickable at {size} width: {clipped}"


def test_first_launch_and_persisted_setup(apps, pages):
    app = apps(fresh=True)
    page = pages(app)
    app.open(page)
    welcome = page.get_by_role("dialog", name="Set up Pathfinder")
    expect(welcome).to_be_visible()
    # A7 (E11): a full-window first run in three steps, with the promise beside it
    expect(welcome.get_by_text(re.compile("Find fresh jobs before everyone else"))).to_be_visible()
    expect(welcome.get_by_role("heading", name="What roles are you looking for?")).to_be_visible()
    assert welcome.bounding_box()["width"] >= page.viewport_size["width"] - 1
    welcome.get_by_role("button", name="Continue").click()
    expect(welcome.get_by_role("heading", name="Where can you work?")).to_be_visible()
    expect(welcome.get_by_role("heading", name="Where can you work?")).to_be_focused()
    welcome.get_by_role("button", name="Back").click()
    expect(welcome.get_by_role("heading", name="What roles are you looking for?")).to_be_visible()
    welcome.get_by_role("button", name="Set up later").click()
    expect(welcome).not_to_be_visible()
    assert not app.api("setup").json()["needed"]
    # First launch must not require a scan to initialize the read-side tables.
    for route in ("postings", "found-on-google", "analytics"):
        app.api(route)
    page.reload()
    expect(page.get_by_role("heading", level=1, name="Jobs")).to_be_visible()  # Today folded into Jobs (Dec 2026)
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
    welcome.get_by_role("button", name="Continue").click()
    welcome.get_by_role("button", name="Continue").click()
    expect(welcome.get_by_role("heading", name="Resume, if you have it")).to_be_visible()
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
    expect(page.locator(".run-control")).to_contain_text("1 of 2", timeout=15000)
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
    matches = page.get_by_role("table", name="To review")
    expect(matches.get_by_text(TITLE, exact=True)).to_be_visible()
    expect(matches.get_by_text(OLDER, exact=True)).to_have_count(0)
    page.locator(".run-control").get_by_role("button", name="Run now").click()
    cancel = page.get_by_role("button", name="Cancel run")
    expect(cancel).to_be_visible()
    expect(page.locator(".run-control")).to_contain_text("1 of 2", timeout=15000)
    match_row = matches.get_by_role("row").filter(has_text=TITLE)
    expect(match_row.get_by_text("New", exact=True)).to_be_visible()
    expect(match_row.get_by_role("button", name=f"Applied, {TITLE}")).to_be_visible()
    expect(page.get_by_text("Mark applied", exact=True)).to_have_count(0)
    match_row.press("Enter")
    drawer = page.get_by_role("complementary", name="Details").filter(has_text=TITLE)
    notes = drawer.get_by_role("textbox", name="Your notes")
    notes.fill("Edited while the fixture scan was running")
    with page.expect_response(_response("jobs", "PATCH")) as edit:
        notes.press("Tab")
    assert edit.value.ok
    page.keyboard.press("Escape")
    expect(drawer).not_to_be_visible()

    match_row.hover()
    with page.expect_response(_response("jobs", "PATCH")) as apply:
        match_row.get_by_role("button", name=f"Applied, {TITLE}").click()
    assert apply.value.ok
    expect(matches.get_by_text(TITLE, exact=True)).to_have_count(1)
    expect(match_row.locator(".status-badge", has_text="Applied")).to_be_visible()
    match_row.hover()
    expect(match_row.get_by_role("button", name=f"Applied, {TITLE}")).to_have_count(1)
    expect(match_row.get_by_role("button", name=f"Applied, {TITLE}")).to_have_attribute("aria-pressed", "true")
    expect(match_row.get_by_role("button", name=f"Skip {TITLE}")).not_to_be_visible()
    expect(match_row.get_by_role("button", name=f"Change status for {TITLE} (currently Applied)")).to_be_visible()
    _open_applied(page)
    applied = page.get_by_role("table", name="Applied jobs")
    expect(applied.get_by_text(CLOSED, exact=True)).to_be_visible()
    applied.get_by_role("row").filter(has_text=TITLE).hover()
    trigger = applied.get_by_role("button", name=f"Change status for {TITLE} (currently Applied)")
    trigger.press("Enter")
    choices = page.get_by_role("group", name=f"Status choices for {TITLE}")
    # New is only via the Applied toggle; the menu starts at the next pipeline stage.
    expect(choices.get_by_role("button", name="Interviewing")).to_be_focused()
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    expect(choices).not_to_be_visible()

    # Stop the scan before confirming a stage change. Live progress re-renders the jobs table and
    # can remount the status portal mid-choice, which flakes browser_gate on Interviewing.
    cancel.click()
    expect(page.get_by_text("Run stopped. Boards not read yet are read next run.")).to_be_visible()
    assert app.api("runs/current").json()["status"] == "cancelled"

    applied.get_by_role("row").filter(has_text=TITLE).hover()
    trigger = applied.get_by_role("button", name=f"Change status for {TITLE} (currently Applied)")
    trigger.press("Enter")
    interviewing = page.get_by_role("group", name=f"Status choices for {TITLE}").get_by_role("button", name="Interviewing")
    expect(interviewing).to_be_focused()
    with page.expect_response(_response("jobs", "PATCH")) as status:
        interviewing.press("Enter")
    assert status.value.ok
    expect(applied.get_by_role("button", name=f"Change status for {TITLE} (currently Interviewing)")).to_be_visible()

    app.stop()
    expect(offline).to_be_visible()
    app.start()
    expect(offline).to_be_hidden(timeout=15000)
    page.reload()
    applied.get_by_role("row").filter(has_text=TITLE).hover()
    expect(applied.get_by_role("button", name=f"Change status for {TITLE} (currently Interviewing)")).to_be_visible()
    applied.get_by_role("row").filter(has_text=TITLE).press("Enter")
    expect(notes).to_have_value("Edited while the fixture scan was running")
    job = next(item for item in app.api("jobs").json() if item["key"] == KEY)
    assert job["applied"] and job["status"] == "Interviewing"


def _assert_board_lanes_usable(page, board):
    offer = board.locator(".board-col.is-empty", has=page.get_by_role("heading", name="Offer", exact=True))
    interviewing = board.locator(".board-col.is-empty", has=page.get_by_role("heading", name="Interviewing", exact=True))
    applied = board.locator(".board-col", has=page.get_by_role("heading", name="Applied", exact=True))
    expect(offer).to_be_visible()
    expect(interviewing).to_be_visible()
    expect(applied).not_to_have_class(re.compile(r"\bis-empty\b"))
    expect(offer.locator(".col-help")).to_be_visible()
    expect(interviewing.get_by_role("heading", name="Interviewing", exact=True)).to_have_css("writing-mode", "horizontal-tb")
    offer_box = offer.bounding_box()
    applied_box = applied.bounding_box()
    interviewing_box = interviewing.bounding_box()
    assert offer_box and applied_box and interviewing_box
    assert offer_box["width"] >= 112, offer_box
    assert interviewing_box["width"] >= 112, interviewing_box
    assert abs(applied_box["width"] - offer_box["width"]) < 24, (applied_box, offer_box)


def test_pipeline_board_drops_new_and_keeps_empty_lanes_usable(apps, pages):
    app = apps()
    page = pages(app)
    app.open(page)
    _nav(page, "Applications").click()
    expect(page.get_by_role("heading", name="Applications", exact=True)).to_be_visible()
    expect(_apps_tab(page, "List")).to_have_attribute("aria-current", "page")  # A4: List first
    _apps_tab(page, "Board").click()
    expect(_apps_tab(page, "Board")).to_have_attribute("aria-current", "page")
    search = page.get_by_role("searchbox", name="Search applications")
    expect(search).to_be_visible()
    board = page.get_by_role("list", name="Applications by status")
    expect(board).to_be_visible()
    expect(board.get_by_role("heading", name="New", exact=True)).to_have_count(0)
    search.fill("no-such-company-xyz")
    expect(page.get_by_text("Nothing on the board fits these filters")).to_be_visible()
    expect(board).to_have_count(0)
    search.fill("")
    expect(board).to_be_visible()
    expect(page.get_by_role("button", name=re.compile(r"open match(?:es)? still New"))).to_be_visible()
    expect(page.get_by_text("Rated apply", exact=True)).to_have_count(0)
    expect(page.get_by_text("Shortlisted", exact=True)).to_be_visible()
    expect(page.locator(".stat.is-zero", has_text="Interviewing")).to_be_visible()
    # The shared time-series chart (#128) marks the week in progress on its last column.
    expect(page.locator(".stats .chart-mark").last).to_have_class(re.compile(r"\bis-current\b"))
    expect(page.locator(".stats .chart-scope")).to_contain_text("Undated excluded")
    expect(page.locator(".stats .chart-actions select")).to_be_visible()
    assert page.locator(".stats .chart-area").evaluate("el => el.clientHeight") == 56
    _assert_board_lanes_usable(page, board)
    # The board is the default view, so the follow-up list is not sitting on top of it.
    expect(page.get_by_role("heading", name="Time to follow up")).to_have_count(0)

    page.set_viewport_size({"width": 1000, "height": 640})
    expect(board).to_be_visible()
    board_box = board.bounding_box()
    assert board_box and board_box["y"] < 640, board_box
    _assert_board_lanes_usable(page, board)
    first_card = board.locator(".pcard").first
    expect(first_card).to_be_visible()
    card_box = first_card.bounding_box()
    assert card_box and card_box["y"] < 640, card_box


def _rgb(color):
    nums = [int(n) for n in re.findall(r"\d+", color)[:3]]
    return nums


def test_analytics_tells_found_saved_and_useful_companies_apart(apps, pages):
    app = apps()
    page = pages(app)
    body = app.api("analytics?days=30").json()
    assert body["growth"]["runs"] is not None
    run = dict(added=0, requests=None, searches=None, boards_seen=None, boards_known=None, watched=None)
    body["growth"] = dict(
        steps=[dict(label=k, value=v) for k, v in (("Found", 9), ("Saved in your list", 8), ("Watched", 7),
                                                   ("Read at least once", 6), ("With a match", 2))],
        not_read=[dict(label="No jobs in your places lately", value=3)], companies=40, boards=43, unsaved=["Acme"],
        runs=[{**run, "at": "2026-12-01T10:00:00+00:00", "added": 2},
              {**run, "at": "2026-12-02T10:00:00+00:00", "added": 0, "requests": 30, "watched": 31}],
        efficiency=dict(runs=1, added=0, requests=30, requests_per_company=None, known_share=80))
    page.route("**/api/analytics?*", lambda route: route.fulfill(json=body))
    app.open(page)
    _open(page, "Stats")
    expect(page.get_by_role("heading", name="Companies found for you")).to_be_visible()
    steps = page.locator(".an-card", has=page.get_by_role("heading", name="From found to useful"))
    expect(steps.locator("li")).to_have_text([re.compile(r"Found\s*9"), re.compile(r"Saved in your list\s*8"),
                                              re.compile(r"Watched\s*7"), re.compile(r"Read at least once\s*6"),
                                              re.compile(r"With a match\s*2")])
    expect(steps).to_contain_text("1 can't be saved yet")
    expect(page.get_by_text("80% of the job boards in the search results were yours already.")).to_be_visible()
    # A run from before this was recorded says so, instead of showing a zero.
    watched = page.locator(".an-card", has=page.get_by_role("heading", name="Companies watched after each run"))
    watched.get_by_role("combobox").select_option(index=0)
    expect(watched).to_contain_text("Not recorded for this run")
    page.set_viewport_size({"width": 390, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_analytics_yield_unlabelled_and_dark_bars(apps, pages):
    """Unlabelled is last, Good/Strong length is not the company total, and dark fills are not paper-white."""
    app = apps()
    app.api("appearance", "PUT", json={"theme": "dark"})
    page = pages(app)
    app.open(page)
    _open(page, "Stats")
    expect(page.get_by_role("heading", name="What you did", exact=True)).to_be_visible()
    expect(page.get_by_text(re.compile(r"% of open\b"))).to_be_visible()  # not "Counts of opening events"
    levels = page.locator(".an-card").filter(has=page.get_by_role("heading", name="Open matches by level", exact=True))
    expect(levels.locator(".hbar-label").last).to_have_text("Unlabelled")
    companies = page.locator(".an-card").filter(
        has=page.get_by_role("heading", name="Companies with the most Good or Strong matches", exact=True))
    expect(companies.locator(".hbar-fill.is-total")).to_have_count(0)
    good_bar = companies.locator(".hbar-fill.is-yield").first
    expect(good_bar).to_be_attached()
    assert good_bar.evaluate("el => el.getBoundingClientRect().width") < 3
    places = page.locator(".an-card").filter(has=page.get_by_role("heading", name="Open matches by place", exact=True))
    assert places.locator(".hbar-fill.is-total").first.evaluate("el => el.getBoundingClientRect().width") > 8
    colors = page.locator(".an-card .hbar-fill, .an-columns .chart-bar").evaluate_all(
        "els => els.map(el => getComputedStyle(el).backgroundColor)")
    assert colors, "analytics rendered no bars"
    for color in colors:
        assert not color.endswith(", 0)"), color
        nums = _rgb(color)
        assert nums and min(nums) < 245, color
        assert tuple(nums) not in ((252, 250, 240), (255, 255, 255)), color


def test_settings_import_preview_save_and_reload(apps, pages):
    app = apps()
    page = pages(app)
    app.open(page)
    _nav(page, "Search setup").click()
    upload = page.get_by_label("LaTeX resume file", exact=True)
    expect(page.get_by_text("No PDF yet")).to_be_visible()
    expect(page.get_by_text("No .tex yet")).to_be_visible()
    with page.expect_response(_response("resume", "POST")) as imported:
        upload.set_input_files({
            "name": "fixture.tex", "mimeType": "application/x-tex",
            "buffer": b"\\documentclass{article}\\begin{document}Fixture resume\\end{document}",
        })
    assert imported.value.ok
    expect(page.get_by_text(re.compile(r"resume\.tex, saved"))).to_be_visible()
    expect(page.get_by_role("button", name="Replace .tex")).to_be_visible()
    titles = page.get_by_role("textbox", name="Job titles", exact=True)
    with page.expect_response(_response("settings/preview", "POST")) as preview:
        titles.fill("Fixture developer")
        titles.press("Enter")
    assert preview.value.ok
    expect(page.get_by_role("heading", name="In plain words")).to_be_visible()
    # D7: the draft is previewed against postings already read, and says so.
    draft = page.get_by_role("region", name=re.compile(r"Preview from postings already read"))
    expect(draft).to_be_visible()
    expect(draft.get_by_text(re.compile(r"To review: \d+ now, \d+ with these settings"))).to_be_visible()
    with page.expect_response(_response("settings", "PUT")) as save:
        page.get_by_role("button", name=re.compile(r"^Save (changes|and re-filter)")).click()
    assert save.value.ok
    expect(page.get_by_text("Saved. Pathfinder is re-filtering saved postings", exact=False)).to_be_visible()
    page.reload()
    expect(page.get_by_role("button", name="Remove Fixture developer", exact=True)).to_be_visible()
    expect(page.get_by_text(re.compile(r"resume\.tex, saved"))).to_be_visible()


def test_jobs_triage_status_filters_inspector_and_keys(apps, pages):
    """Status is a stage at rest, filters stay visible as chips, and the inspector sits beside the list."""
    app = apps()
    page = pages(app, (1440, 900))
    app.open(page)
    _nav(page, "Jobs").click()
    matches = page.get_by_role("table", name="To review")
    row = matches.get_by_role("row").filter(has_text=TITLE)
    expect(row).to_be_visible()
    expect(page.get_by_text("Mark applied", exact=True)).to_have_count(0)
    expect(row.get_by_text("New", exact=True)).to_be_visible()
    expect(row.get_by_role("button", name=f"Applied, {TITLE}")).to_be_visible()
    expect(row.get_by_role("button", name=f"Skip {TITLE}")).to_be_visible()

    pay = row.locator(".pay-range")
    expect(pay).to_have_text("$200k–$300k")
    expect(row.locator(".pay-unit")).to_have_text("CAD / yr")
    assert not pay.evaluate("el => el.scrollWidth > el.clientWidth + 1")
    # Match column shows score + tier only; full ranking reasons live in the inspector.
    expect(row.locator(".match-word")).to_be_visible()
    expect(row.locator(".match-tag")).to_have_count(0)

    page.get_by_role("combobox", name="Found").select_option(label="Any time")
    expect(page.get_by_role("button", name="Remove Found: Any time")).to_be_visible()
    expect(page.get_by_text(re.compile(r"More:\s*\d"))).to_have_count(0)
    older = matches.get_by_role("row").filter(has_text=OLDER)
    expect(older).to_be_visible()
    page.get_by_role("button", name="More filters").click()
    page.get_by_role("group", name="More filters").get_by_label("Level").select_option("Mid")
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Remove Level: Mid")).to_be_visible()
    expect(page.get_by_role("group", name="More filters")).not_to_be_visible()

    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    page.keyboard.press("j")
    expect(row).to_be_focused()
    page.keyboard.press("j")
    expect(older).to_be_focused()
    page.keyboard.press("k")
    expect(row).to_be_focused()
    page.keyboard.press("/")
    search = page.get_by_role("searchbox", name="Search jobs to review")
    expect(search).to_be_focused()
    page.keyboard.press("a")
    expect(search).to_have_value("a")
    expect(row.get_by_text("New", exact=True)).to_be_visible()
    search.fill("")
    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    page.keyboard.press("j")
    expect(row).to_be_focused()
    page.evaluate("() => { window.__opened = ''; window.open = (url) => { window.__opened = String(url); return null; }; }")
    with page.expect_response(_response("opened", "POST")) as opened:
        page.keyboard.press("o")
    assert opened.value.ok
    assert page.evaluate("() => window.__opened").startswith("https://careers.example.invalid/")

    scroller = page.locator(".content")
    before = scroller.evaluate("el => el.scrollTop")
    page.keyboard.press("Space")
    inspector = page.locator(".quick-view")
    expect(inspector).to_be_visible()
    expect(page.locator(".sheet")).to_have_count(0)
    expect(matches).to_be_visible()
    assert scroller.evaluate("el => el.scrollTop") == before
    boxes = page.evaluate("""() => {
        const tableEl = document.querySelector('table[aria-label="To review"]');
        const viewEl = document.querySelector('.quick-view');
        const table = tableEl.getBoundingClientRect();
        const view = viewEl.getBoundingClientRect();
        return { tableRight: table.right, tableWidth: table.width, viewLeft: view.left, viewWidth: view.width,
                 position: getComputedStyle(viewEl).position };
    }""")
    assert boxes["position"] == "sticky"
    assert boxes["tableWidth"] > 180
    assert boxes["viewLeft"] >= boxes["tableRight"] - 2
    assert boxes["viewWidth"] >= 360
    reasons = inspector.locator(".match-reasons")
    expect(reasons).to_be_visible()
    reason = reasons.locator("li").first.inner_text().strip()
    assert len(reason.split()) >= 3, reason  # full ranking line, not a two-word tag
    page.keyboard.press("Escape")
    expect(inspector).not_to_be_visible()

    with page.expect_response(_response("jobs", "PATCH")) as apply:
        page.keyboard.press("a")
    assert apply.value.ok
    expect(row.locator(".status-badge", has_text="Applied")).to_be_visible()
    row.hover()
    expect(row.get_by_role("button", name=f"Applied, {TITLE}")).to_have_count(1)
    expect(row.get_by_role("button", name=f"Applied, {TITLE}")).to_have_attribute("aria-pressed", "true")
    expect(row.get_by_role("button", name=f"Skip {TITLE}")).not_to_be_visible()

    older.focus()
    with page.expect_response(_response("jobs", "PATCH")) as skip:
        page.keyboard.press("s")
    assert skip.value.ok
    expect(older.locator(".status-badge", has_text="Skipped")).to_be_visible()
    older.hover()
    expect(older.get_by_role("button", name=f"Skip {OLDER}")).to_have_count(1)
    expect(older.get_by_role("button", name=f"Skip {OLDER}")).to_have_attribute("aria-pressed", "true")
    expect(older.get_by_role("button", name=f"Applied, {OLDER}")).not_to_be_visible()
    with page.expect_response(_response("jobs", "PATCH")) as unskip:
        older.get_by_role("button", name=f"Skip {OLDER}").click()
    assert unskip.value.ok
    _leave_row(page)
    # Unskip writes New, then the jobs refresh ages this 6-day-old match back to Old.
    expect(older.get_by_text("Old", exact=True)).to_be_visible()
    expect(older.get_by_role("button", name=f"Skip {OLDER}")).to_be_visible()

    page.get_by_role("button", name="Clear all").click()
    expect(page.get_by_role("button", name="Remove Found: Any time")).to_have_count(0)
    expect(page.get_by_role("button", name="Remove Level: Mid")).to_have_count(0)
    expect(older).to_have_count(0)

    _open_applied(page)
    expect(page.get_by_role("searchbox", name="Search applications")).to_be_visible()
    expect(page.get_by_role("combobox", name="Found")).to_be_visible()
    page.get_by_role("button", name="More filters").click()
    expect(page.get_by_role("combobox", name="Fit")).to_be_visible()
    page.keyboard.press("Escape")
    _open(page, "All saved postings")
    saved = page.get_by_role("searchbox", name="Search all saved postings")
    saved.fill("Fixture")
    expect(page.get_by_role("button", name="Remove Title: Fixture")).to_be_visible()
    page.get_by_role("button", name="Clear all").click()
    expect(saved).to_have_value("")
    expect(page.get_by_text("Mark applied", exact=True)).to_have_count(0)


def test_settings_load_keeps_skills_quiet_and_unsaved_work(apps, pages):
    """Which jobs shows the core skill dozen, Copy TOML, per-field Copy, and the save bar blocks leaving."""
    import io

    from pypdf import PdfWriter

    from jobwatcher.skills import SKILLS

    app = apps()
    app.api("settings", "PUT", json={"changes": {"resume": {"skills": list(SKILLS)}}})
    page = pages(app)
    app.open(page)
    _nav(page, "Search setup").click()
    # A4: with skills already chosen the catalogue starts closed; your skills are summarised, one button opens it
    expect(page.locator(".skill-pill")).to_have_count(0)
    expect(page.locator(".skill-summary")).to_contain_text(f"{len(SKILLS)} skills")
    page.get_by_role("button", name=re.compile(r"^Browse suggested skills")).click()
    expect(page.locator(".skill-pill")).to_have_count(12)
    expect(page.get_by_role("button", name="Java", exact=True)).to_have_count(0)
    page.get_by_role("button", name=re.compile(r"^Languages")).click()
    expect(page.get_by_role("button", name="Java", exact=True)).to_be_visible()
    assert page.locator(".skill-pill").count() < 40
    expect(page.get_by_role("button", name="Copy TOML")).to_be_visible()
    expect(page.get_by_role("button", name="Copy Job titles")).to_be_visible()
    assert page.get_by_role("button", name=re.compile(r"^Copy ")).count() > 1
    for switch in page.locator(".settings-forms [role='switch']").all():
        assert switch.inner_text().strip() == ""

    typescript = page.get_by_role("button", name="TypeScript", exact=True)
    expect(typescript).to_have_attribute("aria-pressed", "true")
    typescript.click()
    expect(page.get_by_role("status").filter(has_text="Removed TypeScript.")).to_have_count(0)
    expect(typescript).to_have_attribute("aria-pressed", "false")
    expect(page.get_by_role("region", name="Unsaved changes")).to_be_visible()
    with page.expect_response(_response("settings", "PUT")) as saved_skills:
        page.keyboard.press("Control+s")
    assert saved_skills.value.ok
    expect(page.get_by_role("region", name="Unsaved changes")).to_have_count(0)
    note = page.get_by_role("status").filter(has_text="Removed TypeScript.")
    expect(note).to_be_visible()
    note.get_by_role("button", name="Undo").click()
    expect(typescript).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("region", name="Unsaved changes")).to_be_visible()
    # a toast never covers the unsaved-changes bar (CI caught a toast intercepting Discard)
    assert page.evaluate("""() => { const bar = document.querySelector('.save-bar').getBoundingClientRect();
      return [...document.querySelectorAll('.toast')].every((t) => { const r = t.getBoundingClientRect();
        return r.bottom <= bar.top || r.top >= bar.bottom || r.right <= bar.left || r.left >= bar.right; }); }""")
    page.get_by_role("button", name="Discard").click()
    expect(typescript).to_have_attribute("aria-pressed", "false")
    expect(page.get_by_role("region", name="Unsaved changes")).to_have_count(0)

    # The page shortens your home folder to ~, which is where Windows keeps its temporary folders.
    folder = re.sub(r"^(/Users/[^/]+|/home/[^/]+|[A-Za-z]:\\Users\\[^\\]+)", "~", app.api("meta").json()["folder"])
    opener = page.get_by_role("button", name="Open folder")
    expect(opener).to_have_attribute("title", folder)
    expect(page.get_by_text(folder, exact=False)).to_have_count(0)

    pdf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(72, 72)
    writer.write(pdf)
    with page.expect_response(_response("resume", "POST")) as uploaded:
        page.get_by_label("PDF resume file", exact=True).set_input_files({
            "name": "fixture.pdf", "mimeType": "application/pdf", "buffer": pdf.getvalue(),
        })
    assert uploaded.value.ok
    replace = page.get_by_role("button", name="Replace PDF")
    expect(replace).to_be_visible()
    expect(page.get_by_role("button", name="Upload .tex")).to_be_visible()

    with page.expect_response(_response("settings/preview", "POST")) as copied:
        page.get_by_role("button", name="Copy TOML").click()
    assert copied.value.ok and "skills" in copied.value.json()["toml"]
    expect(page.get_by_text("Copied settings as TOML.")).to_be_visible()

    _nav(page, "Settings").click()  # Search setup and Settings are separate places now
    page.get_by_role("navigation", name="Settings").get_by_role("link", name=re.compile(r"^Finding companies")).click()
    sites = page.locator(".site-grid-wrap").first
    expect(sites.get_by_role("checkbox", name="Ashby")).to_be_checked()
    expect(sites.get_by_role("checkbox", name="Workday")).not_to_be_checked()
    sites.get_by_role("button", name="Select all").click()
    expect(sites.get_by_role("checkbox", name="Workday")).to_be_checked()
    expect(page.get_by_role("region", name="Unsaved changes")).to_be_visible()
    page.get_by_role("navigation", name="Settings").get_by_role("link", name=re.compile(r"^Appearance")).click()
    expect(page.get_by_role("heading", name="Appearance")).to_be_visible()
    expect(page.locator(".skill-pill")).to_have_count(0)

    _nav(page, "Jobs").click()
    leave = page.get_by_role("alertdialog", name="Leave without saving?")
    expect(leave).to_be_visible()
    leave.get_by_role("button", name="Keep editing").click()
    expect(leave).to_be_hidden()
    expect(page.get_by_role("heading", name="Settings", level=1)).to_be_visible()
    with page.expect_response(_response("settings", "PUT")) as save:
        page.keyboard.press("Control+s")
    assert save.value.ok
    expect(page.get_by_role("region", name="Unsaved changes")).to_have_count(0)
    _nav(page, "Jobs").click()
    expect(page.get_by_role("heading", name="Jobs", level=1)).to_be_visible()

    _nav(page, "Settings").click()
    page.get_by_role("navigation", name="Settings").get_by_role("link", name=re.compile(r"^Finding companies")).click()
    page.locator(".site-grid-wrap").first.get_by_role("checkbox", name="Workday").click()
    expect(page.get_by_role("region", name="Unsaved changes")).to_be_visible()
    _nav(page, "Jobs").click()
    leave = page.get_by_role("alertdialog", name="Leave without saving?")
    expect(leave).to_be_visible()
    leave.get_by_role("button", name="Leave without saving").click()
    expect(page.get_by_role("heading", level=1, name="Jobs")).to_be_visible()
    _nav(page, "Settings").click()
    page.get_by_role("navigation", name="Settings").get_by_role("link", name=re.compile(r"^Finding companies")).click()
    expect(page.locator(".site-grid-wrap").first.get_by_role("checkbox", name="Workday")).to_be_checked()


def test_status_rest_affordance(apps, pages):
    """A New row does not rest on an Applied control. Mark applied is not the stage.

    Shipped rows may still show one unpressed Mark applied button. Once that cell
    changes, rest state is the stage itself. A New row offers Applied and Skip
    after hover or focus. An Applied row keeps that pill, and the pill is the
    only Applied control. Skip stays off that row.
    """
    app = apps()
    page = pages(app)
    app.open(page)
    _nav(page, "Jobs").click()
    generation = status_contract()["generation"]
    matches = page.get_by_role("table", name="To review")
    new_row = matches.get_by_role("row").filter(has_text=TITLE)
    expect(new_row).to_be_visible()
    _leave_row(page)
    if generation == "legacy":
        mark = new_row.get_by_role("button", name=f"Mark {TITLE} as applied")
        expect(mark).to_be_visible()
        expect(mark).to_have_attribute("aria-pressed", "false")
        expect(new_row.locator(".application-status").get_by_role("button")).to_have_count(1)
        expect(new_row.get_by_text("Applied", exact=True)).to_have_count(0)
    else:
        _assert_stage_rest(new_row, "New")
        _reveal_triage(new_row)

    _open_applied(page)
    applied = page.get_by_role("table", name="Applied jobs").get_by_role("row").filter(has_text=CLOSED)
    expect(applied).to_be_visible()
    _leave_row(page)
    if generation == "legacy":
        expect(applied.get_by_role("button", name=f"Mark {CLOSED} as not applied")).to_have_attribute("aria-pressed", "true")
        expect(applied.get_by_role("button", name=f"Change status for {CLOSED} (currently Applied)")).to_be_visible()
        expect(applied.get_by_role("button", name=re.compile(r"^Apply$"))).to_have_count(0)
    else:
        _assert_stage_rest(applied, "Applied")
        pill = applied.get_by_role("button", name=re.compile(rf"^Applied, {re.escape(CLOSED)}$"))
        expect(pill).to_be_visible()
        expect(pill).to_have_attribute("aria-pressed", "true")
        expect(applied.get_by_role("button", name=re.compile(r"^Applied\b"))).to_have_count(1)
        applied.hover()
        expect(applied.get_by_role("button", name=re.compile(r"^Skip\b"))).not_to_be_visible()
        expect(applied.get_by_role("button", name=re.compile(r"^Applied\b"))).to_have_count(1)

    _nav(page, "Applications").click()
    _apps_tab(page, "Board").click()
    card = page.locator(".pcard", has_text=TITLE)
    if card.count():
        _leave_row(page)
        if generation == "legacy":
            expect(card.get_by_role("button", name=f"Mark {TITLE} as applied")).to_be_visible()
            expect(card.get_by_text("Applied", exact=True)).to_have_count(0)
        else:
            _assert_stage_rest(card, "New")


def test_narrow_jobs_tabs_reveal_keyboard_focus(apps, pages):
    app = apps(size=105)
    page = pages(app, size=(390, 850))
    app.open(page)
    _nav(page, "Jobs").click()
    _tab(page, "To review").click()
    expect(page.get_by_role("searchbox", name="Search jobs to review")).to_be_visible()
    page.emulate_media(reduced_motion="reduce")
    page.evaluate("document.fonts.ready")
    expect(_tab(page, "To review").locator(".num")).to_be_visible()
    _tab(page, "To review").focus()
    for _ in range(3):
        page.keyboard.press("Tab")
    expect(_tab(page, "Everything")).to_be_focused()
    expect(_tab(page, "Everything")).to_be_in_viewport(ratio=0.99)
    for _ in range(3):
        page.keyboard.press("Shift+Tab")
    expect(_tab(page, "To review")).to_be_in_viewport(ratio=0.99)


def test_active_filters_stay_visible(apps, pages):
    """A non-default facet stays on the Jobs toolbar, on every jobs view's search bar."""
    app = apps()
    page = pages(app)
    app.open(page)
    _nav(page, "Jobs").click()
    generation = filter_contract()["generation"]
    _assert_jobs_toolbars(page, generation)
    _nav(page, "Jobs").click()
    _tab(page, "To review").click()
    expect(page.get_by_role("searchbox", name="Search jobs to review")).to_be_visible()
    expect(page.get_by_text("Last 5 days", exact=True).first).to_be_visible()
    _choose_level(page, "Mid")
    if generation == "legacy":
        more = page.locator(".pill-select", has=page.get_by_role("button", name="More filters"))
        expect(more).to_have_text(re.compile(r"More:\s*1"))
        expect(page.get_by_role("button", name="Clear filters")).to_be_visible()
    else:
        _assert_level_chip(page)
    page.wait_for_function(
        """() => [...Object.values(localStorage)].some((value) => value.includes('"level":"Mid"') || value.includes('"Mid"'))"""
    )
    page.reload()
    expect(page.get_by_role("heading", name="Jobs", level=1)).to_be_visible()
    if generation == "legacy":
        more = page.locator(".pill-select", has=page.get_by_role("button", name="More filters"))
        expect(more).to_have_text(re.compile(r"More:\s*1"))
    else:
        _assert_level_chip(page)
        page.get_by_role("button", name=re.compile(r"Remove Level:\s*Mid")).click()
        expect(page.locator(".active-filter-strip, [aria-label='Active filters']")).to_have_count(0)
        _choose_level(page, "Mid")
        _assert_level_chip(page)
    _clear_filters(page)
    if generation == "legacy":
        more = page.locator(".pill-select", has=page.get_by_role("button", name="More filters"))
        expect(more).to_have_text(re.compile(r"^More$"))
    else:
        expect(page.locator(".active-filter-strip, [aria-label='Active filters']")).to_have_count(0)
    page.reload()
    expect(page.get_by_role("heading", name="Jobs", level=1)).to_be_visible()
    expect(page.get_by_text("Mid", exact=True)).to_have_count(0)


def test_jobs_text_contrast_and_density(apps, pages):
    """Rendered ink stays readable in light, dark, and Sandhyā, and density tokens still apply."""
    app = apps()
    samples = (
        ("light", "screen", 7, 4.5),
        ("dark", "screen", 7, 4.5),
        ("dark", "sandhya", 7, 4.5),
    )
    for theme, paint, primary, secondary in samples:
        # Seed the persisted appearance before opening the page. App's startup
        # query reapplies those preferences, so direct DOM overrides can race it.
        app.api("appearance", "PUT", json={"theme": theme, "paint": paint})
        page = pages(app)
        app.open(page)
        expect(page.get_by_role("table", name="To review")).to_be_visible()
        # Sample settled ink, not a frame in a theme transition.
        page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
        expect(page.locator("html")).to_have_attribute("data-theme", theme)
        expect(page.locator("html")).to_have_attribute("data-theme-choice", theme)
        expect(page.locator("html")).to_have_attribute("data-paint-choice", paint)
        page.evaluate("() => document.fonts.ready.then(() => true)")
        reading = page.evaluate(CONTRAST_SAMPLE)
        _require_contrast(reading["heading"], primary, f"{paint} {theme} heading")
        _require_contrast(reading["header"], secondary, f"{paint} {theme} column header")
        _require_contrast(reading["sub"], secondary, f"{paint} {theme} secondary cell")
        _require_contrast(reading["nav"], secondary, f"{paint} {theme} navigation")

    row = page.evaluate("() => getComputedStyle(document.documentElement).getPropertyValue('--row-h').trim()")
    bonnet = page.evaluate("() => getComputedStyle(document.documentElement).getPropertyValue('--bonnet').trim()")
    assert (row, bonnet) == ("52px", "32px")
    page.evaluate("() => document.documentElement.setAttribute('data-density', 'compact')")
    compact = page.evaluate("""() => {
      const style = getComputedStyle(document.documentElement);
      return [style.getPropertyValue('--row-h').trim(), style.getPropertyValue('--bonnet').trim()];
    }""")
    assert compact == ["40px", "16px"]
    page.get_by_role("button", name="Run now").evaluate(
        "el => el.focus({focusVisible: true})"
    )
    ring = page.evaluate("""() => {
      const style = getComputedStyle(document.activeElement);
      return { style: style.outlineStyle, width: style.outlineWidth };
    }""")
    assert ring["style"] == "solid" and float(ring["width"].rstrip("px")) >= 2, ring


def _leave_row(page):
    page.mouse.move(0, 0)
    page.evaluate("() => { const el = document.activeElement; if (el instanceof HTMLElement) el.blur(); }")


def _assert_stage_rest(scope, stage):
    expect(scope.get_by_text(stage, exact=True).first).to_be_visible()
    expect(scope.get_by_text("Mark applied", exact=True)).to_have_count(0)
    expect(scope.get_by_role("button", name=re.compile(r"Mark .+ as applied"))).to_have_count(0)
    revealed = scope.locator(".status-triage.is-revealed")
    if revealed.count():
        if stage == "New":
            expect(scope.get_by_role("button", name=re.compile(r"^Applied\b"))).to_be_visible()
            expect(scope.get_by_role("button", name=re.compile(r"^Skip\b"))).to_be_visible()
            return
        if stage == "Applied":
            expect(scope.get_by_role("button", name=re.compile(r"^Skip\b"))).not_to_be_visible()
            return
    if stage == "Applied":
        # The sticky pill is the toggle, so it is visible at rest. Skip is not.
        expect(scope.get_by_role("button", name=re.compile(r"^Skip\b"))).not_to_be_visible()
        return
    expect(scope.get_by_role("button", name=re.compile(r"^Applied\b|^Skip\b"))).not_to_be_visible()


def _reveal_triage(row):
    apply = row.get_by_role("button", name=re.compile(r"^Applied\b"))
    skip = row.get_by_role("button", name=re.compile(r"^Skip\b"))
    row.hover()
    if not apply.count() or not apply.first.is_visible():
        row.focus()
    expect(apply).to_be_visible()
    expect(skip).to_be_visible()


def _assert_jobs_toolbars(page, generation):
    labels = (
        ("To review", "Search jobs to review"),
    )
    for tab, label in labels:
        _tab(page, tab).click()
        bar = page.get_by_role("search")
        expect(bar).to_be_visible()
        if generation == "legacy":
            expect(bar.get_by_role("searchbox", name=label)).to_be_visible()
        else:
            expect(bar.get_by_role("searchbox").first).to_be_visible()
    _open_applied(page)
    expect(page.get_by_role("searchbox", name="Search applications")).to_be_visible()
    _open(page, "All saved postings")
    expect(page.get_by_role("searchbox", name="Search all saved postings")).to_be_visible()


def _choose_level(page, value):
    # The shipped More control is an opacity-0 hit target over the visible "More" pill.
    pills = page.locator(".pill-select")
    labels = [text.strip() for text in pills.all_inner_texts()]
    more_at = next((i for i, label in enumerate(labels) if label == "More" or label.startswith("More:")), None)
    if more_at is not None:
        pills.nth(more_at).click(force=True)
        group = page.get_by_role("group", name="More filters")
        expect(group).to_be_visible()
        group.get_by_label("Level").select_option(value)
        page.keyboard.press("Escape")
        expect(group).to_be_hidden()
        return
    toolbar = page.get_by_role("search")
    named = toolbar.get_by_label("Level")
    if named.count():
        named.first.select_option(value)
        return
    opener = page.get_by_role("button", name=re.compile(r"^(Add filter|\+ Filter|Filter)$"))
    if opener.count() and opener.first.is_visible():
        opener.first.click()
        page.get_by_role("option", name="Level").click()
        page.get_by_role("option", name=value).click()
        return
    # The More pill's hit target is an invisible button. Its visible word can be missing from
    # innerText while the button is still there, which is how the rest of this gate opens Level.
    more = page.get_by_role("search").get_by_role("button", name="More filters")
    if more.count() and more.first.is_visible():
        more.first.click()
        group = page.get_by_role("group", name="More filters")
        expect(group).to_be_visible()
        group.get_by_label("Level").select_option(value)
        page.keyboard.press("Escape")
        expect(group).to_be_hidden()
        return
    raise AssertionError("Jobs has no Level control to set an active facet")


def _assert_level_chip(page):
    strip = page.locator(".active-filter-strip, [aria-label='Active filters']")
    expect(strip.first).to_be_visible()
    expect(strip.first).to_contain_text("Level")
    expect(strip.first).to_contain_text("Mid")
    expect(page.get_by_role("button", name=re.compile(r"Remove Level:\s*Mid"))).to_be_visible()
    expect(page.get_by_role("button", name=re.compile(r"^Clear all$|^Clear filters$"))).to_be_visible()


def _clear_filters(page):
    page.get_by_role("button", name=re.compile(r"^Clear all$|^Clear filters$")).click()


def _require_contrast(sample, floor, label):
    assert sample and sample["fg"] and sample["bg"], f"missing {label}"
    ratio = contrast_ratio(
        (sample["fg"]["r"], sample["fg"]["g"], sample["fg"]["b"]),
        (sample["bg"]["r"], sample["bg"]["g"], sample["bg"]["b"]),
    )
    assert ratio >= floor, f"{label} contrast {ratio:.2f} is below {floor} ({sample})"


CONTRAST_SAMPLE = """() => {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const context = canvas.getContext("2d", { colorSpace: "srgb", willReadFrequently: true });
  function rgba(color) {
    if (!color || color === "transparent") return null;
    context.clearRect(0, 0, 1, 1);
    context.fillStyle = "#000";
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = context.getImageData(0, 0, 1, 1).data;
    if (a === 0) return null;
    return { r, g, b, a: a / 255 };
  }
  function paint(el) {
    const raw = getComputedStyle(el).color;
    const fg = rgba(raw);
    let node = el;
    while (node) {
      const bg = rgba(getComputedStyle(node).backgroundColor);
      if (bg && bg.a >= 0.99) return { fg, bg, raw };
      node = node.parentElement;
    }
    return { fg, bg: rgba(getComputedStyle(document.body).backgroundColor), raw };
  }
  function pick(selector) {
    const el = document.querySelector(selector);
    return el ? paint(el) : null;
  }
  return {
    heading: pick("h1"),
    header: pick(".data th"),
    sub: pick(".cell-sub"),
    nav: pick("button.nav-item:not(.is-active)"),
  };
}"""


def test_old_addresses_redirect_to_the_four_places(apps, pages):
    """03 §4 / 08 §4: every old hash and bookmark lands on its new place, and Back does not return to the old one."""
    app = apps()
    page = pages(app)
    app.open(page)
    expect(_nav(page, "Jobs")).to_have_attribute("aria-current", "page")
    cases = {
        "#/": "#/jobs", "#/dashboard": "#/jobs", "#/jobs?job=k1": "#/jobs?job=k1",
        "#/close": "#/jobs?view=close", "#/postings": "#/jobs?view=all",
        "#/jobs?view=interested": "#/applications?view=list&group=interested",
        "#/google": "#/companies?tab=searches", "#/activity": "#/companies?tab=activity",
        "#/companies?c=Maple": "#/companies?c=Maple",
        "#/pipeline": "#/applications?view=board", "#/pipeline?view=board": "#/applications?view=board",
        "#/pipeline?view=list": "#/applications?view=list", "#/applied": "#/applications?view=list",
        "#/pipeline?view=followups": "#/applications?view=list&group=needs-you",
        "#/outreach?c=Maple": "#/applications?c=Maple&view=outreach", "#/analytics": "#/analytics",
        "#/applications?view=stats": "#/analytics",
        "#/settings?tab=jobs": "#/setup", "#/settings?tab=keys": "#/settings?tab=connections&section=sec-keys",
        "#/settings?tab=claude": "#/settings?tab=connections&section=sec-claude", "#/settings?tab=appearance": "#/settings?tab=appearance",
        "#/how": "#/how",
    }
    place = {"jobs": "Jobs", "applications": "Applications", "analytics": "Analytics", "companies": "Companies", "setup": "Search setup",
             "settings": "Settings"}
    for old, new in cases.items():
        page.evaluate("h => { location.hash = h }", old)
        page.wait_for_function("want => location.hash === want", arg=new)
        name = place.get(new[2:].split("?")[0])
        if name:
            expect(_nav(page, name)).to_have_attribute("aria-current", "page")
    for name, icon_only in (("Jobs", False), ("Jobs", True)):
        if icon_only:
            _nav(page, "Icons only").click()
            expect(page.locator(".shell")).to_have_class(re.compile(r"\bis-rail\b"))
        expect(_nav(page, name)).to_be_visible()  # the name survives in the rail
    _nav(page, "Show labels").click()
    expect(page.locator(".shell")).not_to_have_class(re.compile(r"\bis-rail\b"))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_sidebar_and_section_navigation(apps, pages, theme):
    app = apps()
    app.api("appearance", "PUT", json={"theme": theme})
    page = pages(app)
    page.emulate_media(reduced_motion="reduce")
    app.open(page)
    help_button = _nav(page, "Help")
    for width in (232, 56):
        expect(page.locator(".sidenav")).to_have_css("width", f"{width}px")
        help_button.hover()
        centers = page.locator(".nav-item > svg").evaluate_all(
            "icons => icons.map(i => {const r = i.getBoundingClientRect(); return r.x + r.width / 2})")
        assert len(centers) >= 7 and max(centers) - min(centers) <= 1, centers
        help_button.press("Enter")
        expect(page.get_by_role("menuitem", name=re.compile("Check for updates"))).to_be_visible()
        page.keyboard.press("Escape")
        expect(help_button).to_be_focused()
        page.locator(".nav-rail-toggle").click()

    _nav(page, "Settings").click()
    category = page.get_by_role("navigation", name="Settings").get_by_role("link", name=re.compile(r"^Finding companies"))
    category.click()
    # Connections also has five items. Wait for the new route, not the old list.
    expect(category).to_have_attribute("aria-current", "page")
    items = page.locator('.settings-nav-sections[aria-label="Sections in Finding companies"] .settings-rail-item')
    expect(items).to_have_text(["Web search", "Search builder", "Your searches", "Open company lists", "Careers websites"])
    for target in ("sec-search", "search-builder", "search-list", "sec-explore", "sec-career_sites"):
        expect(page.locator("#" + target)).to_be_visible()
    page.evaluate("() => document.fonts.ready.then(() => true)")
    bottom = page.locator(".topbar").evaluate("e => e.getBoundingClientRect().bottom")
    for fraction in (0, 0.5, 1):
        page.locator(".content").evaluate("(e, f) => e.scrollTop = f * (e.scrollHeight - e.clientHeight)", fraction)
        expect(items.first).to_be_visible()
        box = items.first.evaluate("e => {const r = e.getBoundingClientRect(); return {y: r.y, height: r.height};}")
        assert box["height"] > 0 and box["y"] >= bottom, (fraction, box, bottom)
        expect(items.last).to_be_in_viewport(ratio=1)
    for index, target in enumerate(("sec-search", "search-builder", "search-list", "sec-explore", "sec-career_sites")):
        items.nth(index).click()
        y = page.locator("#" + target).evaluate("e => e.getBoundingClientRect().y")
        assert bottom <= y < 800, (target, y)
    page.set_viewport_size({"width": 1340, "height": 220})
    items.first.focus()
    for _ in range(4):
        page.keyboard.press("Tab")
    expect(items.last).to_be_focused()
    expect(items.last).to_be_in_viewport(ratio=1)
    page.set_viewport_size({"width": 1180, "height": 800})
    expect(page.locator(".settings-rail")).to_have_css("position", "static")
    expect(page.locator(".settings-rail")).to_have_css("overflow-y", "visible")


def test_chart_alignment(apps, pages):
    app = apps()
    page = pages(app)
    app.open(page)
    _open(page, "Stats")
    page.locator("button.hbar-label").first.wait_for()
    for width in (390, 900, 1000, 1280, 1340, 1920, 2560):
        page.set_viewport_size({"width": width, "height": 850})
        assert page.evaluate("""() => [...document.querySelectorAll('.an-card, .hbars li, .an-legend')]
          .every(e => e.scrollWidth <= e.clientWidth + 1)"""), width
        assert page.locator(".hbars").evaluate_all("""charts => charts.length && charts.every(chart => {
          const left = chart.getBoundingClientRect().left;
          const rail = chart.querySelector('.hbar-track').getBoundingClientRect();
          return [...chart.children].every(row => {
            const [label, track, value] = row.children;
            const bar = track.getBoundingClientRect(), text = label.getBoundingClientRect();
            return getComputedStyle(label).textAlign === 'left' && Math.abs(text.left - left) < 1 &&
              Math.abs(bar.left - rail.left) < 1 && Math.abs(bar.right - rail.right) < 1 && bar.width > 0 && text.right <= value.getBoundingClientRect().left &&
              (bar.top >= text.bottom || (text.width <= 200 && text.right <= bar.left));
          });
        })"""), width



def test_jobs_actions_stay_inside_their_column(apps, pages):
    """Tailor resume and Find recruiter used to run 25 px past the table's right edge."""
    app = apps()
    page = pages(app)
    page.set_viewport_size({"width": 1920, "height": 900})  # narrower windows hide this column
    app.open(page)
    page.locator("td.col-do .do-cell").first.wait_for()
    for width in (1536, 1600, 1920, 2560):
        page.set_viewport_size({"width": width, "height": 900})
        over = page.evaluate("""() => Math.max(0, ...[...document.querySelectorAll('td.col-do')]
          .filter(td => td.offsetParent).flatMap(td => {
            const edge = td.getBoundingClientRect().right - parseFloat(getComputedStyle(td).paddingRight);
            return [...td.querySelectorAll('.do-cell > *')].map(e => e.getBoundingClientRect().right - edge);
          }))""")
        assert over <= 0.5, f"{width}px: {over:.1f}px past the column"
        # Read once: the list can redraw between two reads, and a label that has gone would never be found.
        cut = page.evaluate("""() => [...document.querySelectorAll('td.col-do .recruiter-label')]
          .filter(e => e.offsetParent && e.scrollWidth > e.clientWidth).length""")
        assert not cut, f"{width}px: Find recruiter is cut short"

@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_jobs_panel_frames(apps, pages, motion):
    app = apps()
    page = pages(app)
    page.emulate_media(reduced_motion=motion)
    app.open(page)
    title = page.get_by_role("row").filter(has_text=TITLE).locator("button.job-title")
    title.wait_for()
    for width in (959, 960, 1340, 1599, 1600, 2560):
        page.set_viewport_size({"width": width, "height": 900})
        for opening in (True, False):
            page.evaluate("""() => {
              window.samples = [];
              const sample = () => {
                const q = s => document.querySelector(s);
                const rect = s => q(s)?.getBoundingClientRect();
                const panel = rect('.quick-view'), table = rect('.jobs-workspace table');
                const row = rect('button.job-title'), content = q('.content');
                const count = document.querySelectorAll('.jobs-workspace thead th').length;
                const span = q('.jobs-workspace .job-group td')?.colSpan;
                samples.push([!!panel, rect('.sidenav').width, table.x, table.width, panel?.width,
                              row.x, row.y, count, span, content.scrollWidth - content.clientWidth]);
                window.frame = requestAnimationFrame(sample);
              };
              sample();
            }""")
            if opening:
                title.click()
                panel = page.locator(".quick-view")
                expect(panel).to_be_visible()
                if width < 960:
                    expect(panel).to_have_css("position", "fixed")
                else:
                    assert panel.bounding_box()["x"] >= title.bounding_box()["x"] + title.bounding_box()["width"]
                if motion == "reduce":
                    expect(panel).to_have_css("animation-name", "none")
            else:
                page.keyboard.press("Escape")
                expect(page.locator(".quick-view")).to_have_count(0)
            page.wait_for_function("open => samples.filter(s => s[0] === open).length >= 15", arg=opening)
            frames = page.evaluate("() => { cancelAnimationFrame(frame); return samples }")
            changed = [f for f in frames if f[0] == opening]
            assert frames[-len(changed):] == changed
            assert all(f == changed[-1] for f in changed), (width, opening, changed)
            assert all((span is None or span == count) and overflow <= 1
                       for *_, count, span, overflow in changed), changed

    # On resize, the old sheet top must not determine the newly docked panel height.
    page.set_viewport_size({"width": 959, "height": 850})
    title.click()
    expect(panel).to_have_css("position", "fixed")
    page.set_viewport_size({"width": 960, "height": 850})
    expect(panel).to_have_css("position", "sticky")
    assert panel.evaluate("e => e.getBoundingClientRect().bottom <= innerHeight")
    panel.get_by_role("button", name="Close details").click()
    expect(panel).to_have_count(0)


def test_jobs_panel_geometry_and_no_dead_band(apps, pages):
    """UX-JOBS-001 and 08 §5: P = clamp(440, round8(0.38 × M), 880); the list's cells fill the table, panel open or closed."""
    app = apps()
    page = pages(app)
    app.open(page)
    _nav(page, "Jobs").click()
    table = page.get_by_role("table", name="To review")
    expect(table).to_be_visible()
    for width in (1000, 1280, 1340, 1600, 1920, 2560):
        page.set_viewport_size({"width": width, "height": 900})
        for open_panel in (False, True):
            if open_panel:
                table.get_by_role("row").filter(has_text=TITLE).locator("button.job-title").click()
                expect(page.locator(".quick-view")).to_be_visible()
                page.wait_for_timeout(250)
            m = page.evaluate("""() => {
              const t = document.querySelector('table[aria-label="To review"]');
              const tr = t.getBoundingClientRect();
              const heads = [...t.querySelectorAll('thead th')].filter(th => th.getBoundingClientRect().width > 0);
              const used = heads.reduce((sum, th) => sum + th.getBoundingClientRect().width, 0);
              const group = t.querySelector('tbody tr.job-group td');
              const panel = document.querySelector('.quick-view');
              const nav = document.querySelector('.sidenav').getBoundingClientRect().width;
              return { table: tr.width, used, group: group ? group.getBoundingClientRect().width : null,
                       panel: panel ? panel.getBoundingClientRect().width : 0, nav, scroll: document.querySelector('.content').scrollWidth - document.querySelector('.content').clientWidth };
            }""")
            assert abs(m["table"] - m["used"]) < 2, (width, open_panel, m)  # no dead band
            if m["group"] is not None:
                assert abs(m["group"] - m["table"]) < 2, (width, open_panel, m)
            assert m["scroll"] <= 1, (width, open_panel, m)  # no sideways scroll
            if open_panel:
                assert m["nav"] == (56 if width < 1600 else 232), (width, m)
                expected = min(880, max(440, round(0.38 * (width - m["nav"]) / 8) * 8))
                assert abs(m["panel"] - expected) <= 1, (width, expected, m)
                page.keyboard.press("Escape")
                expect(page.locator(".quick-view")).to_have_count(0)


def test_interested_is_a_decision_with_its_own_view(apps, pages):
    app = apps()
    page = pages(app)
    app.open(page)
    _nav(page, "Jobs").click()
    row = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE)
    row.hover()
    with page.expect_response(_response("jobs", "PATCH")) as saved:
        row.get_by_role("button", name=f"Interested, {TITLE}").click()
    assert saved.value.ok and saved.value.json()["status"] == "Interested"
    expect(page.get_by_text(re.compile(r"Press P to prepare it now"))).to_be_visible()
    expect(row.locator(".status-badge", has_text="Interested")).to_be_visible()  # stays in place this visit
    _nav(page, "Applications").click()  # Interested jobs wait in Applications (R5d)
    _apps_tab(page, "Interested").click()
    interested = page.get_by_role("table", name="Interested").get_by_role("row").filter(has_text=TITLE)
    expect(interested).to_be_visible()
    interested.focus()
    with page.expect_response(_response("jobs", "PATCH")) as back:
        page.keyboard.press("u")
    assert back.value.ok and back.value.json()["status"] == "New"


def test_applications_remembers_list_or_board_and_prepares_interested(apps, pages):
    """A4 and 08 §6: List first, then the last of List and Board; Interested jobs wait here until applied."""
    app = apps()
    page = pages(app)
    app.open(page)
    _nav(page, "Applications").click()
    expect(_apps_tab(page, "List")).to_have_attribute("aria-current", "page")
    _apps_tab(page, "Board").click()
    _nav(page, "Jobs").click()
    _nav(page, "Applications").click()
    expect(_apps_tab(page, "Board")).to_have_attribute("aria-current", "page")
    _apps_tab(page, "List").click()

    _nav(page, "Jobs").click()
    row = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE)
    row.hover()
    with page.expect_response(_response("jobs", "PATCH")):
        row.get_by_role("button", name=f"Interested, {TITLE}").click()
    expect(page.get_by_text(re.compile(r"Press P to prepare it now"))).to_be_visible()
    page.keyboard.press("p")  # Prepare now, while the message shows
    expect(page).to_have_url(re.compile(r"#/applications\?.*group=interested"))
    expect(_apps_tab(page, "Interested")).to_have_attribute("aria-current", "page")
    prepared = page.get_by_role("table", name="Interested").get_by_role("row").filter(has_text=TITLE)
    expect(prepared).to_be_visible()
    panel = page.locator(".quick-view")  # Prepare now opens the job beside the list
    expect(panel).to_be_visible()
    with page.expect_response(_response("jobs", "PATCH")) as applied:
        panel.get_by_role("button", name=f"Applied, {TITLE}").click()
    assert applied.value.ok and applied.value.json()["status"] == "Applied" and applied.value.json()["applied"]
    expect(panel.get_by_label("Applied on")).to_be_visible()  # D2: the date is editable once applied


# ---------------------------------------------------------------- Phase 2 P0 (accessibility and motion)
_IN_MODAL = """() => { const ds = [...document.querySelectorAll('[role=dialog][aria-modal=true],[role=alertdialog][aria-modal=true]')];
  const d = ds[ds.length - 1]; return { open: !!d, inside: !!d && d.contains(document.activeElement),
    name: d ? (document.getElementById(d.getAttribute('aria-labelledby') || '')?.textContent || '').trim() : null }; }"""


def _contained(page, presses=25):
    """Tab and Shift+Tab never leave the top dialog: indexes of any press that did."""
    out = []
    for key in ("Tab", "Shift+Tab"):
        for i in range(presses):
            page.keyboard.press(key)
            if not page.evaluate(_IN_MODAL)["inside"]:
                out.append((key, i))
    return out


def _ai_asks_first(page, sent):
    """A fictional active AI that has not been agreed to; any write is answered here, so nothing is consented or sent."""
    status = {"key_set": True, "provider": "anthropic", "used": 0, "limit": 0, "model": "fixture-model", "score_new_matches": False,
              "resume_tex": "", "resume_tex_found": False, "latex": None, "rules_found": False, "unscored": 0, "scoring": False,
              "consented": None, "automatic_consent": None, "remote_host": None}

    def handle(route):
        request = route.request
        path = urlsplit(request.url).path
        if request.method != "GET" and (path.startswith("/api/ai") or path.startswith("/api/outreach") or "/fit" in path):
            sent.append(path)
            return route.fulfill(status=403, json={"detail": "blocked in this test"})
        if path == "/api/ai":
            return route.fulfill(json=status)
        return route.fallback()
    page.route("**/api/**", handle)


def test_report_a_problem_keeps_focus_inside_and_returns_it(apps, pages):
    """P0-1: Tab and Shift+Tab stay in the dialog, the page behind can't be used, Escape and Cancel give focus back."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    help_button = page.get_by_role("button", name="Help")
    for close in ("Escape", "Cancel"):
        help_button.click()
        page.get_by_role("menuitem", name="Report a problem").click()
        dialog = page.get_by_role("dialog", name="Report a problem")
        expect(dialog).to_be_visible()
        expect(dialog.get_by_label("In a few words")).to_be_focused()
        assert _contained(page) == []
        page.keyboard.press("/")  # the Jobs search shortcut does nothing behind a dialog
        assert page.evaluate(_IN_MODAL)["inside"]
        hit = page.evaluate("""() => { const r = document.querySelector('.sidenav .nav-item').getBoundingClientRect();
          return !!document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest('.sidenav'); }""")
        assert not hit, "the sidebar can still be clicked behind the dialog"
        if close == "Escape":
            page.keyboard.press("Escape")
        else:
            dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).to_be_hidden()
        expect(help_button).to_be_focused()


def test_ai_consent_question_is_contained_and_never_agrees_by_itself(apps, pages):
    """P0-1: the consent question is an alert dialog that starts on Not now, keeps focus, nests over Message, and
    Escape closes only the top dialog. Nothing is agreed or sent."""
    app = apps()
    page = pages(app, (1340, 880))
    sent = []
    _ai_asks_first(page, sent)
    app.open(page)
    row = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE)
    row.get_by_role("button", name=TITLE, exact=True).click()
    panel = page.locator(".quick-view")
    score = panel.get_by_role("button", name="Score my fit")
    score.click()
    question = page.get_by_role("alertdialog", name=re.compile("Before anything goes to"))
    expect(question).to_be_visible()
    expect(question.get_by_role("button", name="Not now")).to_be_focused()
    assert _contained(page) == []
    page.keyboard.press("Escape")
    expect(question).to_be_hidden()
    expect(score).to_be_focused()
    score.click()
    expect(question).to_be_visible()
    question.get_by_role("button", name="Not now").click()
    expect(question).to_be_hidden()
    expect(score).to_be_focused()
    assert sent == []


_NOTE_ON_TOP = """() => { const t = document.querySelector('.toast'); const r = t.getBoundingClientRect();
  return [0.1, 0.5, 0.9].every((x) => t.contains(document.elementFromPoint(r.left + r.width * x, r.top + r.height / 2)))
    && r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight; }"""


def _message_dialog(page):
    """The Message dialog on the first fixture job, with one person added, as #63 was reported."""
    row = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE)
    row.get_by_role("button", name=TITLE, exact=True).click()
    page.locator(".quick-view").get_by_role("button", name="Message", exact=True).click()
    dialog = page.get_by_role("dialog", name=re.compile("^Message "))
    expect(dialog.get_by_text("Pat Lee")).to_be_visible()
    return dialog


@pytest.mark.parametrize("size,scheme", [((1366, 800), "light"), ((390, 844), "dark")])
def test_message_dialog_shows_its_own_failures_and_notes_stay_on_top(apps, pages, size, scheme):
    """#63: a failure in the Message dialog is shown beside the button, once, and what you typed stays. A note that
    does appear while a dialog is open sits above it, can be dismissed, and leaves the dialog and its focus alone."""
    app = apps()
    app.api("jobs/recruiter/person", "POST", json={"key": KEY, "name": "Pat Lee", "position": "Recruiter", "email": "pat@example.invalid"})
    page = pages(app, size)
    page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', { value: { writeText: () => Promise.reject(new Error('no')) } });""")
    reason = "No Anthropic key yet. Add one in Settings, Connections."
    page.route("**/api/outreach/draft", lambda r: r.fulfill(status=400, json={"detail": reason}))
    page.route("**/api/jobs/recruiter/person", lambda r: r.fulfill(status=400, json={"detail": "That address is not valid."}))
    app.open(page)
    dialog = _message_dialog(page)

    # the failure is inside the dialog, under the button, announced once, and the button can be pressed again
    write = dialog.get_by_role("button", name="Write it myself")
    write.click()
    alert = dialog.get_by_role("alert")
    expect(alert).to_have_text(reason)
    expect(page.locator(".toast")).to_have_count(0)
    assert page.get_by_role("alert").count() == 1
    gap = alert.bounding_box()["y"] - (write.bounding_box()["y"] + write.bounding_box()["height"])
    assert 0 <= gap < 60, f"the reason is {gap}px from its button"
    expect(write).to_be_enabled()
    inside = """() => document.querySelector('.modal.message').contains(document.activeElement)"""
    for key in ["Tab"] * 12 + ["Shift+Tab"] * 12:
        page.keyboard.press(key)
        assert page.evaluate(inside), f"{key} left the Message dialog"

    # a failed add keeps the name you typed, and replaces the first reason instead of adding to it
    dialog.get_by_role("button", name="Work out their email from their name").click()
    dialog.get_by_label("Name", exact=True).fill("Sam Roe")
    dialog.get_by_label("Email", exact=True).fill("sam@example.invalid")
    dialog.get_by_role("button", name="Add Sam").click()
    expect(dialog.get_by_role("alert")).to_have_text("That address is not valid.")
    expect(dialog.get_by_label("Name", exact=True)).to_have_value("Sam Roe")

    # a note about something else, over the dialog
    dialog.get_by_role("button", name="Copy Pat Lee's email").click()
    note = page.locator(".toast").filter(has_text="Copying didn't work")
    expect(note).to_be_visible()
    assert page.evaluate(_NOTE_ON_TOP), "the note is behind the dialog"
    note.get_by_role("button", name="Dismiss").click()
    expect(note).to_be_hidden()
    expect(dialog).to_be_visible()
    page.keyboard.press("Tab")
    assert page.evaluate(inside)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(page.locator(".quick-view")).to_be_visible()  # Escape closed the top layer only


def test_notes_stay_above_nested_and_library_dialogs(apps, pages):
    """#63: the same for a question on top of the Message dialog, and for the ui/ dialogs, which open in a portal of their own."""
    app = apps()
    app.api("jobs/recruiter/person", "POST", json={"key": KEY, "name": "Pat Lee", "position": "Recruiter", "email": "pat@example.invalid"})
    page = pages(app, (1340, 880))
    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', { value: { writeText: () => Promise.reject(new Error('no')) } });""")
    page.route("**/api/jobs/recruiter?*", lambda r: r.fulfill(json={**r.fetch().json(), "writer": True}))
    page.route("**/api/outreach/drafts/*/open", lambda r: r.fulfill(json={"ok": True}))
    sent = []
    _ai_asks_first(page, sent)
    app.open(page)
    dialog = _message_dialog(page)
    dialog.get_by_role("button", name="Copy Pat Lee's email").click()
    note = page.locator(".toast")
    expect(note).to_be_visible()
    dialog.get_by_role("button", name="Write with Claude").click()
    question = page.get_by_role("alertdialog", name=re.compile("Before anything goes to"))
    expect(question).to_be_visible()
    assert page.evaluate(_NOTE_ON_TOP), "the note is behind the nested question"
    note.get_by_role("button", name="Dismiss").click()
    expect(question).to_be_visible()
    question.get_by_role("button", name="Not now").click()
    expect(question).to_be_hidden()
    expect(dialog).to_be_visible()
    assert sent == []

    # "Did you send it?" is a ui/ dialog, and "Opened in your mail app" shows at the same moment
    page.unroute("**/api/**")
    page.route("**/api/outreach/drafts/*/open", lambda r: r.fulfill(json={"ok": True}))
    dialog.get_by_role("button", name="Write it myself").click()
    dialog.get_by_role("button", name="Open in mail app").click()
    asked = page.get_by_role("dialog", name="Did you send it?")
    expect(asked).to_be_visible()
    expect(note).to_contain_text("Opened in your mail app")
    assert page.evaluate(_NOTE_ON_TOP), "the note is behind the ui/ dialog"
    note.get_by_role("button", name="Dismiss").click()
    expect(asked).to_be_visible()
    asked.get_by_role("button", name="Not yet").click()
    expect(asked).to_be_hidden()
    expect(dialog).to_be_visible()


def test_reduced_motion_jumps_without_animation(apps, pages):
    """P0-2: with reduced motion, a programmatic jump has no in-between scroll positions; without it, it may glide."""
    app = apps()
    page = pages(app, (1340, 640))
    app.open(page)
    trace = """async () => { const c = document.querySelector('.content'); const before = c.scrollTop; const seen = [];
      document.querySelector('.settings-rail[aria-label="Sections in Search setup"] .settings-rail-item:last-child').click();
      for (let i = 0; i < 40; i++) { await new Promise(r => requestAnimationFrame(r)); seen.push(Math.round(c.scrollTop)); }
      const end = seen[seen.length - 1]; return { moved: end !== before, between: new Set(seen.filter(v => v !== before && v !== end)).size }; }"""
    for reduce, expect_between in (("reduce", False), ("no-preference", True)):
        page.emulate_media(reduced_motion=reduce)  # changed while the app is open: read at the moment of the jump
        _nav(page, "Search setup").click()
        expect(page.get_by_role("textbox", name="Job titles", exact=True)).to_be_visible()
        expect(page.locator("#order-extras")).to_be_visible()
        expect(page.get_by_role("button", name="More matching options", exact=True)).to_be_visible()
        # The resume has an answer of its own. Coming during the jump, it makes the page 40 px taller, and the browser
        # moves the scroll position along so that you stay where you are: one step, and not an animation.
        expect(page.locator(".resume-now").first).to_have_text(re.compile(r"\S"))
        # The rail renders before the settings data. Stabilize the loaded layout and
        # reset instantly so late content/scroll anchoring isn't mistaken for animation.
        page.evaluate("""async () => {
            await document.fonts.ready;
            const c = document.querySelector('.content');
            c.scrollTo({top: 0, behavior: 'instant'});
            let previous = '', stable = 0;
            for (let i = 0; i < 120 && stable < 5; i++) {
                await new Promise(r => requestAnimationFrame(r));
                const target = document.querySelector('#order-extras').getBoundingClientRect();
                const now = [c.scrollHeight, c.scrollTop, target.top, target.height].join(',');
                stable = now === previous ? stable + 1 : 0;
                previous = now;
            }
            if (stable < 5 || c.scrollTop !== 0) throw new Error('Settings layout did not settle at the top');
        }""")
        result = page.evaluate(trace)
        assert result["moved"], result
        assert (result["between"] > 0) == expect_between, (reduce, result)
    # Companies › Edit asked for a smooth jump outright; under reduced motion it now lands at once
    page.emulate_media(reduced_motion="reduce")
    _nav(page, "Companies").click()
    page.locator("table.data tbody tr[tabindex]").first.click()
    edit = page.get_by_role("button", name="Edit", exact=True)
    edit.wait_for()
    page.evaluate("document.querySelector('.content').scrollTo(0, 0)")
    jump = page.evaluate("""async () => { const c = document.querySelector('.content'); const before = c.scrollTop; const seen = [];
      [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Edit').click();
      for (let i = 0; i < 40; i++) { await new Promise(r => requestAnimationFrame(r)); seen.push(Math.round(c.scrollTop)); }
      const end = seen[seen.length - 1]; return { moved: end !== before, between: new Set(seen.filter(v => v !== before && v !== end)).size }; }""")
    assert jump["moved"] and jump["between"] == 0, jump


def test_toasts_and_save_bar_centre_on_the_page_with_the_rail(apps, pages):
    """P0-3: one navigation width drives the toast and the Settings save bar, with the full sidebar and with icons only."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    centres = """() => { const c = document.querySelector('.content').getBoundingClientRect(); const mid = (r) => r && Math.round(r.left + r.width / 2);
      return { content: mid(c), toast: mid(document.querySelector('.toast')?.getBoundingClientRect()), save: mid(document.querySelector('.save-bar')?.getBoundingClientRect()) }; }"""
    for rail in (False, True):
        if rail:
            page.get_by_role("button", name="Icons only").click()
            expect(page.locator(".shell.is-rail")).to_have_count(1)
        _nav(page, "Jobs").click()
        first = page.locator('table[aria-label="To review"] tbody tr[tabindex]').first
        first.focus()
        with page.expect_response(_response("jobs", "PATCH")):
            page.keyboard.press("s")
        toast = page.locator(".toast").filter(has_text="Skipped").last
        expect(toast).to_be_visible()
        box, content = toast.bounding_box(), page.evaluate(centres)["content"]
        assert abs(box["x"] + box["width"] / 2 - content) <= 2, (rail, box, content)
        with page.expect_response(_response("jobs", "PATCH")):
            toast.get_by_role("button", name="Undo").click()
        _nav(page, "Search setup").click()
        combo = page.get_by_role("textbox", name="Job titles", exact=True)
        combo.fill("Fixture developer")
        combo.press("Enter")
        expect(page.locator(".save-bar")).to_be_visible()
        at = page.evaluate(centres)
        assert abs(at["save"] - at["content"]) <= 2, (rail, at)
        page.locator(".save-bar").get_by_role("button", name=re.compile("Discard|Undo|Cancel")).first.click()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_closed_and_decided_rows_stay_readable(apps, pages, theme):
    """P0-5: closed and just-decided rows are quieter through colour and words, never opacity, and keep 4.5:1."""
    app = apps()
    page = pages(app, (1600, 900))
    page.emulate_media(color_scheme=theme)
    app.open(page)
    readable = """(cls) => { const parse = (c) => { const p = c.match(/[\\d.]+/g).map(Number);
        return c.startsWith('color(') ? p.map((v, i) => (i < 3 ? v * 255 : v)) : p; };  // color(srgb 0-1 ...) from color-mix
      const lum = ([r, g, b]) => [r, g, b].map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
      const bg = (el) => { for (let e = el; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor; const p = parse(c); if (p.length < 4 || p[3] === 1) return p; } return [255, 255, 255]; };
      const rows = [...document.querySelectorAll('table.data tbody tr.' + cls)]; let worst = Infinity, faded = 0;
      for (const tr of rows) for (const el of tr.querySelectorAll('.cell-main, .cell-sub, .job-title, .row-state')) {
        if (el.closest('.col-decide') || !el.textContent.trim()) continue;
        for (let e = el; e && e !== tr.parentElement; e = e.parentElement) if (Number(getComputedStyle(e).opacity) < 1) faded++;
        const a = lum(parse(getComputedStyle(el).color)), b = lum(bg(el)); worst = Math.min(worst, (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)); }
      return { rows: rows.length, worst, faded }; }"""
    first = page.locator('table[aria-label="To review"] tbody tr[tabindex]').first
    first.focus()
    with page.expect_response(_response("jobs", "PATCH")):
        page.keyboard.press("s")  # decided in this visit: the row stays where it was
    page.mouse.move(5, 5)
    decided = page.evaluate(readable, "is-decided")
    assert decided["rows"] == 1 and decided["faded"] == 0 and decided["worst"] >= 4.5, decided
    _open_applied(page)
    closed_row = page.get_by_role("table", name="Applied jobs").get_by_role("row").filter(has_text=CLOSED)
    expect(closed_row.locator(".row-state")).to_have_text("Closed")
    closed = page.evaluate(readable, "is-closed")
    assert closed["rows"] >= 1 and closed["faded"] == 0 and closed["worst"] >= 4.5, closed


# ---------------------------------------------------------------- Phase 2 UX (goal-first setup, one Settings list)
def test_search_setup_puts_needed_choices_first(apps, pages):
    """Titles and places come first and say they are needed; the resume and finer rules follow, closed by default."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    _nav(page, "Search setup").click()
    forms = page.locator(".settings-forms")
    expect(forms.locator("#sec-resume")).to_be_visible()
    headings = forms.locator(":scope > section > h2").all_inner_texts()
    assert [h.split("\n")[0].replace("Needed", "").replace("Optional", "").strip() for h in headings[:3]] == [
        "What you are looking for", "Where you can work", "Your resume and skills"], headings
    expect(forms.locator("#sec-jobs .need-tag")).to_have_text("Needed")
    expect(forms.locator("#sec-places .need-tag")).to_have_text("Needed")
    expect(forms.locator("#sec-resume .need-tag")).to_have_text("Optional")
    tops = page.evaluate("() => ['sec-jobs', 'sec-places', 'sec-resume'].map(id => document.getElementById(id).getBoundingClientRect().top)")
    assert tops == sorted(tops), tops
    assert tops[0] < 880, "the job titles start on the first screen"
    extras = page.locator("#order-extras")
    expect(extras).not_to_have_attribute("open", "")
    # each place shows its words as one line; the chips open on request and close again
    card = page.locator(".region-card").first
    expect(card.locator(".region-summary")).to_contain_text("words:")
    toggle = card.get_by_role("button", name="Edit words")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    expect(card.get_by_role("button", name="Done")).to_have_attribute("aria-expanded", "true")
    expect(card.locator("[data-slot='combobox-chips'], .list-field").first).to_be_visible()
    # the section list follows the scroll, and a pick puts focus on the section heading
    page.locator(".content").evaluate("e => e.scrollTop = e.scrollHeight")
    expect(page.locator(".settings-rail-item[aria-current='true']")).to_have_text("More matching options")
    page.locator(".settings-rail-item", has_text="Places").click()
    expect(page.locator("#sec-places")).to_be_focused()
    expect(page.locator(".settings-rail-item[aria-current='true']")).to_have_text("Places")


def test_settings_is_one_grouped_list(apps, pages):
    """Option B: Settings opens on Connections, one list names every category, and only the open one lists sections."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    _nav(page, "Settings").click()
    nav = page.get_by_role("navigation", name="Settings")
    expect(nav.get_by_role("link")).to_have_count(7)
    expect(nav.get_by_role("link", name=re.compile("^Connections"))).to_have_attribute("aria-current", "page")
    expect(page.locator(".page-head [role='tablist'], .settings-tabs")).to_have_count(0)
    expect(nav.get_by_role("list", name="Sections in Connections")).to_be_visible()
    nav.get_by_role("link", name=re.compile("^Runs and alerts")).click()
    expect(page).to_have_url(re.compile(r"tab=runs"))
    expect(nav.get_by_role("link", name=re.compile("^Runs and alerts"))).to_have_attribute("aria-current", "page")
    expect(nav.get_by_role("list", name="Sections in Connections")).to_have_count(0)
    # searching shows where the hits are, per category
    page.get_by_label("Search settings").fill("ntfy")
    expect(nav.get_by_role("link", name=re.compile(r"^Runs and alerts\s*\d+ matching"))).to_be_visible()
    page.get_by_label("Search settings").fill("")
    # narrow: one wrapped row of categories, no section list that could scroll away with focus on it
    page.set_viewport_size({"width": 1000, "height": 700})
    expect(nav.locator(".settings-nav-sections")).to_be_hidden()
    expect(nav.get_by_role("link", name=re.compile("^Updates"))).to_be_in_viewport()


def test_suggest_support_and_update_check_are_one_press_away(apps, pages):
    """Suggest a feature and Support Pathfinder sit in the sidebar foot; Check for updates in Help asks GitHub again."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    foot = page.get_by_role("navigation", name="System")
    support = foot.get_by_role("link", name=re.compile("^Support Pathfinder"))
    expect(support).to_have_attribute("href", re.compile("^https://github.com/sponsors/"))
    suggest = foot.get_by_role("button", name="Suggest a feature")
    suggest.click()
    dialog = page.get_by_role("dialog", name="Suggest a feature")
    expect(dialog.get_by_label("The idea, in a few words")).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(suggest).to_be_focused()
    _nav(page, "Help").click()
    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/update" and "force=true" in r.url):
        page.get_by_role("menuitem", name="Check for updates").click()
    expect(page.get_by_role("heading", name="Updates", exact=True)).to_be_visible()
    expect(page.get_by_text("You have the latest version.")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    for item in foot.locator(".nav-item").all():  # the foot wraps on a phone instead of running past the edge
        box = item.bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= 390, (item.inner_text(), box)


def test_keyboard_shortcuts_from_help_and_question_mark(apps, pages):
    """The keys that exist are listed in one dialog, from Help or with ?, never while typing."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    help_button = page.get_by_role("button", name="Help")
    help_button.click()
    page.get_by_role("menuitem", name=re.compile("Keyboard shortcuts")).click()
    dialog = page.get_by_role("dialog", name="Keyboard shortcuts")
    expect(dialog).to_be_visible()
    for key in ("Interested", "Applied", "Skip", "Undo the last decision"):
        expect(dialog.get_by_text(re.compile(key)).first).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(help_button).to_be_focused()
    search = page.get_by_placeholder("Title, company, place or stack")
    search.click()
    page.keyboard.type("?")
    expect(dialog).to_be_hidden()
    expect(search).to_have_value("?")
    search.fill("")
    page.locator('table[aria-label="To review"] tbody tr[tabindex]').first.focus()
    page.keyboard.press("?")
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")


def test_jobs_panel_puts_the_decision_first(apps, pages):
    """While a job waits for a decision the footer is the decision; the facts that decide come before the bookkeeping."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    row = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE)
    row.get_by_role("button", name=TITLE, exact=True).click()
    panel = page.locator(".quick-view")
    expect(panel.get_by_role("button", name="Interested")).to_be_visible()
    expect(panel.locator(".sheet-foot").get_by_role("button", name="Tailor resume")).to_have_count(0)
    expect(panel.get_by_label(f"Outreach for {TITLE}")).to_have_count(0)
    about = panel.get_by_role("region", name="About the job")
    expect(about.locator("dt").first).to_have_text("Pay")
    more = about.locator("details.more-facts")
    expect(more).not_to_have_attribute("open", "")
    more.locator("summary").click()
    expect(more.get_by_text("Board", exact=True)).to_be_visible()
    fit = panel.locator(".fit-unset")
    expect(fit).to_contain_text("Add an AI")
    expect(fit.get_by_role("button", name="Set up in Settings")).to_be_visible()


def test_empty_views_say_what_belongs_there(apps, pages):
    """An empty decision list explains how jobs get there and links back to To review, not to Run now."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    _tab(page, "Skipped").click()
    expect(page.get_by_text("Nothing skipped", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Open To review")).to_be_visible()
    expect(page.get_by_role("button", name="Run now", exact=True).locator("visible=true")).to_have_count(1)  # only the top bar's
    _nav(page, "Applications").click()
    _apps_tab(page, "Interested").click()
    expect(page.get_by_text("Nothing marked Interested", exact=True)).to_be_visible()
    page.get_by_role("button", name="Open To review").click()
    expect(page.get_by_role("heading", level=1, name="Jobs")).to_be_visible()


@pytest.mark.parametrize("size", ["phone", "desktop"])
def test_list_field_entry_width_and_tag_alignment(apps, pages, size):
    """A growing list never takes width from the entry row; add/remove keep existing list semantics."""
    app = apps()
    page = pages(app, SIZES[size])
    app.open(page)
    _nav(page, "Search setup").click()
    field = page.locator(".list-field").filter(has=page.get_by_role("button", name="Copy Job titles", exact=True))
    titles = field.get_by_role("textbox", name="Job titles", exact=True)
    add = field.get_by_role("button", name="Add to Job titles", exact=True)
    tags = field.locator(".list-field-tag")

    field.get_by_role("button", name="Edit as text", exact=True).click()
    # Base UI's enclosing FieldLabel can supply the accessible name of the
    # replacement textarea. Scope to the actual textarea in this list field.
    editor = field.locator('textarea[data-slot="textarea"]')
    expect(editor).to_be_visible()
    expect(editor).not_to_have_value("")
    editor.fill("")
    field.get_by_role("button", name="Done", exact=True).click()
    expect(titles).to_be_visible()
    expect(tags).to_have_count(0)
    expect(add).to_be_disabled()

    def geometry():
        return titles.evaluate("""el => {
            const input = el.getBoundingClientRect();
            const editor = el.closest('.list-field-editor').getBoundingClientRect();
            return {width: input.width, x: input.left - editor.left, y: input.top - editor.top};
        }""")

    baseline = geometry()
    assert baseline["width"] > 80, baseline
    for previous, count in ((0, 1), (1, 10), (10, 30), (30, 100)):
        titles.fill(", ".join(f"Fixture title {i}" for i in range(previous, count)))
        if count == 1:
            titles.press("Enter")
        else:
            add.click()
        expect(tags).to_have_count(count)
        expect(titles).to_have_value("")
        expect(titles).to_be_focused()
        for dimension, expected in baseline.items():
            assert abs(geometry()[dimension] - expected) <= 1, (size, count, dimension, geometry(), baseline)

    titles.fill("fixture title 0")
    add.click()
    expect(tags).to_have_count(100)  # case-insensitive duplicate
    titles.evaluate("""el => {
        const data = new DataTransfer();
        data.setData('text/plain', '"Toronto, Ontario", Fixture pasted');
        el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true}));
    }""")
    expect(tags).to_have_count(102)
    expect(field.get_by_role("button", name="Remove Toronto, Ontario", exact=True)).to_be_visible()

    long_title = "Long" * 80
    titles.fill(long_title)
    add.click()
    expect(tags).to_have_count(103)
    layout = field.locator(".list-field-tags").evaluate("""list => {
        const bounds = list.getBoundingClientRect();
        const center = el => { const r = el.getBoundingClientRect(); return r.top + r.height / 2; };
        return [...list.querySelectorAll('.list-field-tag')].every(tag => {
            const r = tag.getBoundingClientRect();
            const label = tag.querySelector('.list-field-tag-label');
            const remove = tag.querySelector('.list-field-tag-remove');
            const icon = remove.querySelector('svg');
            return r.right <= bounds.right + 1 && r.left >= bounds.left - 1
                && Math.abs(center(label) - center(remove)) <= 1
                && Math.abs(center(icon) - center(remove)) <= 1;
        });
    }""")
    assert layout, (size, "tag overflow or misaligned remove icon")

    for name in ("Fixture title 0", "Fixture title 50", long_title):
        field.get_by_role("button", name=f"Remove {name}", exact=True).click()
        expect(field.get_by_role("button", name=f"Remove {name}", exact=True)).to_have_count(0)
    expect(tags).to_have_count(100)
    expect(field.get_by_role("button", name="Remove Fixture title 51", exact=True)).to_be_visible()

    # Clicking Add must not race the input's existing commit-on-blur behavior.
    titles.fill("Fixture last")
    add.click()
    expect(tags).to_have_count(101)
    expect(field.get_by_role("button", name="Remove Fixture last", exact=True)).to_have_count(1)
    titles.fill("Fixture blur")
    field.get_by_role("button", name="Copy Job titles", exact=True).focus()
    expect(field.get_by_role("button", name="Remove Fixture blur", exact=True)).to_have_count(1)

    expect(page.get_by_role("region", name="Unsaved changes")).to_be_visible()
    page.get_by_role("button", name="Discard", exact=True).click()
    expect(field.get_by_role("button", name="Remove Fixture last", exact=True)).to_have_count(0)


def test_settings_deep_links_open_their_section(apps, pages):
    """A2: ?tab=&section= opens and focuses a section; legacy links still work; unknown values fall back safely."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    nav = page.get_by_role("navigation", name="Settings")
    page.evaluate("h => { location.hash = h }", "#/settings?tab=connections&section=keys")
    expect(page.locator("#sec-keys")).to_be_focused()
    expect(nav.get_by_role("link", name=re.compile("^Connections"))).to_have_attribute("aria-current", "page")
    page.evaluate("h => { location.hash = h }", "#/settings?tab=keys")  # the old Keys tab
    expect(page).to_have_url(re.compile(r"tab=connections"))
    expect(page.locator("#sec-keys")).to_be_focused()
    page.evaluate("h => { location.hash = h }", "#/settings?section=runs")  # legacy: section names a category
    expect(nav.get_by_role("link", name=re.compile("^Runs and alerts"))).to_have_attribute("aria-current", "page")
    page.evaluate("h => { location.hash = h }", "#/settings?tab=nonsense&section=also-nonsense")
    expect(nav.get_by_role("link", name=re.compile("^Connections"))).to_have_attribute("aria-current", "page")
    expect(page.locator("#sec-status")).to_be_visible()
    page.evaluate("h => { location.hash = h }", "#/settings?section=sec-alerts")  # a section alone finds its category
    expect(nav.get_by_role("link", name=re.compile("^Runs and alerts"))).to_have_attribute("aria-current", "page")
    expect(page.locator("#sec-alerts")).to_be_focused()
    page.evaluate("h => { location.hash = h }", "#/settings?tab=runs&section=sec-advanced")
    expect(page.locator("#sec-advanced")).to_be_focused()
    expect(nav.get_by_role("button", name="Posting storage")).to_be_visible()
    page.evaluate("h => { location.hash = h }", "#/settings?tab=advanced")  # the settings file keeps its own category
    expect(page.locator("#sec-settings-file")).to_be_visible()
    page.evaluate("h => { location.hash = h }", "#/settings?section=sec-alerts")
    expect(page.locator("#sec-alerts")).to_be_focused()
    page.evaluate("h => { location.hash = h }", "#/setup?section=order-extras")  # a closed group opens
    expect(page.locator("#order-extras")).to_have_attribute("open", "")
    expect(page.locator("#order-extras > summary")).to_be_focused()
    page.go_back()
    expect(nav.get_by_role("link", name=re.compile("^Runs and alerts"))).to_have_attribute("aria-current", "page")
    # scrolling never changes the address
    url = page.url
    page.locator(".content").evaluate("e => e.scrollTop = e.scrollHeight")
    page.wait_for_timeout(200)
    assert page.url == url


def test_connections_rows_say_what_is_known(apps, pages):
    """A1 and A6: one row per connection in words, Set up jumps to the keys, usage this month and the settings file."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    _nav(page, "Settings").click()
    rows = page.locator(".conn-row")
    expect(rows).to_have_count(5)
    web = rows.filter(has_text="Web search")
    expect(web.locator(".conn-state")).to_have_text("Not set up")
    expect(rows.filter(has_text="LaTeX").locator(".conn-state")).to_contain_text(re.compile("Found on this computer|Not set up"))
    web.get_by_role("button", name="Set up Web search").click()
    expect(page.locator("#sec-keys")).to_be_focused()
    expect(page.get_by_role("heading", name="Usage this month")).to_be_visible()
    expect(page.get_by_role("meter", name=re.compile("Web searches"))).to_be_visible()
    nav = page.get_by_role("navigation", name="Settings")
    nav.get_by_role("link", name=re.compile("^Advanced")).click()
    expect(page.get_by_role("heading", name="Settings file")).to_be_visible()
    expect(page.locator(".settings-forms").get_by_role("button", name="Copy TOML")).to_be_visible()
    for width in (900, 1000, 1920):
        page.set_viewport_size({"width": width, "height": 800})
        nav.get_by_role("link", name=re.compile("^Connections")).click()
        assert page.locator(".conn-row").first.evaluate("e => e.scrollWidth <= e.clientWidth + 1"), width


def _many_applications(page, count=20):
    """Fictional applications for ordering and lane tests: the fixture's one application, copied with new keys."""
    def jobs(route):
        resp = route.fetch()
        body = resp.json()
        rows = body if isinstance(body, list) else body.get("jobs", [])
        base = next(j for j in rows if j.get("title") == CLOSED)
        made = []
        for i in range(count):
            j = dict(base, key=f"fixture-app-{i:02d}", title=f"Fixture application {i:02d}", company=f"Fixture Co {i % 7}",
                     status="Applied", open=True, applied=f"2026-11-{(i % 27) + 1:02d}T12:00:00Z")
            made.append(j)
        rows.extend(made)
        return route.fulfill(response=resp, json=body)

    def pipeline(route):
        resp = route.fetch()
        body = resp.json()
        body["follow_up_after_days"] = 14
        body["follow_ups"] = [{"key": "fixture-app-03", "company": "Fixture Co 3", "title": "Fixture application 03", "kind": "application", "days": 20},
                              {"key": "fixture-app-07", "company": "Fixture Co 0", "title": "Fixture application 07", "kind": "application", "days": 30}]
        body["waiting"] = [{"key": "fixture-app-05", "company": "Fixture Co 5", "title": "Fixture application 05", "kind": "application", "days": 10},
                           {"key": "fixture-app-09", "company": "Fixture Co 2", "title": "Fixture application 09", "kind": "application", "days": 2},
                           {"key": "fixture-app-11", "company": "Fixture Co 4", "title": "Fixture application 11", "kind": "application", "days": "bad"}]
        body["follow_up_count"] = 2
        return route.fulfill(response=resp, json=body)
    page.route("**/api/jobs", jobs)
    page.route("**/api/pipeline", pipeline)


def test_applications_next_date_order_and_board_batches(apps, pages):
    """A3: Next date puts due follow-ups first (most overdue first), then coming up (soonest first), then no date;
    a bad date is ignored. The Board shows 8 cards a lane with Show N more and Show fewer, and keeps the full count."""
    app = apps()
    page = pages(app, (1340, 880))
    _many_applications(page)
    app.open(page)
    _nav(page, "Applications").click()
    _apps_tab(page, "List").click()
    page.get_by_role("button", name="Next date").click()
    expect(page.locator("table.data tbody tr[tabindex] button.job-title").first).to_have_text("Fixture application 07")
    titles = page.locator("table.data tbody tr[tabindex] button.job-title").all_inner_texts()
    assert titles[:4] == ["Fixture application 07", "Fixture application 03", "Fixture application 05", "Fixture application 09"], titles[:6]
    groups = page.locator("table.data tbody tr.group-row, table.data tbody tr[class*='group']").all_inner_texts()
    assert any("Follow-up due" in g for g in groups) and any("Coming up" in g for g in groups) and any("No date yet" in g for g in groups), groups
    first = page.locator("table.data tbody tr[tabindex]").first
    expect(first.locator(".next-date")).to_have_text(re.compile(r"^(Email follow-up|Follow-up) due"))  # A8: said per row
    assert page.locator("table.data tbody tr[tabindex] .next-date").count() < len(titles)  # no-date rows stay quiet
    page.reload()
    expect(page.get_by_role("button", name="Next date")).to_have_attribute("aria-pressed", "true")  # remembered
    _apps_tab(page, "Board").click()
    lane = page.locator(".board-col").filter(has=page.get_by_role("heading", name="Applied", exact=True))
    expect(lane.locator(".col-head .num")).to_have_text("21")  # the fixture's own application plus 20 copies
    expect(lane.locator(".pcard")).to_have_count(8)
    expect(lane.locator(".pcard").first).to_contain_text("Fixture application 07")  # most overdue first
    lane.get_by_role("button", name=re.compile(r"^Show 8 more")).click()
    expect(lane.locator(".pcard")).to_have_count(16)
    lane.get_by_role("button", name=re.compile(r"^Show 5 more")).click()
    expect(lane.locator(".pcard")).to_have_count(21)
    expect(lane.get_by_role("button", name=re.compile(r"^Show \d+ more"))).to_have_count(0)
    lane.get_by_role("button", name="Show fewer").click()
    expect(lane.locator(".pcard")).to_have_count(8)



def test_first_run_role_groups_edit_titles_visibly(apps, pages):
    """A7: role cards add or remove their titles in the visible list, the levels switch edits Skip titles with, and
    Continue waits for at least one title and one place. Nothing is saved until you choose to."""
    app = apps(fresh=True)
    page = pages(app, (1340, 880))
    writes = []
    page.on("request", lambda r: writes.append(r.url) if r.method == "PUT" and r.url.endswith("/api/settings") else None)
    app.open(page)
    welcome = page.get_by_role("dialog", name="Set up Pathfinder")
    mobile = welcome.get_by_role("checkbox", name=re.compile("^Mobile"))
    expect(mobile).not_to_be_checked()
    mobile.check()
    titles = welcome.locator(".field-stack").filter(has_text="Your job titles")
    expect(titles).to_contain_text("React Native")
    mobile.uncheck()
    expect(titles).not_to_contain_text("React Native")
    for card in welcome.locator(".role-card input").all():
        if card.is_checked():
            card.uncheck()
    welcome.locator(".field-stack").filter(has_text="Your job titles").locator("button[aria-label^='Remove']").evaluate_all("bs => bs.forEach(b => b.click())")
    expect(welcome.get_by_role("button", name="Continue")).to_be_disabled()
    expect(welcome.get_by_text("Pick a group or add a job title to continue.")).to_be_visible()
    welcome.get_by_role("checkbox", name=re.compile("^Full stack")).check()
    expect(welcome.get_by_role("button", name="Continue")).to_be_enabled()
    levels = welcome.get_by_role("switch", name=re.compile("Leave out levels"))
    was = levels.is_checked()
    levels.click()
    expect(levels).to_be_checked(checked=not was)
    assert writes == []


def test_narrow_jobs_sheet_is_a_modal_dialog(apps, pages):
    """B1: below 960 px the Jobs details sheet traps focus (25 Tab and 25 Shift+Tab), blocks the list behind it,
    closes on Escape and gives focus back to the row; docked at 960 px and up it stays a non-modal region."""
    app = apps()
    page = pages(app, (900, 800))
    app.open(page)
    opener = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE).get_by_role("button", name=TITLE, exact=True)
    opener.click()
    sheet = page.get_by_role("dialog", name=TITLE)
    expect(sheet).to_be_visible()
    expect(sheet).to_have_attribute("aria-modal", "true")
    escapes = []
    for key in ("Tab", "Shift+Tab"):
        for i in range(25):
            page.keyboard.press(key)
            if not sheet.evaluate("el => el.contains(document.activeElement)"):
                escapes.append((key, i))
    assert escapes == [], escapes
    assert page.evaluate("() => !!document.querySelector('.sidenav').closest('[inert]') && !!document.querySelector('.jobs-main').closest('[inert]')")
    box = page.locator(".sidenav .nav-item").nth(1).bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)  # Applications, behind the sheet
    expect(page.get_by_role("heading", level=1, name="Jobs")).to_be_visible()
    expect(sheet).to_be_visible()
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
    row = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE)
    assert row.evaluate("r => r === document.activeElement || r.contains(document.activeElement)"), "focus goes back to the job's row"
    # resizing to the docked layout while open keeps focus in the panel and drops the modal state
    opener.click()
    expect(page.get_by_role("dialog", name=TITLE)).to_be_visible()
    page.set_viewport_size({"width": 1340, "height": 800})
    expect(page.get_by_role("dialog", name=TITLE)).to_have_count(0)
    panel = page.locator(".quick-view")
    expect(panel).to_have_attribute("aria-label", "Details")
    assert page.evaluate("() => !document.querySelector('[inert]')"), "nothing stays inert once docked"
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)


def test_a_late_key_answer_never_drops_focus_out_of_the_jobs_sheet(apps, pages):
    """B1: Find recruiter is another element once Pathfinder knows that no Hunter key is set up. When that answer came
    while it had focus, focus fell to the page. The AI buttons had the same problem and now wait for their answer."""
    app = apps()
    page = pages(app, (900, 800))
    held = []
    page.route("**/api/outreach/credits", held.append)
    app.open(page)
    page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE).get_by_role("button", name=TITLE, exact=True).click()
    sheet = page.get_by_role("dialog", name=TITLE)
    control = sheet.get_by_role("button", name="Find recruiter", exact=True)
    control.focus()
    expect(control).to_be_focused()
    assert held, "the answer has to be still on its way"
    for route in held:
        route.continue_()
    expect(sheet.get_by_role("button", name="Find recruiter needs a Hunter key", exact=True)).to_be_focused()
    page.keyboard.press("Tab")
    assert sheet.evaluate("el => el.contains(document.activeElement)")


def test_single_key_shortcuts_never_fire_while_typing_or_in_a_layer(apps, pages):
    """B2: S (Skip) does nothing while typing, with a menu open, inside a dialog or with a modifier; after a dialog
    closes, keyboard triage works again. No status changes until the last step."""
    app = apps()
    page = pages(app, (1340, 880))
    edits = []
    page.on("request", lambda r: edits.append(r.url) if r.method == "PATCH" and "/api/jobs" in r.url else None)
    app.open(page)
    row = page.locator('table[aria-label="To review"] tbody tr[tabindex]').first
    search = page.get_by_placeholder("Title, company, place or stack")
    search.click()
    page.keyboard.type("s")
    expect(search).to_have_value("s")
    search.fill("")
    columns = page.get_by_role("button", name="Columns")
    columns.click()
    expect(page.get_by_role("menu")).to_be_visible()
    page.keyboard.press("s")
    page.keyboard.press("Escape")
    # The menu is still mounted during its exit transition. The shortcut guard
    # intentionally blocks keys while a layer exists, even after it is hidden.
    expect(page.locator('[role="menu"]')).to_have_count(0)
    expect(columns).to_be_focused()
    row.focus()
    expect(row).to_be_focused()
    page.keyboard.press("Control+s")
    page.keyboard.press("?")
    dialog = page.get_by_role("dialog", name="Keyboard shortcuts")
    expect(dialog).to_be_visible()
    page.keyboard.press("s")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(page.locator('[aria-modal="true"]')).to_have_count(0)
    page.wait_for_timeout(200)
    assert edits == [], edits
    row.focus()
    expect(row).to_be_focused()
    with page.expect_response(_response("jobs", "PATCH")):
        page.keyboard.press("s")
    expect(page.locator(".toast").filter(has_text="Skipped")).to_be_visible()


def test_skip_link_reaches_the_list_in_one_tab(apps, pages):
    """B3: the first Tab stop is Skip to content; it moves focus to the list on Jobs and to the heading elsewhere,
    below the sticky top bar, and never changes the address."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    page.locator('table[aria-label="To review"] tbody tr[tabindex]').first.wait_for()
    page.keyboard.press("Tab")
    skip = page.get_by_role("link", name="Skip to content")
    expect(skip).to_be_focused()
    url = page.url
    page.keyboard.press("Enter")
    row = page.locator('table[aria-label="To review"] tbody tr[tabindex]').first
    expect(row).to_be_focused()
    assert page.url == url
    bar = page.locator(".topbar").bounding_box()
    assert row.bounding_box()["y"] >= bar["y"] + bar["height"] - 1
    page.keyboard.press("j")  # triage keys work straight away
    page.evaluate("h => { location.hash = h }", "#/settings")
    page.reload()
    page.get_by_role("heading", level=1, name="Settings").wait_for()
    page.keyboard.press("Tab")
    expect(skip).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", level=1, name="Settings")).to_be_focused()


_TARGETS_JS = r"""() => {
  const sel = 'button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=switch], [role=checkbox], [role=tab], [role=menuitem], [tabindex]:not([tabindex="-1"])';
  const els = [...document.querySelectorAll(sel)].filter(e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && !e.closest('[inert], .skip-link') && !(e.tagName === 'TR'); });
  const rects = els.map(e => e.getBoundingClientRect());
  const out = { total: els.length, small: 0, spacingOk: 0, inline: 0, fail: [] };
  els.forEach((e, i) => {
    const r = rects[i];
    if (r.width >= 24 && r.height >= 24) return;
    out.small++;
    // inline exception: a link or text button inside a sentence of text
    const inlineText = (e.tagName === 'A' || e.classList.contains('text-button')) && getComputedStyle(e).display.startsWith('inline') && e.parentElement && /\S/.test([...e.parentElement.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(''));
    if (inlineText) { out.inline++; return; }
    // spacing exception: a 24 px circle centred on the target touches no other target or circle
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const clear = rects.every((o, j) => { if (j === i) return true;
      const ox = Math.max(o.left, Math.min(cx, o.right)), oy = Math.max(o.top, Math.min(cy, o.bottom));
      const d = Math.hypot(cx - ox, cy - oy); const small = o.width < 24 || o.height < 24;
      const dc = Math.hypot(cx - (o.left + o.width / 2), cy - (o.top + o.height / 2));
      return d >= 12 && (!small || dc >= 24); });
    if (clear) { out.spacingOk++; return; }
    out.fail.push({ what: (e.getAttribute('aria-label') || e.textContent || e.tagName).trim().slice(0, 30), cls: (e.className || '').toString().split(' ').slice(0, 2).join('.'), w: Math.round(r.width), h: Math.round(r.height) });
  });
  return out;
}"""


def _settled(page, timeout=15000):
    """The screen at the address has rendered and stopped moving: its heading is there, nothing is loading, no
    animation or transition is running, and the layout held still for two frames. A fixed sleep measured a screen
    that a busy computer had not finished drawing."""
    page.wait_for_function("""() => {
      const main = document.querySelector('#main-content .page');
      if (!main || !main.querySelector('h1')) return false;
      if (document.querySelector('.loading, .skeleton, [aria-busy="true"]')) return false;
      return document.getAnimations().every(a => a.playState !== 'running');
    }""", timeout=timeout)
    page.evaluate("""() => new Promise(done => {
      const shot = () => [...document.querySelectorAll('button, a[href], input, select, summary')]
        .map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round).join(); }).join('|');
      let last = shot(), same = 0;
      const tick = () => { const now = shot(); same = now === last ? same + 1 : 0; last = now;
        if (same >= 2) done(); else requestAnimationFrame(tick); };
      requestAnimationFrame(tick);
    })""")


def test_pointer_targets_meet_the_24px_minimum_or_its_spacing_exception(apps, pages):
    """B4: WCAG 2.5.8 audit of every visible pointer target on the busiest screens, wide and narrow. A target under
    24 by 24 px passes only when it is inline in text or a 24 px circle on it touches no other target."""
    app = apps()
    for size in ((1340, 880), (900, 880)):
        page = pages(app, size)
        app.open(page)
        page.locator('table[aria-label="To review"] tbody tr[tabindex]').first.wait_for()
        for h in ("#/jobs", "#/setup", "#/settings?tab=connections", "#/settings?tab=runs",
                  "#/applications?view=list", "#/applications?view=board", "#/companies"):
            page.evaluate("h => { location.hash = h }", h)
            _settled(page)  # measure the finished screen, not one still loading or mid-transition
            res = page.evaluate(_TARGETS_JS)
            assert res["total"] > 5, (size, h)
            assert not res["fail"], (size, h, res["fail"][:5])


def test_counts_charts_and_the_details_panel_explain_themselves_without_hover(apps, pages):
    """B5: the open row names its panel (aria-controls), a sidebar count says what it counts on keyboard focus, and
    every column chart can show its numbers as a visible table."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    row = page.locator('table[aria-label="To review"] tbody tr[tabindex]').first
    row.click()
    panel = page.locator("#job-details")
    expect(panel).to_be_visible()
    expect(row).to_have_attribute("aria-controls", "job-details")
    assert page.locator("tr[aria-controls]").count() == 1
    jobs = page.locator(".nav-item", has_text="Jobs")
    label = jobs.get_attribute("aria-label")
    jobs.focus()
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Tab")
    tip = jobs.locator(".nav-tip")
    if "," in (label or ""):
        expect(tip).to_be_visible()
        assert tip.inner_text() in label
    page.evaluate("h => { location.hash = h }", "#/analytics")
    toggle = page.get_by_role("button", name="Show the numbers").first
    toggle.wait_for()
    table = page.locator(f'#{toggle.get_attribute("aria-controls")}'.replace(":", "\\:"))
    assert table.evaluate("t => Boolean(t.closest('.sr-only'))")  # hidden in a clipped box until asked for
    toggle.click()
    expect(page.get_by_role("button", name="Hide the numbers").first).to_have_attribute("aria-expanded", "true")
    assert not table.evaluate("t => Boolean(t.closest('.sr-only'))")
    assert table.locator("tbody tr").count() >= 1


def test_updater_dialogs_share_the_modal_pattern_and_never_install_here(apps, pages):
    """B6 (presentation only): What's new, the save-changes question and the install notes use the shared Modal.
    Every update call is answered by a route mock, so nothing is downloaded, installed or restarted."""
    import json as _json
    app = apps()
    page = pages(app, (1340, 880))
    news = {"version": "9.9.9", "news": [{"version": "9.9.9", "date": None, "title": "Fixture release",
                                         "items": [{"kind": "new", "lead": "", "text": "A fixture change."}]}]}
    seen = []
    page.route("**/api/news", lambda r: r.fulfill(status=200, content_type="application/json", body=_json.dumps(news)))
    page.route("**/api/news/seen", lambda r: (seen.append(1), r.fulfill(status=200, content_type="application/json", body="{}")))
    info = {"current": "1.0.0", "kind": "git", "commit": "abc", "date": None, "latest": "9.9.9", "url": None, "newer": True,
            "behind": 1, "changes": [{"sha": "f1", "message": "Fixture change"}], "can_update": True, "problem": None,
            "installed": False, "checked": "2026-12-21T00:00:00Z", "review_id": "fixture-review"}
    page.route(re.compile(r".*/api/update\?.*"), lambda r: r.fulfill(status=200, content_type="application/json", body=_json.dumps(info)))
    applies = []

    def apply(route):
        applies.append(route.request.post_data_json)
        if not applies[-1].get("save_changes"):
            route.fulfill(status=428, content_type="application/json", body=_json.dumps({"detail": "Fixture: program files changed."}))
        else:
            route.fulfill(status=200, content_type="application/json",
                          body=_json.dumps({"from": "1.0.0", "to": "9.9.9", "files": 1, "packages": False, "restart": False}))
    page.route("**/api/update/apply", apply)
    app.open(page)

    whats = page.get_by_role("dialog", name="Pathfinder is now 9.9.9")
    expect(whats).to_be_visible()
    expect(whats.get_by_role("button", name="Got it")).to_be_focused()
    for _ in range(6):
        page.keyboard.press("Tab")
        assert page.evaluate("document.querySelector('[role=dialog]').contains(document.activeElement)")
    page.keyboard.press("Escape")
    expect(whats).to_have_count(0)
    assert seen

    page.get_by_role("button", name="Update ready").click()
    page.get_by_role("button", name="Update now").click()
    ask = page.get_by_role("alertdialog", name="Update anyway?")
    expect(ask).to_be_visible()
    expect(ask).to_contain_text("Fixture: program files changed.")
    expect(ask.get_by_role("button", name="Save copies and update")).to_be_focused()
    page.mouse.click(5, 5)  # outside: the question stays
    expect(ask).to_be_visible()
    page.keyboard.press("Escape")  # Escape means Not now
    expect(ask).to_have_count(0)
    assert len(applies) == 1
    expect(page.get_by_role("dialog", name=re.compile("Updat"))).to_have_count(0)  # back to idle, nothing installed

    page.get_by_role("button", name="Update ready").click()
    page.get_by_role("button", name="Update now").click()
    ask.get_by_role("button", name="Save copies and update").click()
    done = page.get_by_role("dialog", name="Updated. Open it again")
    expect(done).to_be_visible()
    assert applies[-1]["save_changes"] is True and applies[-1]["review_id"] == "fixture-review"
    page.keyboard.press("Escape")  # an install in progress or done holds the window
    expect(done).to_be_visible()


def _application_mix(page):
    """Fictional mix for List and Board parity: open, closed and repeat applications, Interested, Skipped, and a
    Skipped job that was applied to (an application on both sides, P-09). Built from the fixture's own application."""
    def jobs(route):
        resp = route.fetch()
        body = resp.json()
        rows = body if isinstance(body, list) else body.get("jobs", [])
        base = next(j for j in rows if j.get("title") == CLOSED)
        def make(key, title, **kw):
            rows.append(dict(base, key=key, title=title, company="Mixco", same_as=None, **kw))
        for i in range(12):
            make(f"mix-app-{i:02d}", f"Mix applied {i:02d}", status="Applied", open=True, applied=f"2026-11-{i + 1:02d}T12:00:00Z")
        for i in range(3):
            make(f"mix-closed-{i:02d}", f"Mix closed {i:02d}", status="Applied", open=False, applied=f"2026-10-{i + 1:02d}T12:00:00Z")
        for i in range(2):
            make(f"mix-repeat-{i:02d}", f"Mix repeat {i:02d}", status="Applied", open=True, applied="2026-11-20T12:00:00Z")
            rows[-1]["same_as"] = "mix-app-00"
        for i in range(2):
            make(f"mix-int-{i:02d}", f"Mix interested {i:02d}", status="Interested", open=True, applied=None, application_recorded=False)
        make("mix-skip-00", "Mix skipped 00", status="Skipped", open=True, applied=None, application_recorded=False)
        make("mix-withdrawn-00", "Mix withdrawn 00", status="Skipped", open=True, applied="2026-11-02T12:00:00Z")
        return route.fulfill(response=resp, json=body)
    page.route("**/api/jobs", jobs)


def test_applications_list_and_board_share_filters_counts_and_order(apps, pages):
    """Phase 2 UX completion: search, closed, repeat and found filters are one saved state for List and Board, kept
    across view switches and reloads; both views say "Showing N of M" with a named unit and state their order;
    Board lanes restart at 8 cards when a filter changes."""
    app = apps()
    page = pages(app, (1340, 880))
    _application_mix(page)
    app.open(page)
    _nav(page, "Applications").click()
    _apps_tab(page, "List").click()
    list_count = page.locator(".jobs-meta .jobs-count")
    expect(list_count).to_have_text("Showing 19 of 19 applications")  # P-09: repeats and the applied-then-skipped job count
    expect(page.locator(".jobs-order-note")).to_have_text("Newest found first")
    expect(_apps_tab(page, "List")).to_contain_text("19")
    page.get_by_role("button", name="Next date").click()
    expect(page.locator(".jobs-order-note")).to_contain_text("Follow-ups due first")
    page.get_by_role("button", name="Newest", exact=True).click()

    _apps_tab(page, "Board").click()
    board_count = page.locator(".board-meta .jobs-count")
    expect(board_count).to_have_text("Showing 22 of 22 jobs on the board, 19 of them applications")
    expect(page.locator(".board-meta")).to_contain_text("follow-ups due first")
    applied = page.locator(".board-col").filter(has=page.get_by_role("heading", name="Applied", exact=True))
    expect(applied.locator(".pcard")).to_have_count(8)
    applied.get_by_role("button", name=re.compile(r"^Show 8 more")).click()
    expect(applied.locator(".pcard")).to_have_count(16)

    # search on the Board: the lane restarts at its first batch, says "of", and the List has the same search
    search = page.get_by_label("Search applications")
    search.fill("Mix closed")
    expect(board_count).to_have_text("Showing 3 of 22 jobs on the board, 3 of them applications")
    expect(applied.locator(".col-head .num")).to_have_text("3 of 18")
    expect(applied.locator(".pcard")).to_have_count(3)
    _apps_tab(page, "List").click()
    expect(page.get_by_label("Search applications")).to_have_value("Mix closed")
    expect(list_count).to_have_text("Showing 3 of 19 applications")
    page.reload()
    expect(page.get_by_label("Search applications")).to_have_value("Mix closed")
    expect(list_count).to_have_text("Showing 3 of 19 applications")
    page.get_by_label("Search applications").fill("")

    # closed postings hidden on the List: the Board hides them too (3 closed copies and the fixture's own closed one)
    page.get_by_role("button", name=re.compile(r"^More filters")).click()
    page.get_by_role("checkbox", name="Show closed postings").uncheck()
    page.keyboard.press("Escape")
    expect(list_count).to_have_text("Showing 15 of 19 applications")
    _apps_tab(page, "Board").click()
    expect(page.get_by_role("button", name="More filters, 1 set")).to_be_visible()  # the List's choice, counted here too
    page.get_by_role("button", name=re.compile(r"^More filters")).click()
    expect(page.get_by_role("checkbox", name="Show closed postings")).not_to_be_checked()
    expect(board_count).to_have_text("Showing 18 of 22 jobs on the board, 15 of them applications")
    expect(applied.locator(".pcard")).to_have_count(8)  # a filter change starts the lane again

    # repeat postings folded on the Board: the List follows
    page.get_by_role("checkbox", name="Show every posting of the same job").uncheck()
    page.keyboard.press("Escape")
    expect(board_count).to_have_text("Showing 16 of 22 jobs on the board, 13 of them applications")
    _apps_tab(page, "List").click()
    expect(list_count).to_have_text("Showing 13 of 19 applications")

    # nothing fits: the Board says so and Clear filters brings everything back, on both views
    _apps_tab(page, "Board").click()
    page.get_by_label("Search applications").fill("zz no such job")
    empty = page.locator(".empty").filter(has_text="Nothing on the board fits these filters")
    expect(empty).to_be_visible()
    empty.get_by_role("button", name="Clear filters").click()
    expect(board_count).to_have_text("Showing 22 of 22 jobs on the board, 19 of them applications")
    _apps_tab(page, "List").click()
    expect(list_count).to_have_text("Showing 19 of 19 applications")

    # the found window is the same saved choice in both views, and both counts follow it
    page.get_by_label("Found").select_option("day")
    listed = list_count.inner_text()
    _apps_tab(page, "Board").click()
    expect(page.get_by_label("Found")).to_have_value("day")
    shown = int(re.match(r"Showing (\d+) of", board_count.inner_text()).group(1))
    assert int(re.search(r"(\d+) of them", board_count.inner_text()).group(1)) == int(re.match(r"Showing (\d+)", listed).group(1))
    assert shown <= 22
    page.get_by_label("Found").select_option("")


def test_board_names_list_filters_it_does_not_apply(apps, pages):
    """A List-only filter (here Level) has no meaning on the Board, so the Board says so instead of ignoring it silently."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    page.evaluate("""() => localStorage.setItem('jw.appliedFilters', JSON.stringify({ level: 'Senior', text: '' }))""")
    page.evaluate("h => { location.hash = h }", "#/applications?view=board")
    expect(page.locator(".board-meta")).to_contain_text("List filters for Level don't apply on the Board.")


def _fail(page, pattern, times=2, status=500, detail="Fixture: read failed"):
    """Answer a local read with an error `times` times (the app retries a failed read once), then let it through."""
    page.route(pattern, lambda r: r.fulfill(status=status, json={"detail": detail}), times=times)


def test_stats_say_no_runs_yet_and_recover_from_a_failed_read(apps, pages):
    """Phase 2 UX completion: with no runs, Stats says so and offers Run now instead of dropping the run charts; a
    failed read shows Try again, not an error above an endless skeleton."""
    app = apps()
    page = pages(app, (1340, 880))

    def no_runs(route):
        resp = route.fetch()
        body = resp.json()
        body["runs"] = []
        route.fulfill(response=resp, json=body)
    page.route(re.compile(r".*/api/analytics\?.*"), no_runs)
    _fail(page, re.compile(r".*/api/analytics\?.*"))  # registered last, so it answers first, twice
    app.open(page)
    page.evaluate("h => { location.hash = h }", "#/analytics")
    note = page.locator(".error-note").filter(has_text="Fixture: read failed")
    expect(note).to_be_visible(timeout=15000)
    expect(page.get_by_text("Working out your charts")).to_have_count(0)
    note.get_by_role("button", name="Try again").click()
    runs = page.locator(".an-card").filter(has=page.get_by_role("heading", name="Runs", exact=True))
    expect(runs.get_by_text("No runs yet")).to_be_visible()
    expect(runs.get_by_role("button", name="Run now")).to_be_enabled()  # offered, not pressed: no run starts here
    assert app.api("runs/current").json() is None


def test_connections_tell_reading_from_failure_and_never_guess(apps, pages):
    """Connections: while this computer's settings are read the rows say so; if the read fails they say they
    couldn't read and offer Try again (a local read, never a provider call); after it works the real states show."""
    app = apps()
    page = pages(app, (1340, 880))
    held = []
    page.route("**/api/keys", lambda r: held.append(r), times=1)
    app.open(page)
    page.evaluate("h => { location.hash = h }", "#/settings?tab=connections")
    rows = page.locator(".conn-row")
    expect(rows.filter(has_text="People lookup").locator(".conn-state")).to_have_text("Checking this computer")
    _fail(page, "**/api/keys")
    held[0].fulfill(status=500, json={"detail": "Fixture: read failed"})
    alert = page.locator(".conn-failed")
    expect(alert).to_be_visible(timeout=15000)
    expect(rows.filter(has_text="People lookup").locator(".conn-state")).to_have_text("Couldn't read")
    expect(page.get_by_text("Unknown", exact=True)).to_have_count(0)
    calls = []
    page.on("request", lambda r: calls.append(urlsplit(r.url).path) if "/api/" in r.url else None)
    alert.get_by_role("button", name="Try again").click()
    expect(alert).to_have_count(0)
    expect(rows.filter(has_text="People lookup").locator(".conn-state")).to_have_text(re.compile("^(Not set up|Key saved, not checked here)$"))
    assert all(path.startswith("/api/") for path in calls) and "/api/keys" in calls  # only this app's own endpoints


def test_close_matches_load_with_the_table_skeleton(apps, pages):
    app = apps()
    page = pages(app, (1340, 880))
    held = []
    page.route("**/api/review-inventory?*", lambda r: held.append(r), times=1)
    app.open(page)
    _tab(page, "Close matches").click()
    expect(page.locator(".loading").get_by_role("status")).to_contain_text("Loading close matches")
    for _ in range(200):  # the page says so a moment before its request arrives here
        if held:
            break
        page.wait_for_timeout(50)
    held[0].continue_()
    expect(page.locator(".loading")).to_have_count(0)


def test_close_matches_groups_keep_undo_and_say_what_is_unsorted(apps, pages):
    """Each group shows only its own jobs, a job you dismissed can be brought back, and one your settings rule out can't be added."""
    app = apps()
    page = pages(app, (1340, 880))
    base = {"company": "Fixture Co", "url": "https://example.test/j", "locations": ["Toronto"], "provider": "greenhouse",
            "posted": None, "first_seen": "2026-12-20T12:00:00Z", "older": False, "missing": [], "confidence": "", "action": "", "score": None}
    jobs = {"review": [dict(base, key="near", title="Near miss", outcome="review", hard=False, skipped=False, reasons=[{"code": "skills", "text": "Lists 1 of your skills"}])],
            "excluded": [dict(base, key="gone", title="Dismissed job", outcome="excluded", hard=True, skipped=True, reasons=[]),
                         dict(base, key="hard", title="Ruled out job", outcome="excluded", hard=True, skipped=False, reasons=[{"code": "title", "text": "Title is excluded"}])]}
    left, sent = {"n": 1200}, []

    def inventory(route):
        group = re.search(r"outcome=(\w+)", route.request.url)[1]
        rows = jobs.get(group, [])
        route.fulfill(json={"jobs": rows, "total": len(rows), "total_open": 1203, "unchecked": left["n"], "hidden_disabled": 0, "hidden_skipped": 1,
                            "counts": {"review": 1, "excluded": 2, "pending": 0, "eligible": 0, "tracked": 0}, "offset": 0, "next_offset": None})

    def skip(route):
        sent.append(route.request.post_data_json)
        route.fulfill(json={"ok": True})
    page.route("**/api/review-inventory?*", inventory)
    page.route("**/api/close-matches/skip", skip)
    page.route("**/api/description?*", lambda r: r.fulfill(json={"text": "Fictional."}))
    app.open(page)
    _tab(page, "Close matches").click()
    expect(page.get_by_text("1,200 saved postings are still being sorted")).to_be_visible()
    left["n"] = 0  # it asks again by itself until everything is sorted
    expect(page.get_by_text("still being sorted")).to_have_count(0, timeout=8000)
    expect(page.get_by_role("button", name="Near miss")).to_be_visible()
    page.get_by_role("button", name="Excluded (2)").click()
    expect(page.get_by_role("button", name="Near miss")).to_have_count(0)
    page.get_by_role("button", name="Ruled out job").click()
    expect(page.get_by_text("Title is excluded").last).to_be_visible()
    expect(page.get_by_role("button", name="Add to To review")).to_have_count(0)
    expect(page.get_by_role("button", name="Bring it back")).to_have_count(0)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Dismissed job").click()
    page.get_by_role("button", name="Bring it back").click()
    expect(page.get_by_text("Brought back.")).to_be_visible()
    assert sent == [{"key": "gone", "undo": True}]


def test_possible_careers_sites_are_only_read_after_you_add_one(apps, pages):
    app = apps()
    page = pages(app, (1340, 880))
    waiting, sent = [{"url": f"https://{h}.example.test/", "host": f"{h}.example.test", "seen": "2026-12-20T12:00:00Z"} for h in ("one", "two")], []

    def act(route):
        sent.append((route.request.url.rsplit("/api/", 1)[1], route.request.post_data_json))
        waiting.pop(0)
        route.fulfill(json={"ok": True, "message": "Added One."} if "companies" in route.request.url else {"ok": True})
    page.route("**/api/site-candidates", lambda r: r.fulfill(json={"total": len(waiting), "sites": waiting}))
    page.route("**/api/site-candidates/dismiss", act)
    page.route("**/api/companies/add", act)
    app.open(page)
    _nav(page, "Companies").click()
    _companies_tab(page, "Find more").click()
    group = page.locator("details.possible-sites")
    expect(group.locator("summary")).to_contain_text("2")
    group.locator("summary").click()
    group.get_by_role("button", name="Add one.example.test").click()
    expect(group.locator("summary")).to_contain_text("1")
    group.get_by_role("button", name="Dismiss two.example.test").click()
    expect(group).to_have_count(0)
    assert sent == [("companies/add", {"link": "https://one.example.test/"}),
                    ("site-candidates/dismiss", {"url": "https://two.example.test/"})]


def test_failed_lists_offer_try_again_instead_of_an_endless_skeleton(apps, pages):
    """Sweep: Companies and saved postings showed their error above a skeleton that never ended. Now the error stands
    alone with Try again, and the list comes back when the read works."""
    app = apps()
    page = pages(app, (1340, 880))
    _fail(page, "**/api/companies")
    app.open(page)
    page.evaluate("h => { location.hash = h }", "#/companies")
    note = page.locator(".error-note").filter(has_text="Fixture: read failed")
    expect(note).to_be_visible(timeout=15000)
    expect(page.get_by_text("Loading your companies")).to_have_count(0)
    note.get_by_role("button", name="Try again").click()
    expect(note).to_have_count(0)
    expect(page.locator("table.data tbody tr").first).to_be_visible()


def test_a_posting_that_left_its_list_says_not_confirmed(apps, pages):
    """S02: open, but its careers site's list no longer shows it and nothing proves it closed: the row and the details
    say "Not confirmed" instead of "Still open"."""
    app = apps()
    page = pages(app, (1340, 880))

    def jobs(route):
        resp = route.fetch()
        body = resp.json()
        rows = body if isinstance(body, list) else body.get("jobs", [])
        for j in rows:
            if j.get("title") == TITLE:
                j["availability"] = "unknown"
        route.fulfill(response=resp, json=body)
    page.route("**/api/jobs", jobs)
    app.open(page)
    row = page.locator("table.data tbody tr", has_text=TITLE).first
    expect(row.locator(".row-state")).to_have_text("Not confirmed")
    row.click()
    page.locator("#job-details").get_by_text("More details").click()
    expect(page.locator("#job-details")).to_contain_text("Not confirmed: the last read couldn't show it is still listed")


# ------------------------------------------------------------------ colour roles, rendered, in every theme
THEMES = ("screen", "sandhya", "dhruva", "ujas", "utthana")
ROLE_PAIRS = (  # foreground, backgrounds, minimum (text 4.5, UI edges and indicators 3)
    ("text", ("canvas", "surface", "surface-raised", "surface-sunken", "surface-highlight", "selected-bg"), 4.5),
    ("text-secondary", ("canvas", "surface", "surface-raised", "surface-sunken", "surface-highlight"), 4.5),
    ("text-tertiary", ("canvas", "surface", "surface-raised"), 4.5),
    ("paint-text", ("canvas", "surface", "surface-raised"), 4.5),
    ("positive", ("surface", "positive-soft"), 4.5), ("negative", ("surface", "negative-soft"), 4.5),
    ("info", ("surface", "info-soft"), 4.5), ("caution-text", ("surface", "caution-soft"), 4.5),
    ("on-action", ("action",), 4.5), ("on-paint", ("paint",), 4.5), ("on-negative-fill", ("negative-fill",), 4.5),
    ("line-strong", ("canvas", "surface", "surface-raised"), 3), ("light", ("canvas", "surface", "surface-raised"), 3),
    ("control-on", ("surface", "surface-raised"), 3), ("selected-line", ("canvas", "surface"), 3),
    ("focus", ("canvas", "surface", "surface-raised", "surface-sunken"), 3),
)
# Recorded in docs/design-system/existing-theme-audit.md. Kanso's book sets line-strong #64696A (3.35:1 on its
# canvas); on the raised tone it is 2.82:1, and Utthāna's colours are Mridul Sharma's to change, not ours.
ROLE_EXCEPTIONS = {
    ("screen", "dark", "line-strong", "surface-raised"),
    ("utthana", "dark", "line-strong", "surface-raised"), ("utthana", "light", "text-secondary", "surface-sunken"),
    ("utthana", "light", "text-secondary", "surface-highlight"),
}
RESOLVE_ROLES = r"""(roles) => {
  const host = document.querySelector('.page') || document.body, probe = document.createElement('i');
  host.appendChild(probe); const out = {};
  for (const r of roles) { probe.style.backgroundColor = ''; probe.style.backgroundColor = `var(--${r})`;
    out[r] = getComputedStyle(probe).backgroundColor; }
  probe.remove(); return out; }"""


def _resolved_rgb(css_colour):
    numbers = [float(n) for n in re.findall(r"[\d.]+", css_colour)]
    if css_colour.startswith("color(srgb"):
        numbers = [n * 255 for n in numbers[:3]] + numbers[3:]
    alpha = numbers[3] if len(numbers) > 3 else 1
    return "#%02X%02X%02X" % tuple(round(n) for n in numbers[:3]), alpha


def _roles(page):
    names = sorted({fg for fg, _bgs, _need in ROLE_PAIRS} | {bg for _fg, bgs, _need in ROLE_PAIRS for bg in bgs})
    return page.evaluate(RESOLVE_ROLES, names)


@pytest.mark.parametrize("paint", THEMES)
def test_every_theme_resolves_every_role_to_a_readable_pair(apps, pages, paint):
    app = apps(size=4)
    page = pages(app, size=(1400, 900))
    failures = []
    for mode in ("light", "dark"):
        app.api("appearance", "PUT", json={"theme": mode, "paint": paint})
        app.open(page)
        page.reload()
        page.locator(".page").first.wait_for()
        values = _roles(page)
        for fg, bgs, need in ROLE_PAIRS:
            for bg in bgs:
                (f, fa), (b, ba) = _resolved_rgb(values[fg]), _resolved_rgb(values[bg])
                assert fa == 1 and ba == 1, f"{paint} {mode}: --{fg} or --{bg} did not resolve ({values[fg]}, {values[bg]})"
                ratio = contrast_ratio(f, b)
                if ratio < need and (paint, mode, fg, bg) not in ROLE_EXCEPTIONS:
                    failures.append(f"{paint} {mode}: --{fg} {f} on --{bg} {b} is {ratio:.2f}:1, needs {need}")
    assert not failures, "\n".join(failures)


def test_switching_theme_leaves_no_value_behind(apps, pages):
    """Every role after switching while the app runs equals the same theme loaded fresh."""
    app = apps(size=4)
    page = pages(app, size=(1400, 900))
    app.api("appearance", "PUT", json={"theme": "dark", "paint": "screen"})
    app.open(page)
    page.reload()
    page.locator(".page").first.wait_for()
    fresh = _roles(page)
    for paint in ("sandhya", "utthana", "dhruva", "screen"):
        page.evaluate("(p) => document.documentElement.setAttribute('data-paint-choice', p)", paint)
    page.wait_for_timeout(100)
    assert _roles(page) == fresh


def test_appearance_groups_and_choice_text_width(apps, pages):
    """Kanso, Sandhya, Dhruva and Ujas are one group, Utthana sits under Community themes, and the two groups are one choice.
    Every choice's text gets the row's width, on a desktop and on a phone, with or without a swatch."""
    app = apps()
    page = pages(app, size=(1340, 900))
    app.open(page)
    _nav(page, "Settings").click()
    page.get_by_role("navigation", name="Settings").get_by_role("link", name=re.compile(r"^Appearance")).click()
    themes = page.get_by_role("radiogroup", name="Theme", exact=True)
    community = page.get_by_role("radiogroup", name="Community themes", exact=True)
    expect(themes.get_by_role("radio")).to_have_count(4)
    expect(community.get_by_role("radio")).to_have_count(1)
    for retired in ("Structural", "Tiger Eye", "Infrared", "Nori", "Sumi"):
        expect(page.get_by_role("radio", name=retired, exact=True)).to_have_count(0)
    with page.expect_response(_response("appearance", "PUT")):
        community.get_by_role("radio").first.click()
    expect(page.locator("html")).to_have_attribute("data-paint-choice", "utthana")
    expect(themes.locator('[role="radio"][aria-checked="true"]')).to_have_count(0)
    with page.expect_response(_response("appearance", "PUT")):
        themes.get_by_role("radio").first.click()
    expect(page.locator("html")).to_have_attribute("data-paint-choice", "screen")
    expect(community.locator('[role="radio"][aria-checked="true"]')).to_have_count(0)
    for width in (1340, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_timeout(100)
        squeezed = page.evaluate("""() => [...document.querySelectorAll('.theme-choice')].filter(row => {
          const text = row.querySelector('.theme-text'); return text && text.getBoundingClientRect().width < row.clientWidth * 0.5;
        }).map(row => row.textContent.slice(0, 30))""")
        assert not squeezed, f"choice text squeezed at {width}px: {squeezed}"


def test_chart_discovery_distinguishes_no_search_from_zero(apps, pages):
    app = apps()
    page = pages(app, (390, 844))

    def fill(route):
        response = route.fetch()
        data = response.json()
        data.update(enabled=True, days=[
            dict(day="2026-12-01", runs=1, queries=2, added=0, boards=3),
            dict(day="2026-12-02", runs=0, queries=0, added=0, boards=0),
        ])
        route.fulfill(response=response, json=data)

    page.route("**/api/discovery", fill)
    app.open(page)
    page.evaluate("location.hash = '#/companies?tab=find'")
    page.get_by_role("button", name="Show detail", exact=True).click()
    chart = page.locator(".finding .chart-series")
    expect(chart.locator(".chart-zero")).to_have_count(1)
    expect(chart.locator(".chart-unknown")).to_have_count(1)
    reading = chart.locator(".chart-detail > span:visible")
    expect(reading).to_contain_text("No search recorded")
    chart.get_by_role("button", name="Previous observation").click()
    expect(reading).to_contain_text("2 searches")
    expect(reading).to_contain_text("3 job boards")


def test_chart_usage_failure_is_local_and_retryable(apps, pages):
    app = apps()
    page = pages(app)
    _fail(page, re.compile(r".*/api/telemetry/usage[?].*"))
    app.open(page)
    _open(page, "Stats")
    note = page.locator(".error-note").filter(has_text="Fixture: read failed")
    expect(note).to_be_visible(timeout=15000)
    expect(page.locator(".chart-series").first).to_be_visible()
    note.get_by_role("button", name="Try again").click()
    expect(note).to_have_count(0)
    expect(page.get_by_role("button", name="Privacy and usage", exact=True)).to_be_visible()


def test_chart_touch_and_shared_run_selection(apps, pages):
    app = apps()
    page = pages(app, (390, 844), touch=True)

    def fill(route):
        response = route.fetch()
        data = response.json()
        run = dict(at="2026-10-23T12:00:00Z", new_matches=1, new_postings=7, paused=0,
                   minutes=0.25, boards_read=4, requests=8)
        data["runs"] = [run, dict(run, minutes=1)]
        data["companies"] = [dict(label="Long company name " * 12, value=101, good=1)]
        route.fulfill(response=response, json=data)

    page.route(re.compile(r".*/api/analytics\?.*"), fill)
    app.open(page)
    _open(page, "Stats")
    chart = page.locator(".chart-series").first
    expect(chart.locator(".chart-mark")).to_have_count(30)
    chart.locator(".chart-mark").nth(3).tap()
    expect(chart.locator(".chart-mark").nth(3)).to_have_class(re.compile("chart-active"))
    page.get_by_role("button", name="14 days", exact=True).tap()
    expect(chart.locator(".chart-mark")).to_have_count(14)
    expect(chart.locator(".chart-mark").last).to_have_class(re.compile("chart-active"))
    expect(page.locator(".hbars").first).to_contain_text("Long company name")
    assert page.locator(".hbars").first.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    charts = page.locator(".an-run-head ~ .an-card")
    expect(charts).to_have_count(4)
    charts.first.locator(".chart-mark").first.tap()
    for card in charts.all():
        expect(card.locator(".chart-mark").first).to_have_class(re.compile("chart-active"))
    expect(charts.nth(2).locator(".chart-detail > span:visible")).to_contain_text("0.25 minutes")
    expect(charts.first.get_by_role("status")).to_contain_text("#1")
    charts.nth(1).locator(".chart-mark").last.tap()
    expect(charts.first.get_by_role("status")).to_be_empty()
    expect(charts.nth(1).get_by_role("status")).to_contain_text("#2")


def test_shared_visualization_daily_values_and_keyboard(apps, pages):
    """The chart is readable without hover; resizing never drops a daily observation."""
    app = apps()
    page = pages(app, (1340, 880))
    app.open(page)
    _open(page, "Stats")
    page.get_by_role("button", name="90 days", exact=True).click()
    chart = page.locator(".chart-series").first
    expect(chart.locator(".chart-mark")).to_have_count(90)
    selector = chart.locator("select")
    expect(selector.locator("option")).to_have_count(90)
    expect(page.get_by_role("heading", name="Currently open")).to_be_visible()
    expect(chart.locator(".chart-detail > span:visible")).to_contain_text("in progress")
    marks = chart.locator(".chart-mark")
    marks.nth(4).click()
    marks.nth(9).hover()
    expect(marks.nth(9)).to_have_class(re.compile("chart-active"))
    page.mouse.move(0, 0)
    expect(marks.nth(4)).to_have_class(re.compile("chart-active"))
    chart.get_by_role("button", name="Previous observation").click()
    expect(marks.nth(3)).to_have_class(re.compile("chart-active"))
    chart.get_by_role("button", name="Next observation").click()
    expect(marks.nth(4)).to_have_class(re.compile("chart-active"))
    page.emulate_media(reduced_motion="reduce")
    for paint in THEMES:
        for mode in ("light", "dark"):
            page.evaluate("""([paint, mode]) => {
                const root = document.documentElement;
                root.dataset.paintChoice = paint;
                root.dataset.theme = mode;
            }""", [paint, mode])
            expect(marks.nth(4)).to_have_class(re.compile("chart-active"))
            assert chart.locator(".chart-swatch").evaluate_all(
                "els => new Set(els.map(e => getComputedStyle(e).backgroundColor)).size === 2")
    selector.focus()
    marks.nth(9).hover()
    page.keyboard.press("ArrowLeft")
    assert selector.evaluate("s => s.selectedIndex") == 3
    page.keyboard.press("Home")
    assert selector.evaluate("s => s.selectedIndex") == 0
    toggle = chart.get_by_role("button", name="Show the numbers")
    toggle.focus()
    page.keyboard.press("Enter")
    expect(chart.locator("tbody tr")).to_have_count(90)
    expect(chart.get_by_role("button", name="Hide the numbers")).to_have_attribute("aria-expanded", "true")
    for width in (320, 390, 768, 1340, 1920):
        page.set_viewport_size({"width": width, "height": 880})
        assert chart.locator(".chart-area").evaluate("e => e.clientWidth > 0")
        expect(chart.locator(".chart-mark")).to_have_count(90)
        expect(marks.first).to_have_class(re.compile("chart-active"))
        assert chart.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    chart.get_by_role("button", name="Show weekly sums").click()
    expect(chart.locator(".chart-key")).to_contain_text("Weekly sums")
    expect(chart.locator(".chart-detail > span:visible")).to_contain_text("partial week")
    assert chart.locator(".chart-mark").count() < 90
    expect(chart.locator("tbody")).not_to_contain_text("for the week")
    expect(chart.locator("tbody tr")).to_have_count(90)
    chart.get_by_role("button", name="Show daily columns").click()
    expect(chart.locator(".chart-mark")).to_have_count(90)
    expect(page.get_by_role("heading", name="Tracker activity and current stages")).to_be_visible()


def test_jobs_title_keeps_its_width_with_the_panel_open(apps, pages):
    """A narrow window with the job panel open squeezed Role to ~55 px, cutting titles mid-word ("Develope", "Not conf").
    Decide now compacts and the other fixed columns leave first, so Role keeps 240 px and nothing in it is cut."""
    app = apps()
    page = pages(app)
    page.set_viewport_size({"width": 1600, "height": 900})
    app.open(page)
    page.get_by_role("combobox", name="Found").select_option(label="Any time")
    page.get_by_role("row").filter(has_text=TITLE).locator("button.job-title").click()
    expect(page.locator(".quick-view")).to_be_visible()
    for width in (960, 1100, 1200, 1288, 1340, 1440, 1599, 1600, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        page.wait_for_timeout(150)
        report = page.evaluate("""() => {
          const cells = [...document.querySelectorAll('.jobs-workspace tbody td.col-title')].filter(td => td.offsetParent);
          const cut = [...document.querySelectorAll('.jobs-workspace td.col-title :is(.job-title, .row-state)')]
            .filter(e => e.offsetParent && e.scrollWidth > e.clientWidth + 1).map(e => e.textContent);
          const table = document.querySelector('.jobs-workspace table'), wrap = table?.parentElement;
          return { min: Math.min(...cells.map(td => td.getBoundingClientRect().width)), cut,
                   over: table && wrap ? table.getBoundingClientRect().width - wrap.getBoundingClientRect().width : 0 };
        }""")
        assert report["min"] >= 239, f"{width}px: Role is {report['min']:.0f} px"
        assert report["cut"] == [], f"{width}px: cut off: {report['cut']}"
        assert report["over"] <= 1, f"{width}px: the table runs {report['over']:.0f} px past the list"


def test_jobs_rows_have_rounded_ends(apps, pages):
    app = apps()
    page = pages(app)
    app.open(page)
    row = page.get_by_role("row").filter(has_text=TITLE)
    row.locator("button.job-title").wait_for()
    radius = row.locator("td").first.evaluate("td => parseFloat(getComputedStyle(td).borderTopLeftRadius)")
    expected = page.evaluate("() => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--r-m'))")
    assert radius == expected and radius > 0
    assert page.locator("table.data").first.evaluate("t => getComputedStyle(t).borderCollapse") == "separate"


def test_jobs_posted_filter(apps, pages):
    """Posted filters by when the employer posted, separately from when Pathfinder found it."""
    app = apps()
    page = pages(app)
    page.set_viewport_size({"width": 1600, "height": 900})
    app.open(page)
    page.get_by_role("combobox", name="Found").select_option(label="Any time")
    rows = page.get_by_role("row")
    expect(rows.filter(has_text=OLDER)).to_have_count(1)  # posted six days ago
    posted = page.get_by_role("combobox", name="Posted")
    posted.select_option(label="Last 24 hours")
    expect(rows.filter(has_text=TITLE)).to_have_count(1)
    expect(rows.filter(has_text=OLDER)).to_have_count(0)
    expect(page.get_by_role("button", name="Remove Posted: Last 24 hours")).to_be_visible()
    posted.select_option(label="Last 7 days")
    expect(rows.filter(has_text=OLDER)).to_have_count(1)
    page.get_by_role("button", name="Remove Posted: Last 7 days").click()
    expect(page.get_by_role("combobox", name="Posted")).to_have_value("")


def _saved_settings(page, app, ready):
    """The work eligibility answers once the save has arrived. wait_for_function can't do this: it takes a promise for a yes."""
    for _ in range(100):
        answers = {f["key"]: f["value"] for s in app.api("settings").json()["sections"] if s["id"] == "eligibility" for f in s["fields"]}
        if ready(answers):
            return answers
        page.wait_for_timeout(100)
    raise AssertionError(f"The save never arrived: {answers}")


@pytest.mark.parametrize("size,scheme", [((1366, 900), "light"), ((390, 844), "dark")])
def test_who_may_apply_is_explained_and_your_lists_stay_optional(apps, pages, size, scheme):
    """#91: a job says who may apply in the posting's own words and never claims you can't when nothing was said. After you
    list where you can work, a rule you meet is no longer a warning. Citizenship and clearance are separate choices."""
    app = apps()
    page = pages(app, size)
    page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
    rules = [{"id": "citizens_only", "label": "Canadian citizens only", "countries": ["canada"], "quote": "Canadian citizenship is required.", "status": "unknown"}]

    def handle(route):
        jobs = route.fetch().json()
        for job in jobs:
            job["work_auth"] = rules if job["key"] == KEY else []
        route.fulfill(json=jobs)
    page.route(re.compile(r"/api/jobs$"), handle)
    app.open(page)
    row = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text=TITLE)
    expect(row.locator(".warn")).to_have_text("Canadian citizens only")
    row.get_by_role("button", name=TITLE, exact=True).click()
    told = page.locator(".work-rules")
    expect(told).to_contain_text("Check whether this is you.")
    expect(told.locator("q")).to_have_text("Canadian citizenship is required.")
    rules[0]["status"] = "meets"
    page.reload()
    expect(row).to_be_visible()
    expect(row.locator(".warn")).to_have_count(0)
    page.unroute(re.compile(r"/api/jobs$"))

    page.goto(f"{app.origin}/#token=fixture-only&events=fixture-only")
    page.evaluate("location.hash = '#/setup'")
    page.locator("#order-extras > summary").click()
    extras = page.locator("#order-extras")
    expect(extras.get_by_role("heading", name="Citizenship and work permits")).to_be_visible()
    expect(extras.get_by_role("combobox", name="Citizens-only jobs")).to_contain_text("show")
    expect(extras.get_by_role("switch", name="Skip clearance jobs")).to_be_visible()
    box = extras.locator("#f-citizen_of")
    box.fill("Canada")
    box.press("Enter")
    page.get_by_role("button", name=re.compile("^Save")).first.click()
    saved = _saved_settings(page, app, lambda answers: answers["citizen_of"])
    assert saved == {"citizen_of": ["Canada"], "resident_of": [], "authorized_in": [], "citizenship_complete": False, "authorized_complete": False}


def test_your_citizenship_answers_are_left_out_of_copied_settings_and_can_be_cleared(pages, apps):
    app = apps(size=1)
    page = pages(app)
    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', { value: { writeText: (t) => { window.copied = t; return Promise.resolve(); } } });""")
    app.api("settings", "PUT", json={"changes": {"eligibility": {"citizen_of": ["Iceland"], "citizenship_complete": True}}})
    page.goto(f"{app.origin}/#token=fixture-only&events=fixture-only")
    page.evaluate("location.hash = '#/settings?tab=advanced'")
    page.get_by_role("button", name="Copy TOML").click()
    expect(page.get_by_text("without your citizenship and work permits")).to_be_visible()
    copied = page.evaluate("window.copied")
    assert "[jobs]" in copied and "Iceland" not in copied and "citizen_of" not in copied

    page.evaluate("location.hash = '#/setup'")
    page.locator("#order-extras > summary").click()
    extras = page.locator("#order-extras")
    expect(extras.get_by_role("switch", name="That's every country I'm a citizen or resident of")).to_be_checked()
    extras.get_by_role("button", name="Remove Iceland").click()
    extras.get_by_role("switch", name="That's every country I'm a citizen or resident of").click()
    page.get_by_role("button", name=re.compile("^Save")).first.click()
    _saved_settings(page, app, lambda answers: not answers["citizen_of"])
    assert "Iceland" not in app.api("settings").text


# points -> what is shown out of 100. 4.4 and 4.5 sit either side of a mark; None has no score at all.
_SCORES = {"Lowest": (-5, 0), "Fair edge": (1.5, 40), "Almost good": (4.4, 59), "Good edge": (4.5, 60), "Strong edge": (7, 75),
           "Highest": (14, 100), "No score": (None, None)}


def _scored_jobs(page):
    """The first fixture job, once for each score above."""
    def handle(route):
        base = next(j for j in route.fetch().json() if j["key"] == KEY)
        route.fulfill(json=[
            {**base, "key": f"fixture:score-{i}", "title": f"Score: {name}", "same_as": None, "copies": 0,
             "rank": None if points is None else {"score": points, "reasons": [["fixture", points]], "top": "fixture"}}
            for i, (name, (points, _)) in enumerate(_SCORES.items())])
    page.route(re.compile(r"/api/jobs$"), handle)


@pytest.mark.parametrize("size,scheme", [((1600, 900), "light"), ((390, 844), "dark")])
def test_jobs_match_range(apps, pages, size, scheme):
    """#64: the score shown out of 100 is the one the range uses. Both ends count, a job with no score is left out
    while a limit is set, a range that can't work says so and changes nothing, and the range is remembered."""
    app = apps()
    page = pages(app, size)
    page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
    _scored_jobs(page)
    app.open(page)
    rows = page.get_by_role("table", name="To review").get_by_role("row")

    def shows(*names):
        expect(rows.filter(has_text="Score: ")).to_have_count(len(names))
        for name in names:
            expect(rows.filter(has_text=f"Score: {name}")).to_have_count(1)
        expect(page.locator(".jobs-count")).to_contain_text(f"Showing {len(names)} of {len(_SCORES)}")
        gone = len(_SCORES) - len(names)
        hidden = page.get_by_role("group", name="Hidden jobs")
        expect(hidden).to_contain_text(f"{gone} by other filters") if gone else expect(hidden).to_have_count(0)

    shows(*_SCORES)
    for name, (points, shown) in _SCORES.items():
        cell = rows.filter(has_text=f"Score: {name}").locator(".match-cell")
        if shown is None:
            expect(cell).to_have_count(0)
        else:
            expect(cell.locator(".num")).to_have_text(str(shown))
            assert cell.get_attribute("title").startswith(f"{shown} out of 100, ")

    page.get_by_role("button", name=re.compile("^(More filters|Filters)")).click()
    low, high = page.get_by_label("Lowest match score"), page.get_by_label("Highest match score")
    low.fill("60")
    shows("Good edge", "Strong edge", "Highest")
    low.fill("59")
    shows("Almost good", "Good edge", "Strong edge", "Highest")
    high.fill("75")
    shows("Almost good", "Good edge", "Strong edge")
    low.fill("")
    shows("Lowest", "Fair edge", "Almost good", "Good edge", "Strong edge")
    low.fill("75")
    shows("Strong edge")  # equal ends are one score
    for bad, why in (("80", "Lowest is above highest"), ("abc", "whole numbers from 0 to 100"), ("101", "whole numbers"), ("5.5", "whole numbers")):
        low.fill(bad[:3])
        expect(page.locator(".score-range [role=status]")).to_contain_text(why)
        expect(low).to_have_attribute("aria-invalid", "true")
        shows("Strong edge")
    low.fill("0")
    high.fill("")
    shows(*[name for name, (points, _) in _SCORES.items() if points is not None])  # 0 is a limit: only the unscored job goes
    high.fill("0")
    shows("Lowest")
    high.fill("100")
    low.fill("100")
    shows("Highest")
    assert low.bounding_box()["width"] >= 60 and high.bounding_box()["width"] >= 60

    # remembered after a reload, and its chip takes off the range but not the level
    page.get_by_label("Level", exact=True).select_option(label="Mid")
    page.keyboard.press("Escape")
    page.reload()
    shows("Highest")
    page.get_by_role("button", name="Remove Match: 100").click()
    shows(*_SCORES)
    expect(page.get_by_role("button", name="Remove Level: Mid")).to_be_visible()
    page.get_by_role("button", name=re.compile("^(More filters|Filters)")).click()
    expect(low).to_have_value("")


def test_match_range_works_with_analytics_links_and_the_board(apps, pages):
    """#64: a word from Analytics and a range both apply, clearing one keeps the other, saved entries that make no sense
    are ignored, and the Board says a match limit is not applied there."""
    app = apps()
    page = pages(app, (1600, 900))
    _scored_jobs(page)
    app.open(page)
    rows = page.get_by_role("table", name="To review").get_by_role("row").filter(has_text="Score: ")
    expect(rows).to_have_count(len(_SCORES))
    page.evaluate("location.hash = '#/jobs?score=Good&found=any'")
    expect(rows).to_have_count(1)
    page.evaluate("location.hash = '#/jobs?score=Strong&found=any'")
    expect(rows).to_have_count(2)
    page.get_by_role("button", name="More filters").click()
    page.get_by_label("Highest match score").fill("80")
    expect(rows).to_have_count(1)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Remove Match score: Strong").click()
    expect(rows).to_have_count(5)
    expect(page.get_by_role("button", name="Remove Match: 80 or less")).to_be_visible()

    page.evaluate("""() => localStorage.setItem('jw.jobFiltersV2', JSON.stringify({ found: '', scoreMin: 90, scoreMax: '10' }))""")
    page.goto("about:blank")
    app.open(page)
    expect(rows).to_have_count(1)  # the usable limit stays, the text one is dropped
    page.evaluate("""() => localStorage.setItem('jw.appliedFilters', JSON.stringify({ closed: true, repeats: true, scoreMin: 0 }))""")
    _nav(page, "Applications").click()
    _apps_tab(page, "Board").click()
    expect(page.get_by_text(re.compile(r"\bMatch\b")).first).to_be_visible()


@pytest.mark.parametrize("size,scheme", [((1366, 800), "dark"), ((390, 844), "light")])
def test_focus_goes_back_one_layer_at_a_time(apps, pages, size, scheme):
    """After #63: Escape closes the question, then the Message dialog, then the job's details, and each time the keyboard is
    where it was before. Beside the list, closing the details used to leave the keyboard nowhere."""
    app = apps()
    app.api("jobs/recruiter/person", "POST", json={"key": KEY, "name": "Pat Lee", "position": "Recruiter", "email": "pat@example.invalid"})
    page = pages(app, size)
    page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
    page.route("**/api/jobs/recruiter?*", lambda r: r.fulfill(json={**r.fetch().json(), "writer": True}))
    _ai_asks_first(page, [])
    app.open(page)
    dialog = _message_dialog(page)
    write = dialog.get_by_role("button", name="Write with Claude")
    write.click()
    expect(page.get_by_role("alertdialog").get_by_role("button", name="Not now")).to_be_focused()
    page.keyboard.press("Escape")
    expect(write).to_be_focused()
    page.keyboard.press("Escape")
    details = page.locator(".quick-view")
    expect(details.get_by_role("button", name="Message", exact=True)).to_be_focused()
    in_the_list = "() => Boolean(document.activeElement.closest('table.data tbody tr'))"
    page.keyboard.press("Escape")
    expect(details).to_have_count(0)
    page.wait_for_function(in_the_list)
    page.get_by_role("table", name="To review").get_by_role("button", name=TITLE, exact=True).click()
    details.get_by_role("button", name="Close details").focus()
    page.keyboard.press("Enter")
    expect(details).to_have_count(0)
    page.wait_for_function(in_the_list)


def test_a_company_without_a_careers_link_shows_its_official_board(apps, pages):
    """#44: the board stands in for the careers page only when there is none, and says that it does."""
    app = apps(size=1)
    page = pages(app, (1340, 880))
    changes = [{"careers_url": "", "board": "greenhouse", "slug": "maple"}]

    def companies(route):
        body = route.fetch().json()
        (body if isinstance(body, list) else body["companies"])[0].update(changes[0])
        route.fulfill(json=body)
    page.route("**/api/companies", companies)
    app.open(page)

    def careers():
        page.evaluate("location.hash = '#/companies'")
        page.reload()
        page.locator("table.data tbody tr").first.click()
        return page.locator(".details section[aria-label='Careers'] dl > div").filter(has=page.locator("dt", has_text=re.compile("^Careers page$")))
    shown = careers()
    expect(shown.get_by_role("link")).to_have_attribute("href", "https://job-boards.greenhouse.io/maple")
    expect(shown).to_contain_text("this is its official board")
    changes[0] = {"careers_url": "https://maple.example/careers", "board": "greenhouse", "slug": "maple"}
    shown = careers()
    expect(shown.get_by_role("link")).to_have_attribute("href", "https://maple.example/careers")
    changes[0] = {"careers_url": "", "board": "greenhouse", "slug": "../evil"}
    expect(careers()).to_have_count(0)


def test_jobs_sheet_pending_status_cannot_drop_focus(apps, pages):
    """Late setup replaces both AI actions. Neither transient control should take focus."""
    app = apps()
    page = pages(app, (900, 800))
    pending = []
    page.route("**/api/ai", lambda route: pending.append(route))
    app.open(page)
    opener = page.get_by_role("table", name="To review").get_by_role("button", name=TITLE, exact=True)
    opener.click()
    sheet = page.get_by_role("dialog", name=TITLE)
    expect(sheet).to_be_visible()
    score = sheet.get_by_role("button", name="Score my fit", exact=True)
    tailor = sheet.get_by_role("button", name="Tailor resume", exact=True)
    expect(score).to_be_visible()
    expect(tailor).to_be_visible()
    assert pending
    assert _contained(page) == []
    for action in (score, tailor):
        expect(action).to_be_disabled()
        action.evaluate("button => button.focus()")
        assert sheet.evaluate("el => el.contains(document.activeElement)")
    for route in pending:
        route.fulfill(json={"key_set": False, "resume_tex_found": False})
    expect(sheet.get_by_role("button", name="Set up in Settings")).to_be_visible()
    assert sheet.evaluate("el => el.contains(document.activeElement)")
    assert _contained(page) == []
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
