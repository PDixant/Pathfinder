"""Saves, undo, reconnect-owned job fields, and Pipeline cohorts stay consistent."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Barrier

import pytest

from jobwatcher import tracked
from jobwatcher.server import pipeline_stats


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    monkeypatch.setattr(tracked, "STATE_PATH", tmp_path / "state.json")
    return {"postings_db": str(tmp_path / "postings.db")}


def _job(status="New", **extra):
    return {"key": "k", "title": "Engineer", "company": "Maple", "status": status, "open": True, **extra}


def _read(cfg, key="k"):
    return tracked.load_jobs(cfg)[key]


def test_direct_stage_move_stamps_today_and_legacy_imports_stay_undated(cfg):
    when = "2020-01-15T00:00:00+00:00"
    tracked.add_job(cfg, "direct", _job(key="direct"))
    tracked.add_job(cfg, "legacy", _job(key="legacy", status="Interviewing"))
    tracked.add_job(cfg, "dated", _job(key="dated", status="Rejected", applied=when))
    tracked.add_job(cfg, "skipped", _job(key="skipped", status="Applied"))

    direct = tracked.edit_job(cfg, "direct", {"status": "Offer"})
    legacy = tracked.edit_job(cfg, "legacy", {"status": "Rejected"})
    skipped = tracked.edit_job(cfg, "skipped", {"status": "Skipped"})
    assert direct["applied"] and "application_recorded" not in direct
    assert "applied" not in legacy and "application_recorded" not in legacy
    assert _read(cfg, "dated")["applied"] == when
    assert skipped["status"] == "Skipped" and skipped["application_recorded"] is True and "applied" not in skipped

    untouched = {"imported": _job(key="imported", status="Rejected")}
    stats = pipeline_stats({**untouched, "direct": direct, "legacy": legacy, "dated": _read(cfg, "dated"),
                            "skipped": skipped})
    assert stats["applied_total"] == 5
    assert stats["undated_applications"] == 3  # imported, legacy, and the skipped record
    assert stats["heard_back"] == 4
    assert "applied" not in untouched["imported"]


def test_undo_restores_the_exact_timestamp_unless_a_later_edit_won(cfg):
    original = "2024-05-01T00:00:00+00:00"
    tracked.add_job(cfg, "k", _job(status="Applied", applied=original, notes="keep"))
    undo = {}
    tracked.edit_job(cfg, "k", {"status": "New"}, capture=undo)
    restored = tracked.edit_job(cfg, "k", {}, undo=undo)
    assert (restored["status"], restored["applied"], restored["notes"]) == ("Applied", original, "keep")

    again = {}
    tracked.edit_job(cfg, "k", {"status": "New"}, capture=again)
    tracked.edit_job(cfg, "k", {"notes": "newer"})
    exact = tracked.edit_job(cfg, "k", {}, undo=again)
    assert exact["status"] == "Applied" and exact["applied"] == original and exact["notes"] == "newer"

    moved = {}
    current = tracked.edit_job(cfg, "k", {"status": "Offer"}, capture=moved)
    assert current["applied"] == original  # a later stage does not invent a new application date
    tracked.edit_job(cfg, "k", {"status": "Rejected"})
    with pytest.raises(tracked.JobEditConflict):
        tracked.edit_job(cfg, "k", {}, undo=moved)
    kept = _read(cfg)
    assert kept["status"] == "Rejected" and kept["applied"] == original and kept["notes"] == "newer"


def test_overlapping_edits_keep_status_and_notes(cfg):
    tracked.add_job(cfg, "k", _job())
    start = Barrier(2)

    def status():
        start.wait(timeout=5)
        tracked.edit_job(cfg, "k", {"status": "Applied"})

    def notes():
        start.wait(timeout=5)
        tracked.edit_job(cfg, "k", {"notes": "from the other save"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        tuple(pool.map(lambda fn: fn(), (status, notes)))
    job = _read(cfg)
    assert job["status"] == "Applied" and job["notes"] == "from the other save" and job["applied"]


def test_a_run_save_keeps_an_undo_and_an_unrelated_fit_score(cfg):
    tracked.add_job(cfg, "k", _job(status="Applied", applied="2024-05-01T00:00:00+00:00"))
    tracked.edit_job(cfg, "k", {"status": "New"})
    state = {"jobs": {"k": _job(status="Applied", applied="2024-05-01T00:00:00+00:00", fit={"verdict": "SKIP"},
                                notes="run copy")}}
    tracked.save_state(cfg, state, "2000-01-01T00:00:00+00:00")
    job = state["jobs"]["k"]
    assert job["status"] == "New" and "applied" not in job
    assert job["fit"]["verdict"] == "SKIP" and job["notes"] == "run copy"


def test_pipeline_board_caps_follow_ups_and_collapses_empty_lanes():
    """P2.1: at most three follow-ups by default, New off the board, empty lanes are 48px rails."""
    root = Path(__file__).resolve().parents[1]
    screen = (root / "ui" / "src" / "screens" / "Pipeline.tsx").read_text(encoding="utf-8")
    css = (root / "ui" / "src" / "styles.css").read_text(encoding="utf-8")
    assert "const FOLLOW_CAP = 3" in screen
    assert "follow_ups.slice(0, FOLLOW_CAP)" in screen
    assert 'status !== "New"' in screen
    assert "Rated apply" not in screen
    assert "Shortlisted" in screen
    assert "Draft follow-up" in screen
    assert "Check done" in screen
    assert "ApplicationStatus" not in screen
    assert re.search(r"\.board-col\.is-empty \{[^}]*flex:\s*0 0 48px", css)
    assert ".stat.is-zero" in css
    assert ".stats .week.is-current .week-bar" in css


def test_analytics_chart_fills_stay_off_paper_white():
    """Dark Sumi sets --light to paper (#FCFAF0). Analytics bars must not use that token."""
    css = (Path(__file__).resolve().parents[1] / "ui" / "src" / "styles.css").read_text(encoding="utf-8")
    start = css.index("/* analytics:")
    block = css[start:css.index("/* the run, small", start)].lower()
    assert "var(--light)" not in block
    assert "#fcfaf0" not in block and "#fff" not in block
    assert "--an-count" in block and "is-yield" in block and "is-strong" in block


def test_settings_sources_keep_one_copy_and_a_quiet_switch():
    """Settings load: one Copy TOML, no per-field Copy, Replace resume is the outline button, toasts can wait."""
    root = Path(__file__).resolve().parents[1]
    settings = (root / "ui" / "src" / "screens" / "Settings.tsx").read_text(encoding="utf-8")
    resume = (root / "ui" / "src" / "screens" / "ResumeUpload.tsx").read_text(encoding="utf-8")
    live = (root / "ui" / "src" / "live.ts").read_text(encoding="utf-8")
    assert "Copy TOML" in settings and "CopyField" not in settings
    assert 'value ? "On" : "Off"' not in settings
    assert "setLeaveGuard" in settings and "Control+S" in settings
    assert 'r?.pdf ? "button small" : "button primary"' in resume
    assert "Replace resume" in resume
    assert "export function toastDurationMs" in live
    assert "persist" in live


def test_keyboard_focus_stays_in_the_open_note(tmp_path):
    """A refresh of the job list must not move focus from the note being typed."""
    pytest.importorskip("playwright.sync_api")
    if not (Path(__file__).resolve().parents[1] / "jobwatcher" / "ui_dist" / "assets" / "app.js").exists():
        pytest.skip("interface bundle is not built")
    server = subprocess.Popen(
        [sys.executable, "-c", FOCUS_SERVER, str(tmp_path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, "JOBWATCHER_HOME": str(tmp_path)},
    )
    try:
        assert server.stdout is not None
        line = server.stdout.readline()
        assert line.startswith("PORT "), server.stderr.read() if server.stderr else line
        port = int(line.split()[1])
        from playwright.sync_api import expect, sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(f"http://127.0.0.1:{port}/#token=focus-token", wait_until="networkidle")
            page.locator(".nav-item", has_text="Jobs").click()
            row = page.get_by_role("row", name="Focus fixture")
            expect(page.get_by_text("Mark applied", exact=True)).to_have_count(0)
            expect(row.get_by_text("New", exact=True)).to_be_visible()
            expect(row.get_by_role("button", name="Apply to Focus fixture")).not_to_be_visible()
            expect(row.locator(".pay-range")).to_have_text("—")
            row.focus()
            expect(row.get_by_role("button", name="Apply to Focus fixture")).to_be_visible()
            page.get_by_role("combobox", name="Status").select_option("Skipped")
            expect(page.get_by_role("button", name="Remove Status: Skipped")).to_be_visible()
            expect(page.get_by_text("More:", exact=False)).to_have_count(0)
            page.get_by_role("button", name="Clear all").click()
            expect(row).to_be_visible()
            scroller = page.locator(".content")
            before = scroller.evaluate("el => el.scrollTop")
            row.focus()
            row.press("Enter")
            inspector = page.locator(".quick-view")
            expect(inspector).to_be_visible()
            expect(page.locator(".sheet")).to_have_count(0)
            expect(page.get_by_role("table", name="Your matches")).to_be_visible()
            assert scroller.evaluate("el => el.scrollTop") == before
            notes = page.get_by_role("textbox", name="Your notes")
            notes.click()
            notes.type("Still typing")
            page.evaluate("""async (key) => {
              await fetch("/api/opened", {method: "POST", headers: {"X-Token": "focus-token", "Content-Type": "application/json"},
                body: JSON.stringify({key, place: "focus test"})});
              window.dispatchEvent(new CustomEvent("pf:opened", {detail: key}));
            }""", "focus:1")
            page.wait_for_timeout(400)  # the jobs refetch and the drawer render that used to steal focus
            expect(notes).to_be_focused()
            expect(notes).to_have_value("Still typing")
            expect(row.get_by_text("New", exact=True)).to_be_visible()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)


FOCUS_SERVER = r"""
import sys
from pathlib import Path
import uvicorn
from jobwatcher import updates
from jobwatcher.server import create_app
from jobwatcher.tracked import add_job, connect, set_meta

updates.check = lambda *args, **kwargs: {"newer": False, "current": "1.8.0", "latest": "1.8.0",
    "can_update": False, "mode": "portable", "news": []}
home = Path(sys.argv[1])
cfg = {"postings_db": str(home / "postings.db")}
add_job(cfg, "focus:1", {"key": "focus:1", "title": "Focus fixture", "company": "Maple", "status": "New",
    "open": True, "found": "2026-12-17T20:00:00+00:00", "url": "https://jobs.example.invalid/focus"})
db = connect(cfg)
try:
    with db:
        set_meta(db, "setup_done", "focus")
finally:
    db.close()
app = create_app("focus-token")
sock = __import__("socket").socket()
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
print(f"PORT {port}", flush=True)
config = uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=1)
uvicorn.Server(config).run(sockets=[sock])
"""
