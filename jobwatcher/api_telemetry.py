"""Route group extracted from server.py. Paths and JSON stay the same."""
from __future__ import annotations


from fastapi import Body, HTTPException

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .tracker import *  # noqa: F401,F403
from .tracked import *  # noqa: F401,F403
from . import telemetry
from .server import set_meta_value, theme_choice, paint_choice, PAINTS, THEMES

def register(app, ctx):

    files = ctx.files
    companies_file = ctx.companies_file
    runs = ctx.runs
    job_signals = ctx.job_signals
    hub = ctx.hub
    scheduler = ctx.scheduler
    imports = ctx.imports
    reviewed_update = ctx.reviewed_update
    config_or_fail = ctx.config_or_fail
    started_on = ctx.started_on
    ranked = ctx.ranked
    # ------------------------------------------------------------- privacy / telemetry (local)
    @app.get("/api/telemetry")
    def telemetry_status():
        cfg = config_or_fail()
        st = telemetry.status(cfg)
        st["should_prompt"] = telemetry.should_prompt(cfg)
        return st

    @app.put("/api/telemetry")
    def telemetry_options(body: dict = Body(...)):
        cfg = config_or_fail()
        st = telemetry.set_options(
            cfg,
            local_logging=body.get("local_logging"),
            share_weekly=body.get("share_weekly"),
            dismiss_prompt=bool(body.get("dismiss_prompt")),
        )
        if any(k in body for k in ("local_logging", "share_weekly")):
            telemetry.record(cfg, "settings_saved", {"section": "privacy"})
        st["should_prompt"] = telemetry.should_prompt(cfg)
        return st

    @app.get("/api/telemetry/preview")
    def telemetry_preview():
        return telemetry.preview(config_or_fail())

    @app.get("/api/telemetry/usage")
    def telemetry_usage(days: int | None = None):
        """Allowlisted usage charts for the Analytics screen (local only).

        Omit days to keep the current ISO week. Pass 14, 30, or 90 to match the
        Analytics time frame.
        """
        if days is None:
            return telemetry.usage_for_analytics(config_or_fail())
        return telemetry.usage_for_analytics(config_or_fail(), days=days)

    @app.get("/api/telemetry/export")
    def telemetry_export():
        return telemetry.export_json(config_or_fail())

    @app.post("/api/telemetry/clear")
    def telemetry_clear():
        return telemetry.clear_history(config_or_fail())

    @app.post("/api/telemetry/reset-install-id")
    def telemetry_reset_id():
        st = telemetry.reset_install_id(config_or_fail())
        st["should_prompt"] = telemetry.should_prompt(config_or_fail())
        return st

    @app.post("/api/telemetry/screen")
    def telemetry_screen(body: dict = Body(...)):
        """UI navigated to a screen. Fire-and-forget; never blocks the window."""
        cfg = config_or_fail()
        screen = str(body.get("screen") or "")
        mapped = telemetry.screen_for_route(screen)
        if mapped:
            telemetry.record(cfg, "screen_viewed", {"screen": mapped})
        tab = telemetry.jobs_tab_for_route(screen)
        if tab:
            telemetry.record(cfg, "jobs_tab_switched", {"tab": tab})
        return {"ok": True}

    @app.get("/api/appearance")
    def appearance():
        cfg, _ = files.config()
        return {"theme": theme_choice(cfg), "paint": paint_choice(cfg)}

    @app.put("/api/appearance")
    def set_appearance(body: dict = Body(...)):
        theme, paint = body.get("theme"), body.get("paint")
        if theme is None and paint is None:
            raise HTTPException(400, "Send a theme, a paint, or both.")
        if theme is not None and theme not in THEMES:
            raise HTTPException(400, f"Pick one of: {', '.join(THEMES)}.")
        if paint is not None and paint not in PAINTS:
            raise HTTPException(400, f"Pick one of: {', '.join(PAINTS)}.")
        cfg = config_or_fail()
        if theme is not None:
            set_meta_value(cfg, "theme", theme)
        if paint is not None:
            set_meta_value(cfg, "paint", paint)
        telemetry.record(cfg, "settings_saved", {"section": "appearance"})
        return {"theme": theme_choice(cfg), "paint": paint_choice(cfg)}


