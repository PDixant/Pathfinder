"""Measure the Your matches Title column on demo fixture data.

Phase 2 and later must keep Title at least 240 px with the inspector closed,
and at least 180 px with it open. This check records the current widths.

    python tests/title_width.py
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from browser_fixture import TITLE, FixtureApp  # noqa: E402

WIDTHS = (1000, 1100, 1280, 1300, 1340, 1366, 1440, 1536, 1920)
CLOSED_MIN = 240
OPEN_MIN = 180
HEIGHT = 800


def _nav(page, name: str):
    return page.get_by_role("complementary", name="Sidebar").get_by_role("button", name=name)


def _title_width(page) -> float:
    cell = page.locator('table[aria-label="Your matches"] th.col-title')
    cell.wait_for(state="attached")
    width = cell.evaluate("el => el.getBoundingClientRect().width")
    return float(width)


def measure() -> list[dict]:
    rows: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="pathfinder-title-") as raw:
        app = FixtureApp(Path(raw)).start()
        try:
            with sync_playwright() as driver:
                browser = driver.chromium.launch(args=[
                    "--disable-background-networking", "--no-proxy-server",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ])
                try:
                    context = browser.new_context(
                        viewport={"width": WIDTHS[0], "height": HEIGHT},
                        service_workers="block",
                    )
                    page = context.new_page()
                    page.set_default_timeout(15000)
                    app.open(page)
                    page.get_by_role("complementary", name="Sidebar").wait_for()
                    _nav(page, "Jobs").click()
                    page.get_by_role("table", name="Your matches").wait_for()
                    page.get_by_text(TITLE, exact=True).wait_for()
                    for width in WIDTHS:
                        page.set_viewport_size({"width": width, "height": HEIGHT})
                        page.wait_for_timeout(150)
                        closed = _title_width(page)
                        page.get_by_role("row").filter(has_text=TITLE).locator("button.job-title").click()
                        page.locator(".quick-view").wait_for()
                        opened = _title_width(page)
                        page.keyboard.press("Escape")
                        page.locator(".quick-view").wait_for(state="hidden")
                        rows.append({
                            "width": width,
                            "closed": round(closed, 1),
                            "open": round(opened, 1),
                            "closed_ok": closed >= CLOSED_MIN,
                            "open_ok": opened >= OPEN_MIN,
                        })
                    context.close()
                finally:
                    browser.close()
        finally:
            app.close()
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enforce", action="store_true",
                        help="Exit 1 when Title is narrower than the Phase 2 limits.")
    args = parser.parse_args()
    rows = measure()
    print(f"{'window':>8}  {'closed':>8}  {'open':>8}  closed>=240  open>=180")
    failed = False
    for row in rows:
        print(f"{row['width']:8d}  {row['closed']:8.1f}  {row['open']:8.1f}  "
              f"{'yes' if row['closed_ok'] else 'NO':>10}  {'yes' if row['open_ok'] else 'NO':>9}")
        failed = failed or not row["closed_ok"] or not row["open_ok"]
    if args.enforce and failed:
        print("Title is narrower than the Phase 2 limits.")
        return 1
    if failed:
        print("Title is currently below the Phase 2 limits. Re-run with --enforce from Phase 2 on.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
