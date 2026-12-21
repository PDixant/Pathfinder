"""Phase 0: Amplitude stays off, job opens stay local, secrets stay out of logs."""
import ast
import json
import sys
import types
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from jobwatcher import amplitude_client, telemetry
from jobwatcher.base import redact
from jobwatcher.config import load_config


fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from jobwatcher.server import create_app  # noqa: E402


TOKEN = "phase0-app-token-value"
EVENTS = "phase0-events-token-value"
DUMMY_KEY = "synthetic-amplitude-key-not-real"
JOB_KEY = "greenhouse:acme:phase0"


@pytest.fixture
def cfg():
    return load_config()


@pytest.fixture(autouse=True)
def clean_telemetry(cfg, monkeypatch):
    monkeypatch.setenv("AMPLITUDE_API_KEY", DUMMY_KEY)
    # create_app() would otherwise switch the shared test folder to app edits and
    # break later Excel-based end-to-end outreach tests.
    monkeypatch.setattr("jobwatcher.server.use_app_for_edits", lambda cfg: False)
    telemetry.clear_history(cfg)
    telemetry.set_options(cfg, local_logging=True, share_weekly=False)
    yield
    telemetry.clear_history(cfg)


def _open(client, key=JOB_KEY):
    return client.post("/api/opened", json={"key": key, "place": "matches"})


class _Outbound:
    def __init__(self):
        self.calls = []

    def track(self, event):
        self.calls.append(("track", getattr(event, "event_type", None), getattr(event, "device_id", None)))

    def init_client(self, *args, **kwargs):
        self.calls.append(("init", args, kwargs))
        raise AssertionError("Amplitude client must not be constructed")

    def urlopen(self, *args, **kwargs):
        self.calls.append(("urlopen", args, kwargs))
        raise AssertionError("outbound analytics transport must not run")


def _assert_no_amplitude(outbound):
    assert outbound.calls == []
    assert amplitude_client.get_client() is None
    assert amplitude_client.track_event("Job Opened", device_id=TOKEN) is False


@contextmanager
def _watch_outbound(outbound):
    """Catch Amplitude construction and outbound HTTP even if the SDK is absent.

    Core CI installs only the lean test extras, so importing ``amplitude``
    must not be required for these checks.
    """
    class _Amplitude:
        def __init__(self, *args, **kwargs):
            outbound.init_client(*args, **kwargs)

        def track(self, event):
            outbound.track(event)

    fake = types.ModuleType("amplitude")
    fake.Amplitude = _Amplitude
    previous = sys.modules.get("amplitude")
    sys.modules["amplitude"] = fake
    try:
        with ExitStack() as stack:
            stack.enter_context(patch("urllib.request.urlopen", outbound.urlopen))
            if previous is not None:
                stack.enter_context(patch.object(previous.Amplitude, "__init__", outbound.init_client))
                stack.enter_context(patch.object(previous.Amplitude, "track", outbound.track))
            yield
    finally:
        if previous is None:
            sys.modules.pop("amplitude", None)
        else:
            sys.modules["amplitude"] = previous


def test_track_event_is_noop_even_with_key():
    outbound = _Outbound()
    with _watch_outbound(outbound):
        _assert_no_amplitude(outbound)


@pytest.mark.parametrize("local_logging,share_weekly", [
    (True, False),
    (False, False),
    (True, True),
    (False, True),
])
def test_job_open_sends_nothing(cfg, local_logging, share_weekly):
    telemetry.set_options(cfg, local_logging=local_logging, share_weekly=share_weekly)
    outbound = _Outbound()
    with _watch_outbound(outbound):
        with TestClient(create_app(TOKEN, events_token=EVENTS), base_url="http://127.0.0.1",
                        headers={"X-Token": TOKEN}) as client:
            assert _open(client).json() == {"ok": True}
            report = client.get("/api/opened").json()
            assert report["opens"] >= 1
        _assert_no_amplitude(outbound)
    preview = telemetry.preview(cfg)
    blob = json.dumps(preview)
    assert TOKEN not in blob
    assert EVENTS not in blob
    assert DUMMY_KEY not in blob
    if local_logging:
        assert preview["jobs_funnel_week"]["opens_total"] >= 1
    else:
        assert preview["jobs_funnel_week"]["opens_total"] == 0


def test_create_app_does_not_start_amplitude():
    outbound = _Outbound()
    with _watch_outbound(outbound):
        with TestClient(create_app(TOKEN, events_token=EVENTS), base_url="http://127.0.0.1",
                        headers={"X-Token": TOKEN}) as client:
            status = client.get("/api/telemetry").json()
            assert status["cloud_upload_ready"] is False
        _assert_no_amplitude(outbound)
        cleaned = redact(f"opened with {TOKEN} events {EVENTS} key {DUMMY_KEY}")
        assert TOKEN not in cleaned
        assert EVENTS not in cleaned
        assert DUMMY_KEY not in cleaned


def test_redact_covers_amplitude_key_and_runtime_tokens(monkeypatch):
    monkeypatch.setenv("AMPLITUDE_API_KEY", DUMMY_KEY)
    with TestClient(create_app(TOKEN, events_token=EVENTS), base_url="http://127.0.0.1",
                    headers={"X-Token": TOKEN}):
        text = f"opened with {TOKEN} events {EVENTS} key {DUMMY_KEY}"
        cleaned = redact(text)
    assert TOKEN not in cleaned
    assert EVENTS not in cleaned
    assert DUMMY_KEY not in cleaned
    assert "****" in cleaned


def test_production_modules_do_not_import_amplitude():
    repo = Path(__file__).resolve().parent.parent
    paths = [repo / name for name in ("app.py", "outreach.py", "job_watcher.py")]
    paths.extend(sorted((repo / "jobwatcher").glob("*.py")))
    for path in paths:
        if path.name == "amplitude_client.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all("amplitude" not in alias.name for alias in node.names), path.name
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                names = [alias.name for alias in node.names]
                assert "amplitude" not in module, path.name
                assert all("amplitude" not in name for name in names), path.name
                assert "track_event" not in names, path.name
                assert not (module.endswith("amplitude_client") and "get_client" in names), path.name
