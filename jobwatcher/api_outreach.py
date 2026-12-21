"""Route group extracted from server.py. Paths and JSON stay the same."""
from __future__ import annotations


from fastapi import Body, HTTPException

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .tracker import *  # noqa: F401,F403
from .tracked import *  # noqa: F401,F403
from . import outreach_app
from . import keys as keystore
from . import server as _srv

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
    # ------------------------------------------------------------- outreach
    def problem(fn, *args):
        try:
            return fn(*args)
        except outreach_app.OutreachProblem as exc:
            raise HTTPException(400, str(exc)) from None
        except KeyError:
            raise HTTPException(404, "That draft no longer exists.") from None

    @app.get("/api/outreach")
    def outreach_overview(include_skipped: bool = False):
        cfg = config_or_fail()
        month = dt.datetime.now().strftime("%Y-%m")
        used = files.state().get("hunter", {}).get("credits_by_month", {}).get(month, 0)
        companies, skipped = problem(outreach_app.overview, cfg, include_skipped)
        return {"companies": companies, "skipped": skipped,
                "hunter": {"used": used, "limit": cfg["outreach"]["monthly_hunter_credit_limit"],
                           "key_set": bool(os.environ.get("HUNTER_API_KEY"))},
                "writer": {"key_set": keystore.ai_key_set(cfg), "model": cfg["outreach"]["model"]},
                "gmail": bool(os.environ.get("GMAIL_ADDRESS") and os.environ.get("GMAIL_APP_PASSWORD")),
                "follow_up_after_days": cfg["outreach"]["follow_up_after_days"],
                "packets": outreach_app.packets(cfg)}

    @app.post("/api/outreach/contacts")
    def outreach_contacts(body: dict = Body(...)):
        cfg, company = config_or_fail(), str(body.get("company") or "")
        outreach_app.LOOKING.add(company)
        hub.publish("job_changed", {})  # Jobs shows it's looking; the window can be closed meanwhile
        try:
            problem(outreach_app.find_contacts, cfg, company)
        finally:
            outreach_app.LOOKING.discard(company)
            files.forget("state")
            hub.publish("job_changed", {})
        return {"ok": True}

    @app.get("/api/outreach/credits")
    def outreach_credits():
        return outreach_app.credits(config_or_fail())

    @app.post("/api/outreach/contacts/picked")
    def outreach_contacts_picked(body: dict = Body(...)):
        """Look up several companies at once: the ones behind the matches you ticked."""
        cfg = config_or_fail()
        c = outreach_app.credits(cfg)
        if not c["key_set"]:
            raise HTTPException(400, "Add your Hunter key in Settings, under Connections then Keys and accounts, to find contacts.")
        jobs_, known = files.jobs(cfg), outreach_app.looked_up(cfg)
        names = list(dict.fromkeys(jobs_[k]["company"] for k in body.get("keys") or [] if k in jobs_))
        names = [n for n in names if n not in known and n not in outreach_app.LOOKING]
        if not names:
            raise HTTPException(400, "Everyone you picked has been looked up already.")
        if len(names) > c["left"]:
            raise HTTPException(400, f"That's {len(names)} companies, and you have {c['left']} Hunter credits left this month. "
                                     "Pick fewer.")
        runs.find_picked(cfg, names)
        return {"queued": len(names)}

    @app.post("/api/outreach/drafts/picked")
    def outreach_drafts_picked(body: dict = Body(...)):
        """A starting draft for each company behind the matches you ticked. Nothing is sent."""
        made = problem(outreach_app.start_drafts, config_or_fail(), [str(k) for k in body.get("keys") or []])
        hub.publish("job_changed", {})
        return {"made": len(made), "first": made[0]["company"] if made else None}

    @app.post("/api/outreach/write")
    def outreach_write(body: dict = Body(...)):
        cfg = config_or_fail()
        return problem(outreach_app.write_drafts, cfg, str(body.get("company") or ""),
                       [str(e) for e in body.get("emails") or []], bool(body.get("follow_up")),
                       str(body.get("key") or "") or None)

    def tracked_key(cfg, key):
        if key not in files.jobs(cfg):
            raise HTTPException(404, "That job is not in your tracker.")
        return key

    @app.get("/api/jobs/recruiter")
    def job_recruiter(key: str):
        """The Message window: who was found, drafts about this match, and who you've written to."""
        cfg = config_or_fail()
        month = dt.datetime.now().strftime("%Y-%m")
        used = files.state().get("hunter", {}).get("credits_by_month", {}).get(month, 0)
        return {**outreach_app.for_job(cfg, tracked_key(cfg, key)),
                "hunter": {"used": used, "limit": cfg["outreach"]["monthly_hunter_credit_limit"],
                           "key_set": bool(os.environ.get("HUNTER_API_KEY")), "auto": cfg["outreach"]["find_after_runs"]},
                "writer": keystore.ai_key_set(cfg),
                "gmail": bool(os.environ.get("GMAIL_ADDRESS") and os.environ.get("GMAIL_APP_PASSWORD"))}

    @app.get("/api/jobs/recruiter/guess")
    def recruiter_guess(key: str, name: str = ""):
        """The likely addresses of a person you name. Free: nothing is sent anywhere."""
        cfg = config_or_fail()
        return outreach_app.guess_addresses(cfg, tracked_key(cfg, key), name[:120])

    def recruiter_change(fn, body, *fields):
        cfg = config_or_fail()
        out = problem(fn, cfg, tracked_key(cfg, str(body.get("key") or "")), *[str(body.get(f) or "") for f in fields])
        files.forget("state")
        hub.publish("job_changed", {})
        return {"ok": True, "result": out}

    @app.post("/api/jobs/recruiter/person")
    def recruiter_add(body: dict = Body(...)):
        return recruiter_change(outreach_app.add_person, body, "name", "position", "email")

    @app.post("/api/jobs/recruiter/remove")
    def recruiter_remove(body: dict = Body(...)):
        return recruiter_change(outreach_app.remove_person, body, "email")

    @app.post("/api/jobs/recruiter/check")
    def recruiter_check(body: dict = Body(...)):
        return recruiter_change(outreach_app.check_person, body, "email")

    @app.post("/api/jobs/recruiter/website")
    def recruiter_website(body: dict = Body(...)):
        return recruiter_change(lambda cfg, key, site: outreach_app.set_website(cfg, files.jobs(cfg)[key]["company"], site),
                                body, "website")

    @app.post("/api/outreach/draft")
    def outreach_draft(body: dict = Body(...)):
        """A starting email you write yourself."""
        cfg = config_or_fail()
        return problem(outreach_app.start_draft, cfg, tracked_key(cfg, str(body.get("key") or "")), str(body.get("email") or ""))

    @app.patch("/api/outreach/drafts/{draft_id}")
    def outreach_edit(draft_id: int, body: dict = Body(...)):
        return problem(outreach_app.edit_draft, config_or_fail(), draft_id, body)

    @app.delete("/api/outreach/drafts/{draft_id}")
    def outreach_delete(draft_id: int):
        problem(outreach_app.delete_draft, config_or_fail(), draft_id)
        return {"deleted": draft_id}

    @app.post("/api/outreach/drafts/{draft_id}/open")
    def outreach_open(draft_id: int):
        path = problem(outreach_app.open_in_mail_app, config_or_fail(), draft_id)
        return {"path": str(path)}

    @app.post("/api/outreach/drafts/{draft_id}/gmail")
    def outreach_gmail(draft_id: int):
        return {"mailbox": problem(outreach_app.gmail_draft, config_or_fail(), draft_id)}

    @app.post("/api/outreach/drafts/{draft_id}/sent")
    def outreach_sent(draft_id: int):
        return problem(outreach_app.mark_sent, config_or_fail(), draft_id)

    @app.post("/api/outreach/replied")
    def outreach_replied(body: dict = Body(...)):
        problem(outreach_app.mark_replied, config_or_fail(), str(body.get("company") or ""))
        return {"ok": True}

    @app.post("/api/outreach/packet")
    def outreach_packet():
        """Without an Anthropic key: the packet for your Claude agent, like `python outreach.py`."""
        import outreach
        cfg = config_or_fail()
        held = RunLock()
        if not held.acquire():
            raise HTTPException(409, "A run is going. Make the packet when it finishes.")
        try:
            folder = outreach.prepare(cfg)
        except outreach.OutreachError as exc:
            raise HTTPException(400, str(exc)) from None
        finally:
            held.release()
        if not folder:
            raise HTTPException(400, "Nothing to prepare: set Outreach to Email on the jobs you want first.")
        return {"folder": Path(folder).relative_to(_srv.BASE).as_posix()}

    @app.post("/api/outreach/import")
    def outreach_import(body: dict = Body(...)):
        return {"imported": problem(outreach_app.import_packet, config_or_fail(), str(body.get("folder") or ""))}


