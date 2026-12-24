"""Routes for the optional account (jobwatcher/account.py). Tokens never reach the window: it only learns what to show."""
from __future__ import annotations

import uuid
from urllib.parse import parse_qsl, urlencode, urlsplit

from fastapi import Body, HTTPException

from . import account as accounts
from .base import *  # noqa: F401,F403
from .filters import level_for
from .tracked import add_job


def register(app, ctx):
    me = app.state.account = accounts.Account()

    def changed():
        ctx.hub.publish("account_changed", {})

    def do(work):
        try:
            return work()
        except accounts.SignedOut as exc:
            changed()
            raise HTTPException(409, str(exc)) from None
        except accounts.AccountProblem as exc:
            raise HTTPException({"off": 404, "offline": 503}.get(exc.code, 400), str(exc)) from None

    @app.get("/api/account")
    def status():
        return do(me.status)

    @app.post("/api/account/sign-in")
    def sign_in():
        if not accounts.available():
            raise HTTPException(404, "Accounts aren't available in this copy.")
        do(lambda: me.start_sign_in(changed))
        return {"ok": True}

    @app.post("/api/account/cancel")
    def cancel():
        me.cancel_sign_in()
        return {"ok": True}

    @app.post("/api/account/sign-out")
    def sign_out(body: dict = Body(default={})):
        do(lambda: me.sign_out(everywhere=body.get("everywhere") is True))
        changed()
        return {"ok": True}

    @app.post("/api/account/name")
    def name(body: dict = Body(...)):
        return do(lambda: me.call("PATCH", "/v1/me", {"display_name": str(body.get("name") or "")[:80]}))

    @app.post("/api/account/buy")
    def buy(body: dict = Body(...)):
        do(lambda: me.buy(str(body.get("product") or "")))
        return {"ok": True}

    @app.post("/api/account/manage")
    def manage():
        do(me.manage)
        return {"ok": True}

    @app.get("/api/account/export")
    def export():
        return do(lambda: me.call("GET", "/v1/me/export"))

    @app.post("/api/account/delete")
    def delete(body: dict = Body(...)):
        if body.get("sure") is not True:
            raise HTTPException(400, "Confirm that you want to delete the account.")
        do(me.delete)
        changed()
        return {"ok": True}

    @app.post("/api/account/start-again")
    def start_again():
        do(lambda: me.register(again=True))
        changed()
        return {"ok": True}

    # ------------------------------------------------------------ reminders
    def tracked(body):
        job = ctx.files.jobs(ctx.config_or_fail()).get(str(body.get("key") or ""))
        if not job:
            raise HTTPException(404, "That job is not in your tracker.")
        return job

    def identity(value):
        try:
            return str(uuid.UUID(str(value)))
        except ValueError:
            raise HTTPException(400, "Send the reminder's id.") from None

    @app.get("/api/account/reminders")
    def reminders():
        return {"reminders": do(me.reminders)}

    @app.post("/api/account/reminders")
    def remind(body: dict = Body(...)):
        """A new reminder, or a new time for one when `version` is sent."""
        version = body.get("version")
        if version is not None and type(version) is not int:
            raise HTTPException(400, "Send the version you were looking at.")
        return do(lambda: me.remind(identity(body.get("id")), tracked(body), str(body.get("at") or "")[:16], str(body.get("zone") or "")[:64], version))

    @app.post("/api/account/reminders/cancel")
    def cancel_reminder(body: dict = Body(...)):
        return do(lambda: me.cancel_reminder(identity(body.get("id"))))

    # ------------------------------------------------------------ jobs saved from the browser
    @app.get("/api/account/saved")
    def saved():
        return {"count": len(do(lambda: me.call("GET", "/v1/inbox")).get("saved", []))}

    @app.post("/api/account/saved/collect")
    def collect():
        cfg = ctx.config_or_fail()
        have = {plain_address(j.get("url")) for j in ctx.files.jobs(cfg).values()}

        def keep(item):
            address = plain_address(item["url"])
            if address in have:
                return False
            have.add(address)
            host = (urlsplit(item["url"]).hostname or "").removeprefix("www.")
            job = {"key": "browser:" + hashlib.sha256(address.encode()).hexdigest()[:24], "company": host, "provider": "other", "title": item["title"] or host, "locations": [],
                   "region": "Remote / Unlisted", "stack": [], "url": item["url"], "posted": None, "found": dt.datetime.now(dt.timezone.utc).isoformat(),
                   "status": "Interested", "notes": "", "open": True, "level": level_for(item["title"]), "match_origin": "browser"}
            return add_job(cfg, job["key"], job)
        out = do(lambda: me.collect(keep))
        if out["added"]:
            ctx.hub.publish("job_changed", {})
        return out


CLICKS = {"gclid", "fbclid", "msclkid", "gh_src", "trk", "refid", "trackingid"}  # exact names: "reference" could be the job itself


def plain_address(url):
    """The same posting from two links counts as one: without the fragment, a final slash, and the parts that only track a click."""
    u = urlsplit(str(url or ""))
    query = sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not k.lower().startswith("utm_") and k.lower() not in CLICKS)
    return f"{(u.hostname or '').removeprefix('www.')}{u.path.rstrip('/')}?{urlencode(query)}{'#' + u.fragment if u.fragment[:1] in ('/', '!') else ''}"  # some sites keep the job after "#/"
