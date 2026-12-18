"""Alerts route group.

The first route group pulled out of server.py. Paths and JSON stay the same:
POST /api/alerts/test returns {"sent": true}, and GET /api/alerts/topic returns
{"topic": "..."}. The ntfy provider builds the request. This module does not
read or write postings, the tracker, or settings files except through the
config loader the app passes in.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .alerts import provider as ntfy


class AlertSent(BaseModel):
    sent: bool


class AlertTopic(BaseModel):
    topic: str


def alerts_router(config_or_fail):
    """Routes for the alerts group. config_or_fail() is the app's settings loader."""
    router = APIRouter()

    @router.post("/api/alerts/test", response_model=AlertSent)
    def alerts_test() -> AlertSent:
        cfg = config_or_fail()
        if not os.environ.get("NTFY_TOPIC", "").strip():
            raise HTTPException(400, "Make your ntfy topic first, in Settings under Runs and alerts.")
        if not ntfy.send(cfg, "Pathfinder test", "Phone alerts work. New matches will show up here."):
            raise HTTPException(400, "ntfy didn't accept the alert. Check the topic and server.")
        return AlertSent(sent=True)

    @router.get("/api/alerts/topic", response_model=AlertTopic)
    def alerts_topic() -> AlertTopic:
        return AlertTopic(topic=ntfy.suggest_topic())

    return router


__all__ = ["AlertSent", "AlertTopic", "alerts_router"]
