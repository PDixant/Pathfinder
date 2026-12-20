"""Route group extracted from server.py. Paths and JSON stay the same."""
from __future__ import annotations

import asyncio

from fastapi import Body, Request
from fastapi.responses import StreamingResponse

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .tracker import *  # noqa: F401,F403
from .tracked import *  # noqa: F401,F403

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
    # ------------------------------------------------------------- runs
    @app.post("/api/runs", status_code=202)
    def start_run(body: dict = Body(default={})):
        return runs.start(body.get("mode", "full"), body.get("search"), body.get("company"))

    @app.get("/api/runs/current")
    def current_run():
        return runs.snapshot()

    @app.get("/api/runs")
    def past_runs(limit: int = 50):
        return run_history(config_or_fail(), max(1, min(limit, 200)))

    @app.delete("/api/runs/current")
    def cancel_run():
        return runs.cancel()

    @app.get("/api/events")
    async def events(request: Request):
        loop, queue = asyncio.get_running_loop(), asyncio.Queue(maxsize=2000)
        hub.add(loop, queue)

        async def stream():
            try:
                yield "retry: 2000\n\n"
                yield f"data: {json.dumps({'kind': 'hello', 'run': runs.snapshot()})}\n\n"
                while not await request.is_disconnected():
                    try:
                        message = await asyncio.wait_for(queue.get(), timeout=15)
                    except asyncio.TimeoutError:
                        yield ": still here\n\n"
                        continue
                    yield f"data: {json.dumps(message, default=str)}\n\n"
            finally:
                hub.remove(loop, queue)
        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


