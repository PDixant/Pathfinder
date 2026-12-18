"""Local privacy-first telemetry: allowlist, canary, record and preview."""
import json

import pytest

from jobwatcher import telemetry
from jobwatcher.config import load_config


@pytest.fixture
def cfg():
    return load_config()


@pytest.fixture(autouse=True)
def clean_telemetry(cfg):
    telemetry.clear_history(cfg)
    telemetry.set_options(cfg, local_logging=True, share_weekly=False)
    yield
    telemetry.clear_history(cfg)


def test_unknown_event_rejected(cfg):
    assert telemetry.record(cfg, "not_a_real_event", {"x": 1}) is False


def test_unknown_property_rejected(cfg):
    assert telemetry.record(cfg, "screen_viewed", {"screen": "jobs", "company": "Acme"}) is False


def test_bad_enum_rejected(cfg):
    assert telemetry.record(cfg, "screen_viewed", {"screen": "not_a_screen"}) is False


def test_canary_pattern_catches_secrets_and_pii():
    for sample in (
        "sk-ant-api-key-value",
        "AIzaSyDummyKey",
        "github_pat_11AAAA",
        "ghp_abcdefghijklmnop",
        "user@example.com",
        "https://boards.greenhouse.io/acme",
        r"C:\Users\me\resume.pdf",
        "/Users/me/Documents/resume.pdf",
    ):
        assert telemetry._CANARY.search(json.dumps({"v": sample})), sample


def test_canary_blocks_poisoned_props(monkeypatch):
    """If a property ever accepted free text, the canary must still refuse secrets."""
    monkeypatch.setitem(telemetry.PROPS, "screen_viewed", {"screen": None})  # pretend free bool-shaped; use str via override
    # Replace rule with a permissive frozenset that includes a poison string.
    monkeypatch.setitem(
        telemetry.PROPS, "screen_viewed",
        {"screen": frozenset({"jobs", "https://evil.example/job"})},
    )
    with pytest.raises(ValueError, match="canary"):
        telemetry._clean_props("screen_viewed", {"screen": "https://evil.example/job"})


def test_record_and_preview(cfg):
    assert telemetry.record(cfg, "app_session_started", {"trigger": "launch"}) is True
    assert telemetry.record(cfg, "screen_viewed", {"screen": "jobs"}) is True
    telemetry.record_job_open(cfg, "jobs", job_key="greenhouse:acme:1")
    preview = telemetry.preview(cfg)
    assert preview["schema_version"] == telemetry.SCHEMA_VERSION
    assert preview["jobs_funnel_week"]["opens_total"] >= 1
    assert preview["screen_views"].get("jobs", 0) >= 1
    assert preview.get("install_id") in (None, "") or isinstance(preview["install_id"], str)
    # Rollup must never include the local job key (local_job_key is not exported).
    blob = json.dumps(preview)
    assert "greenhouse:acme" not in blob
    assert "https://" not in blob


def test_local_logging_off_is_noop(cfg):
    telemetry.set_options(cfg, local_logging=False)
    assert telemetry.record(cfg, "screen_viewed", {"screen": "today"}) is False
    preview = telemetry.preview(cfg)
    assert preview["screen_views"] == {}


def test_share_creates_install_id(cfg):
    st = telemetry.status(cfg)
    assert st["local_logging"] is True
    assert st["share_weekly"] is False
    telemetry.set_options(cfg, share_weekly=True)
    st = telemetry.status(cfg)
    assert st["share_weekly"] is True
    assert st["install_id_set"] is True
    assert st["install_id_preview"].endswith("…")


def test_soft_invite_after_five_opens(cfg):
    assert telemetry.should_prompt(cfg) is False
    for _ in range(5):
        telemetry.record(cfg, "job_opened_from_pathfinder", {"screen": "jobs_matches"})
    assert telemetry.should_prompt(cfg) is True
    telemetry.set_options(cfg, dismiss_prompt=True)
    assert telemetry.should_prompt(cfg) is False


def test_clear_history(cfg):
    telemetry.record(cfg, "screen_viewed", {"screen": "analytics"})
    assert telemetry.clear_history(cfg) == {"ok": True}
    assert telemetry.preview(cfg)["screen_views"] == {}


def test_telemetry_api_routes():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from jobwatcher.server import create_app

    with TestClient(create_app("tel-token"), base_url="http://127.0.0.1",
                    headers={"X-Token": "tel-token"}) as client:
        st = client.get("/api/telemetry").json()
        assert st["local_logging"] is True
        assert st["share_weekly"] is False
        assert "should_prompt" in st
        assert client.put("/api/telemetry", json={"share_weekly": True}).json()["share_weekly"] is True
        assert client.get("/api/telemetry/preview").status_code == 200
        assert client.get("/api/telemetry/export").status_code == 200
        assert client.post("/api/telemetry/screen", json={"screen": "dashboard"}).json() == {"ok": True}
        assert client.post("/api/telemetry/clear").json() == {"ok": True}
        reset = client.post("/api/telemetry/reset-install-id").json()
        assert reset["install_id_set"] is True
        client.put("/api/telemetry", json={"local_logging": True, "share_weekly": False})
