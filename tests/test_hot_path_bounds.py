"""Regression coverage for measured Jobs, retention and scan-queue bounds."""
import csv
import datetime as dt
import gzip
import json
import locale
import socket
import threading
import time

import pytest

import jobwatcher as jw
from jobwatcher.base import all_matches
from jobwatcher.config import load_config
from jobwatcher.eligibility import requirements
from jobwatcher.ranking import Ranker
from jobwatcher.signals import AUTH_RULES, RELOCATION_NO, RELOCATION_YES, read, work_auth, years_required
from jobwatcher.store import PostingStore
from jobwatcher.tracked import connect


TEXTS = [
    "Must be a Canadian citizen to access this Vancouver role.",
    "U.S. citizenship is required for this position.",
    "Citizens only. No exceptions for Toronto applicants.",
    "An active TS/SCI and public trust are discussed in onboarding.",
    "This role requires Top Secret clearance.",
    "We will not sponsor a visa, now or in the future.",
    "Visa sponsorship is not available.",
    "The museum welcomes citizen journalism and event sponsorship.",
    "Relocation assistance is offered for the move to Ottawa.",
    "No relocation is provided.",
    "RELOCATION PACKAGE available for en-CA and en-US hires.",
    "relocat\u0130on assistance",
    "Build services. 5+ years of experience with Python.",
    "Preferred qualifications\n7+ years of experience",
    "We have been around for 20 years. You need three years of experience.",
    "5+ YRS of experience in a track record of delivery.",
    "Experience with TypeScript, C++ and caf\u00e9 testing.",
    "typescript and c++ without the accent.",
    "",
]


def _direct_auth(text):
    return requirements(text) + [{"id": key, "label": label} for key, label, _needles, rx in AUTH_RULES if text and rx.search(text)]


def _direct_relocation(text):
    if not text:
        return None
    if RELOCATION_NO.search(text):
        return False
    if RELOCATION_YES.search(text):
        return True
    return None


def test_description_prechecks_match_regex_and_casefold():
    job = {"region": "Toronto", "locations": ["Toronto, ON"], "title": "Engineer"}
    for text in TEXTS:
        assert read(job, text)["work_auth"] == _direct_auth(text)
        assert read(job, text)["relocation"] == _direct_relocation(text)
    assert years_required("5+ years of experience") == 5
    assert years_required("Preferred qualifications\n7+ years of experience") is None
    assert years_required("We have shipped for 20 years. Three years of experience required.") == 3
    assert years_required("5+ YRS experience in production systems.") == 5
    ranker = Ranker({"ranking": {"enabled": True, "prefer_words": ["TypeScript", "C++", "caf\u00e9"],
                                 "good_title_words": [], "poor_title_words": [], "learn_from_choices": False},
                     "regions": [{"name": "Toronto"}], "resume": {"skills": []}, "years_experience": 0})
    samples = ["TypeScript and C++", "typescript", "A Caf\u00e9 team", "plain python", "\u0130stanbul TypeScript"]
    for text in samples:
        assert ranker.read_text(text)["words"] == all_matches(ranker.prefer, text)
    current = locale.setlocale(locale.LC_ALL)
    try:
        for name in ("C", "en_US.UTF-8", "en_CA.UTF-8", "tr_TR.UTF-8"):
            try:
                locale.setlocale(locale.LC_ALL, name)
            except locale.Error:
                continue
            assert work_auth("Must be a Canadian citizen") == _direct_auth("Must be a Canadian citizen")
    finally:
        locale.setlocale(locale.LC_ALL, current)


def test_jobs_gzip_negotiation_and_loopback_wire_bytes(tmp_path):
    pytest.importorskip("fastapi")
    pytest.importorskip("uvicorn")
    from jobwatcher.server import create_app, jobs_response
    payload = [{"key": f"k{i}", "title": "Engineer", "notes": "n" * 40} for i in range(40)]
    plain = jobs_response(_request(""), payload)
    accepted = jobs_response(_request("gzip"), payload)
    identity = jobs_response(_request("identity"), payload)
    rejected = jobs_response(_request("gzip;q=0, identity;q=1"), payload)
    other = jobs_response(_request("deflate"), payload)
    tiny = jobs_response(_request("gzip"), [{"key": "one"}])
    assert "content-encoding" not in {name.lower() for name in plain.headers}
    assert accepted.headers["content-encoding"] == "gzip"
    assert accepted.headers["vary"] == "Accept-Encoding"
    assert gzip.decompress(accepted.body) == plain.body
    assert len(accepted.body) < len(plain.body)
    for response in (identity, rejected, other):
        assert "content-encoding" not in {name.lower() for name in response.headers}
        assert response.body == plain.body
    assert "content-encoding" not in {name.lower() for name in tiny.headers}

    home = jw.BASE
    saved = tmp_path / "saved"
    saved.mkdir()
    names = ("companies.csv", "postings.db", "postings.db-wal", "postings.db-shm", "job_watcher_state.json")
    for name in names:
        if (home / name).exists():
            (home / name).replace(saved / name)
    server = None
    try:
        with (home / "companies.csv").open("w", newline="", encoding="utf-8") as stream:
            csv.writer(stream).writerows([
                ("company", "board", "slug", "enabled"), ("Fixture", "greenhouse", "fixture", "yes")])
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        rows = [(f"fixture:{i}", json.dumps({
            "key": f"fixture:{i}", "company": "Fixture", "title": f"Engineer {i}", "open": True,
            "found": now, "posted": now, "status": "New", "notes": "synthetic " * 12,
            "locations": ["Toronto"], "region": "Toronto", "url": "https://example.invalid",
            "provider": "fixture"})) for i in range(40)]
        db = connect(load_config())
        try:
            with db:
                db.executemany("INSERT INTO jobs (key, data) VALUES (?, ?)", rows)
        finally:
            db.close()
        app = create_app("bounds-token")
        port, server = _serve(app)
        encoded, decoded, headers = _raw(port, "/api/jobs", "gzip")
        assert headers["content-encoding"] == "gzip"
        assert headers["vary"] == "Accept-Encoding"
        assert headers["cache-control"] == "no-store"
        assert len(encoded) < len(decoded)
        assert json.loads(decoded)[0]["key"] == "fixture:0"
        raw, decoded, headers = _raw(port, "/api/jobs", None)
        assert "content-encoding" not in headers
        assert raw == decoded
        _today_raw, today, today_headers = _raw(port, "/api/jobs/today", "gzip")
        assert "content-encoding" not in today_headers
        assert json.loads(today)[0]["key"]
        refused, _, _ = _raw(port, "/api/jobs", "gzip", host="example.invalid")
        assert refused.startswith(b"HTTP/1.1 403")
        app.state.detach()
    finally:
        if server is not None:
            server.should_exit = True
        for name in names:
            (home / name).unlink(missing_ok=True)
            if (saved / name).exists():
                (saved / name).replace(home / name)


def test_scan_window_bounds_queue_and_cancel(tmp_path, monkeypatch):
    from jobwatcher import runner
    queued = 0
    peak = 0
    lock = threading.Lock()
    real = runner.ThreadPoolExecutor

    class Counted(real):
        def submit(self, *args, **kwargs):
            nonlocal queued, peak
            with lock:
                queued += 1
                peak = max(peak, queued)
            future = super().submit(*args, **kwargs)
            future.add_done_callback(lambda _finished: _finished_one())
            return future

    def _finished_one():
        nonlocal queued
        with lock:
            queued -= 1

    def fetch(row, *_args):
        if int(row["slug"].split("-")[1]) == 10:
            jw.CANCEL.set()
        return {"row": row, "provider": row["board"], "res": {"slug": row["slug"], "complete": True},
                "postings": [], "details": 0}

    monkeypatch.setattr(runner, "ThreadPoolExecutor", Counted)
    monkeypatch.setattr(runner, "fetch_board", fetch)
    rows = [dict(company=f"Company {i}", board=("greenhouse", "lever", "ashby")[i % 3], slug=f"board-{i}",
                 enabled="yes", status="ok") for i in range(300)]
    store = PostingStore(tmp_path / "postings.db")
    state = {"resolved": {}, "companies": {}, "jobs": {}}
    jw.CANCEL.clear()
    try:
        _, stats = runner.fetch_all({"parallel_requests": 8, "check_all_every_run": True}, state, store, rows,
                                    None, dt.datetime.now(dt.timezone.utc), dt.timedelta(days=1), None, False)
    finally:
        jw.CANCEL.clear()
        store.close()
    assert peak < 40
    assert queued == 0
    assert stats["fetched"] + stats["deferred"] == 300
    assert len(state["companies"]) == 300
    assert stats["deferred"] > 0


def test_prune_truncates_released_wal_and_keeps_tracked_text(tmp_path):
    path = tmp_path / "postings.db"
    store = PostingStore(path)
    store.db.execute("PRAGMA journal_mode=WAL")
    now = dt.datetime(2026, 12, 17, tzinfo=dt.timezone.utc)
    old = now - dt.timedelta(days=6)
    other = None
    try:
        store.save_board("fixture:1", "Fixture", "fixture", [
            {"key": "tracked", "title": "Engineer", "url": "https://example.invalid/1",
             "text": "keep this description"},
            {"key": "open-old", "title": "Engineer", "url": "https://example.invalid/2",
             "text": "drop this description"},
        ], old, True, False)
        store.save_board("fixture:1", "Fixture", "fixture", [], now, True, False)
        other = jw.sqlite3.connect(path)
        other.execute("BEGIN")
        other.execute("SELECT COUNT(*) FROM postings").fetchone()
        assert store.prune(5, {"tracked"}, now) == (0, 1)
        assert store.text_of("tracked") == "keep this description"
        assert store.text_of("open-old") is None
        wal = path.with_name(path.name + "-wal")
        held = wal.stat().st_size if wal.exists() else 0
        other.close()
        other = None
        store.prune(5, {"tracked"}, now)
        released = wal.stat().st_size if wal.exists() else 0
        assert released < held or released == 0
    finally:
        if other is not None:
            other.close()
        store.close()


def _request(encoding):
    from starlette.requests import Request
    headers = [] if encoding is None else [(b"accept-encoding", encoding.encode())]
    return Request({"type": "http", "headers": headers, "query_string": b""})


def _serve(app):
    import uvicorn
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    return port, server


def _raw(port, path, encoding, host=None):
    host = host or f"127.0.0.1:{port}"
    extra = f"Accept-Encoding: {encoding}\r\n" if encoding else ""
    message = f"GET {path} HTTP/1.1\r\nHost: {host}\r\nX-Token: bounds-token\r\n{extra}Connection: close\r\n\r\n"
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(message.encode())
        raw = b""
        while chunk := sock.recv(65536):
            raw += chunk
    if host.startswith("example."):
        return raw, b"", {}
    head, body = raw.split(b"\r\n\r\n", 1)
    headers = {line.split(":", 1)[0].lower(): line.split(":", 1)[1].strip()
               for line in head.decode().split("\r\n")[1:]}
    if headers.get("transfer-encoding") == "chunked":
        body = _unchunk(body)
    decoded = gzip.decompress(body) if headers.get("content-encoding") == "gzip" else body
    return body, decoded, headers


def _unchunk(body):
    out = b""
    while body:
        size, body = body.split(b"\r\n", 1)
        count = int(size.split(b";", 1)[0], 16)
        if count == 0:
            break
        out += body[:count]
        body = body[count + 2:]
    return out
