"""The first module-contract slice: ntfy provider, alerts routes, and durable owners.

Old JSON, Excel, and SQLite fixtures still load. pathfinder and jobwatcher stay
aliases of the same desktop entry. Lint for this change is pyflakes on the
modules named below.
"""
import ast
import json
import sqlite3
from pathlib import Path

import pytest

from jobwatcher import alerts
from jobwatcher.alerts import AlertDelivery, NtfyAlerts
from jobwatcher.contracts import DURABLE_OBJECTS, REMAINING
from jobwatcher.store import POSTINGS_SCHEMA, PostingStore
from jobwatcher.tracker import read_excel_edits
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parent.parent
TOUCHED = (
    "jobwatcher/__init__.py",
    "jobwatcher/alerts.py",
    "jobwatcher/alerts_api.py",
    "jobwatcher/contracts.py",
    "jobwatcher/server.py",
    "tests/test_module_contracts.py",
)


def _route_modules(routes):
    found = {}
    for route in routes:
        original = getattr(route, "original_router", None)
        if original is not None:
            found.update(_route_modules(original.routes))
            continue
        endpoint = getattr(route, "endpoint", None)
        path = getattr(route, "path", None)
        if path and endpoint is not None:
            found[path] = endpoint.__module__
    return found


def _imports(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            found.append((node.module, tuple(alias.name for alias in node.names)))
    return found


def test_migrated_modules_use_explicit_imports():
    for path in ("jobwatcher/alerts.py", "jobwatcher/alerts_api.py", "jobwatcher/contracts.py"):
        assert all("*" not in names for _, names in _imports(path))
    init = _imports("jobwatcher/__init__.py")
    assert ("alerts", ("NtfyAlerts",)) in init
    assert ("contracts", ("DURABLE_OBJECTS", "REMAINING")) in init
    server = _imports("jobwatcher/server.py")
    assert ("alerts_api", ("alerts_router",)) in server
    source = (ROOT / "jobwatcher/server.py").read_text(encoding="utf-8")
    assert "def alerts_test" not in source and "def alerts_topic" not in source


def test_ntfy_provider_builds_the_same_request(monkeypatch):
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    sent = []

    class Reply:
        status_code = 200

    monkeypatch.setattr(alerts.requests, "post", lambda url, data=None, headers=None, timeout=None, **kwargs: sent.append(
        (url, data, headers, timeout)) or Reply())
    ntfy = NtfyAlerts()
    assert ntfy.send({"alerts": {}}, "Hello", "Body") is False
    assert sent == []
    cfg = {"alerts": {"ntfy_topic": "jobwatcher-abc", "ntfy_server": "https://ntfy.sh/"}}
    assert ntfy.send(cfg, "Café", "Maple: Frontend", "https://x") is True
    url, data, headers, timeout = sent[0]
    assert url == "https://ntfy.sh/jobwatcher-abc"
    assert data == b"Maple: Frontend" and headers["Click"] == "https://x"
    assert headers["Title"] == "Caf?" and headers["Tags"] == "briefcase" and timeout == 10
    assert isinstance(ntfy.delivery(cfg, "Café", "Body"), AlertDelivery)


def test_ntfy_failure_and_wording_stay_put(monkeypatch):
    monkeypatch.delenv("NTFY_TOPIC", raising=False)

    def down(*args, **kwargs):
        raise alerts.requests.RequestException("down")

    monkeypatch.setattr(alerts.requests, "post", down)
    assert alerts.send({"alerts": {"ntfy_topic": "topic"}}, "T", "M") is False

    class Rejected:
        status_code = 403

    monkeypatch.setattr(alerts.requests, "post", lambda *args, **kwargs: Rejected())
    assert alerts.send({"alerts": {"ntfy_topic": "topic"}}, "T", "M") is False
    assert alerts.new_matches({"alerts": {"ntfy_topic": ""}}, [{"company": "A", "title": "B"}]) is False
    assert alerts.suggest_topic().startswith("jobwatcher-") and len(alerts.suggest_topic()) > 20
    assert "save_json" not in (ROOT / "jobwatcher/alerts.py").read_text(encoding="utf-8")
    assert "sqlite" not in (ROOT / "jobwatcher/alerts.py").read_text(encoding="utf-8")


def test_alert_routes_keep_the_old_json(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from jobwatcher.alerts_api import AlertSent, AlertTopic
    from jobwatcher.server import create_app

    assert set(AlertTopic.model_fields) == {"topic"}
    assert set(AlertSent.model_fields) == {"sent"}
    monkeypatch.setattr("jobwatcher.server.use_app_for_edits", lambda cfg: False)
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    with TestClient(create_app("t"), base_url="http://127.0.0.1", headers={"X-Token": "t"}) as client:
        missing = client.post("/api/alerts/test")
        assert missing.status_code == 400
        assert missing.json()["detail"] == "Make your ntfy topic first, in Settings under Runs and alerts."
        topic = client.get("/api/alerts/topic")
        assert topic.status_code == 200 and set(topic.json()) == {"topic"}
        assert topic.json()["topic"].startswith("jobwatcher-")
        routes = _route_modules(client.app.routes)
        assert routes["/api/alerts/test"] == routes["/api/alerts/topic"] == "jobwatcher.alerts_api"

        monkeypatch.setenv("NTFY_TOPIC", "jobwatcher-test")

        class Reply:
            status_code = 500

        monkeypatch.setattr(alerts.requests, "post", lambda *args, **kwargs: Reply())
        refused = client.post("/api/alerts/test")
        assert refused.status_code == 400
        assert refused.json()["detail"] == "ntfy didn't accept the alert. Check the topic and server."

        class Ok:
            status_code = 204

        monkeypatch.setattr(alerts.requests, "post", lambda *args, **kwargs: Ok())
        sent = client.post("/api/alerts/test")
        assert sent.status_code == 200 and sent.json() == {"sent": True}


def test_durable_owners_name_real_modules_and_the_old_fixtures():
    package = {path.stem for path in (ROOT / "jobwatcher").glob("*.py")}
    roots = {path.stem for path in ROOT.glob("*.py")}
    allowed = package | roots | {"shared"}
    ids = [item.id for item in DURABLE_OBJECTS]
    assert len(ids) == len(set(ids))
    assert {item.kind for item in DURABLE_OBJECTS} >= {"json", "xlsx", "sqlite"}
    for item in DURABLE_OBJECTS:
        assert item.owner in allowed
        assert item.path and item.note
    secrets = next(item for item in DURABLE_OBJECTS if item.id == "secrets")
    assert secrets.owner == "keys"
    shared = {item.id for item in DURABLE_OBJECTS if item.owner == "shared"}
    assert shared == {"app-meta", "board-readings", "run-state"}
    assert REMAINING and all(isinstance(item, str) and item for item in REMAINING)


def test_legacy_json_jobs_still_migrate(tmp_path, monkeypatch):
    from jobwatcher import tracked

    state_path = tmp_path / "job_watcher_state.json"
    job = {"key": "legacy:1", "company": "Maple", "title": "Engineer", "status": "New", "notes": "kept"}
    state_path.write_text(json.dumps({"jobs": {"legacy:1": job}, "resolved": {}, "companies": {}}), encoding="utf-8")
    monkeypatch.setattr(tracked, "STATE_PATH", state_path)
    monkeypatch.setattr(tracked, "BASE", tmp_path)
    cfg = {"postings_db": str(tmp_path / "postings.db")}
    assert tracked.load_jobs(cfg)["legacy:1"]["notes"] == "kept"
    assert (tmp_path / "job_watcher_state.before-database.json").is_file()
    assert tracked.load_jobs(cfg)["legacy:1"]["title"] == "Engineer"
    raw = json.loads(state_path.read_text(encoding="utf-8"))
    assert raw["jobs"]["legacy:1"]["notes"] == "kept"


def test_older_excel_tracker_edits_still_read(tmp_path):
    book = Workbook()
    sheet = book.active
    sheet.title = "Jobs"
    sheet.append(["Found", "Company", "Status", "Notes", "Key"])
    sheet.append(["2020-01-01", "Maple", "Interviewing", "call back", "legacy:1"])
    path = tmp_path / "job_tracker.xlsx"
    book.save(path)
    book.close()
    assert read_excel_edits(path) == {"legacy:1": {"status": "Interviewing", "notes": "call back"}}

    current = Workbook()
    jobs = current.active
    jobs.title = "Jobs"
    jobs.append(["Status", "Notes", "Outreach", "Key"])
    jobs.append(["Applied", "hello", "Sent", "legacy:2"])
    current_path = tmp_path / "current.xlsx"
    current.save(current_path)
    current.close()
    assert read_excel_edits(current_path)["legacy:2"] == {
        "status": "Applied", "notes": "hello", "outreach": "Sent"}


def test_existing_postings_sqlite_still_opens(tmp_path):
    path = tmp_path / "postings.db"
    db = sqlite3.connect(path)
    db.executescript(POSTINGS_SCHEMA)
    db.execute(
        "INSERT INTO postings (key, board, company, provider, title, locations, url, posted,"
        " first_seen, last_seen, open, baseline, text) VALUES (?,?,?,?,?,?,?,?,?,?,1,0,?)",
        ("gh:1", "maple", "Maple", "greenhouse", "Engineer", '["Toronto"]',
         "https://example.com/j", None, "2020-01-01T00:00:00+00:00", "2020-01-01T00:00:00+00:00", None),
    )
    db.commit()
    db.close()
    store = PostingStore(path)
    try:
        row = store.open_postings()[0]
        assert row["key"] == "gh:1" and row["title"] == "Engineer" and row["provider"] == "greenhouse"
        assert json.loads(row["locations"]) == ["Toronto"]
    finally:
        store.close()


def test_both_cli_aliases_remain():
    try:
        import tomllib
    except ImportError:  # pragma: no cover
        import tomli as tomllib
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["pathfinder"] == scripts["jobwatcher"] == "jobwatcher.desktop:main"
    watcher = (ROOT / "job_watcher.py").read_text(encoding="utf-8")
    assert "from jobwatcher.cli import main" in watcher
    assert "from jobwatcher.desktop import main" in (ROOT / "app.py").read_text(encoding="utf-8")


def test_touched_modules_are_the_contract_slice():
    """The patch stays off updater, scheduler, freshness, privacy, and Jobs hot paths."""
    forbidden = {
        "jobwatcher/updates.py", "jobwatcher/scheduler.py", "jobwatcher/runner.py",
        "jobwatcher/store.py", "jobwatcher/systems.py", "jobwatcher/boards.py",
        "jobwatcher/ranking.py", "jobwatcher/signals.py", "jobwatcher/safeweb.py",
        "jobwatcher/keys.py", "jobwatcher/config.py",
    }
    assert forbidden.isdisjoint(TOUCHED)
