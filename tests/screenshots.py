"""Capture the main Pathfinder screens on demo fixture data.

Used by later redesign PRs for before and after shots. Never reads the owner's
home, .env, or keys: the fixture server uses a throwaway folder.

    python tests/screenshots.py --out /tmp/pathfinder-shots
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from browser_fixture import FixtureApp  # noqa: E402

SIZES = ((1000, 640), (1280, 800), (1340, 880), (1440, 900))
SCREENS = (
    ("today", "Today", None),
    ("jobs", "Jobs", "Your matches"),
    ("close-matches", "Jobs", "Close matches"),
    ("companies", "Companies", None),
    ("applications", "Applications", None),
    ("outreach", "Outreach", None),
    ("all-saved-postings", "All saved postings", None),
    ("found-on-google", "Found on Google", None),
    ("analytics", "Stats", "Analytics"),
    ("activity", "Stats", "Activity"),
    ("settings", "Settings", None),
)


def _nav(page, name: str):
    return page.get_by_role("navigation", name="Screens").get_by_role("button", name=name)


def capture(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="pathfinder-shots-") as raw:
        app = FixtureApp(Path(raw)).start()
        try:
            with sync_playwright() as driver:
                browser = driver.chromium.launch(args=[
                    "--disable-background-networking", "--no-proxy-server",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ])
                try:
                    for width, height in SIZES:
                        context = browser.new_context(
                            viewport={"width": width, "height": height},
                            service_workers="block",
                        )
                        page = context.new_page()
                        page.set_default_timeout(15000)
                        app.open(page)
                        page.get_by_role("navigation", name="Screens").wait_for()
                        for slug, nav, tab in SCREENS:
                            _nav(page, nav).click()
                            if tab:
                                views = "Stats views" if nav == "Stats" else "Jobs views"
                                page.get_by_role("navigation", name=views).get_by_role("button", name=tab).click()
                            page.wait_for_timeout(250)
                            path = out / f"{slug}-{width}x{height}.png"
                            page.screenshot(path=str(path), full_page=False)
                            written.append(path)
                        context.close()
                finally:
                    browser.close()
        finally:
            app.close()
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("/tmp/pathfinder-shots"))
    args = parser.parse_args()
    written = capture(args.out)
    for path in written:
        print(path)
    print(f"{len(written)} screenshots in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
