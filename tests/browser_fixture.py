"""Loopback-only production bundle and API fixtures for the browser gate and Jobs profile."""
import argparse
import csv
import datetime as dt
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

import requests

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "fixture-only"
TITLE = "Fixture: Apply control"
OLDER = "Fixture: Older match"
CLOSED = "Fixture: Older application"
KEY = "fixture:new"


class FixtureApp:
    def __init__(self, path, *, size=0, fresh=False, invalid=False):
        self.home = path / "data"
        self.home.mkdir(parents=True)
        self.log_path = path / "server.log"
        self.size = size
        self.fresh = fresh
        self.invalid = invalid
        self.port = 0
        self.process = None
        self.http = requests.Session()
        self.http.trust_env = False
        self.http.headers["X-Token"] = TOKEN

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.port}"

    def api(self, path, method="GET", *, timeout=10, **kwargs):
        response = self.http.request(method, f"{self.origin}/api/{path}", timeout=timeout, **kwargs)
        assert response.ok, f"{method} {path}: {response.status_code} {response.text[:400]}"
        return response

    def start(self):
        env = os.environ.copy()
        for key in ("SERPER_API_KEY", "BRAVE_API_KEY", "SERPAPI_API_KEY", "HUNTER_API_KEY",
                    "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "ANTHROPIC_API_KEY"):
            env.pop(key, None)
        env.update(JOBWATCHER_HOME=str(self.home), HOME=str(self.home), XDG_CONFIG_HOME=str(self.home))
        with self.log_path.open("a", encoding="utf-8") as log:
            self.process = subprocess.Popen(
                [sys.executable, __file__, "--serve", "--size", str(self.size), "--port", str(self.port),
                 *(["--fresh"] if self.fresh else []), *(["--invalid"] if self.invalid else [])],
                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
            )
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and self.process.poll() is None:
            output = self.log_path.read_text(encoding="utf-8")
            ports = [line.split()[1] for line in output.splitlines() if line.startswith("FIXTURE_PORT ")]
            if ports:
                self.port = int(ports[-1])
                try:
                    self.api("ping", timeout=0.25)
                    return self
                except requests.ConnectionError:
                    pass
                except requests.Timeout:
                    pass
            time.sleep(0.03)
        self.stop()
        raise AssertionError(f"Fixture server did not start:\n{self.log_path.read_text(encoding='utf-8')}")

    def stop(self):
        if self.process is None:
            return
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.process = None

    def close(self):
        self.stop()
        self.http.close()

    def open(self, page):
        page.goto(f"{self.origin}/#token={TOKEN}&events={TOKEN}")


def _loopback_only():
    """Block outbound Internet even if a fixture accidentally reaches a real adapter."""
    connect, connect_ex, resolve = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def local(host):
        if host not in (None, "localhost") and not (
            isinstance(host, str) and _is_loopback(host)
        ):
            raise RuntimeError(f"Browser fixture blocked non-loopback networking: {host!r}")

    def checked(fn):
        def invoke(sock, address):
            if sock.family in (socket.AF_INET, socket.AF_INET6):
                local(address[0])
            return fn(sock, address)
        return invoke

    def lookup(host, *args, **kwargs):
        local(host)
        return resolve(host, *args, **kwargs)

    socket.socket.connect = checked(connect)
    socket.socket.connect_ex = checked(connect_ex)
    socket.getaddrinfo = lookup


def _is_loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _seed(home, size, fresh, invalid):
    from jobwatcher.config import load_config
    from jobwatcher.store import PostingStore
    from jobwatcher.tracked import connect, db_path, set_meta

    companies = home / "my_companies.csv"
    if companies.exists():
        return  # process restart keeps settings, tracker and setup exactly as they were
    names = [f"Fixture Company {i:03d}" for i in range(100 if size else 1)]
    with companies.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["company", "board", "slug", "enabled", "tier", "score", "region"])
        writer.writerows((name, "greenhouse", f"fixture-{i}", "yes", "B", 60 + i % 20, "Vancouver / BC")
                         for i, name in enumerate(names))
    if invalid:
        (home / "my_settings.toml").write_text("[jobs\n", encoding="utf-8")
        return
    if fresh:
        return
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    cfg = load_config()
    if not size:
        records = [
            (KEY, TITLE, names[0], now, "New", True),
            ("fixture:older", OLDER, names[0], now - dt.timedelta(days=6), "New", True),
            ("fixture:closed", CLOSED, names[0], now - dt.timedelta(days=30), "Applied", False),
        ]
    else:
        roles = ("Software Engineer", "Full Stack Developer", "Frontend Engineer", "Platform Engineer", "Data Engineer")
        records = [
            (f"fixture:{i:05d}", f"{roles[i % len(roles)]} — team {i // 100:03d}-{i % 11:02d}", names[i % len(names)],
             now - dt.timedelta(hours=i % 240, seconds=i), "Applied" if i % 9 == 0 else "New", i % 13 != 0)
            for i in range(size)
        ]
    batches = {name: [] for name in names}
    rows = []
    for i, (key, title, company, found, status, opened) in enumerate(records):
        url = f"https://careers.example.invalid/job/{i}"
        locations = ["Vancouver, BC", "Remote (Canada)"] if i % 3 == 0 else ["Vancouver, BC"]
        row = dict(key=key, title=title, company=company, found=found.isoformat(), posted=found.isoformat(),
                   status=status, open=opened, region="Vancouver / BC", locations=locations, provider="greenhouse",
                   url=url, level="Mid", stack=["Python", "SQL"], notes="Fixture application notes" if status == "Applied" else "")
        rows.append((key, json.dumps(row)))
        text = (
            f"<h2>{title}</h2><p>{company} is hiring in Vancouver for its product team. "
            "Build Python and SQL services, write TypeScript interfaces, and monitor production. "
            f"{3 + i % 6}+ years of experience. Salary CAD $200,000–$300,000. Hybrid schedule.</p>"
            "<p>Partner with a cross-functional team on design, accessibility and performance.</p>" * 8
        )
        batches[company].append(dict(key=key, title=title, url=url, locations=locations, posted=found, text=text))
    db = connect(cfg)
    try:
        with db:
            db.executemany("INSERT INTO jobs (key, data) VALUES (?, ?)", rows)
            set_meta(db, "setup_done", "fixture")
    finally:
        db.close()
    store = PostingStore(db_path(cfg))
    try:
        for i, (company, postings) in enumerate(batches.items()):
            store.save_board(f"greenhouse:fixture-{i}", company, "greenhouse", postings, now,
                             complete=True, first_time=False)
        with store.db:
            store.db.executemany("UPDATE postings SET open=0, closed=? WHERE key=?",
                                 [(now.isoformat(), key) for key, _, _, _, _, opened in records if not opened])
    finally:
        store.db.close()


def _serve(args):
    sys.path.insert(0, str(ROOT))
    _loopback_only()
    import uvicorn
    from jobwatcher import server
    from jobwatcher.base import CANCEL, emit, part_of_run

    def offline_run(*_args, run_id=None, control=None, offline=False, **_kwargs):
        part_of_run(True, run_id)
        CANCEL.clear()
        if control:
            control.attach()
        try:
            # POST /api/runs must reach the browser before board progress events; otherwise SSE
            # updates are dropped while state.run is still null (see ui/src/live.ts).
            time.sleep(0.25)
            if offline:
                emit("run_finished", status="finished", new=0, run_id=run_id)
                return []
            emit("boards_started", total=2, run_id=run_id)
            emit("board_done", company="Fixture Company 000", done=1, total=2, outcome="read", run_id=run_id)
            # Wait for the real cancel endpoint to release the run, never for a provider response.
            if not CANCEL.wait(timeout=30):
                emit("run_failed", error="Fixture scan timed out waiting for cancellation", run_id=run_id)
            else:
                emit("run_finished", status="cancelled", new=0, run_id=run_id)
            return []
        finally:
            part_of_run(False)
            CANCEL.clear()

    from jobwatcher import runner

    runner.run_once = offline_run
    server.run_once = offline_run
    from jobwatcher import __version__ as APP_VERSION
    server.updates.check = lambda *_args, **_kwargs: {
        "available": False, "newer": False, "kind": "git", "current": APP_VERSION,
        "checked": dt.datetime.now(dt.timezone.utc).isoformat(), "changes": [],
        "can_update": False, "problem": None, "url": None, "latest": APP_VERSION,
        "news": [], "behind": None, "commit": None, "date": None, "installed": False,
    }
    _seed(Path(os.environ["JOBWATCHER_HOME"]), args.size, args.fresh, args.invalid)
    app = server.create_app(TOKEN, events_token=TOKEN)
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", args.port))
        print(f"FIXTURE_PORT {sock.getsockname()[1]}", flush=True)
        config = uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=1)
        uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--size", type=int, default=0)
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--invalid", action="store_true")
    _serve(parser.parse_args())
    raise SystemExit(0)


import pytest  # noqa: E402 — --serve subprocess exits above


@pytest.fixture
def apps(tmp_path):
    instances = []

    def start(**kwargs):
        instance = FixtureApp(tmp_path / str(len(instances)), **kwargs)
        instances.append(instance)
        return instance.start()

    yield start
    for instance in reversed(instances):
        instance.close()


@pytest.fixture(scope="session")
def browser():
    # This gate is invoked explicitly: a missing Python package or Chromium is an error.
    from playwright.sync_api import sync_playwright

    with sync_playwright() as driver:
        instance = driver.chromium.launch(args=[
            "--disable-background-networking", "--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
        ])
        yield instance
        instance.close()


@pytest.fixture
def pages(browser):
    contexts = []

    def new(app, size=(1366, 800)):
        context = browser.new_context(viewport=dict(zip(("width", "height"), size)), service_workers="block")
        denied, errors = [], []
        contexts.append((context, denied, errors))

        def restrict(route):
            url = urlsplit(route.request.url)
            if f"{url.scheme}://{url.netloc}" == app.origin:
                route.continue_()
            else:
                denied.append(route.request.url)
                route.abort()

        context.route("**/*", restrict)
        page = context.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        return page

    yield new
    for context, _, _ in contexts:
        context.close()
    denied = [url for _, blocked, _ in contexts for url in blocked]
    errors = [error for _, _, raised in contexts for error in raised]
    assert not denied, f"Browser attempted non-fixture requests: {denied}"
    assert not errors, f"Browser script errors: {errors}"
