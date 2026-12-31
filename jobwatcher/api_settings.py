"""Route group extracted from server.py. Paths and JSON stay the same."""
from __future__ import annotations


from fastapi import Body, HTTPException, Request

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .tracker import *  # noqa: F401,F403
from .tracked import *  # noqa: F401,F403
from . import searchbuilder
from . import skills as skills_module
from . import ai
from . import telemetry
from . import keys as keystore
from . import settings as settings_module
from . import server as _srv
from .server import _prune_after_settings

RESUME_LIMIT = skills_module.MAX_BYTES


async def _read_resume_bytes(request: Request):
    """Read an upload without trusting Content-Length alone."""
    raw_length = request.headers.get("content-length")
    if raw_length not in (None, ""):
        try:
            declared = int(raw_length)
        except ValueError:
            raise HTTPException(400, "That upload length is not valid. Choose the resume file again.") from None
        if declared < 0:
            raise HTTPException(400, "That upload length is not valid. Choose the resume file again.")
        if declared > RESUME_LIMIT:
            raise HTTPException(413, "That file is larger than 4.5 MB. Save a smaller copy and choose that.")
    chunks = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > RESUME_LIMIT:
            raise HTTPException(413, "That file is larger than 4.5 MB. Save a smaller copy and choose that.")
        chunks.append(chunk)
    return b"".join(chunks)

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
    # ------------------------------------------------------------- settings and keys
    @app.get("/api/settings")
    def get_settings():
        cfg = config_or_fail()
        return {**settings_module.current(cfg), "explain": describe_config(cfg), "summary": summarize_config(cfg)}

    def resume_status(cfg):
        def about(path):
            path = Path(path)
            path = path if path.is_absolute() else _srv.BASE / path
            try:
                return {"name": path.name, "saved": dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc).isoformat()}
            except OSError:
                return None
        return {"pdf": about(cfg["outreach"]["resume"]), "tex": about(cfg["ai"]["resume_tex"]),
                "skills": cfg["resume"]["skills"], "min_skills": cfg["resume"]["min_skills"]}

    @app.get("/api/resume")
    def resume_now():
        return resume_status(config_or_fail())

    @app.post("/api/resume")
    async def resume_upload(request: Request, filename: str):
        """Save a resume where everything that uses it looks, and read your skills from it. It stays
        on this computer: Claude only gets it with a request you've agreed to."""
        cfg = config_or_fail()
        chosen = Path(filename).name
        if chosen != filename or not chosen or chosen in (".", ".."):
            raise HTTPException(400, "Choose the resume file again from your computer.")
        filename = chosen
        data = await _read_resume_bytes(request)
        try:
            kind, text = skills_module.read_resume(filename, data)
            found = skills_module.skills_in(text)
            where = skills_module.store(kind, data)
            changes = {"outreach": {"resume": where}} if kind == "pdf" else {"ai": {"resume_tex": where}}
            if found and (kind == "pdf" or not cfg["resume"]["skills"]):  # a .tex doesn't undo what your PDF said
                changes["resume"] = {"skills": skills_module.merged(found, cfg["resume"]["skills"])}
            cfg = settings_module.save(changes)
        except skills_module.ResumeProblem as exc:
            raise HTTPException(400, str(exc)) from None
        except ConfigError as exc:
            raise HTTPException(400, str(exc)) from None
        files.forget("config")
        hub.publish("job_changed", {})
        years_offer = None
        if not cfg.get("years_experience"):
            from .signals import years_required
            guess = years_required(text)
            if guess:
                years_offer = guess
        return {**resume_status(cfg), "kind": kind, "found": found if "resume" in changes else [],
                "readable": bool(found), "years_offer": years_offer}

    def _search_cost(cfg):
        s = cfg["search"]
        long = [q["query"] for q in search_queries(cfg) if not query_fits(q["query"], s["provider"])]
        return {"pages_per_query": s["pages_per_query"], "all_results": bool(s.get("all_results")),
                "queries": most_queries(s, len(search_queries(cfg, retired=files.state().get("search", {}).get("retired")))),
                "too_long": long}

    @app.post("/api/settings/preview")
    def preview_settings(body: dict = Body(...)):
        make_my_copies()
        text = CONFIG_PATH.read_text(encoding="utf-8-sig") if CONFIG_PATH.exists() else ""
        changes = body.get("changes") or {}
        try:
            new_text, cfg = settings_module.apply_changes(text, changes)
        except ConfigError as exc:
            raise HTTPException(400, str(exc)) from None
        try:
            shared, left_out = settings_module.shareable(text if not changes else new_text)
        except ConfigError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"explain": describe_config(cfg), "summary": summarize_config(cfg), "searches": search_queries(cfg, include_removed=True, retired=files.state().get("search", {}).get("retired")),
                "toml": shared, "left_out": left_out,  # for Copy settings, so never your citizenship answers
                "counts": _preview_counts(cfg) if body.get("counts") else None,
                **_search_cost(cfg)}

    def _preview_counts(cfg):
        """D7: the draft against postings already read. None when there is nothing read yet."""
        from .filters import Rules, preview_counts
        from .store import PostingStore
        from .tracked import db_path, load_jobs
        path = db_path(cfg)
        if not path.exists():
            return None
        store = PostingStore(path, cfg.get("keep_postings_days", 5))
        try:
            rules = Rules(cfg)
            return preview_counts(store, load_jobs(cfg), rules, dt.datetime.now(dt.timezone.utc), rules.max_age)
        finally:
            store.close()

    @app.post("/api/search/build")
    def build_searches(body: dict = Body(...)):
        """The search builder: searches for these job boards, titles and places. Sends nothing."""
        return searchbuilder.build(body, config_or_fail())

    @app.get("/api/search/queries")
    def search_list():
        cfg = config_or_fail()
        return {"searches": search_queries(cfg, include_removed=True, retired=files.state().get("search", {}).get("retired")),
                **_search_cost(cfg)}

    def _google_checks_payload():
        payload = google_checks(config_or_fail())
        opened = files.state().get("google_checks_opened") or {}
        if not isinstance(opened, dict):
            opened = {}
        checks = []
        for check in payload["checks"]:
            query = check["title"] if payload["source"] == "searches" else query_from_google_url(check["url"])
            if payload["source"] == "saved":
                label, group = check["title"], check.get("group") or ""
            else:
                group, label = readable_google_check(check["title"])
            stamp = opened.get(check["id"])
            checks.append({**check, "query": query, "label": label, "group": group,
                           "last_opened": stamp if isinstance(stamp, str) else None})
        return {**payload, "checks": checks}

    @app.get("/api/search/checks")
    def search_checks():
        """Searches to open in Google yourself. Saved ones when you have them, otherwise the career searches your settings build."""
        return _google_checks_payload()

    @app.post("/api/search/open")
    def open_search_checks(body: dict = Body(...)):
        """Open searches from your own list in the system browser. Other addresses are refused."""
        wanted = body.get("ids")
        if not isinstance(wanted, list) or not wanted or not all(isinstance(i, str) and i for i in wanted):
            raise HTTPException(400, "Choose a search to open.")
        known = {c["id"]: c["url"] for c in google_checks(config_or_fail())["checks"]}
        ids, urls = [], []
        for check_id in dict.fromkeys(wanted):
            url = known.get(check_id)
            if not url:
                raise HTTPException(400, "That search isn't in your list. Reload and try again.")
            ids.append(check_id)
            urls.append(url)
        if len(urls) > 12:
            raise HTTPException(400, "Open up to 12 at a time.")
        from .desktop import open_in_browser
        opened_ids = [check_id for check_id, url in zip(ids, urls) if open_in_browser(url)]
        if not opened_ids:
            raise HTTPException(400, "Couldn't open your browser. The search is still listed here.")
        state = load_json(_srv.STATE_PATH, {})
        stamps = dict(state.get("google_checks_opened") or {})
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
        for check_id in opened_ids:
            stamps[check_id] = now
        state["google_checks_opened"] = stamps
        save_json(_srv.STATE_PATH, state)
        files.forget("state")
        return {"opened": len(opened_ids)}

    @app.put("/api/settings")
    def put_settings(body: dict = Body(...)):
        changes = body.get("changes") or {}
        before = None
        try:
            before = _srv.load_config()
        except ConfigError:
            pass
        try:
            cfg = settings_module.save(changes)
        except ConfigError as exc:
            raise HTTPException(400, str(exc)) from None
        # Keep Model in the active provider's family when Active AI changes or Model is wrong-family.
        ai_patch = (changes or {}).get("ai") if isinstance((changes or {}).get("ai"), dict) else None
        if ai_patch is not None:
            provider = keystore.active_ai_provider(cfg)
            current_model = str((cfg.get("ai") or {}).get("model") or "").strip()
            if "active_ai" in ai_patch or not ai.model_matches_provider(provider, current_model):
                wanted = ai.resolve_model_for_provider(cfg, provider)
                if wanted != current_model:
                    try:
                        cfg = settings_module.save({"ai": {"model": wanted}})
                    except ConfigError:
                        pass
        files.forget("config")
        # Map which settings sections changed → allowlisted settings_saved.section values.
        section_map = {
            "jobs": "which_jobs", "resume": "which_jobs", "places": "which_jobs", "ranking": "which_jobs",
            "search": "finding_companies", "explore": "finding_companies", "career_sites": "finding_companies",
            "schedule": "runs_alerts", "tracker": "runs_alerts", "alerts": "runs_alerts",
            "ai": "claude_email", "outreach": "claude_email",
        }
        for mapped in {section_map[s] for s in changes if s in section_map}:
            telemetry.record(cfg, "settings_saved", {"section": mapped})
        # Beta flags (names only, on/off) — no résumé content.
        for flag, path in (("gap_list_beta", ("resume", "gap_list_beta")),
                           ("resume_match_local_v1", ("resume", "resume_match_local_v1"))):
            try:
                new_val = (cfg.get(path[0]) or {}).get(path[1])
                old_val = ((before or {}).get(path[0]) or {}).get(path[1]) if before else None
            except Exception:
                continue
            if new_val is not None and bool(new_val) != bool(old_val):
                telemetry.record(cfg, "beta_flag_toggled", {
                    "flag_name": flag, "state": "on" if new_val else "off",
                })
        pruned = 0
        if any(section in changes for section in ("jobs", "eligibility", "resume", "places", "ranking")):
            pruned = _prune_after_settings(cfg)
        hub.publish("settings_changed", {})
        return {**settings_module.current(cfg), "explain": describe_config(cfg), "summary": summarize_config(cfg),
                "pruned": pruned}

    @app.get("/api/keys")
    def get_keys():
        cfg, _ = files.config()
        provider = ((cfg or {}).get("search") or {}).get("provider", "serper")
        return {"store": keystore.store_available(), "store_name": keystore.store_name(), "search_provider": provider,
                "ai_provider": keystore.active_ai_provider(cfg), "keys": keystore.status()}

    @app.put("/api/ai/provider")
    def put_ai_provider(body: dict = Body(...)):
        """Set which AI is active and write a matching Model (Ollama: a pulled tag)."""
        provider = str(body.get("provider") or "").strip()
        if provider not in keystore.AI_PROVIDERS:
            raise HTTPException(400, "Unknown AI provider. Choose anthropic, gemini, openai, or ollama.")
        cfg, _ = files.config()
        ollama_ids = ai.list_ollama_models(cfg) if provider == "ollama" else []
        model = ai.resolve_model_for_provider(cfg, provider, ollama_ids=ollama_ids)
        cfg = settings_module.save({"ai": {"active_ai": provider, "model": model}})
        files.forget("config")
        hub.publish("settings_changed", {})
        return {"ai_provider": keystore.active_ai_provider(cfg), "model": model,
                "ollama_models": ollama_ids, "keys": keystore.status()}

    @app.get("/api/ai/ollama/models")
    def get_ollama_models():
        """List tags pulled in local Ollama (for the Model picker)."""
        cfg, _ = files.config()
        ids = ai.list_ollama_models(cfg)
        return {"ok": bool(ids) or True, "models": ids, "model": ai.model_for(cfg)}

    @app.post("/api/ai/ollama/test")
    def test_ollama_endpoint():
        """Check that local Ollama answers; if Model is missing, pick a pulled tag and save it."""
        cfg, _ = files.config()
        ok, message, model, ids = ai.test_ollama(cfg)
        saved = None
        if ok and ids and model and model != str((cfg.get("ai") or {}).get("model") or "").strip():
            cfg = settings_module.save({"ai": {"model": model}})
            files.forget("config")
            hub.publish("settings_changed", {})
            saved = model
            message = f"{message} Saved Model as {model}."
        return {"ok": ok, "message": message, "model": model, "models": ids, "saved_model": saved}

    @app.put("/api/keys/{name}")
    def put_key(name: str, body: dict = Body(...)):
        try:
            where = keystore.save_key(name, str(body.get("value") or ""), plain_file_ok=bool(body.get("plain_file_ok")))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"saved": where, "keys": keystore.status()}

    @app.delete("/api/keys/{name}")
    def delete_key(name: str):
        try:
            detail = keystore.delete_key(name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"keys": keystore.status(), **(detail or {})}

    @app.post("/api/keys/{name}/test")
    def test_key(name: str):
        if name not in keystore.KEYS:
            raise HTTPException(400, f"Unknown key {name}")
        cfg, _ = files.config()
        ok, message = keystore.test_key(name, cfg)
        return {"ok": ok, "message": message}

    @app.get("/api/log")
    def log_tail(lines: int = 300):
        lines = max(10, min(lines, 2000))
        try:
            with open(LOG_PATH, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - lines * 220))
                text = f.read().decode("utf-8", "replace")
        except FileNotFoundError:
            return {"lines": []}
        return {"lines": text.splitlines()[-lines:]}

    @app.get("/api/settings/explain")
    def explain():
        return {"text": describe_config(config_or_fail())}


