"""Route group extracted from server.py. Paths and JSON stay the same."""
from __future__ import annotations

import sqlite3

from fastapi import Body, HTTPException

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .tracker import *  # noqa: F401,F403
from .tracked import *  # noqa: F401,F403
from . import channel, feedback, news, system, updates
from . import __version__
from .server import meta_value, set_meta_value, AFTER_UPDATE_MODES

def _updates_itself():
    """A beta run from source updates with Git. An installed one updates itself only once it trusts a beta key."""
    return channel.UPDATES or (updates.kind() in ("installed", "portable") and updates.packaged.ready())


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
    # ------------------------------------------------------------- schedule, startup, setup, updates
    @app.get("/api/schedule")
    def schedule_status():
        cfg = config_or_fail()
        keep_in_tray = bool(cfg["schedule"].get("keep_in_tray"))
        return {**scheduler.status(cfg), "startup_supported": system.startup_supported(),
                "startup": system.startup_enabled(), "tray": keep_in_tray and bool(getattr(app.state, "tray", False)),
                "keep_in_tray": keep_in_tray}

    @app.post("/api/schedule/pause")
    def schedule_pause(body: dict = Body(...)):
        cfg = config_or_fail()
        scheduler.set_paused(cfg, bool(body.get("paused")))
        hub.publish("schedule_changed", {})
        return scheduler.status(cfg)

    @app.post("/api/startup")
    def startup(body: dict = Body(...)):
        try:
            return {"startup": system.set_startup(bool(body.get("on")))}
        except (RuntimeError, OSError) as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/system/old-tasks")
    def old_tasks():
        try:
            return {"tasks": system.old_tasks()}
        except Exception as exc:  # PowerShell missing or blocked
            return {"tasks": [], "error": str(exc)}

    @app.post("/api/system/old-tasks/disable")
    def disable_old_task(body: dict = Body(...)):
        try:
            system.disable_task(str(body.get("name") or ""), str(body.get("path") or "\\"))
        except (RuntimeError, OSError) as exc:
            raise HTTPException(400, f"Could not turn it off: {exc}") from None
        return {"tasks": system.old_tasks()}

    @app.get("/api/setup")
    def setup_status():
        cfg = config_or_fail()
        db = connect(cfg)
        try:
            done = get_meta(db, "setup_done")
        finally:
            db.close()
        never_run = not files.state().get("last_run")
        return {"needed": not done and never_run, "companies": len(files.company_rows(cfg))}

    @app.post("/api/setup/done")
    def setup_done():
        cfg = config_or_fail()
        db = connect(cfg)
        try:
            with db:
                set_meta(db, "setup_done", dt.datetime.now(dt.timezone.utc).isoformat())
        finally:
            db.close()
        return {"needed": False}

    @app.get("/api/update")
    def update(force: bool = False, target_echo: bool = False):
        if not _updates_itself():
            return {"newer": False, "kind": channel.CHANNEL, "current": __version__, "installed": False, "can_update": False,
                    "changes": [], "news": [], "problem": channel.NO_UPDATES}
        return reviewed_update.check(__version__, force, supports_target=target_echo)

    def changelog():
        try:
            return (defaults_dir() / "CHANGELOG.md").read_text(encoding="utf-8")
        except OSError:
            return ""

    @app.get("/api/news/current")
    def current_release():
        """Installed release notes stay available after the welcome note is dismissed."""
        return next((r for r in news.since(changelog(), "0") if r["version"] == __version__), None)

    @app.get("/api/news")
    def whats_new():
        """What's new since you last looked, for the note after an update. Nothing on a first visit."""
        cfg, _ = files.config()
        if cfg is None:
            return {"version": __version__, "news": []}
        text = changelog()
        seen = meta_value(cfg, "seen_version")
        if not seen and not files.state().get("last_run"):
            set_meta_value(cfg, "seen_version", __version__)  # just installed: all of it is new
            return {"version": __version__, "news": []}
        # From before this was remembered: the newest version only
        return {"version": __version__, "news": news.since(text, seen) if seen else news.since(text, "0")[:1]}

    @app.post("/api/news/seen")
    def news_seen():
        cfg = config_or_fail()
        set_meta_value(cfg, "seen_version", __version__)
        return {"ok": True}

    @app.post("/api/update/apply")
    def update_apply(body: dict = Body(default={})):
        """Install the newer version, then close and open the app again so it runs. then_run: a run
        to start as soon as the new version opens (from Run now's update check)."""
        if runs.active():
            raise HTTPException(409, "A run is going. Update when it finishes.")
        saved_cfg = None
        try:
            if not _updates_itself():
                raise updates.UpdateProblem(channel.NO_UPDATES)
            if updates.kind() in ("installed", "portable"):
                if not updates.packaged.ready():
                    raise updates.UpdateProblem("Verified Windows update artifacts are unavailable. This copy cannot update in-app.")
                if not getattr(app.state, "close_for_restart", None):  # opened in a browser: nothing here can close it
                    raise updates.UpdateProblem("Open Pathfinder in its own window to update it, not in a browser.")
            reviewed = reviewed_update.target(body.get("review_id"))
            then_run = str(body.get("then_run") or "")

            def save_handoff():
                nonlocal saved_cfg
                if then_run in AFTER_UPDATE_MODES:
                    cfg, _ = files.config()
                    if cfg is None:
                        raise updates.UpdateProblem("Fix your Pathfinder settings before requesting a run after the update.")
                    try:
                        set_meta_value(cfg, "run_after_update", json.dumps({"mode": then_run, "target": reviewed["target"]}))
                    except sqlite3.Error as exc:
                        raise updates.UpdateProblem("Pathfinder couldn't save your run request. No update was applied.") from exc
                    saved_cfg = cfg

            result = updates.apply(save_changes=body.get("save_changes") is True,
                                   step=lambda text: hub.publish("update_step", {"text": text}),
                                   reviewed=reviewed, before_install=save_handoff)
        except updates.ChangedCode as exc:
            raise HTTPException(428, str(exc)) from None  # the window asks, then sends save_changes
        except updates.UpdateBusy as exc:
            raise HTTPException(409, str(exc)) from None
        except updates.UpdateProblem as exc:
            if saved_cfg is not None:
                try:
                    set_meta_value(saved_cfg, "run_after_update", "")
                except sqlite3.Error:
                    log.warning("Couldn't clear the run requested after a failed update.")
            raise HTTPException(400, str(exc)) from None
        close = getattr(app.state, "close_for_restart", None)
        app.state.finish_update = result.pop("finish", None)  # the packaged app: run once it has closed
        if close:
            # The installer, or the new portable copy, reopens the app itself; anything else reopens here.
            app.state.restart_after_close = not result.get("installer")
            threading.Timer(1.5, close).start()  # after this answer reaches the window
        hub.publish("updated", {"to": result["to"]})
        return {**result, "restart": bool(close)}

    @app.get("/api/feedback")
    def feedback_details():
        """What a problem report can include: app details and the end of the log, keys taken out.
        Nothing is sent from here; the app fills in GitHub's form and you submit it yourself."""
        return feedback.feedback_info()


