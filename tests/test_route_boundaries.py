"""Contracts shared by the initial HTML and the appearance API."""
import ast
import sqlite3
from pathlib import Path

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


def test_static_routes_follow_api_routes(request):
    app = server.create_app("test-only")
    request.addfinalizer(app.state.detach)
    paths = [route.path for route in app.routes if hasattr(route, "path")]
    assert paths[-2:] == ["/api/{rest:path}", "/{path:path}"]
    assert paths.count("/api/appearance") == 2


def test_route_import_boundaries():
    # These groups still use live server paths and helpers. Shrink this set as they migrate.
    legacy = {"api_reading", "api_outreach", "api_settings"}
    migrated = {"api_runs", "api_system", "api_telemetry", "api_ui"}
    for group in sorted(migrated | legacy):
        path = Path(server.__file__).with_name(group + ".py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                assert all(alias.name != "*" for alias in node.names), path
                if group in migrated:
                    assert node.module not in {"server", "jobwatcher.server"}, path
                    if node.module in (None, "jobwatcher"):
                        assert all(alias.name != "server" for alias in node.names), path
            elif isinstance(node, ast.Import) and group in migrated:
                assert all(alias.name != "jobwatcher.server" for alias in node.names), path
