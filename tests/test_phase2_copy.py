"""Phase 2 P0-6 (H-01): directions in messages name places that still exist.

Keys moved into Settings > Connections (Keys and accounts), Today became Jobs, and Your matches became To review.
These checks pin the specific messages that told people where to go; they do not ban the old words anywhere else
(changelog entries, route aliases and code comments keep them on purpose)."""
from __future__ import annotations

from pathlib import Path

import pytest

from jobwatcher import ai, outreach_app

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui" / "src"


def _where(message: str) -> None:
    assert "Connections" in message and "Keys and accounts" in message, message
    assert "under Keys," not in message and "under Keys." not in message, message


def test_missing_ai_key_points_to_connections(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cfg = {"ai": {"active_ai": "anthropic", "model": "claude-sonnet-5-5"}}
    with pytest.raises(ai.AIProblem) as caught:
        ai._key(cfg)
    _where(str(caught.value))


def test_missing_hunter_key_points_to_connections(monkeypatch, tmp_path):
    monkeypatch.delenv("HUNTER_API_KEY", raising=False)
    with pytest.raises(outreach_app.OutreachProblem) as caught:
        outreach_app._find_contacts({"postings_db": str(tmp_path / "postings.db")}, "Fixture Co", auto=False)
    _where(str(caught.value))


@pytest.mark.parametrize("path, retired, current", [
    ("components/RunControls.tsx", "See this run on Today", "See this run in Jobs"),
    ("screens/SettingsExtras.tsx", "Add it under Keys.", "Add it in Connections, under Keys and accounts."),
    ("screens/settings/plain.tsx", "Add it under Keys.", "Add it in Connections, under Keys and accounts."),
    ("screens/jobs/CloseMatches.tsx", "Added to Your matches.", "It's in To review now."),
    ("screens/jobs/CloseMatches.tsx", "These missed Your matches", "These missed To review"),
    ("screens/Settings.tsx", "Saved. Your matches update", "Saved. Jobs to review update"),
])
def test_ui_directions_name_current_places(path, retired, current):
    source = (UI / path).read_text(encoding="utf-8")
    assert retired not in source
    assert current in source
