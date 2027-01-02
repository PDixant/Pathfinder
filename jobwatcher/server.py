"""The local API behind the desktop app (app.py).

It listens on 127.0.0.1 only. Every /api call must carry the app token in the X-Token header;
only the live-events stream may also use a separate short token in the query string. Requests
addressed to any other host name are refused, so other programs and web pages cannot drive it.
Runs started here use the same run_once as the command line, under the
same lock, so the app, a terminal and the scheduled task never run at the same time.

Opening the app makes it the place you edit Status, Notes and Outreach (they live in
postings.db); job_tracker.xlsx is still rewritten after every run, as a copy. Company edits made
while a run holds companies.csv are queued and applied when the run saves.
"""
from __future__ import annotations

import asyncio
import gzip
import hmac
import secrets
import sqlite3
import uuid
from contextlib import asynccontextmanager, contextmanager

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .tracker import *  # noqa: F401,F403
from .tracked import *  # noqa: F401,F403
from .tracked import STATE_EDIT_LOCK
from .discovery import (add_company, bring_back_search, companies_without_boards, home_page, import_companies,
                        search_funnel)
from .openlists import progress as explore_progress
from .runner import RunControl, run_once
from .scheduler import Scheduler
from .runstate import CLOCKS, clocks
from . import searchbuilder
from . import skills as skills_module
from .filters import Rules, job_action_keys
from .found import found_on_google
from .ranking import Ranker, same_job_groups, skill_idf_table
from .counts import match_counts, your_matches_count
from .filters import find_close_matches, prune_unacted, set_aside, level_for, inspect_posting, posting_facts_of, why_not
from .spreadsheet import csv_text
from . import analytics
from . import ai, alerts, feedback, news, outreach_app, referrals, signals, system, updates
from . import telemetry
from .alerts_api import alerts_router
from . import __version__
from . import keys as keystore
from . import settings as settings_module

UI_DIR = Path(__file__).resolve().parent / "ui_dist"
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


DEV_UI_PORT = 5173


def _allowed_origin(origin, port=None, dev=False):
    """Allow the app window (this server's own port) and, with --dev, the local Vite server.
    Reject every other Origin, including other programs' pages on this computer."""
    try:
        from urllib.parse import urlsplit
        parsed = urlsplit(origin)
        origin_port = parsed.port
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").strip("[]")
    return host in ALLOWED_HOSTS and (origin_port == port or (dev and origin_port == DEV_UI_PORT))


def _content_security_policy(dev=False):
    # Production UI is self-hosted. React sets style attributes, so style-src allows inline styles.
    # Scripts stay on this origin; the theme boot file replaced the old inline script.
    connect = "'self'"
    if dev:
        connect = "'self' http://127.0.0.1:5173 http://localhost:5173 ws://127.0.0.1:5173 ws://localhost:5173"
    return (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        f"connect-src {connect}; "
        "object-src 'none'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "frame-ancestors 'none'"
    )
RUN_MODES = {
    "full": "Check every company",
    "refilter": "Re-filter saved postings",
    "since": "Since your last check",
    "search": "Search the web, then check every company",
    "career_pages": "Find job boards for companies with none",
    "check": "Check one company",
}


def jobs_response(request, jobs):
    """Encode the JSON-native Jobs list once; compress only for clients that accept it."""
    response = JSONResponse(jobs, headers={"Vary": "Accept-Encoding"})
    # Most loopback clients accept gzip. Leave small and legacy-client bodies alone.
    if len(response.body) < 1024:
        return response
    qualities = {}
    for item in ",".join(request.headers.getlist("accept-encoding")).split(","):
        coding, _, params = item.partition(";")
        name, _, value = params.strip().partition("=")
        try:
            quality = float(value) if name.lower().strip() == "q" else float(not params)
        except ValueError:
            quality = 0.0
        qualities[coding.strip().lower()] = quality if 0 < quality <= 1 else 0.0
    quality = qualities.get("gzip", qualities.get("*", 0))
    if not quality or quality < qualities.get("identity", 0):
        return response
    body = gzip.compress(response.body, compresslevel=1, mtime=0)
    if len(body) >= len(response.body):
        return response
    return Response(body, media_type="application/json",
                    headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})


# ----------------------------------------------------------------- reading files safely
class Files:
    """Reads the state, companies list and tracker, re-reading a file only when it changes."""

    def __init__(self):
        self._cache = {}
        self._lock = threading.Lock()

    @property
    def home(self):
        return BASE

    def _cached(self, key, paths, loader):
        stamp = []
        for p in paths:
            try:
                info = p.stat()
                stamp.append((p, info.st_mtime_ns, info.st_size))
            except FileNotFoundError:
                stamp.append((p, None))
        return self._reuse(key, stamp, loader)

    def _reuse(self, key, stamp, loader):
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] == stamp:
                return hit[1]
        value = loader()
        with self._lock:
            self._cache[key] = (stamp, value)
        return value

    def fresh_config(self):
        try:
            return load_config(), None
        except ConfigError as exc:
            return None, str(exc)

    def config(self):
        return self._cached("config", [CONFIG_PATH, BASE / "config.toml"], self.fresh_config)

    def state(self):
        with STATE_EDIT_LOCK:
            # External tools can replace or rewrite a file without changing size or mtime.
            # Compare the actual snapshot and reuse its parsed object on a hit.
            path = STATE_PATH
            try:
                raw = path.read_bytes()
            except FileNotFoundError:
                self.forget("state")
                return {}
            try:
                return self._reuse("state", (path, raw), lambda: json.loads(raw.decode("utf-8")))
            except json.JSONDecodeError:
                log.warning("%s is corrupted; starting fresh", path.name)
                return {}

    @contextmanager
    def edit_state(self):
        """Serialize route edits across app instances in this process. Never mutate the cached reader snapshot."""
        with STATE_EDIT_LOCK:
            path = STATE_PATH
            # A failed read must not turn the next edit into an empty replacement.
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                state = {}
            yield state
            save_json(path, state)
            self.forget("state")

    def company_rows(self, cfg):
        path = companies_path(cfg)
        return self._cached("companies", [path, CONFIG_PATH], lambda: load_company_rows(cfg))

    def jobs(self, cfg):
        """Tracked jobs, from postings.db. Reading them is the app pulling the tracker, so New
        matches past two days age here, and a last-run match starts its 24 hour hold."""
        from .aging import age_saved_jobs
        return age_saved_jobs(cfg, present=True)

    def forget(self, key):
        with self._lock:
            self._cache.pop(key, None)


THEMES = ("system", "light", "dark")  # Settings, Appearance: follow the computer, or always light or dark
# Settings, Appearance, Theme: "screen" is Kanso itself (one body, a paint per screen); the rest are whole themes.
PAINTS = ("screen", "sandhya", "dhruva", "ujas", "utthana")  # a saved theme that is no longer offered opens as Kanso
AFTER_UPDATE_MODES = ("full", "since", "search")  # runs that can wait for an update to finish first


def meta_value(cfg, name, default=""):
    db = connect(cfg)
    try:
        return get_meta(db, name, default)
    finally:
        db.close()


def set_meta_value(cfg, name, value):
    db = connect(cfg)
    try:
        with db:
            set_meta(db, name, value)
    finally:
        db.close()


def handoff_after_update(cfg, runs):
    """Consume only a request for the running revision, and only after Runs accepts it."""
    db = connect(cfg)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            value = get_meta(db, "run_after_update")
            if not value:
                return
            if value in AFTER_UPDATE_MODES:  # the previous updater only saved these after success
                mode = value
            else:
                try:
                    pending = json.loads(value)
                    mode = pending["mode"]
                    if pending["target"] != updates.running_target():
                        return
                except (TypeError, ValueError, KeyError, updates.UpdateProblem):
                    return
            if mode not in AFTER_UPDATE_MODES:
                return
            runs.start(mode, source="app")
            set_meta(db, "run_after_update", "")
            log.info("Updated. Started the run you asked for.")
    except (sqlite3.Error, HTTPException) as exc:
        log.info("The run requested after the update is still pending: %s", exc)
    finally:
        db.close()


def _appearance_choice(cfg, key, choices, default):
    if cfg is None:
        return default
    try:
        value = meta_value(cfg, key, default)
    except sqlite3.Error:
        return default
    return value if value in choices else default


def theme_choice(cfg):
    return _appearance_choice(cfg, "theme", THEMES, "system")


def paint_choice(cfg):
    return _appearance_choice(cfg, "paint", PAINTS, "screen")


def postings_db(cfg):
    if not db_path(cfg).exists():
        return None
    return connect(cfg)


def _skill_idf(cfg):
    """Local skill IDF from recent open descriptions, refreshed at most daily."""
    db = postings_db(cfg)
    if db is None:
        return {}
    try:
        raw = get_meta(db, "skill_idf", "")
        saved = json.loads(raw) if raw else {}
        built = parse_date(saved.get("built"))
        now = dt.datetime.now(dt.timezone.utc)
        if built and now - built < dt.timedelta(days=1) and saved.get("weights"):
            return saved["weights"]
        skills = (cfg.get("resume") or {}).get("skills") or []
        if not skills:
            return {}
        since = (now - dt.timedelta(days=7)).isoformat()
        titles = Rules(cfg)

        def descriptions():
            # Keep only the current description while counting skill occurrences.
            rows = db.execute("SELECT title, text FROM postings WHERE open=1 AND text IS NOT NULL "
                              "AND first_seen >= ?", (since,))
            for row in rows:
                if titles.title_ok(row["title"] or ""):
                    try:
                        yield zlib.decompress(row["text"]).decode("utf-8", "replace")
                    except Exception:
                        continue

        table = skill_idf_table(descriptions(), skills, now)
        set_meta(db, "skill_idf", json.dumps(table))
        db.commit()
        return table["weights"]
    except (sqlite3.Error, ValueError, TypeError):
        return {}
    finally:
        db.close()


def _job_texts(cfg, keys):
    db = postings_db(cfg)
    if db is None:
        return {}
    try:
        out = {}
        keys = list(keys)
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            marks = ",".join("?" * len(chunk))
            for row in db.execute(f"SELECT key, text FROM postings WHERE key IN ({marks})", chunk):
                out[row["key"]] = zlib.decompress(row["text"]).decode("utf-8", "replace") if row["text"] else ""
        return out
    finally:
        db.close()


def _migrate_nominations(cfg):
    db = postings_db(cfg)
    if db is None:
        return
    try:
        old = get_meta(db, "nominations_skipped", "")
        if old and not get_meta(db, "close_matches_skipped", ""):
            set_meta(db, "close_matches_skipped", old)
    finally:
        db.close()


def _prune_after_settings(cfg):
    from .store import PostingStore
    path = db_path(cfg)
    if not path.exists():
        return 0
    store = PostingStore(path, cfg.get("keep_postings_days", 5))
    try:
        now = dt.datetime.now(dt.timezone.utc)
        jobs = load_jobs(cfg)
        rules = Rules(cfg)
        candidates = prune_unacted(store, jobs, rules, now, rules.max_age)
        removed = {}
        db = connect(cfg)
        try:
            if candidates:
                # Evaluate filters outside the write lock. Recheck each full row under the
                # writer reservation so even edits without a timestamp win over this snapshot.
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    protected = job_action_keys(db)
                    started = now.isoformat()
                    for key, candidate in candidates.items():
                        row = db.execute("SELECT data, edited FROM jobs WHERE key=?", (key,)).fetchone()
                        if row is None:
                            continue
                        current = json.loads(row["data"])
                        if current != candidate or (row["edited"] or "") >= started or key in protected:
                            jobs[key] = current
                            continue
                        db.execute("DELETE FROM jobs WHERE key=?", (key,))
                        removed[key] = current
                    if removed:
                        set_meta(db, "refilter_prune", json.dumps(removed, default=str))
            set_aside(db, store, jobs, removed, rules, now)
        finally:
            db.close()
        return len(removed)
    finally:
        store.close()


class CompaniesFile:
    """Changes to companies.csv happen only while holding the run lock. If a run has it, an edit
    is queued for the run to apply when it saves."""

    def __init__(self):
        self.lock = threading.Lock()

    def try_change(self, change):
        with self.lock:
            held = RunLock()
            if not held.acquire():
                return False
            try:
                change()
                return True
            finally:
                held.release()


EDITABLE_COMPANY = {"allow_public", "board", "slug", "careers_url", "domain", "ats", "enabled", "region", "priority", "notes", "hubs"}
BOARD_CHOICES = ["auto", "greenhouse", "ashby", "lever", "workday", "smartrecruiters", "workable", "gem", "bamboohr",
                 "breezy", "rippling", "website", "other"]


def lock_held_elsewhere():
    """True when another process (a terminal or the scheduled task) is running."""
    probe = RunLock()
    if probe.acquire():
        probe.release()
        return False
    return True


# ----------------------------------------------------------------- live events
class EventHub:
    """Fans run events and log lines out to every open window (Server-Sent Events)."""

    def __init__(self):
        self.clients = set()
        self.lock = threading.Lock()

    def add(self, loop, queue):
        with self.lock:
            self.clients.add((loop, queue))

    def remove(self, loop, queue):
        with self.lock:
            self.clients.discard((loop, queue))

    def publish(self, kind, data):
        message = {"kind": kind, "at": dt.datetime.now(dt.timezone.utc).isoformat(), **data}
        with self.lock:
            clients = list(self.clients)
        for loop, queue in clients:
            try:
                loop.call_soon_threadsafe(_offer, queue, message)
            except RuntimeError:  # that window's loop has closed
                self.remove(loop, queue)


def _offer(queue, message):
    if queue.full():  # a window that stopped reading; drop its oldest message
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    queue.put_nowait(message)


class LogToEvents(logging.Handler):
    def __init__(self, hub):
        super().__init__(level=logging.INFO)
        self.hub = hub
        self.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M"))

    def emit(self, record):
        try:
            self.hub.publish("log", {"line": self.format(record), "level": record.levelname})
        except Exception:
            pass


# ----------------------------------------------------------------- runs
class Runs:
    """Starts runs on a worker thread and keeps a live summary of the current one."""

    def __init__(self, hub):
        self.hub = hub
        self.lock = threading.Lock()
        self.thread = None
        self.current = None
        self.control = None
        self.closing = False
        self.notify = None  # set by the desktop app when it has a tray icon
        self.scoring = None
        self.finding = None
        self.ranks = None  # set by create_app: (cfg, tracked jobs) -> Match scores
        on_event(self._on_event)

    def active(self):
        return bool(self.thread and self.thread.is_alive())

    def snapshot(self):
        with self.lock:
            return self._snapshot_locked()

    def _snapshot_locked(self):
        run = dict(self.current) if self.current else None
        if run:
            run["new"] = list(run["new"])
            if run["status"] == "running" and run["phase"] != "starting":
                run["requests"] = dict(LIMITER.counts.most_common(6))
        return run

    def start(self, mode, search=None, company=None, source="app", scheduled_slot=None):
        if mode not in RUN_MODES:
            raise HTTPException(400, f"Unknown run mode {mode!r}. Use one of: {', '.join(RUN_MODES)}.")
        if mode == "check" and not company:
            raise HTTPException(400, "Say which company to check.")
        with self.lock:
            if self.closing:
                raise HTTPException(409, "Pathfinder is closing.")
            if self.active():
                raise HTTPException(409, "A run is already going in this window.")
            if lock_held_elsewhere():
                raise HTTPException(409, "A run is going in a terminal or the scheduled task. "
                                         "Try again when it finishes.")
            started = dt.datetime.now(dt.timezone.utc)
            self.control = RunControl()
            self.current = {
                "id": uuid.uuid4().hex[:8], "mode": mode, "source": source,
                "label": f"Check {company}" if mode == "check" else RUN_MODES[mode], "status": "running",
                "phase": "starting", "started": started.isoformat(), "finished": None,
                "done": 0, "total": None, "last_company": "", "failed_boards": 0, "new": [],
                "rate_limited": [], "waiting": [], "requests": {}, "error": "", "cancelled": False}
            # Not a daemon: closing the window waits for a run to save before the app exits.
            prior_thread = self.thread
            self.thread = threading.Thread(
                target=self._work, args=(mode, search, company, source, started, self.current["id"],
                                         self.control, scheduled_slot), name="jobwatcher-run")
            try:
                self.thread.start()
            except Exception:
                self.thread, self.current, self.control = prior_thread, None, None
                raise
            # Return under the lock like before: callers (and early-cancel tests) must be able to
            # cancel before the worker publishes run_started. Telemetry must not delay that.
            snap = self._snapshot_locked()
        trigger = "scheduled" if source == "schedule" else "manual"

        def _record_start():
            try:
                telemetry.record(load_config(), "scan_run_started", {"trigger": trigger})
            except Exception:
                pass

        threading.Thread(target=_record_start, name="jobwatcher-tel-start", daemon=True).start()
        return snap

    def cancel(self):
        with self.lock:
            if not self.active() or self.current["status"] != "running":
                raise HTTPException(404, "No run is going in this window.")
            if not self.control.cancel():
                raise HTTPException(409, "The run is finishing.")
            self.current["cancelled"] = True
            self.current["phase"] = "cancelling"
            run = self._snapshot_locked()
            self.hub.publish("run_cancelling", {"run_id": run["id"], "run": run})
            return run

    def wait(self, timeout=None):
        if self.thread:
            self.thread.join(timeout)

    def shutdown(self):
        with self.lock:
            self.closing = True
            if self.active() and self.current["status"] == "running" and self.control.cancel():
                log.info("Closing: stopping the run, then saving what it found. This can take a minute.")
        self.wait()

    def _work(self, mode, search, company, source, started, run_id, control, scheduled_slot):
        try:
            cfg = load_config()
            if self.notify:
                cfg["desktop_notifications"] = False  # the tray says it instead
            summary = {}
            found = run_once(
                cfg, offline=(mode == "refilter"), since_check=(mode == "since"),
                search=True if mode == "search" else False if mode in ("refilter", "check", "career_pages") else search,
                find_pages=(mode == "career_pages"), verify=(mode == "check"),
                only=[company] if mode == "check" else "missing" if mode == "career_pages" else None,
                label=f"Checked {company}" if mode == "check" else None, source=source, started=started,
                run_id=run_id, control=control, scheduled_slot=scheduled_slot, summary=summary)
            added = summary.get("companies_added")
            if added and self.notify and cfg["alerts"].get("companies_added", True):
                self.notify(*alerts.companies_message(added))
            if found and self.notify:
                self.notify(f"{len(found)} new {'match' if len(found) == 1 else 'matches'}",
                            "\n".join(f"{m['company']}: {m['title']}" if isinstance(m, dict) else str(m) for m in found[:4]))
            if mode != "refilter" and self.snapshot()["status"] == "finished":
                self.score(cfg, summary.get("new_keys"), automatic=True)
                self.find_recruiters(cfg)
        except Busy:
            pass
        except ConfigError as exc:
            self._on_event("run_failed", {"error": f"Settings problem: {exc}", "run_id": run_id})
        except Exception as exc:
            self._on_event("run_failed", {"error": str(exc), "run_id": run_id})
            log.exception("Run failed")

    def score(self, cfg, keys, *, automatic=False):
        """Claude fit scores for these matches on a side thread (a new run can start meanwhile)."""
        if not keys or not keystore.ai_key_set(cfg):
            return False
        if automatic and (not cfg["ai"]["score_new_matches"] or not ai.consented(cfg, automatic=True)):
            return False
        with self.lock:
            if self.scoring and self.scoring.is_alive():
                return False
            def work():
                ai.score_new(cfg, keys, on_each=lambda key: self.hub.publish("job_changed", {"key": key}),
                             automatic=automatic)
            self.scoring = threading.Thread(target=work, name="jobwatcher-fit", daemon=True)
            self.scoring.start()
        return True

    def find_recruiters(self, cfg):
        """People to write to at your newest matches, on a side thread, when you've turned it on."""
        if not cfg["outreach"]["find_after_runs"] or not os.environ.get("HUNTER_API_KEY"):
            return
        with self.lock:
            if self.finding and self.finding.is_alive():
                return

            def work():
                try:
                    ranks = self.ranks(cfg, load_jobs(cfg)) if self.ranks else {}
                    outreach_app.find_after_run(cfg, lambda key: (ranks.get(key) or {}).get("score", 0),
                                                on_each=lambda company: self.hub.publish("job_changed", {}))
                except Exception:
                    log.exception("Looking up recruiters failed")
            self.finding = threading.Thread(target=work, name="jobwatcher-recruiters", daemon=True)
            self.finding.start()

    def find_picked(self, cfg, companies):
        """The companies you ticked on Jobs, on a side thread so you can carry on."""
        def work():
            each = lambda company: self.hub.publish("job_changed", {})  # noqa: E731
            try:
                result = outreach_app.find_many(cfg, companies, each)
            except Exception:
                log.exception("Looking up recruiters failed")
                result = {"asked": 0, "found": 0, "problem": "Something went wrong. Activity has the details."}
            each(None)
            self.hub.publish("recruiters_done", result)
        outreach_app.LOOKING.update(companies)  # before answering, so the window shows it at once
        threading.Thread(target=work, name="jobwatcher-recruiters-picked", daemon=True).start()

    def _on_event(self, kind, data):
        scan_done = None
        with self.lock:
            run = self.current
            if not data.get("run_id"):
                # Not emitted by a run (e.g. changes from Add company).
                if kind == "company_added":
                    self.hub.publish(kind, data)
                return
            if not run or data["run_id"] != run["id"] or run["status"] != "running":
                return
            if run["phase"] != "cancelling" or kind not in ("phase", "boards_started"):
                if kind == "phase":
                    run["phase"] = data.get("name", "")
                elif kind == "boards_started":
                    run.update(phase="boards", total=data.get("total", 0), done=0)
                elif kind == "board_done":
                    run.update(done=data.get("done", 0), total=data.get("total"),
                               last_company=data.get("company", ""), waiting=[])
                    if data.get("outcome", "read" if data.get("ok") else "error") == "error":
                        run["failed_boards"] += 1  # a board with none found yet, or paused, isn't a failure
                elif kind == "waiting":
                    run["waiting"] = list(data.get("companies") or [])
                elif kind == "rate_limited":
                    run["rate_limited"] = (run["rate_limited"] + [data.get("site", "")])[-20:]
                elif kind == "new_match":
                    run["new"].append(data.get("text", ""))
                elif kind in ("run_finished", "run_failed", "run_skipped"):
                    run.update(status={"run_finished": data.get("status", "finished"),
                                       "run_failed": "failed", "run_skipped": "skipped"}[kind],
                               finished=data.get("finished") or dt.datetime.now(dt.timezone.utc).isoformat(),
                               error=data.get("error", "") or (
                                   "A scan already covered this scheduled time." if data.get("reason") == "covered"
                                   else "Another run was going, so this one did not start."
                                   if kind == "run_skipped" else ""),
                               requests=dict(LIMITER.counts.most_common(6)) if run["phase"] != "starting" else {})
                    run["cancelled"] = run["status"] == "cancelled"
                    scan_done = (kind, run.get("cancelled"), data.get("status"), len(run.get("new") or []))
            if kind in ("run_started", "run_finished", "run_failed", "run_skipped"):
                data = {**data, "run": self._snapshot_locked()}
            self.hub.publish(kind, data)
        if scan_done:
            self._record_scan_done(*scan_done)

    @staticmethod
    def _record_scan_done(kind, cancelled, status, new_n):
        """Local telemetry for scan completion. Never blocks the run event path."""
        try:
            cfg = load_config()
            if kind == "run_finished":
                outcome = "cancelled" if cancelled or status == "cancelled" else "ok"
            elif kind == "run_failed":
                outcome = "failed"
            else:
                outcome = "cancelled"
            telemetry.record(cfg, "scan_run_completed", {
                "outcome": outcome,
                "new_matches_bucket": "0" if new_n <= 0 else "1_to_10" if new_n <= 10 else (
                    "11_to_50" if new_n <= 50 else "51_plus"),
            })
        except Exception:
            pass


# ----------------------------------------------------------------- signals from descriptions
def _readers_version():
    """Changes whenever the code that reads descriptions does, so an update never shows old readings."""
    from . import base, contacts, countries, eligibility, ranking, skills
    seen = zlib.crc32(__version__.encode() if getattr(sys, "frozen", False) else b"")
    for module in (signals, contacts, countries, eligibility, ranking, skills, base):
        try:
            seen = zlib.crc32(Path(module.__file__).read_bytes(), seen)
        except (OSError, TypeError):
            pass  # the installed app has no source files; its version number changes instead
    return seen


class Signals:
    """Pay, work authorization, workplace and relocation read from each saved description. Reading a
    thousand of them takes seconds, so what was read is kept in postings.db until the description, the
    job's title or place, or what's looked for changes."""

    def __init__(self):
        self._cache = {}
        self._lock = threading.Lock()
        self._reading = threading.Lock()  # two screens asking at once: the second waits and reuses the first's work
        self._version = _readers_version()

    def for_jobs(self, cfg, jobs, ranker=None):
        db = postings_db(cfg)
        if db is None:
            return {}, {}
        try:
            with self._reading:
                out = self._read(db, jobs, ranker)
            history = signals.posting_history(db, list(jobs.values()))
        finally:
            db.close()
        return out, history

    def _read(self, db, jobs, ranker):
        out, fresh = {}, []
        sign = f"{self._version}|{ranker.signature if ranker else ''}"
        sign = zlib.crc32(sign.encode())
        keys = list(jobs)
        extra = facts_column(db)
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            marks = ",".join("?" * len(chunk))
            saved = None
            for r in db.execute(f"SELECT key, text{extra} FROM postings WHERE key IN ({marks})", chunk):
                key, blob, job = r["key"], r["text"], jobs[r["key"]]
                facts = posting_facts_of(r)
                about = json.dumps([job.get("title"), job.get("region"), job.get("locations"),
                                    *([facts.get("compensation"), facts.get("workplace"),
                                       facts.get("workplace_source")] if facts else [])])
                stamp = f"{sign}.{zlib.crc32(about.encode())}.{zlib.crc32(blob) if blob is not None else ''}"
                with self._lock:
                    hit = self._cache.get(key)
                if hit and hit[0] == stamp:
                    out[key] = hit[1]
                    continue
                # A fully warm batch needs no persisted readings. On the first miss
                # fetch the batch once, still checking each stamp against live inputs.
                if saved is None:
                    rows = db.execute(f"SELECT key, stamp, value FROM readings WHERE key IN ({marks})", chunk)
                    saved = {row["key"]: (row["stamp"], row["value"]) for row in rows}
                value = None
                if key in saved and saved[key][0] == stamp:
                    try:
                        value = json.loads(saved[key][1])
                    except ValueError:
                        value = None  # read it again
                if value is None:
                    text = zlib.decompress(blob).decode("utf-8", "replace") if blob is not None else ""
                    value = signals.stated(signals.read(job, text), facts)
                    if ranker:
                        value["rank"] = ranker.read_text(text, job.get("title") or "")
                    fresh.append((key, stamp, json.dumps(value)))
                with self._lock:
                    self._cache[key] = (stamp, value)
                out[key] = value
        if fresh:
            try:
                with db:
                    db.executemany("INSERT INTO readings (key, stamp, value) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE "
                                   "SET stamp=excluded.stamp, value=excluded.value", fresh)
                    db.execute("DELETE FROM readings WHERE key NOT IN (SELECT key FROM jobs)")
            except sqlite3.Error:
                log.debug("Couldn't keep what was read from descriptions", exc_info=True)
        return out


def follow_ups(cfg, jobs, now=None):
    """Applications and emails that are due a nudge."""
    now = now or dt.datetime.now(dt.timezone.utc)
    days = int(cfg["outreach"]["follow_up_after_days"])
    due = []
    for j in jobs.values():
        if not j.get("open"):
            continue
        applied = parse_date(j.get("applied"))
        if j.get("status") == "Applied" and applied and now - applied >= dt.timedelta(days=days):
            changed = parse_date(j.get("status_changed")) or applied
            if now - changed >= dt.timedelta(days=days):
                due.append({"key": j["key"], "company": j.get("company", ""), "title": j.get("title", ""),
                            "kind": "application", "days": (now - applied).days})
        sent = parse_date(j.get("outreach_sent"))
        if j.get("outreach") == "Sent" and sent and not j.get("outreach_followup") and now - sent >= dt.timedelta(days=days):
            due.append({"key": j["key"], "company": j.get("company", ""), "title": j.get("title", ""),
                        "kind": "email", "days": (now - sent).days})
    return sorted(due, key=lambda d: -d["days"])


def waiting_follow_ups(cfg, jobs, now=None):
    """Applications and emails that are still inside the wait, so they are not due yet."""
    now = now or dt.datetime.now(dt.timezone.utc)
    days = int(cfg["outreach"]["follow_up_after_days"])
    due_keys = {(d["key"], d["kind"]) for d in follow_ups(cfg, jobs, now)}
    waiting = []
    for j in jobs.values():
        if not j.get("open"):
            continue
        applied = parse_date(j.get("applied"))
        if j.get("status") == "Applied" and applied and (j["key"], "application") not in due_keys:
            waiting.append({"key": j["key"], "company": j.get("company", ""), "title": j.get("title", ""),
                            "kind": "application", "days": max(0, (now - applied).days)})
        sent = parse_date(j.get("outreach_sent"))
        if j.get("outreach") == "Sent" and sent and not j.get("outreach_followup") and (j["key"], "email") not in due_keys:
            waiting.append({"key": j["key"], "company": j.get("company", ""), "title": j.get("title", ""),
                            "kind": "email", "days": max(0, (now - sent).days)})
    return sorted(waiting, key=lambda d: d["days"])


def facts_column(db):
    """", facts" once the store has added that column; a database from an older version may not have it yet."""
    return ", facts" if any(r[1] == "facts" for r in db.execute("PRAGMA table_info(postings)")) else ""


def _posting_text(db, key):
    row = db.execute("SELECT text FROM postings WHERE key=?", (key,)).fetchone()
    return zlib.decompress(row["text"]).decode("utf-8") if row and row["text"] is not None else None


def _check_line(ok, text):
    return {"ok": bool(ok), "text": text}


def posting_report(cfg, row, text_of, tracked=False):
    """Read-only checks for one saved posting: first miss, every miss, and pass lines."""
    rules = Rules(cfg)
    now = dt.datetime.now(dt.timezone.utc)
    seen = inspect_posting(row, text_of, rules, now, rules.max_age)
    misses = [{"code": code, "text": why_not(code, detail, rules, rules.max_age)} for code, detail in seen["misses"]]
    # Tracked rows and current matches are already in Your matches, so the list
    # column stays empty even when today's filters would name a miss.
    first = None if (tracked or seen["match"] or not misses) else misses[0]["text"]
    checks = []
    title = row["title"]
    if rules.title_ok(title):
        word = rules.title_word(title)
        checks.append(_check_line(True, f"Title matches {word}" if word else "Title matches one of your job titles"))
    else:
        checks.append(_check_line(False, why_not("title", title, rules, rules.max_age)))
    posted = parse_date(row["posted"])
    appeared = posted or (None if row["baseline"] else parse_date(row["first_seen"]))
    if appeared is None:
        checks.append(_check_line(False, why_not("undated", None, rules, rules.max_age)))
    elif now - appeared > rules.max_age:
        checks.append(_check_line(False, why_not("old", appeared, rules, rules.max_age)))
    else:
        when = appeared.astimezone()
        checks.append(_check_line(True, f"Posted {when:%b} {when.day}, inside your {rules.max_age.total_seconds() / 3600:g} hour limit"))
    locations = json.loads(row["locations"] or "[]")
    region = seen["evidence"].get("region") or rules.region_for(locations, posting_facts_of(row))
    if region:
        checks.append(_check_line(True, f"In {region}"))
    elif any(code == "region" for code, _ in seen["misses"]):
        checks.append(_check_line(False, why_not("region", locations, rules, rules.max_age)))
    if seen["pending"]:
        checks.append(_check_line(False, why_not("no_text", None, rules, rules.max_age)))
    shown = {"title", "undated", "old", "region", "no_text"}
    for miss in misses:
        if miss["code"] not in shown:
            checks.append(_check_line(False, miss["text"]))
            shown.add(miss["code"])
    if tracked:
        checks.append(_check_line(True, "Already in your tracker"))
    elif seen["match"]:
        checks.append(_check_line(True, "Fits your settings"))
    return {"first_miss": first, "misses": misses, "checks": checks, "match": bool(seen["match"]),
            "tracked": tracked, "pending": seen["pending"]}


def pipeline_stats(jobs, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    by_status = Counter(j.get("status") or "New" for j in jobs.values())
    applications = [j for j in jobs.values() if is_application(j)]  # the same rule as counts.applications_count
    applied = [parse_date(j.get("applied")) for j in applications if j.get("applied")]
    applied = [a for a in applied if a]
    weeks = []
    start = (now - dt.timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    for back in range(7, -1, -1):
        lo = start - dt.timedelta(weeks=back)
        weeks.append({"week": lo.date().isoformat(), "applied": sum(1 for a in applied if lo <= a < lo + dt.timedelta(weeks=1))})
    heard = sum(j.get("status") in ("Interviewing", "Offer", "Rejected") for j in applications)
    sent = len(applications)
    fits = Counter((j.get("fit") or {}).get("verdict") for j in jobs.values() if j.get("open") and j.get("fit"))
    return {"by_status": {s: by_status.get(s, 0) for s in STATUSES}, "applied_total": sent,
            "applied_weeks": weeks, "undated_applications": sent - len(applied), "heard_back": heard,
            "response_rate": round(heard / sent * 100) if sent else None,
            "fit": {"APPLY": fits.get("APPLY", 0), "STRETCH": fits.get("STRETCH", 0), "SKIP": fits.get("SKIP", 0)}}


def _inside(folder, name):
    target = (BASE / name).resolve()
    return target if target.is_file() and folder.resolve() in target.parents else None


# ----------------------------------------------------------------- the app
_SEARCH_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) \d{2}:\d{2}\s+Web search \([^)]*\): (\d+) quer\w+, .*?"
                          r"(\d+) job boards? in the results, (\d+) new compan")


def search_days(history, days=30, today=None, log_text=""):
    """New companies, job boards and queries per day for the last `days` days. Runs from before
    search history was kept are read from the log, so the chart starts full."""
    today = today or dt.date.today()
    first = today - dt.timedelta(days=days - 1)
    rows = {(first + dt.timedelta(days=i)).isoformat(): {"added": 0, "boards": 0, "queries": 0, "runs": 0}
            for i in range(days)}
    seen = set()
    for h in history:
        d = (parse_date(h.get("at")) or dt.datetime.min).astimezone().date().isoformat() if h.get("at") else ""
        if d in rows:
            r = rows[d]
            r["added"] += h.get("added", 0)
            r["boards"] += h.get("boards", 0)
            r["queries"] += h.get("queries", 0)
            r["runs"] += 1
            seen.add(d)
    for line in log_text.splitlines():
        m = _SEARCH_LINE.match(line)
        if m and m.group(1) in rows and m.group(1) not in seen:
            r = rows[m.group(1)]
            r["queries"] += int(m.group(2))
            r["boards"] += int(m.group(3))
            r["added"] += int(m.group(4))
            r["runs"] += 1
    return [{"day": d, **v} for d, v in rows.items()]


def code_stamp():
    """How many of Pathfinder's own files there are and when the newest changed: its Python code and
    the built interface. A change means the running app is out of date until it restarts."""
    count, newest = 0, 0.0
    # DirEntry shares metadata between is_file and stat (already supplied by Windows).
    pending = [(Path(__file__).resolve().parent, ".py"), (UI_DIR, "")]
    while pending:
        folder, suffix = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name == "__pycache__":
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append((entry.path, suffix))
                        elif os.path.normcase(entry.name).endswith(suffix) and entry.is_file():
                            count += 1
                            newest = max(newest, entry.stat().st_mtime)
                    except OSError:
                        continue  # a file can disappear during an update
        except OSError:
            continue
    return count, newest


def create_app(token, dev=False, schedule=False, events_token=None):
    if events_token is None:
        events_token = secrets.token_urlsafe(16)
    hub, files, companies_file = EventHub(), Files(), CompaniesFile()
    runs, job_signals = Runs(hub), Signals()
    reviewed_update = updates.ReviewedUpdate()
    scheduler = Scheduler(runs, lambda: not runs.active() and not lock_held_elsewhere())
    imports = {}  # spreadsheet previews waiting for confirmation
    try:
        use_app_for_edits(load_config())  # from now on the app is where you edit
    except ConfigError:
        pass  # the window shows the settings problem
    remember_secret(token)
    remember_secret(events_token)
    try:
        telemetry.record(load_config(), "app_session_started", {"trigger": "launch"})
    except Exception:
        pass
    log_handler = LogToEvents(hub)
    guard_logs(log_handler)
    log.addHandler(log_handler)
    if log.getEffectiveLevel() > logging.INFO:  # the window shows progress lines even if nothing else logs
        log.setLevel(logging.INFO)

    def detach():
        log.removeHandler(log_handler)
        off_event(runs._on_event)

    @asynccontextmanager
    async def lifespan(_app):
        if schedule:
            scheduler.start()
        try:
            yield
        finally:
            scheduler.close()
            runs.shutdown()
            detach()

    app = FastAPI(title="Pathfinder", docs_url="/api/docs" if dev else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if dev else None, lifespan=lifespan)
    app.state.runs, app.state.hub, app.state.files, app.state.detach = runs, hub, files, detach
    app.state.scheduler = scheduler
    app.state.events_token = events_token
    if schedule:
        def run_after_update():
            """You pressed Update, then run: the new version starts the run you asked for."""
            cfg, _ = files.config()
            if cfg is not None:
                handoff_after_update(cfg, runs)
        threading.Timer(3.0, run_after_update).start()  # once the window has opened

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in ALLOWED_HOSTS:
            return JSONResponse({"detail": "This server only answers the Pathfinder window."}, 403)
        origin = request.headers.get("origin")
        if origin and not _allowed_origin(origin, request.url.port, dev):
            return JSONResponse({"detail": "This server only answers the Pathfinder window."}, 403)
        if request.url.path.startswith("/api/"):
            header = request.headers.get("x-token") or ""
            if hmac.compare_digest(header.encode(), token.encode()):
                pass
            elif request.url.path == "/api/events":
                query = request.query_params.get("token") or ""
                if not hmac.compare_digest(query.encode(), events_token.encode()):
                    return JSONResponse({"detail": "Missing or wrong app token. Reopen the app."}, 401)
            else:
                return JSONResponse({"detail": "Missing or wrong app token. Reopen the app."}, 401)
        response = await call_next(request)
        response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = _content_security_policy(dev)
        return response

    def config_or_fail():
        cfg, problem = files.config()
        if cfg is None:
            raise HTTPException(422, f"Settings problem in {CONFIG_PATH.name}: {problem}")
        return cfg

    class Ctx:
        pass
    ctx = Ctx()
    ctx.files, ctx.companies_file, ctx.runs = files, companies_file, runs
    ctx.hub, ctx.scheduler = hub, scheduler
    ctx.imports, ctx.reviewed_update = imports, reviewed_update
    ctx.config_or_fail = config_or_fail
    ctx.ui_dir = UI_DIR
    ctx.theme_choice, ctx.paint_choice = theme_choice, paint_choice
    ctx.themes, ctx.paints = THEMES, PAINTS
    ctx.meta_value, ctx.set_meta_value = meta_value, set_meta_value
    ctx.after_update_modes = AFTER_UPDATE_MODES

    def ranked(cfg, tracked):
        """Signals, history, how many times each was opened, and the Match score, for tracked jobs."""
        cfg = dict(cfg)
        cfg["skill_idf"] = _skill_idf(cfg)
        ranker = Ranker(cfg)
        found, history = job_signals.for_jobs(cfg, tracked, ranker)
        opened = open_counts(cfg)
        weights = ranker.learned(tracked.values(), lambda j: ((found.get(j["key"]) or {}).get("rank") or {}).get("words") or [],
                                 opened=set(opened))
        ranks = {k: ranker.score(j, found.get(k) or {}, history.get(k), weights) for k, j in tracked.items()}
        return found, history, opened, ranks

    runs.ranks = lambda cfg, tracked: ranked(cfg, tracked)[3]

    ctx.ranked = ranked

    from . import api_account, api_reading, api_settings, api_runs, api_outreach, api_system, api_telemetry, api_ui
    api_account.register(app, ctx)
    api_reading.register(app, ctx)
    api_settings.register(app, ctx, prune_after_settings=_prune_after_settings)
    api_runs.register(app, ctx)
    api_outreach.register(app, ctx)
    api_system.register(app, ctx)
    api_telemetry.register(app, ctx)
    api_ui.register(app, ctx)

    return app


__all__ = ["create_app", "UI_DIR", "Runs", "EventHub", "Files"]
