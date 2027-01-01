"""Route group extracted from server.py. Paths and JSON stay the same."""
from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse


def register(app, ctx):
    files = ctx.files

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def unknown(rest: str):
        raise HTTPException(404, f"No such endpoint: /api/{rest}")

    # ------------------------------------------------------------- the window's files
    @app.get("/{path:path}")
    def ui(path: str):
        if not ctx.ui_dir.exists():
            return JSONResponse({"detail": "The app's interface files are missing (jobwatcher/ui_dist). "
                                           "Build them with: cd ui && npm install && npm run build"}, 500)
        target = (ctx.ui_dir / path).resolve()
        if path and target.is_file() and ctx.ui_dir in target.parents:
            fonts = path.startswith("assets/") and path.endswith((".woff", ".woff2"))
            cache = "public, max-age=31536000, immutable" if fonts else "no-cache"
            return FileResponse(target, headers={"Cache-Control": cache})
        # The page arrives already in your chosen theme, so it never flashes the other one first.
        page = (ctx.ui_dir / "index.html").read_text(encoding="utf-8")
        cfg = files.config()[0]
        page = page.replace("<html ", f'<html data-theme-choice="{ctx.theme_choice(cfg)}" '
                                      f'data-paint-choice="{ctx.paint_choice(cfg)}" ', 1)
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})
