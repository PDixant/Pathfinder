from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from jobwatcher import ai, tracked


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture-key")
    return {"postings_db": str(tmp_path / "postings.db"), "ai": {"monthly_limit": 1, "score_new_matches": True}}


def test_consent_is_separate_and_old_consent_is_not_extended(cfg, monkeypatch):
    monkeypatch.setattr(ai, "tool_call", lambda payload, timeout: payload)
    with closing(tracked.connect(cfg)) as db, db:
        tracked.set_meta(db, "ai_consent", "legacy")
    assert not ai.consented(cfg) and not ai.consented(cfg, automatic=True)
    ai.give_consent(cfg)
    with pytest.raises(ai.AIProblem, match="your OK"):
        ai.request_tool(cfg, {"kind": "fit"}, automatic=True)
    assert ai.used_this_month(cfg) == 0
    ai.set_automatic_consent(cfg, True)
    assert ai.request_tool(cfg, {"kind": "fit"}, automatic=True) == {"kind": "fit"}
    ai.set_automatic_consent(cfg, False)
    assert ai.consented(cfg) and not ai.consented(cfg, automatic=True)


def test_one_remaining_request_is_shared_by_competing_workflows(cfg, monkeypatch):
    ai.give_consent(cfg)
    ai.set_automatic_consent(cfg, True)
    start = Barrier(4)
    reached_vendor = []
    monkeypatch.setattr(ai, "tool_call", lambda payload, timeout: reached_vendor.append(payload) or {})

    def use(kind):
        start.wait(timeout=10)
        try:
            ai.request_tool(cfg, kind, automatic=kind == "automatic")
            return True
        except ai.AIProblem as error:
            assert "limit of 1" in str(error)
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(use, ["fit", "tailor", "draft", "automatic"])) == 1
    assert len(reached_vendor) == ai.used_this_month(cfg) == 1


def test_uncertain_attempt_counts_against_its_month(cfg, monkeypatch):
    ai.give_consent(cfg)
    month = ["2026-12"]
    monkeypatch.setattr(ai, "_month", lambda: month[0])

    def timeout(*args, **kwargs):
        month[0] = "2027-01"
        raise ai.AIProblem("test: no response")

    monkeypatch.setattr(ai, "tool_call", timeout)
    with pytest.raises(ai.AIProblem, match="no response"):
        ai.request_tool(cfg, {})
    assert ai.used_this_month(cfg) == 0
    month[0] = "2026-12"
    assert ai.used_this_month(cfg) == 1
    with pytest.raises(ai.AIProblem, match="limit of 1"):
        ai.request_tool(cfg, {})
    cfg["ai"]["monthly_limit"] = 0
    monkeypatch.setattr(ai, "tool_call", lambda payload, timeout: {})
    ai.request_tool(cfg, {})
    assert ai.used_this_month(cfg) == 2
