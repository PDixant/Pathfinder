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


def test_usage_for_analytics_charts(cfg):
    """Analytics charts come from allowlisted events only — no job keys or URLs."""
    import datetime as dt

    now = dt.datetime(2026, 12, 16, 15, tzinfo=dt.timezone.utc)  # Tuesday of 2026-W51
    assert telemetry.record(cfg, "app_session_started", {"trigger": "launch"}, now=now) is True
    assert telemetry.record(cfg, "app_session_ended", {"duration_bucket": "1m_to_5m"}, now=now) is True
    assert telemetry.record(cfg, "screen_viewed", {"screen": "jobs"}, now=now) is True
    assert telemetry.record(cfg, "screen_viewed", {"screen": "analytics"}, now=now) is True
    assert telemetry.record(
        cfg, "job_opened_from_pathfinder", {"screen": "jobs_matches"},
        job_key="greenhouse:acme:secret-role", now=now) is True
    assert telemetry.record(
        cfg, "job_status_changed",
        {"from_status": "new", "to_status": "applied", "had_prior_open": True, "source": "table"},
        now=now) is True
    assert telemetry.record(
        cfg, "scan_run_completed",
        {"outcome": "ok", "new_matches_bucket": "1_to_10"}, now=now) is True

    usage = telemetry.usage_for_analytics(cfg, now=now)
    assert usage["local_logging"] is True
    assert usage["has_events"] is True
    assert usage["iso_week"] == "2026-W51"
    assert len(usage["days"]) == 7
    assert usage["totals"]["sessions"] == 1
    assert usage["totals"]["opens"] == 1
    assert usage["totals"]["screen_views"] == 2
    assert usage["totals"]["status_changes"] == 1
    assert usage["totals"]["scans"] == 1
    assert usage["totals"]["active_days"] == 1
    assert any(b["label"] == "Jobs" and b["value"] == 1 for b in usage["screens"])
    assert any(b["label"] == "Jobs · matches" and b["value"] == 1 for b in usage["opens_by_screen"])
    assert any(b["label"] == "Status changes" and b["value"] == 1 for b in usage["actions"])
    assert any(b["label"] == "Scans" and b["value"] == 1 for b in usage["actions"])
    assert any(b["label"] == "1–5 min" and b["value"] == 1 for b in usage["session_durations"])
    opens_tue = next(x for x in usage["opens_by_day"] if x["day"] == "2026-12-16")
    assert opens_tue["value"] == 1
    blob = json.dumps(usage)
    assert "greenhouse" not in blob
    assert "acme" not in blob
    assert "secret-role" not in blob
    assert "https://" not in blob

    older = now - dt.timedelta(days=10)
    assert telemetry.record(cfg, "screen_viewed", {"screen": "today"}, now=older) is True
    week = telemetry.usage_for_analytics(cfg, now=now)
    ranged = telemetry.usage_for_analytics(cfg, now=now, days=14)
    assert len(week["days"]) == 7
    assert len(ranged["days"]) == 14
    assert ranged["span_days"] == 14
    assert ranged["totals"]["screen_views"] == week["totals"]["screen_views"] + 1
    assert any(x["day"] == "2026-12-06" and x["value"] == 1 for x in ranged["events_by_day"])
    blob = json.dumps(ranged)
    assert "greenhouse" not in blob and "https://" not in blob


def test_usage_respects_local_logging_off(cfg):
    telemetry.record(cfg, "screen_viewed", {"screen": "today"})
    telemetry.set_options(cfg, local_logging=False)
    usage = telemetry.usage_for_analytics(cfg)
    assert usage["local_logging"] is False
    assert usage["has_events"] is False
    assert usage["totals"]["events"] == 0
    assert usage["screens"] == []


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
        usage = client.get("/api/telemetry/usage")
        assert usage.status_code == 200
        body = usage.json()
        assert "local_logging" in body and "totals" in body and "screens" in body
        assert len(body["days"]) == 7
        assert "local_job_key" not in json.dumps(body)
        ranged = client.get("/api/telemetry/usage", params={"days": 14})
        assert ranged.status_code == 200
        assert len(ranged.json()["days"]) == 14
        assert client.get("/api/telemetry/export").status_code == 200
        assert client.post("/api/telemetry/screen", json={"screen": "dashboard"}).json() == {"ok": True}
        assert client.post("/api/telemetry/clear").json() == {"ok": True}
        reset = client.post("/api/telemetry/reset-install-id").json()
        assert reset["install_id_set"] is True
        client.put("/api/telemetry", json={"local_logging": True, "share_weekly": False})
