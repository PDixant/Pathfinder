"""Routes for the optional account (jobwatcher/account.py). Tokens never reach the window: it only learns what to show."""
from __future__ import annotations

import zlib

from fastapi import Body, HTTPException

from . import account as accounts
from .server import postings_db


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

    @app.post("/api/account/summary")
    def summary(body: dict = Body(...)):
        """A short summary of one saved posting. Only that posting's text is sent, and only when you ask."""
        db = postings_db(ctx.config_or_fail())
        row = None
        if db is not None:
            try:
                row = db.execute("SELECT text FROM postings WHERE key=?", (str(body.get("key") or ""),)).fetchone()
            finally:
                db.close()
        if not row or row["text"] is None:
            raise HTTPException(404, "This posting has no saved description.")
        text = zlib.decompress(row["text"]).decode("utf-8")
        return {"summary": str(do(lambda: me.summarize(text)).get("summary") or "")}
