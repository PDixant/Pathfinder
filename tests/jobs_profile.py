"""Opt-in Jobs benchmark: python -m pytest -q -s tests/jobs_profile.py."""
from collections import Counter
import json
import os
from pathlib import Path
import platform
import statistics
import time
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

pytest.register_assert_rewrite("browser_fixture")
from browser_fixture import TOKEN
pytest_plugins = ("browser_fixture",)

ROW = 'table[aria-label="To review"] tbody tr[tabindex]'
SAMPLES = 5
BURST_EDITS = 8
BURST_INTERVAL_MS = 100
OBSERVE_MS = 2000


def _measure(app, route):
    start = time.perf_counter()
    response = app.api(route, timeout=90)
    ms = round((time.perf_counter() - start) * 1000, 1)
    return {"ms": ms, "bytes": len(response.content), "rows": len(response.json())}


def _visible(page):
    return page.wait_for_function(
        """(selector) => {
            const row = document.querySelector(selector);
            return row?.getBoundingClientRect().height > 0 && performance.now();
        }""",
        arg=ROW, timeout=90000,
    ).json_value()


def _navigation(page, app, *, reload=False):
    if reload:
        page.reload(wait_until="commit")
    else:
        page.goto(f"{app.origin}/#/jobs", wait_until="commit")
    visible = _visible(page)
    jobs = page.evaluate("""() => performance.getEntriesByName(location.origin + "/api/jobs")[0]?.toJSON()""")
    assert jobs and jobs["responseEnd"] > 0
    return {
        "first_row_ms": round(visible, 1),
        "jobs_response_end_ms": round(jobs["responseEnd"], 1),
        "after_jobs_response_ms": round(visible - jobs["responseEnd"], 1),
        "jobs_browser_body_bytes": jobs["decodedBodySize"],
    }


def _rss_kib(app):
    """Linux high-water mark including the complete Python process, not Chromium."""
    status = Path(f"/proc/{app.process.pid}/status")
    if status.exists():
        return int(next(line.split()[1] for line in status.read_text().splitlines() if line.startswith("VmHWM:")))
    return None


def _counts(requests):
    counts = Counter(requests)
    return {"api_gets": sum(counts.values()), "jobs_gets": counts["/api/jobs"],
            "today_gets": counts["/api/jobs/today"], "paths": dict(sorted(counts.items()))}


def _observe_requests(page):
    requests, bodies = [], []

    def request_started(request):
        path = urlsplit(request.url).path
        if request.method == "GET" and path.startswith("/api/"):
            requests.append(path)

    def response_finished(request):
        if request.method == "GET" and urlsplit(request.url).path == "/api/jobs":
            response = request.response()
            if response and response.ok:
                bodies.append(len(response.body()))

    page.on("request", request_started)
    page.on("requestfinished", response_finished)
    return requests, bodies


def _profile_page(app, pages):
    page = pages(app)
    # Authenticate a direct Jobs navigation without Today prefetch warming the rank cache.
    page.add_init_script(
        # Direct navigation skips the launch hash. Seed both fixture credentials just as
        # browser_fixture.open does, otherwise the SSE connection gets a 401 on every reload.
        f"if (location.origin === {json.dumps(app.origin)}) {{"
        f"sessionStorage.setItem('jw.token', {json.dumps(TOKEN)});"
        f"sessionStorage.setItem('jw.events', {json.dumps(TOKEN)});"
        "}"
    )
    return page


@pytest.mark.parametrize("size", [1000, 10000])
def test_jobs_profile(size, apps, pages):
    api_app = apps(size=size)
    today_cold = _measure(api_app, "jobs/today")  # no rich Jobs rank cache yet
    before_jobs = _rss_kib(api_app)
    jobs_cold = _measure(api_app, "jobs")
    jobs_warm = [_measure(api_app, "jobs") for _ in range(SAMPLES)]
    today_warm = [_measure(api_app, "jobs/today") for _ in range(SAMPLES)]
    api_peak = _rss_kib(api_app)
    assert jobs_cold["rows"] == size
    assert today_cold["rows"] == size - (size + 12) // 13
    assert all(sample["rows"] == size for sample in jobs_warm)

    app = apps(size=size)  # independently cold process for first browser navigation
    page = _profile_page(app, pages)
    offline = page.get_by_text("Reconnecting to the app")
    cold_nav = _navigation(page, app)
    warm_nav = [_navigation(page, app, reload=True) for _ in range(SAMPLES)]
    expect(offline).to_be_hidden()

    # Use a separate, already-warm backend for edits so interrupted requests aren't
    # retried during the reconnect measurement.
    burst_page = _profile_page(api_app, pages)
    _navigation(burst_page, api_app)
    expect(burst_page.get_by_text("Reconnecting to the app")).to_be_hidden()
    requests, bodies = _observe_requests(burst_page)

    start = time.perf_counter()
    for edit in range(BURST_EDITS):
        api_app.api("jobs", "PATCH", params={"key": f"fixture:{edit + 1:05d}"}, json={"notes": f"Profile edit {edit}"})
        if edit != BURST_EDITS - 1:
            burst_page.wait_for_timeout(BURST_INTERVAL_MS)
    burst_send_ms = round((time.perf_counter() - start) * 1000, 1)
    burst_page.wait_for_timeout(OBSERVE_MS)  # measure request amplification over the fixed observation window
    burst = {**_counts(requests), "jobs_completed": len(bodies), "jobs_bytes_received": sum(bodies),
             "edit_send_ms": burst_send_ms}
    burst_page.context.close()
    api_app.stop()

    requests, bodies = _observe_requests(page)
    app.stop()
    expect(offline).to_be_visible(timeout=10000)
    app.start()
    start = time.perf_counter()
    expect(offline).to_be_hidden(timeout=10000)
    reconnect_ms = round((time.perf_counter() - start) * 1000, 1)
    page.wait_for_timeout(OBSERVE_MS)
    reconnect = {**_counts(requests), "jobs_completed": len(bodies), "jobs_bytes_received": sum(bodies),
                 "connected_ms_from_ready": reconnect_ms}
    expect(page.locator(ROW).first).to_be_visible()
    print(json.dumps({
        "jobs": size, "platform": platform.platform(), "python": platform.python_version(),
        "chromium": page.context.browser.version,
        "api": {"jobs_cold": jobs_cold, "jobs_warm": jobs_warm, "today_cold": today_cold,
                "today_warm": today_warm, "rss_hwm_before_jobs_kib": before_jobs, "rss_hwm_after_jobs_kib": api_peak},
        "browser": {"cold": cold_nav, "warm": warm_nav,
                    "warm_first_row_median_ms": statistics.median(sample["first_row_ms"] for sample in warm_nav)},
        "burst": {**burst, "edits": BURST_EDITS, "interval_ms": BURST_INTERVAL_MS, "observe_ms": OBSERVE_MS},
        "reconnect": {**reconnect, "observe_ms": OBSERVE_MS},
        "revision": os.getenv("PATHFINDER_PROFILE_REVISION", "working tree"),
    }, sort_keys=True))
