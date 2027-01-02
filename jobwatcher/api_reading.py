"""Route group extracted from server.py. Paths and JSON stay the same."""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import sqlite3
import threading
import uuid
import zlib
from collections import Counter
from pathlib import Path

from fastapi import Body, HTTPException, Request

from .base import (
    LEVEL_COLORS, LOG_PATH, OUTREACH, OUTREACH_COLORS, RateLimited, RunLock, SETTINGS, STATUSES,
    STATUS_COLORS, TIER_COLORS, log, parse_date, replace_file,
)
from .config import search_queries
from .companies import CompanySaveError, entry_for, is_enabled, load_company_rows, require_company_rows_saved
from .tracked import (
    JobEditConflict, add_job, apply_company_edit, connect, db_path, edit_job, edits_in, get_meta,
    is_application, log_open, open_counts, opens_report, opens_since, pending_company_edits,
    queue_company_edit, run_history, save_company_rows_with_edits, set_meta, update_job,
)
from .discovery import (try_again_at, add_company, dismiss_site_candidate, site_candidates, bring_back_search, companies_without_boards, home_page, import_companies,
                        search_funnel)
from .openlists import progress as explore_progress
from .runstate import CLOCKS, clocks
from .filters import Rules
from .found import found_on_google
from .eligibility import annotate
from .ranking import Ranker, same_job_groups
from .counts import FAILED_RESULTS, issue_count, needs_you_count, summary_counts
from .filters import REVIEW_OUTCOMES, find_close_matches, level_for, posting_facts_of, review_inventory_item, review_inventory_page
from .sources import summarize
from .spreadsheet import csv_text
from . import analytics, company_graph
from . import ai, outreach_app, referrals
from . import telemetry
from .alerts_api import alerts_router
from . import __version__
from . import keys as keystore
from . import server as _srv
from .server import RUN_MODES, jobs_response, postings_db, _skill_idf, lock_held_elsewhere, follow_ups, waiting_follow_ups, posting_report, pipeline_stats, search_days, BOARD_CHOICES, EDITABLE_COMPANY, _inside, _migrate_nominations, _posting_text


def register(app, ctx):
    files = ctx.files
    companies_file = ctx.companies_file
    runs = ctx.runs
    hub = ctx.hub
    imports = ctx.imports
    config_or_fail = ctx.config_or_fail
    ranked = ctx.ranked

    def company_rows_now(cfg):
        """Company rows with any edits still waiting to be written."""
        pending = {}
        for _, name, fields in pending_company_edits(cfg):
            pending.setdefault(name, {}).update(fields)
        rows = []
        for row in files.company_rows(cfg):
            if row["company"] in pending:
                row = dict(row)
                apply_company_edit(row, pending[row["company"]])
            rows.append(row)
        return rows

    def turned_off_companies(cfg):
        return {row["company"] for row in company_rows_now(cfg) if not is_enabled(row)}

    def listing_jobs(cfg, jobs=None):
        """Tracked jobs for the listings. A turned-off company keeps only its applications."""
        jobs = files.jobs(cfg) if jobs is None else jobs
        off = turned_off_companies(cfg)
        if not off:
            return jobs
        return {key: job for key, job in jobs.items()
                if is_application(job) or (job.get("company") or "") not in off}

    # ------------------------------------------------------------- reading
    @app.get("/api/ping")
    def ping():
        return {"app": "jobwatcher", "folder": str(files.home), "version": __version__}

    @app.post("/api/window/focus")
    def focus():
        """Another launch of the app asks this one to come to the front instead of opening twice."""
        bring = getattr(app.state, "focus", None)
        if bring:
            threading.Thread(target=bring, daemon=True).start()
        try:
            telemetry.record(config_or_fail(), "app_session_started", {"trigger": "focus_return"})
        except Exception:
            pass
        return {"focused": bool(bring)}

    started_on = _srv.code_stamp()

    @app.get("/api/meta")
    def meta():
        cfg, problem = files.config()
        regions = [{"name": r["name"], "color": r.get("color")} for r in (cfg or {}).get("regions", [])]
        return {"folder": str(files.home), "statuses": STATUSES, "outreach": OUTREACH, "regions": regions,
                "colors": {"status": STATUS_COLORS, "outreach": OUTREACH_COLORS, "level": LEVEL_COLORS,
                           "tier": TIER_COLORS},
                "run_modes": RUN_MODES, "settings_problem": problem,
                # Pathfinder's own files changed since it opened (a git pull, a copied-in update): the
                # running app is still the old version until it restarts
                "code_changed": _srv.code_stamp() != started_on,
                "can_restart": bool(getattr(app.state, "close_for_restart", None))}

    @app.get("/api/discovery")
    def discovery():
        """Finding companies: new companies a day, what each search found last time, and why
        the last search didn't run (no key, limit used up), if it didn't."""
        cfg = config_or_fail()
        st = files.state().get("search", {})
        history = st.get("history", [])
        try:
            log_text = LOG_PATH.read_text(encoding="utf-8", errors="replace")[-400_000:]
        except OSError:
            log_text = ""
        month = dt.datetime.now().astimezone().strftime("%Y-%m")
        state = files.state()
        retired = st.get("retired") or {}
        scores = st.get("scores") or {}
        latest = {}  # each search's newest result list
        for run in reversed(history):
            for p in run.get("searches", []):
                if "results" in p and p["query"] not in latest:
                    latest[p["query"]] = {"at": run["at"], "results": p["results"]}
        running = [q["query"] for q in search_queries(cfg, retired=retired)]
        tracked = files.jobs(cfg)
        _, _, opened, ranks = ranked(cfg, tracked) if scores else ({}, {}, {}, {})
        rows = files.company_rows(cfg)
        searches = []
        for query in running + [q for q in retired if q not in running]:
            sc = scores.get(query, {})
            searches.append({
                "query": query, "retired": (retired.get(query) or {}).get("reason"),
                "retired_at": (retired.get(query) or {}).get("at"),
                "again_at": again.isoformat() if (again := try_again_at(retired.get(query) or {})) else None,
                **{k: sc.get(k, 0) for k in ("runs", "results", "boards", "new", "overlap", "queries")},
                **search_funnel(sc, tracked, ranks, opened, state.get("companies") or {}, rows),
                "first_run": sc.get("first_run"), "companies": (sc.get("companies") or [])[-8:],
                "last": latest.get(query)})
        return {"days": search_days(history, log_text=log_text), "last": history[-1] if history else None,
                "last_skip": st.get("last_skip"), "unsaved": company_graph.names_waiting(state), "enabled": bool(cfg["search"]["enabled"]),
                "used": (st.get("queries_by_month") or {}).get(month, 0),
                "limit": cfg["search"]["monthly_query_limit"],
                "explore": explore_progress(state, cfg), "searches": searches,
                "judge_after": int(cfg["search"].get("judge_after_runs", 6)),
                "remove_weak": bool(cfg["search"].get("remove_weak_searches", True)),
    }

    @app.get("/api/found-on-google")
    def google_jobs():
        """Every job the latest web searches returned, and why each is or isn't in your matches."""
        cfg = config_or_fail()
        state = files.state()
        search = state.get("search", {})
        runs = [run for run in search.get("history", []) if any("results" in p for p in run.get("searches", []))]
        db = postings_db(cfg)
        try:
            jobs = found_on_google(runs, db, set(files.jobs(cfg)), files.company_rows(cfg),
                                   state.get("companies") or {}, Rules(cfg), dt.datetime.now(dt.timezone.utc))
        finally:
            if db is not None:
                db.close()
        return {"jobs": jobs, "searches": len(runs), "since": runs[0]["at"] if runs else None,
                "enabled": bool(cfg["search"]["enabled"])}

    @app.post("/api/search/bring-back")
    def search_bring_back(body: dict = Body(...)):
        """Run a search Pathfinder removed for not paying off. It's judged afresh."""
        query = " ".join(str(body.get("query") or "").split())
        if not query:
            raise HTTPException(400, "Which search?")
        held = RunLock()
        if not held.acquire():
            raise HTTPException(409, "A run is going. Bring the search back when it finishes.")
        try:
            with files.edit_state() as state:
                bring_back_search(state, query)
        finally:
            held.release()
        return {"ok": True}

    @app.post("/api/restart")
    def restart():
        """Close and reopen Pathfinder on the files now on disk (the desktop app only)."""
        close = getattr(app.state, "close_for_restart", None)
        if not close:
            return {"restart": False}
        app.state.restart_after_close = True
        close()
        return {"restart": True}

    @app.post("/api/folder/open")
    def open_home_folder():
        """Open the folder holding your settings, companies, tracker and database."""
        from .desktop import open_folder
        open_folder(files.home)
        return {"folder": str(files.home)}

    @app.post("/api/jobs/seen")
    def jobs_seen():
        """You opened Jobs. Returns the previous time, so this visit can still show what is new since then."""
        with files.edit_state() as state:
            previous = state.get("jobs_last_seen")
            now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
            state["jobs_last_seen"] = now
        return {"previous": previous, "now": now}

    @app.get("/api/summary")
    def summary():
        cfg = config_or_fail()
        state = files.state()
        jobs = listing_jobs(cfg)
        now = dt.datetime.now(dt.timezone.utc)
        month = now.astimezone().strftime("%Y-%m")
        results = Counter(c.get("result", "") for c in state.get("companies", {}).values())
        rows = files.company_rows(cfg)
        enabled = sum(1 for r in rows if is_enabled(r))
        saved = {"total": 0, "open": 0}
        db = postings_db(cfg)
        if db is not None:
            try:
                total, open_ = db.execute("SELECT COUNT(*), SUM(open) FROM postings").fetchone()
                saved = {"total": total or 0, "open": open_ or 0}
            except sqlite3.Error as exc:
                log.debug("postings count failed: %s", exc)
            finally:
                db.close()
        s, o = cfg["search"], cfg["outreach"]
        provider = s.get("provider", "serper")
        key_names = {"serper": "SERPER_API_KEY", "brave": "BRAVE_API_KEY", "serpapi": "SERPAPI_API_KEY"}
        run_times = clocks(cfg, state)
        # Reposts use provider identity and verified links. Descriptions are not evidence of a copy.
        ranks = ranked(cfg, jobs)[3]
        counts = summary_counts(jobs, ranks, state.get("jobs_last_seen"), now)
        counts["needs_you"] = needs_you_count(follow_ups(cfg, jobs), jobs)
        companies_issues = issue_count(rows, state.get("companies", {}), is_enabled)
        return {
            "last_run": state.get("last_run"), **{name: run_times[name] for name in CLOCKS}, "edits_in": edits_in(cfg),
            "jobs": {**counts,
                     "new_24h": sum(1 for j in jobs.values()
                                    if (parse_date(j.get("found")) or now) > now - dt.timedelta(hours=24))},
            "companies": {"listed": len(rows), "enabled": enabled, "results": dict(results), "issues": companies_issues},
            "postings": saved,
            "usage": {
                "month": month,
                "search": {"provider": provider, "used": state.get("search", {}).get("queries_by_month", {})
                           .get(month, 0), "limit": s.get("monthly_query_limit"),
                           "key_set": bool(os.environ.get(key_names.get(provider, ""), ""))},
                "hunter": {"used": state.get("hunter", {}).get("credits_by_month", {}).get(month, 0),
                           "limit": o.get("monthly_hunter_credit_limit"),
                           "key_set": bool(os.environ.get("HUNTER_API_KEY"))},
            },
            "schedule": {"runs_per_day": s.get("runs_per_day")},
            "run": runs.snapshot(),
            "busy_elsewhere": not runs.active() and lock_held_elsewhere(),
        }


    @app.get("/api/analytics")
    def analytics_page(days: int = 30):
        """Charts: your matches, what you did with them, and how runs and job boards are doing."""
        cfg = config_or_fail()
        days = max(7, min(days, 90))
        tracked = listing_jobs(cfg)
        _, _, _, ranks = ranked(cfg, tracked)
        db = postings_db(cfg)
        try:
            per_day = analytics.postings_by_day(db, days=days) if db is not None else {}
        finally:
            if db is not None:
                db.close()
        state, rows, runs = files.state(), files.company_rows(cfg), run_history(cfg, 20)
        return {**analytics.build(tracked, ranks, opens_since(cfg, days), per_day, runs,
                                  state.get("companies") or {}, rows, days=days),
                "growth": company_graph.growth(rows, state, tracked, runs)}

    @app.get("/api/jobs/today")
    def jobs_today():
        """Open matches for the Today page: only what it shows, all of it already in the tracker. The full
        list also reads and scores every description, which Today has no use for and shouldn't wait on."""
        out = []
        for j in listing_jobs(config_or_fail()).values():
            if j.get("open"):
                fit = j.get("fit") or {}
                out.append({"key": j["key"], "company": j.get("company", ""), "title": j.get("title", ""), "open": True,
                            "region": j.get("region", ""), "level": j.get("level", ""), "found": j.get("found"),
                            "posted": j.get("posted"), "status": j.get("status") or "New",
                            "catchup": bool(j.get("catchup")),
                            "fit": {k: fit.get(k) for k in ("verdict", "score", "summary")} if fit else None})
        out.sort(key=lambda j: (j["found"] or "", j["posted"] or ""), reverse=True)
        return out

    @app.get("/api/jobs")
    def jobs(request: Request):
        cfg = config_or_fail()
        scores = {r["company"]: (r.get("score", ""), r.get("tier", "")) for r in files.company_rows(cfg)}
        unread = {name for name, c in files.state().get("companies", {}).items() if c.get("result") in FAILED_RESULTS}
        tracked = listing_jobs(cfg)
        years_rules = Rules(cfg)
        found, history, opened, ranks = ranked(cfg, tracked)
        known = referrals.counts(cfg, {j.get("company", "") for j in tracked.values()})
        same = same_job_groups(tracked.values(), ranks)
        asked, mine, posted = outreach_app.looked_up(cfg), outreach_app.my_contacts(cfg), {}
        for j in tracked.values():
            by_company = posted.setdefault(j.get("company", ""), {})
            for email in (found.get(j["key"]) or {}).get("emails") or ():
                by_company.setdefault(email.lower(), email)

        recruiter_cards = {}
        def recruiter(j):
            company = j.get("company", "")
            if company in outreach_app.LOOKING and company not in asked:
                return {"state": "looking"}
            own = tuple((found.get(j["key"]) or {}).get("emails") or ())
            cache_key = company, own
            if cache_key not in recruiter_cards:
                # Preserve the job's first choice while sharing common cards for the company.
                emails = (*own, *posted[company].values())
                hit = asked.get(company)
                recruiter_cards[cache_key] = outreach_app.card(outreach_app.merge_people(mine.get(company, []), emails, hit), hit)
            return recruiter_cards[cache_key]
        out = []
        for j in tracked.values():
            score, tier = scores.get(j.get("company"), ("", ""))
            sig = found.get(j["key"]) or {}
            fit = j.get("fit") or {}
            out.append({**{k: sig.get(k) for k in ("pay", "work_auth", "workplace", "relocation", "years")},
                "work_auth": annotate(sig.get("work_auth"), years_rules.eligibility),
                "years_over": years_rules.too_many_years(sig.get("years")),
                "title_word": years_rules.title_word(j.get("title", "")),
                "nominated": j.get("nominated") or "",
                **(history.get(j["key"]) or {}), "connections": known.get(j.get("company", ""), 0),
                "fit": {k: fit.get(k) for k in ("verdict", "score", "summary")} if fit else None,
                "tailored": bool(j.get("tailored")),
                "key": j["key"], "company": j.get("company", ""), "title": j.get("title", ""),
                "url": j.get("url", ""), "locations": j.get("locations") or [], "region": j.get("region", ""),
                "level": j.get("level", ""), "stack": j.get("stack") or [], "provider": j.get("provider", ""),
                "found": j.get("found"), "posted": j.get("posted"), "open": bool(j.get("open")),
                "closed": j.get("closed"), "status": j.get("status") or "New", "notes": j.get("notes") or "",
                # D5: open, but its company's last read failed, so Pathfinder cannot say it is still posted.
                # S02: the posting itself left its careers site's list without proof it closed: also unknown.
                "availability": ("closed" if not j.get("open") else "unknown"
                                 if j.get("company") in unread or j.get("availability") == "unverified" else "open"),
                "catchup": bool(j.get("catchup")),
                "outreach": j.get("outreach") or "", "score": score, "tier": tier, "applied": j.get("applied"),
                **({"application_recorded": True} if j.get("application_recorded") else {}),
                "rank": ranks.get(j["key"]), "recruiter": recruiter(j),
                "opened": opened.get(j["key"], (0, None))[0], "last_opened": opened.get(j["key"], (0, None))[1],
                "same_as": same[j["key"]][0] if j["key"] in same and same[j["key"]][0] != j["key"] else None,
                "copies": same[j["key"]][1] if j["key"] in same and same[j["key"]][0] == j["key"] else 0})
        out.sort(key=lambda j: (j["open"], j["found"] or "", j["posted"] or ""), reverse=True)
        return jobs_response(request, out)

    @app.get("/api/close-matches")
    def close_matches():
        """Jobs from the last 7 days that missed Your matches by one check."""
        cfg = config_or_fail()
        _migrate_nominations(cfg)
        from .store import PostingStore
        path = db_path(cfg)
        if not path.exists():
            return {"jobs": []}
        store = PostingStore(path, cfg.get("keep_postings_days", 5))
        try:
            skipped = []
            db = connect(cfg)
            try:
                raw = get_meta(db, "close_matches_skipped", "[]")
                skipped = json.loads(raw) if raw else []
            except ValueError:
                skipped = []
            finally:
                db.close()
            ranker = Ranker({**cfg, "skill_idf": _skill_idf(cfg)})
            rows = find_close_matches(store, files.jobs(cfg), Rules(cfg), dt.datetime.now(dt.timezone.utc),
                                      skip=skipped, ranker=ranker, disabled=turned_off_companies(cfg))
            return {"jobs": rows}
        finally:
            store.close()

    def skipped_candidates(cfg):
        db = connect(cfg)
        try:
            raw = get_meta(db, "close_matches_skipped", "[]")
            skipped = json.loads(raw) if raw else []
            return skipped if isinstance(skipped, list) else []
        except ValueError:
            return []
        finally:
            db.close()

    def review_rules(cfg):
        rules = Rules(cfg)
        rules.ranker = Ranker({**cfg, "skill_idf": _skill_idf(cfg)})  # the same score To review shows
        return rules

    @app.get("/api/review-inventory")
    def review_inventory(offset: int = 0, limit: int = 100, outcome: str = ""):
        """Explain saved open postings, without contacting providers."""
        cfg = config_or_fail()
        if outcome and outcome not in REVIEW_OUTCOMES:
            raise HTTPException(400, f"Outcome must be one of {', '.join(REVIEW_OUTCOMES)}.")
        path = db_path(cfg)
        if not path.exists():
            return {"jobs": [], "page_counts": {}, "total_open": 0, "scanned": 0, "total": 0,
                    "counts": dict.fromkeys(REVIEW_OUTCOMES, 0), "unchecked": 0, "hidden_disabled": 0,
                    "hidden_skipped": 0, "live": True, "offset": max(0, offset), "next_offset": None}
        from .store import PostingStore
        store = PostingStore(path, cfg.get("keep_postings_days", 5))
        try:
            return review_inventory_page(store, files.jobs(cfg), review_rules(cfg), dt.datetime.now(dt.timezone.utc),
                                         offset=offset, limit=limit, outcome=outcome or None,
                                         disabled=turned_off_companies(cfg), skipped=skipped_candidates(cfg))
        finally:
            store.close()

    @app.get("/api/scan-ledger")
    def scan_ledger():
        """What the last scan did at each stage, or null before the first one."""
        config_or_fail()
        return files.state().get("scan_ledger") or None

    @app.get("/api/site-candidates")
    def careers_site_candidates():
        """Search results that may be careers sites. Pathfinder reads none of them until you add one."""
        config_or_fail()
        found = site_candidates(files.state())
        return {"total": len(found), "sites": found[:25]}

    @app.post("/api/site-candidates/dismiss")
    def careers_site_dismiss(body: dict = Body(...)):
        config_or_fail()
        out = {}

        def change():
            out["done"] = dismiss_site_candidate(str(body.get("url") or ""))
        if not companies_file.try_change(change):
            raise HTTPException(409, "A run is going. Dismiss it when the run finishes.")
        if not out["done"]:
            raise HTTPException(404, "That site is no longer waiting.")
        return {"ok": True}

    @app.post("/api/close-matches/add")
    def close_match_add(body: dict = Body(...)):
        cfg = config_or_fail()
        key = str(body.get("key") or "")
        if not key:
            raise HTTPException(400, "Send the posting's key.")
        from .store import PostingStore
        store = PostingStore(db_path(cfg), cfg.get("keep_postings_days", 5))
        try:
            row = store.posting(key)
            if row is None or not store.status_of([key]).get(key):
                raise HTTPException(404, "That posting is no longer saved.")
            rules, now, text = review_rules(cfg), dt.datetime.now(dt.timezone.utc), store.text_of(key)
            # Checked again here: the list you clicked may be older than your settings or the posting.
            item = review_inventory_item(row, text, files.jobs(cfg), rules, now, turned_off_companies(cfg))
            if item["outcome"] == "tracked":
                raise HTTPException(409, "That job is already in your matches.")
            if item["hard"]:
                raise HTTPException(409, "Your settings leave this job out now: "
                                         + "; ".join(r["text"] for r in item["reasons"]) + ".")
            locations = item["locations"]
            region = rules.region_for(locations, posting_facts_of(row)) or "Remote / Unlisted"
            why = str(body.get("why") or body.get("kind") or "one check")[:500]
            job = {"key": key, "company": row["company"], "provider": row["provider"], "title": row["title"],
                   "locations": locations, "region": region, "stack": rules.stack_for(row["title"], text),
                   "url": row["url"], "posted": row["posted"], "found": now.isoformat(), "status": "New",
                   "notes": "", "open": True, "level": level_for(row["title"]),
                   "nominated": why, "match_origin": "close_match"}
            if not add_job(cfg, key, job):
                raise HTTPException(409, "That job is already in your matches.")
            hub.publish("job_changed", {})
            return {"ok": True}
        finally:
            store.close()

    @app.post("/api/close-matches/skip")
    def close_match_skip(body: dict = Body(...)):
        """Not for me. undo: true brings it back to the outcome your settings give it."""
        cfg = config_or_fail()
        key = str(body.get("key") or "")
        if not key:
            raise HTTPException(400, "Send the posting's key.")
        db = connect(cfg)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")  # two quick clicks must not lose one another
                try:
                    skipped = json.loads(get_meta(db, "close_matches_skipped", "[]") or "[]")
                except ValueError:
                    skipped = []
                skipped = [k for k in skipped if k != key] if isinstance(skipped, list) else []
                if body.get("undo") is not True:
                    skipped.append(key)
                set_meta(db, "close_matches_skipped", json.dumps(skipped[-3000:]))
        finally:
            db.close()
        return {"ok": True}

    @app.get("/api/jobs/prune")
    def prune_status():
        cfg = config_or_fail()
        db = postings_db(cfg)
        if db is None:
            return {"count": 0}
        try:
            raw = get_meta(db, "refilter_prune", "")
            removed = json.loads(raw) if raw else {}
            return {"count": len(removed)}
        finally:
            db.close()

    @app.post("/api/jobs/undo-prune")
    def undo_prune():
        cfg = config_or_fail()
        db = connect(cfg)
        try:
            # Serialize consuming the undo batch with both pruning and other undo requests.
            with db:
                db.execute("BEGIN IMMEDIATE")
                removed = json.loads(get_meta(db, "refilter_prune", "") or "{}")
                if not removed:
                    return {"ok": True, "restored": 0}
                # Undo is a user edit. A scan that loaded before it must preserve the restored rows.
                edited = dt.datetime.now(dt.timezone.utc).isoformat()
                restored = db.executemany(
                    "INSERT OR IGNORE INTO jobs (key, data, edited) VALUES (?, ?, ?)",
                    [(k, json.dumps(j, default=str), edited) for k, j in removed.items()]).rowcount
                set_meta(db, "refilter_prune", "")
        finally:
            db.close()
        hub.publish("job_changed", {})
        return {"ok": True, "restored": restored}

    @app.post("/api/opened")
    def opened_posting(body: dict = Body(...)):
        """You clicked a posting's link: logged for the ranking and for what you opened lately."""
        cfg = config_or_fail()
        key = str(body.get("key") or "")[:300]
        if not key:
            raise HTTPException(400, "Send the posting's key.")
        place = str(body.get("place") or "")
        job = files.jobs(cfg).get(key) or {}
        log_open(cfg, key, place, job.get("company") or str(body.get("company") or ""),
                 job.get("title") or str(body.get("title") or ""))
        telemetry.record_job_open(cfg, place, job_key=key)
        return {"ok": True}

    @app.get("/api/opened")
    def opened_report(days: int = 30):
        return opens_report(config_or_fail(), max(1, min(days, 365)))

    @app.patch("/api/jobs")
    def edit(key: str, body: dict = Body(...)):
        cfg = config_or_fail()
        changes = {k: body[k] for k in ("status", "notes", "outreach", "applied") if k in body}
        undo = body.get("undo")
        if (not changes and undo is None) or (changes and "undo" in body):
            raise HTTPException(400, "Send status, notes, outreach or applied.")
        prior_status = None
        if "status" in changes:
            prior = files.jobs(cfg).get(key) or {}
            prior_status = prior.get("status") or "New"
        reverse = {}
        try:
            job = edit_job(cfg, key, changes, undo=undo, capture=reverse)
        except KeyError:
            raise HTTPException(404, "That job is not in your tracker.") from None
        except JobEditConflict as exc:
            raise HTTPException(409, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        if prior_status is not None:
            try:
                had_open = bool(open_counts(cfg).get(key, (0, None))[0])
            except Exception:
                had_open = False
            telemetry.record_status(
                cfg, prior_status, job.get("status") or "New",
                had_prior_open=had_open, source=str(body.get("source") or "table"), job_key=key)
        hub.publish("job_changed", {"key": key})
        return {**{k: job.get(k) for k in ("key", "outreach_sent", "applied", "application_recorded", "status_changed")},
                "status": job.get("status") or "New", "notes": job.get("notes") or "", "outreach": job.get("outreach") or "",
                "undo": reverse or None}

    def ai_problem(fn, *args):
        try:
            return fn(*args)
        except ai.AIProblem as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/jobs/details")
    def job_details(key: str):
        cfg = config_or_fail()
        job = files.jobs(cfg).get(key)
        if not job:
            raise HTTPException(404, "That job is not in your tracker.")
        return {"key": key, "fit": job.get("fit"), "tailored": job.get("tailored"),
                "people": referrals.people_at(cfg, job.get("company", ""))[:25]}

    @app.post("/api/jobs/fit")
    def job_fit(key: str):
        result = ai_problem(ai.fit, config_or_fail(), key)
        hub.publish("job_changed", {"key": key})
        return result

    @app.post("/api/jobs/fit/unscored")
    def fit_unscored(limit: int = 0):
        """Score open matches that have no fit yet, newest first; limit caps how many (0 = all that
        this month's Claude limit allows)."""
        cfg = config_or_fail()
        if not keystore.ai_key_set(cfg):
            raise HTTPException(400, "Add and Set active an AI key in Settings, under Connections then Keys and accounts.")
        if not ai.consented(cfg):
            raise HTTPException(400, ai.CONSENT_NEEDED)
        unscored = [j for j in files.jobs(cfg).values() if j.get("open") and not j.get("fit")]
        unscored.sort(key=lambda j: j.get("found") or "", reverse=True)
        keys = [j["key"] for j in unscored][: limit or None]
        left = max(0, int(cfg["ai"]["monthly_limit"]) - ai.used_this_month(cfg)) if int(cfg["ai"]["monthly_limit"]) else len(keys)
        keys = keys[:left]
        if unscored and not left:
            raise HTTPException(400, "This month's AI request limit is used up (Settings, Connections).")
        if keys and not runs.score(cfg, keys):
            raise HTTPException(409, "Claude is already scoring matches. Try again when it finishes.")
        return {"queued": len(keys)}

    @app.post("/api/jobs/followed-up")
    def followed_up(key: str, kind: str = "application"):
        """You nudged them: the follow-up clock starts again. Email Mark done sets outreach_followup."""
        cfg = config_or_fail()
        if key not in files.jobs(cfg):
            raise HTTPException(404, "That job is not in your tracker.")
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        if kind == "email":
            update_job(cfg, key, {"outreach_followup": now})
        else:
            update_job(cfg, key, {"status_changed": now})
        hub.publish("job_changed", {"key": key})
        return {"ok": True}

    @app.post("/api/jobs/tailor")
    def job_tailor(key: str):
        result = ai_problem(ai.tailor, config_or_fail(), key)
        hub.publish("job_changed", {"key": key})
        return result

    @app.post("/api/files/open")
    def open_file(body: dict = Body(...)):
        """Open a tailored resume (only files inside the tailored resumes folder)."""
        cfg = config_or_fail()
        folder = ai_problem(ai.tailored_folder, cfg)
        target = _inside(folder, str(body.get("path") or ""))
        if not target:
            raise HTTPException(404, "That file is no longer there.")
        from .desktop import open_folder
        open_folder(target if not body.get("folder") else target.parent)
        return {"opened": target.name}

    @app.get("/api/ai")
    def ai_status():
        cfg = config_or_fail()
        a = cfg["ai"]
        tex = Path(a["resume_tex"])
        tex = tex if tex.is_absolute() else files.home / tex
        name, _exe = ai.compiler()
        jobs_ = files.jobs(cfg)
        provider = keystore.active_ai_provider(cfg)
        return {"key_set": keystore.ai_key_set(cfg), "provider": provider,
                "used": ai.used_this_month(cfg),
                "limit": a["monthly_limit"], "model": ai.model_for(cfg), "score_new_matches": a["score_new_matches"],
                "resume_tex": tex.name, "resume_tex_found": tex.exists(), "latex": name,
                "rules_found": (files.home / a["resume_rules"]).exists(),
                "unscored": sum(1 for j in jobs_.values() if j.get("open") and not j.get("fit")),
                "scoring": bool(runs.scoring and runs.scoring.is_alive()), "consented": ai.consented(cfg),
                "remote_host": ai.remote_ollama_host(cfg) or None,
                "automatic_consent": ai.consented(cfg, automatic=True)}

    @app.post("/api/ai/consent")
    def ai_consent():
        """You've read what goes to Claude and agreed; asked once, before the first request."""
        cfg = config_or_fail()
        ai.give_consent(cfg)
        return {"consented": ai.consented(cfg)}

    @app.put("/api/ai/automatic-consent")
    def ai_automatic_consent(body: dict = Body(...)):
        enabled = body.get("enabled")
        if not isinstance(enabled, bool):
            raise HTTPException(400, "Choose whether to allow automatic scoring.")
        cfg = config_or_fail()
        ai.set_automatic_consent(cfg, enabled)
        return {"automatic_consent": ai.consented(cfg, automatic=True)}

    @app.get("/api/connections")
    def connections():
        cfg = config_or_fail()
        rows = files.company_rows(cfg)
        return {"total": referrals.total(cfg),
                "companies": referrals.counts(cfg, [r["company"] for r in rows])}

    @app.post("/api/connections/import")
    async def connections_import(request: Request):
        cfg = config_or_fail()
        data = await request.body()
        if not data or len(data) > 30_000_000:
            raise HTTPException(400, "The file is empty or larger than 30 MB.")
        try:
            saved = referrals.import_csv(cfg, data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        hub.publish("job_changed", {})
        return {"saved": saved}

    @app.delete("/api/connections")
    def connections_clear():
        referrals.clear(config_or_fail())
        hub.publish("job_changed", {})
        return {"saved": 0}

    app.include_router(alerts_router(config_or_fail))

    @app.get("/api/pipeline")
    def pipeline():
        cfg = config_or_fail()
        jobs_ = files.jobs(cfg)
        due = follow_ups(cfg, jobs_)
        waiting = waiting_follow_ups(cfg, jobs_)
        return {**pipeline_stats(jobs_), "follow_ups": due, "follow_up_count": len(due),
                "waiting": waiting, "waiting_count": len(waiting),
                "follow_up_after_days": cfg["outreach"]["follow_up_after_days"]}

    @app.get("/api/description")
    def description(key: str):
        cfg = config_or_fail()
        db = postings_db(cfg)
        if db is None:
            raise HTTPException(404, "No postings saved yet.")
        try:
            row = db.execute("SELECT text, url, title FROM postings WHERE key=?", (key,)).fetchone()
        finally:
            db.close()
        if not row:
            raise HTTPException(404, "That posting is not in your saved postings.")
        text = zlib.decompress(row["text"]).decode("utf-8") if row["text"] is not None else None
        out = {"key": key, "text": text, "url": row["url"]}
        if (cfg.get("resume") or {}).get("gap_list_beta"):
            from . import gap as gap_mod
            title = row["title"] if "title" in row.keys() else ""
            job = files.jobs(cfg).get(key) or {}
            out["gaps"] = gap_mod.for_posting(cfg, title or job.get("title") or "", text)
        return out

    @app.get("/api/postings")
    def postings(q: str = "", where: str = "", status: str = "open", page: int = 1, size: int = 100, days: int = 0):
        cfg = config_or_fail()
        size = max(10, min(size, 500))
        page = max(1, page)
        clauses, params = [], []
        if days > 0:  # first seen within the last few days
            clauses.append("first_seen >= ?")
            params.append((dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat())
        if status == "open":
            clauses.append("open=1")
        elif status == "closed":
            clauses.append("open=0")
        for term in q.split():
            clauses.append("(title LIKE ? OR company LIKE ?)")
            params += [f"%{term}%"] * 2
        if where.strip():
            clauses.append("locations LIKE ?")
            params.append(f"%{where.strip()}%")
        sql_where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        db = postings_db(cfg)
        if db is None:
            return {"total": 0, "page": 1, "size": size, "rows": []}
        tracked = set(files.jobs(cfg))
        try:
            total = db.execute(f"SELECT COUNT(*) FROM postings {sql_where}", params).fetchone()[0]
            rows = db.execute(
                f"SELECT key, company, provider, title, locations, url, posted, first_seen, baseline, open, closed,"
                f" text IS NOT NULL AS has_text{_srv.facts_column(db)}"
                f" FROM postings {sql_where} ORDER BY COALESCE(posted, first_seen) DESC LIMIT ? OFFSET ?",
                params + [size, (page - 1) * size]).fetchall()
            text_of = lambda key: _posting_text(db, key)  # noqa: E731
            reports = {}
            for r in rows:
                try:
                    reports[r["key"]] = posting_report(cfg, r, text_of, r["key"] in tracked)
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    reports[r["key"]] = {"first_miss": None, "match": False}
        finally:
            db.close()
        return {"total": total, "page": page, "size": size, "rows": [
            {"key": r["key"], "company": r["company"], "provider": r["provider"], "title": r["title"],
             "locations": json.loads(r["locations"] or "[]"), "url": r["url"], "posted": r["posted"],
             "first_seen": r["first_seen"], "open": bool(r["open"]), "closed": r["closed"],
             "tracked": r["key"] in tracked, "first_miss": reports[r["key"]]["first_miss"],
             "match": reports[r["key"]]["match"]} for r in rows]}

    @app.get("/api/postings/details")
    def posting_details(key: str):
        """Read-only why this saved posting is or is not a match."""
        cfg = config_or_fail()
        db = postings_db(cfg)
        if db is None:
            raise HTTPException(404, "No postings saved yet.")
        try:
            row = db.execute(
                "SELECT key, company, provider, title, locations, url, posted, first_seen, baseline, open, closed,"
                f" text IS NOT NULL AS has_text{_srv.facts_column(db)} FROM postings WHERE key=?", (key,)).fetchone()
            if not row:
                raise HTTPException(404, "That posting is not in your saved postings.")
            report = posting_report(cfg, row, lambda k: _posting_text(db, k), key in files.jobs(cfg))
        finally:
            db.close()
        return {"key": row["key"], "company": row["company"], "title": row["title"],
                "locations": json.loads(row["locations"] or "[]"), "url": row["url"],
                "posted": row["posted"], "first_seen": row["first_seen"], "open": bool(row["open"]),
                **report}

    @app.get("/api/companies")
    def companies():
        cfg = config_or_fail()
        state = files.state()
        checked, sources = state.get("companies", {}), state.get("additional_sources", {})
        health = state.get("source_health", {})
        pending = {}
        for _, name, fields in pending_company_edits(cfg):
            pending.setdefault(name, {}).update(fields)
        keep = ("priority", "region", "company", "score", "tier", "type", "ticker", "stage", "board", "slug",
                "careers_url", "domain", "ats", "hubs", "status", "verified", "market_cap_b", "stock_12m_pct",
                "revenue_growth_pct", "profit_margin_pct", "last_raise", "layoffs_12m", "metrics_updated", "notes")
        out = []
        for r in files.company_rows(cfg):
            if r["company"] in pending:
                r = dict(r)
                apply_company_edit(r, pending[r["company"]])
            c = checked.get(r["company"], {})
            out.append({**{k: r.get(k, "") for k in keep}, "enabled": is_enabled(r),
                        "result": c.get("result", "" if is_enabled(r) else "OFF"), "why": c.get("error", ""),
                        "checked": c.get("checked"), "last_ok": c.get("last_ok"), "partial": bool(c.get("partial")),
                        "snoozed_until": c.get("snoozed_until") if is_enabled(r) else None,
                        "coverage": c.get("coverage"), "last_complete": c.get("last_complete"),
                        "metrics": c.get("metrics"), "allow_public": r.get("allow_public") == "yes",
                        "sources": [{**summarize(health.get(r["company"], {}).get(key, {})),
                                     "provider": item["provider"], "active": bool(item.get("active"))}
                                    for key, item in sources.get(r["company"], {}).items()],
                        "found_on": c.get("provider") or "",
                        "found_slug": c.get("slug") or "", "open": c.get("open"), "matches": c.get("matches", 0),
                        "pending": r["company"] in pending, "from_config": r.get("region") == "From config file",
                        "home_page": home_page(r), "system": c.get("system", "")})
        return out

    MISSING_FILE = "companies_without_a_board.csv"
    MISSING_COLUMNS = [("company", "Company"), ("region", "Region"), ("priority", "Priority"), ("why", "Why"),
                       ("system", "Job system"), ("looked_up", "Looked up"), ("careers_url", "Careers page"),
                       ("home_page", "Home page")]

    REMOVED_FILE = "companies_removed.csv"

    @app.get("/api/companies/missing")
    def companies_missing():
        """Watched companies Pathfinder can't read jobs from, and why."""
        cfg = config_or_fail()
        return companies_without_boards(files.company_rows(cfg), files.state())

    @app.post("/api/companies/missing/save")
    def save_companies_missing():
        """Write that list as a spreadsheet in your Pathfinder folder, to work through yourself or share."""
        cfg = config_or_fail()
        found = companies_without_boards(files.company_rows(cfg), files.state())
        path = files.home / MISSING_FILE
        tmp = path.with_name(path.stem + ".saving.csv")
        with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow([label for _, label in MISSING_COLUMNS])
            for m in found:
                w.writerow([csv_text(m.get(k, "")) for k, _ in MISSING_COLUMNS])
        try:
            replace_file(tmp, path)
        except PermissionError:
            tmp.unlink(missing_ok=True)
            raise HTTPException(409, f"{MISSING_FILE} is open in another program. Close it and try again.") from None
        return {"path": str(path), "file": MISSING_FILE, "count": len(found)}

    @app.post("/api/companies/missing/remove")
    def remove_companies_missing():
        """Take the companies Pathfinder can't read jobs from out of your company list. They're
        written to companies_removed.csv first, so any of them can be added back."""
        cfg = config_or_fail()
        jobs = files.jobs(cfg)
        with_jobs = {j.get("company") for j in jobs.values() if j.get("open")}
        out = {}

        def change():
            fresh = load_company_rows(cfg)
            gone = {m["company"] for m in companies_without_boards(fresh, files.state())} - with_jobs
            removed = [r for r in fresh if r["company"] in gone and r.get("region") != "From config file"]
            if removed:
                path = files.home / REMOVED_FILE
                # Save the recovery copy before removing anything. A retry of the same
                # rows on the same day must not append the same recovery entry twice.
                tmp = path.with_suffix(".saving.csv")
                try:
                    archived, columns = [], []
                    if path.exists():
                        with open(path, newline="", encoding="utf-8-sig") as f:
                            reader = csv.DictReader(f)
                            columns = reader.fieldnames or []
                            archived = list(reader)
                    today = dt.date.today().isoformat()
                    entries = [{**{k: csv_text(v) for k, v in r.items()}, "removed": today} for r in removed]
                    columns = list(dict.fromkeys(["removed", *columns, *(k for r in entries for k in r)]))
                    recorded = {tuple(r.get(k, "") or "" for k in columns) for r in archived}
                    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
                        w.writeheader()
                        w.writerows(archived)
                        for row in entries:
                            key = tuple(row.get(k, "") or "" for k in columns)
                            if key not in recorded:
                                w.writerow(row)
                                recorded.add(key)
                    replace_file(tmp, path)
                except OSError:
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        log.warning("Couldn't remove the temporary company archive %s.", tmp.name)
                    raise HTTPException(409, f"Couldn't save {REMOVED_FILE}. No companies were removed.") from None
                require_company_rows_saved(cfg, [r for r in fresh if r not in removed])
            out["removed"] = [r["company"] for r in removed]
        try:
            if not companies_file.try_change(change):
                raise HTTPException(409, "A run is using your company list. Try again when it finishes.")
        except CompanySaveError as exc:
            raise HTTPException(409, str(exc)) from None
        files.forget("companies")
        if out["removed"]:
            log.info("Removed %d companies Pathfinder couldn't read jobs from (kept in %s).",
                     len(out["removed"]), REMOVED_FILE)
        return {"count": len(out["removed"]), "file": REMOVED_FILE, "companies": out["removed"]}

    @app.post("/api/companies/check")
    def check_company(name: str, body: dict = Body(default={})):
        """D8, Test now: read one company's board with the link you are editing, and say what it found.
        Nothing is saved: not the company list, not the board cache, not any posting. Uses the run's board limiter."""
        from .boards import load_company
        from .safeweb import address_problem
        cfg = config_or_fail()
        row = next((r for r in load_company_rows(cfg) if r["company"] == name), None)
        if row is None:
            raise HTTPException(404, "That company is not in your company list.")
        trial = dict(row)
        for k in ("board", "slug", "careers_url"):
            if k in body:
                trial[k] = str(body[k] or "").strip()
        if trial.get("board"):
            trial["board"] = trial["board"].lower()
            if trial["board"] not in BOARD_CHOICES:
                raise HTTPException(400, f"Board must be one of {', '.join(BOARD_CHOICES)}.")
        url = trial.get("careers_url") or ""
        if url and not url.startswith("http"):
            url = trial["careers_url"] = "https://" + url
        if url:
            problem = address_problem(url)
            if problem:
                raise HTTPException(400, f"That link can't be read: {problem}")
        entry = entry_for(trial)
        scratch = {"resolved": {}, "companies": {}}  # a throwaway state: the real cache stays as it was
        try:
            loaded = load_company(entry, scratch)
            if loaded is None and url and not entry.startswith("website:"):
                loaded = load_company(f"website:{url}", scratch)
        except RateLimited as exc:
            raise HTTPException(429, f"That board asked Pathfinder to slow down. Try again later. ({exc})")
        except Exception as exc:  # noqa: BLE001 - the reason is shown to you, never a stack trace
            log.info("Test now for %s failed: %s", name, exc)
            return {"ok": False, "reason": "Reading that board failed. Check the link, or try Find the board again."}
        if loaded is None:
            return {"ok": False, "reason": "No job board was found with this link."}
        provider, result = loaded
        jobs = (result or {}).get("jobs") or []
        titles = [str(j.get("title") or "")[:120] for j in jobs[:5]]
        resolved = next(iter(scratch["resolved"].values()), {})
        return {"ok": bool(jobs), "provider": provider, "slug": resolved.get("slug") or trial.get("slug") or "",
                "jobs": len(jobs), "sample": titles,
                "reason": "" if jobs else "The board was found but listed no jobs right now."}

    @app.patch("/api/companies")
    def edit_company(name: str, body: dict = Body(...)):
        cfg = config_or_fail()
        fields = {k: v for k, v in body.items() if k in EDITABLE_COMPANY}
        if not fields:
            raise HTTPException(400, f"Send any of: {', '.join(sorted(EDITABLE_COMPANY))}.")
        if "board" in fields and str(fields["board"]).lower() not in BOARD_CHOICES:
            raise HTTPException(400, f"Board must be one of {', '.join(BOARD_CHOICES)}.")
        if "board" in fields:
            fields["board"] = str(fields["board"]).lower()
        if "priority" in fields and not str(fields["priority"]).strip().isdigit():
            raise HTTPException(400, "Priority must be a whole number (1 is checked first).")
        if "careers_url" in fields and fields["careers_url"] and not str(fields["careers_url"]).startswith("http"):
            fields["careers_url"] = "https://" + str(fields["careers_url"]).strip()
        rows = load_company_rows(cfg)
        if not any(r["company"] == name and r.get("region") != "From config file" for r in rows):
            raise HTTPException(404, "That company is not in your company list.")

        # Queue even when no run is active: this save must follow any older pending changes.
        edit_id = queue_company_edit(cfg, name, fields)
        saved = []

        def change():
            saved.extend(save_company_rows_with_edits(cfg, load_company_rows(cfg)))

        try:
            acquired = companies_file.try_change(change)
        except OSError:
            log.exception("Couldn't write the company list. Its pending edits were kept.")
            acquired = True
        if acquired:
            files.forget("companies")
        if edit_id in saved:
            return {"saved": True, "queued": False}
        detail = ("Your change is queued because the company list is in use. Pathfinder will retry the save."
                  if not acquired else
                  "Your change is queued but isn't in the company file yet. Pathfinder will retry the save.")
        return {"saved": True, "queued": True,
                "detail": detail}

    @app.post("/api/companies/add")
    def add(body: dict = Body(...)):
        cfg = config_or_fail()
        link = str(body.get("link") or "").strip()
        if not link:
            raise HTTPException(400, "Paste a job posting, job board or careers page link.")
        out = {}

        def change():
            SETTINGS["career_sites"] = bool(cfg["career_sites"]["enabled"])
            out["message"] = add_company(cfg, link, (body.get("name") or "").strip() or None)
        try:
            if not companies_file.try_change(change):
                raise HTTPException(409, "A run is going. Add the company when it finishes.")
        except CompanySaveError as exc:
            raise HTTPException(409, str(exc)) from None
        files.forget("companies")
        return out

    @app.post("/api/companies/import")
    async def import_preview(request: Request, filename: str):
        cfg = config_or_fail()
        suffix = Path(filename).suffix.lower()
        if suffix not in (".xlsx", ".csv"):
            raise HTTPException(400, "Choose an .xlsx or .csv file.")
        data = await request.body()
        if not data or len(data) > 20_000_000:
            raise HTTPException(400, "The file is empty or larger than 20 MB.")
        folder = files.home / ".app_window" / "imports"
        folder.mkdir(parents=True, exist_ok=True)
        upload_id = uuid.uuid4().hex[:12]
        path = folder / f"{upload_id}{suffix}"
        path.write_bytes(data)
        try:
            added, updated, seen = import_companies(cfg, [path], save=False)
        except Exception as exc:
            path.unlink(missing_ok=True)
            raise HTTPException(400, f"Could not read that file: {exc}") from None
        imports[upload_id] = path
        show = lambda r: {k: r.get(k, "") for k in ("company", "region", "board", "slug", "careers_url", "notes")}  # noqa: E731
        return {"id": upload_id, "filename": filename, "rows": seen,
                "added": [show(r) for r in added], "updated": [show(r) for r in updated]}

    @app.post("/api/companies/import/{upload_id}")
    def import_confirm(upload_id: str):
        cfg = config_or_fail()
        path = imports.get(upload_id)
        if not path or not path.exists():
            raise HTTPException(404, "That preview has expired. Choose the file again.")
        out = {}

        def change():
            added, updated, _ = import_companies(cfg, [path])
            out.update(added=len(added), updated=len(updated))
        try:
            if not companies_file.try_change(change):
                raise HTTPException(409, "A run is going. Import when it finishes.")
        except CompanySaveError as exc:
            raise HTTPException(409, str(exc)) from None
        path.unlink(missing_ok=True)
        imports.pop(upload_id, None)
        files.forget("companies")
        return out
