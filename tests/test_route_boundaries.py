"""Contracts shared by the initial HTML and the appearance API."""
import sqlite3

import pytest

pytest.importorskip("fastapi")
from jobwatcher import server


@pytest.mark.parametrize("cfg", [None, {}])
def test_appearance_defaults_when_settings_or_database_are_unavailable(cfg, monkeypatch):
    def unavailable(*args):
        assert cfg is not None
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(server, "connect", unavailable)
    assert server.theme_choice(cfg) == "system"
    assert server.paint_choice(cfg) == "screen"


def test_static_routes_follow_api_routes():
    app = server.create_app("test-only")
    paths = [route.path for route in app.routes if hasattr(route, "path")]
    assert paths[-2:] == ["/api/{rest:path}", "/{path:path}"]
    assert paths.count("/api/appearance") == 2
