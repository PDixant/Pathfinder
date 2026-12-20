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
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .tracker import *  # noqa: F401,F403
from .tracked import *  # noqa: F401,F403
from .discovery import (add_company, bring_back_search, companies_without_boards, home_page, import_companies,
                        search_funnel)
from .openlists import progress as explore_progress
from .runner import RunControl, run_once
from .scheduler import Scheduler
from .runstate import CLOCKS, clocks
from . import searchbuilder
from . import skills as skills_module
from .filters import Rules
from .found import found_on_google
from .ranking import Ranker, same_job_groups, skill_idf_table
from .counts import match_counts, your_matches_count
from .filters import find_close_matches, prune_unacted, level_for, inspect_posting, why_not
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

    def _cached(self, key, paths, loader):
        stamp = []
        for p in paths:
            try:
                stamp.append(p.stat().st_mtime_ns)
            except FileNotFoundError:
                stamp.append(None)
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] == stamp:
                return hit[1]
        value = loader()
        with self._lock:
            self._cache[key] = (stamp, value)
        return value

    def config(self):
        def load():
            try:
                return load_config(), None
            except ConfigError as exc:
                return None, str(exc)
        return self._cached("config", [CONFIG_PATH, BASE / "config.toml"], load)

    def state(self):
        return self._cached("state", [STATE_PATH], lambda: load_json(STATE_PATH, {}))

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
PAINTS = ("screen", "structural", "tiger-eye", "infrared", "nori", "sumi", "sandhya", "utthana")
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


def theme_choice(cfg):
    if cfg is None:
        return "system"
    try:
        value = meta_value(cfg, "theme", "system")
    except sqlite3.Error:
        return "system"
    return value if value in THEMES else "system"


def paint_choice(cfg):
    if cfg is None:
        return "screen"
    try:
        value = meta_value(cfg, "paint", "screen")
    except sqlite3.Error:
        return "screen"
    return value if value in PAINTS else "screen"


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
        texts = []
        since = (now - dt.timedelta(days=7)).isoformat()
        titles = Rules(cfg)
        for row in db.execute("SELECT title, text FROM postings WHERE open=1 AND text IS NOT NULL AND first_seen >= ?", (since,)):
            if not titles.title_ok(row["title"] or ""):
                continue
            try:
                texts.append(zlib.decompress(row["text"]).decode("utf-8", "replace"))
            except Exception:
                continue
        table = skill_idf_table(texts, skills, now)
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
        jobs = load_jobs(cfg)
        removed = prune_unacted(store, jobs, Rules(cfg), dt.datetime.now(dt.timezone.utc), Rules(cfg).max_age)
        if not removed:
            return 0
        db = connect(cfg)
        try:
            with db:
                db.executemany("DELETE FROM jobs WHERE key=?", [(k,) for k in removed])
            set_meta(db, "refilter_prune", json.dumps(removed, default=str))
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


EDITABLE_COMPANY = {"board", "slug", "careers_url", "domain", "ats", "enabled", "region", "priority", "notes", "hubs"}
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
    from . import base, contacts, ranking, skills
    seen = zlib.crc32(__version__.encode() if getattr(sys, "frozen", False) else b"")
    for module in (signals, contacts, ranking, skills, base):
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
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            marks = ",".join("?" * len(chunk))
            saved = {r["key"]: (r["stamp"], r["value"])
                     for r in db.execute(f"SELECT key, stamp, value FROM readings WHERE key IN ({marks})", chunk)}
            for r in db.execute(f"SELECT key, text FROM postings WHERE key IN ({marks})", chunk):
                key, blob, job = r["key"], r["text"], jobs[r["key"]]
                about = json.dumps([job.get("title"), job.get("region"), job.get("locations")])
                stamp = f"{sign}.{zlib.crc32(about.encode())}.{zlib.crc32(blob) if blob is not None else ''}"
                with self._lock:
                    hit = self._cache.get(key)
                if hit and hit[0] == stamp:
                    out[key] = hit[1]
                    continue
                value = None
                if key in saved and saved[key][0] == stamp:
                    try:
                        value = json.loads(saved[key][1])
                    except ValueError:
                        value = None  # read it again
                if value is None:
                    text = zlib.decompress(blob).decode("utf-8", "replace") if blob is not None else ""
                    value = signals.read(job, text)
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
    region = rules.region_for(locations)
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
    applications = [j for j in jobs.values() if is_application(j)]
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
    for folder, pattern in ((Path(__file__).resolve().parent, "*.py"), (UI_DIR, "*")):
        for f in folder.rglob(pattern):
            if f.is_file() and "__pycache__" not in f.parts:
                count += 1
                try:
                    newest = max(newest, f.stat().st_mtime)
                except OSError:
                    pass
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
    from .amplitude_client import get_client
    get_client()  # one shared Amplitude client for this process (no-op without AMPLITUDE_API_KEY)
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
        return response

    def config_or_fail():
        cfg, problem = files.config()
        if cfg is None:
            raise HTTPException(422, f"Settings problem in {CONFIG_PATH.name}: {problem}")
        return cfg

    # ------------------------------------------------------------- reading
    @app.get("/api/ping")
    def ping():
        return {"app": "jobwatcher", "folder": str(BASE), "version": __version__}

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

    started_on = code_stamp()

    @app.get("/api/meta")
    def meta():
        cfg, problem = files.config()
        regions = [{"name": r["name"], "color": r.get("color")} for r in (cfg or {}).get("regions", [])]
        return {"folder": str(BASE), "statuses": STATUSES, "outreach": OUTREACH, "regions": regions,
                "colors": {"status": STATUS_COLORS, "outreach": OUTREACH_COLORS, "level": LEVEL_COLORS,
                           "tier": TIER_COLORS},
                "run_modes": RUN_MODES, "settings_problem": problem,
                # Pathfinder's own files changed since it opened (a git pull, a copied-in update): the
                # running app is still the old version until it restarts
                "code_changed": code_stamp() != started_on,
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
                **{k: sc.get(k, 0) for k in ("runs", "results", "boards", "new", "overlap", "queries")},
                **search_funnel(sc, tracked, ranks, opened, state.get("companies") or {}, rows),
                "first_run": sc.get("first_run"), "companies": (sc.get("companies") or [])[-8:],
                "last": latest.get(query)})
        return {"days": search_days(history, log_text=log_text), "last": history[-1] if history else None,
                "last_skip": st.get("last_skip"), "enabled": bool(cfg["search"]["enabled"]),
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
            state = load_json(STATE_PATH, {})
            bring_back_search(state, query)
            save_json(STATE_PATH, state)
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
        open_folder(BASE)
        return {"folder": str(BASE)}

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
        texts = _job_texts(cfg, jobs)
        counts = match_counts(jobs, texts=texts)
        # Same first copy as GET /api/jobs, so the badge matches the default Your matches table.
        counts["your_matches"] = your_matches_count(jobs, ranked(cfg, jobs)[3], texts, now)
        return {
            "last_run": state.get("last_run"), **{name: run_times[name] for name in CLOCKS}, "edits_in": edits_in(cfg),
            "jobs": {**counts,
                     "new_24h": sum(1 for j in jobs.values()
                                    if (parse_date(j.get("found")) or now) > now - dt.timedelta(hours=24))},
            "companies": {"listed": len(rows), "enabled": enabled, "results": dict(results)},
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
        return analytics.build(tracked, ranks, opens_since(cfg, days), per_day, run_history(cfg, 20),
                               files.state().get("companies") or {}, files.company_rows(cfg), days=days,
                               texts=_job_texts(cfg, tracked))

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
        tracked = listing_jobs(cfg)
        years_rules = Rules(cfg)
        found, history, opened, ranks = ranked(cfg, tracked)
        known = referrals.counts(cfg, {j.get("company", "") for j in tracked.values()})
        same = same_job_groups(tracked.values(), ranks, _job_texts(cfg, tracked))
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
                                      skip=skipped, ranker=ranker)
            off = turned_off_companies(cfg)
            return {"jobs": [row for row in rows if row.get("company") not in off]}
        finally:
            store.close()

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
            locations = json.loads(row["locations"] or "[]")
            region = Rules(cfg).region_for(locations) or "Remote / Unlisted"
            why = str(body.get("why") or body.get("kind") or "one check")
            now = dt.datetime.now(dt.timezone.utc)
            job = {"key": key, "company": row["company"], "provider": row["provider"], "title": row["title"],
                   "locations": locations, "region": region, "stack": Rules(cfg).stack_for(row["title"], store.text_of(key)),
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
        cfg = config_or_fail()
        key = str(body.get("key") or "")
        if not key:
            raise HTTPException(400, "Send the posting's key.")
        db = connect(cfg)
        try:
            raw = get_meta(db, "close_matches_skipped", "[]")
            skipped = json.loads(raw) if raw else []
            if key not in skipped:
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
            raw = get_meta(db, "refilter_prune", "")
            removed = json.loads(raw) if raw else {}
            if not removed:
                return {"ok": True, "restored": 0}
            with db:
                db.executemany("INSERT OR IGNORE INTO jobs (key, data) VALUES (?, ?)",
                               [(k, json.dumps(j, default=str)) for k, j in removed.items()])
            set_meta(db, "refilter_prune", "")
        finally:
            db.close()
        hub.publish("job_changed", {})
        return {"ok": True, "restored": len(removed)}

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
        from .amplitude_client import track_event
        # device_id: this process's app token (urlsafe, ≥5 chars); no authenticated user id.
        track_event("Job Opened", device_id=str(token))
        return {"ok": True}

    @app.get("/api/opened")
    def opened_report(days: int = 30):
        return opens_report(config_or_fail(), max(1, min(days, 365)))

    @app.patch("/api/jobs")
    def edit(key: str, body: dict = Body(...)):
        cfg = config_or_fail()
        changes = {k: body[k] for k in ("status", "notes", "outreach") if k in body}
        undo = body.get("undo")
        if (not changes and undo is None) or (changes and "undo" in body):
            raise HTTPException(400, "Send status, notes or outreach.")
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
        return {**{k: job.get(k) for k in ("key", "outreach_sent", "applied", "application_recorded")},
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
            raise HTTPException(400, "Add and Set active an AI key in Settings, under Keys.")
        if not ai.consented(cfg):
            raise HTTPException(400, ai.CONSENT_NEEDED)
        unscored = [j for j in files.jobs(cfg).values() if j.get("open") and not j.get("fit")]
        unscored.sort(key=lambda j: j.get("found") or "", reverse=True)
        keys = [j["key"] for j in unscored][: limit or None]
        left = max(0, int(cfg["ai"]["monthly_limit"]) - ai.used_this_month(cfg)) if int(cfg["ai"]["monthly_limit"]) else len(keys)
        keys = keys[:left]
        if unscored and not left:
            raise HTTPException(400, "This month's AI request limit is used up (Settings, AI help).")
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
        folder = BASE / (cfg["outreach"]["tailored_resumes_folder"] or "resumes")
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
        tex = tex if tex.is_absolute() else BASE / tex
        name, _exe = ai.compiler()
        jobs_ = files.jobs(cfg)
        provider = keystore.active_ai_provider(cfg)
        return {"key_set": keystore.ai_key_set(cfg), "provider": provider,
                "used": ai.used_this_month(cfg),
                "limit": a["monthly_limit"], "model": ai.model_for(cfg), "score_new_matches": a["score_new_matches"],
                "resume_tex": tex.name, "resume_tex_found": tex.exists(), "latex": name,
                "rules_found": (BASE / a["resume_rules"]).exists(),
                "unscored": sum(1 for j in jobs_.values() if j.get("open") and not j.get("fit")),
                "scoring": bool(runs.scoring and runs.scoring.is_alive()), "consented": ai.consented(cfg),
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
                f" text IS NOT NULL AS has_text"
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
                " text IS NOT NULL AS has_text FROM postings WHERE key=?", (key,)).fetchone()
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
        checked = files.state().get("companies", {})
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
        path = BASE / MISSING_FILE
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
                path = BASE / REMOVED_FILE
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
        folder = BASE / ".app_window" / "imports"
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

    # ------------------------------------------------------------- settings and keys
    @app.get("/api/settings")
    def get_settings():
        cfg = config_or_fail()
        return {**settings_module.current(cfg), "explain": describe_config(cfg), "summary": summarize_config(cfg)}

    def resume_status(cfg):
        def about(path):
            path = Path(path)
            path = path if path.is_absolute() else BASE / path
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
        if int(request.headers.get("content-length") or 0) > 20_000_000:
            raise HTTPException(400, "That file is larger than 4.5 MB. Save a smaller copy and choose that.")
        data = await request.body()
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
        return {"explain": describe_config(cfg), "summary": summarize_config(cfg), "searches": search_queries(cfg, include_removed=True, retired=files.state().get("search", {}).get("retired")),
                "toml": text if not changes else new_text,
                **_search_cost(cfg)}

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
        state = load_json(STATE_PATH, {})
        stamps = dict(state.get("google_checks_opened") or {})
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
        for check_id in opened_ids:
            stamps[check_id] = now
        state["google_checks_opened"] = stamps
        save_json(STATE_PATH, state)
        files.forget("state")
        return {"opened": len(opened_ids)}

    @app.put("/api/settings")
    def put_settings(body: dict = Body(...)):
        changes = body.get("changes") or {}
        before = None
        try:
            before = load_config()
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
        if any(section in changes for section in ("jobs", "resume", "places", "ranking")):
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
            raise HTTPException(400, "Add your Hunter key in Settings, under Keys, to find contacts.")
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
        return {"folder": Path(folder).relative_to(BASE).as_posix()}

    @app.post("/api/outreach/import")
    def outreach_import(body: dict = Body(...)):
        return {"imported": problem(outreach_app.import_packet, config_or_fail(), str(body.get("folder") or ""))}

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
        return reviewed_update.check(__version__, force, supports_target=target_echo)

    @app.get("/api/news")
    def whats_new():
        """What's new since you last looked, for the note after an update. Nothing on a first visit."""
        cfg, _ = files.config()
        if cfg is None:
            return {"version": __version__, "news": []}
        try:
            text = (defaults_dir() / "CHANGELOG.md").read_text(encoding="utf-8")
        except OSError:
            text = ""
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
            if updates.kind() in ("installed", "portable"):
                raise updates.UpdateProblem("Verified Windows update artifacts are unavailable. This copy cannot update in-app.")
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
        if close:
            # The installer reopens the app itself once the new version is in; anything else reopens here.
            app.state.restart_after_close = not result.get("installer")
            threading.Timer(1.5, close).start()  # after this answer reaches the window
        hub.publish("updated", {"to": result["to"]})
        return {**result, "restart": bool(close)}

    @app.get("/api/feedback")
    def feedback_details():
        """What a problem report can include: app details and the end of the log, keys taken out.
        Nothing is sent from here; the app fills in GitHub's form and you submit it yourself."""
        return feedback.feedback_info()

    # ------------------------------------------------------------- privacy / telemetry (local)
    @app.get("/api/telemetry")
    def telemetry_status():
        cfg = config_or_fail()
        st = telemetry.status(cfg)
        st["should_prompt"] = telemetry.should_prompt(cfg)
        return st

    @app.put("/api/telemetry")
    def telemetry_options(body: dict = Body(...)):
        cfg = config_or_fail()
        st = telemetry.set_options(
            cfg,
            local_logging=body.get("local_logging"),
            share_weekly=body.get("share_weekly"),
            dismiss_prompt=bool(body.get("dismiss_prompt")),
        )
        if any(k in body for k in ("local_logging", "share_weekly")):
            telemetry.record(cfg, "settings_saved", {"section": "privacy"})
        st["should_prompt"] = telemetry.should_prompt(cfg)
        return st

    @app.get("/api/telemetry/preview")
    def telemetry_preview():
        return telemetry.preview(config_or_fail())

    @app.get("/api/telemetry/usage")
    def telemetry_usage(days: int | None = None):
        """Allowlisted usage charts for the Analytics screen (local only).

        Omit days to keep the current ISO week. Pass 14, 30, or 90 to match the
        Analytics time frame.
        """
        if days is None:
            return telemetry.usage_for_analytics(config_or_fail())
        return telemetry.usage_for_analytics(config_or_fail(), days=days)

    @app.get("/api/telemetry/export")
    def telemetry_export():
        return telemetry.export_json(config_or_fail())

    @app.post("/api/telemetry/clear")
    def telemetry_clear():
        return telemetry.clear_history(config_or_fail())

    @app.post("/api/telemetry/reset-install-id")
    def telemetry_reset_id():
        st = telemetry.reset_install_id(config_or_fail())
        st["should_prompt"] = telemetry.should_prompt(config_or_fail())
        return st

    @app.post("/api/telemetry/screen")
    def telemetry_screen(body: dict = Body(...)):
        """UI navigated to a screen. Fire-and-forget; never blocks the window."""
        cfg = config_or_fail()
        screen = str(body.get("screen") or "")
        mapped = telemetry.screen_for_route(screen)
        if mapped:
            telemetry.record(cfg, "screen_viewed", {"screen": mapped})
        tab = telemetry.jobs_tab_for_route(screen)
        if tab:
            telemetry.record(cfg, "jobs_tab_switched", {"tab": tab})
        return {"ok": True}

    @app.get("/api/appearance")
    def appearance():
        cfg, _ = files.config()
        return {"theme": theme_choice(cfg), "paint": paint_choice(cfg)}

    @app.put("/api/appearance")
    def set_appearance(body: dict = Body(...)):
        theme, paint = body.get("theme"), body.get("paint")
        if theme is None and paint is None:
            raise HTTPException(400, "Send a theme, a paint, or both.")
        if theme is not None and theme not in THEMES:
            raise HTTPException(400, f"Pick one of: {', '.join(THEMES)}.")
        if paint is not None and paint not in PAINTS:
            raise HTTPException(400, f"Pick one of: {', '.join(PAINTS)}.")
        cfg = config_or_fail()
        if theme is not None:
            set_meta_value(cfg, "theme", theme)
        if paint is not None:
            set_meta_value(cfg, "paint", paint)
        telemetry.record(cfg, "settings_saved", {"section": "appearance"})
        return {"theme": theme_choice(cfg), "paint": paint_choice(cfg)}

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def unknown(rest: str):
        raise HTTPException(404, f"No such endpoint: /api/{rest}")

    # ------------------------------------------------------------- the window's files
    @app.get("/{path:path}")
    def ui(path: str):
        if not UI_DIR.exists():
            return JSONResponse({"detail": "The app's interface files are missing (jobwatcher/ui_dist). "
                                           "Build them with: cd ui && npm install && npm run build"}, 500)
        target = (UI_DIR / path).resolve()
        if path and target.is_file() and UI_DIR in target.parents:
            fonts = path.startswith("assets/") and path.endswith((".woff", ".woff2"))
            cache = "public, max-age=31536000, immutable" if fonts else "no-cache"
            return FileResponse(target, headers={"Cache-Control": cache})
        # The page arrives already in your chosen theme, so it never flashes the other one first.
        page = (UI_DIR / "index.html").read_text(encoding="utf-8")
        cfg = files.config()[0]
        page = page.replace("<html ", f'<html data-theme-choice="{theme_choice(cfg)}" '
                                      f'data-paint-choice="{paint_choice(cfg)}" ', 1)
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

    return app


__all__ = ["create_app", "UI_DIR", "Runs", "EventHub", "Files"]
