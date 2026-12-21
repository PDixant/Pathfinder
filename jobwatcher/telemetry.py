"""Privacy-first product telemetry: local events and weekly rollups.

Local SQLite always records allowlisted events (when local logging is on) so Analytics
can grow without the network. A weekly-summary preference is stored locally and off by default.
Nothing here uploads that summary.
Nothing here sends résumé text, about_me, job descriptions, company names, URLs, or keys.
"""
from __future__ import annotations

import hashlib
import platform
import uuid

from .base import *  # noqa: F401,F403
from .tracked import connect, get_meta, set_meta

SCHEMA_VERSION = 1
EVENTS_KEEP_DAYS = 35
MAX_PENDING_WEEKS = 4

# Master switches in telemetry_state / meta-compatible keys.
STATE_SHARE = "telemetry_share"          # '0' | '1' — weekly upload (unused until T2)
STATE_LOCAL = "telemetry_local"          # '0' | '1' — local event log; default on
STATE_INSTALL = "telemetry_install_id"
STATE_PROMPT = "telemetry_prompt_dismissed"
STATE_FIRST = "telemetry_first_seen"
STATE_OPEN_COUNT = "telemetry_job_opens"  # for soft-invite threshold

EVENT_NAMES = frozenset({
    "app_session_started", "app_session_ended", "screen_viewed", "jobs_tab_switched",
    "jobs_filter_applied", "job_opened_from_pathfinder", "job_status_changed",
    "job_bulk_action_used", "scan_run_started", "scan_run_completed", "claude_fit_scored",
    "resume_tailor_started", "resume_tailor_completed", "resume_tailor_exported",
    "pipeline_card_moved", "pipeline_followup_acted", "outreach_contacts_fetched",
    "outreach_draft_generated", "outreach_marked_sent", "settings_saved",
    "beta_flag_toggled", "analytics_exported_locally",
})

# property name → allowed values (None = bool or int bucket only; empty frozenset = no props)
PROPS = {
    "app_session_started": {"trigger": frozenset({"launch", "focus_return", "tray_wake"})},
    "app_session_ended": {"duration_bucket": frozenset({"under_1m", "1m_to_5m", "5m_to_20m", "over_20m"})},
    "screen_viewed": {"screen": frozenset({
        "today", "jobs", "companies", "pipeline", "outreach", "analytics", "activity", "settings"})},
    "jobs_tab_switched": {"tab": frozenset({"your_matches", "applied", "all_saved", "google"})},
    "jobs_filter_applied": {"facet": frozenset({
        "search_text", "found", "region", "fit", "status", "outreach", "more"})},
    "job_opened_from_pathfinder": {"screen": frozenset({
        "today", "jobs_matches", "jobs_applied", "jobs_all_saved", "pipeline", "outreach"})},
    "job_status_changed": {
        "from_status": frozenset({"new", "shortlisted", "applied", "interviewing", "offer", "rejected", "skipped"}),
        "to_status": frozenset({"new", "shortlisted", "applied", "interviewing", "offer", "rejected", "skipped"}),
        "had_prior_open": None,
        "source": frozenset({"table", "drawer", "pipeline", "shortcut"}),
    },
    "job_bulk_action_used": {
        "action": frozenset({"apply", "skip", "find_recruiters"}),
        "count_bucket": frozenset({"2_to_5", "6_to_20", "21_plus"}),
    },
    "scan_run_started": {"trigger": frozenset({"manual", "scheduled"})},
    "scan_run_completed": {
        "outcome": frozenset({"ok", "partial_error", "failed", "cancelled"}),
        "new_matches_bucket": frozenset({"0", "1_to_10", "11_to_50", "51_plus"}),
    },
    "claude_fit_scored": {
        "provider": frozenset({"claude", "gemini"}),
        "outcome": frozenset({"ok", "rate_limited", "quota_failover_offered", "error"}),
    },
    "resume_tailor_started": {"mode": frozenset({"tex_slots", "docx_slots", "template", "suggestions"})},
    "resume_tailor_completed": {
        "provider": frozenset({"claude", "gemini"}),
        "outcome": frozenset({"ok", "drift_flagged", "overflow_flagged", "error"}),
    },
    "resume_tailor_exported": {"artifact": frozenset({"pdf_compiled", "tex_saved", "docx_saved", "bullets_copied"})},
    "pipeline_card_moved": {
        "method": frozenset({"drag", "menu"}),
        "to_stage": frozenset({"applied", "interviewing", "offer", "rejected", "skipped"}),
    },
    "pipeline_followup_acted": {"action": frozenset({"draft_outreach", "marked_done"})},
    "outreach_contacts_fetched": {"outcome": frozenset({"ok", "empty", "quota_limit", "error"})},
    "outreach_draft_generated": {
        "provider": frozenset({"claude_api", "claude_agent", "gemini"}),
        "outcome": frozenset({"ok", "error"}),
    },
    "outreach_marked_sent": {},
    "settings_saved": {"section": frozenset({
        "which_jobs", "finding_companies", "runs_alerts", "claude_email", "keys", "appearance", "privacy"})},
    "beta_flag_toggled": {
        "flag_name": frozenset({"gap_list_beta", "resume_match_local_v1"}),
        "state": frozenset({"on", "off"}),
    },
    "analytics_exported_locally": {"format": frozenset({"json", "zip"})},
}

PLACE_SCREEN = {
    "today": "today", "dashboard": "today",
    "jobs": "jobs_matches", "keyboard": "jobs_matches", "matches": "jobs_matches",
    "applied": "jobs_applied", "postings": "jobs_all_saved", "google": "jobs_all_saved",
    "pipeline": "pipeline", "outreach": "outreach",
}

STATUS_MAP = {
    "New": "new", "Shortlisted": "shortlisted", "Applied": "applied", "Interviewing": "interviewing",
    "Offer": "offer", "Rejected": "rejected", "Skipped": "skipped",
}

_CANARY = re.compile(
    r"(sk-ant-|AIza|github_pat_|ghp_|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|"
    r"https?://|C:\\\\Users\\\\|/Users/|\\\\Users\\\\)",
    re.I,
)


def ensure_schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS telemetry_state (
            key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS telemetry_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts_utc TEXT NOT NULL, iso_week TEXT NOT NULL,
            event_name TEXT NOT NULL, props_json TEXT NOT NULL,
            local_job_key TEXT);
        CREATE INDEX IF NOT EXISTS idx_tel_events_week ON telemetry_events(iso_week, event_name);
        CREATE TABLE IF NOT EXISTS telemetry_weekly_rollups (
            iso_week TEXT PRIMARY KEY, rollup_id TEXT NOT NULL UNIQUE,
            payload_json TEXT NOT NULL, status TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            next_retry_utc TEXT, uploaded_at_utc TEXT);
    """)


def _state(db, key, default=""):
    row = db.execute("SELECT value FROM telemetry_state WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def _set_state(db, key, value):
    db.execute("INSERT INTO telemetry_state(key, value) VALUES(?, ?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def local_logging_on(cfg):
    db = connect(cfg)
    try:
        ensure_schema(db)
        val = _state(db, STATE_LOCAL, "1")
        return val != "0"
    finally:
        db.close()


def share_on(cfg):
    db = connect(cfg)
    try:
        ensure_schema(db)
        return _state(db, STATE_SHARE, "0") == "1"
    finally:
        db.close()


def status(cfg):
    """What Settings shows: toggles, install id presence, soft-invite counters."""
    db = connect(cfg)
    try:
        ensure_schema(db)
        install = _state(db, STATE_INSTALL, "")
        return {
            "local_logging": _state(db, STATE_LOCAL, "1") != "0",
            "share_weekly": _state(db, STATE_SHARE, "0") == "1",
            "install_id_set": bool(install),
            "install_id_preview": (install[:8] + "…") if install else "",
            "prompt_dismissed": _state(db, STATE_PROMPT, "0") == "1",
            "job_opens_counted": int(_state(db, STATE_OPEN_COUNT, "0") or 0),
            "cloud_upload_ready": False,  # T2
            "schema_version": SCHEMA_VERSION,
        }
    finally:
        db.close()


def set_options(cfg, *, local_logging=None, share_weekly=None, dismiss_prompt=None):
    db = connect(cfg)
    try:
        ensure_schema(db)
        with db:
            if local_logging is not None:
                _set_state(db, STATE_LOCAL, "1" if local_logging else "0")
            if share_weekly is not None:
                was = _state(db, STATE_SHARE, "0") == "1"
                _set_state(db, STATE_SHARE, "1" if share_weekly else "0")
                if share_weekly and not was:
                    _ensure_install_id(db)
                if not share_weekly and was:
                    pass  # keep install id until reset
            if dismiss_prompt:
                _set_state(db, STATE_PROMPT, "1")
            if _state(db, STATE_FIRST, "") == "":
                _set_state(db, STATE_FIRST, dt.datetime.now(dt.timezone.utc).date().isoformat())
        return status(cfg)
    finally:
        db.close()


def reset_install_id(cfg):
    db = connect(cfg)
    try:
        ensure_schema(db)
        with db:
            _set_state(db, STATE_INSTALL, str(uuid.uuid4()))
        return status(cfg)
    finally:
        db.close()


def clear_history(cfg):
    db = connect(cfg)
    try:
        ensure_schema(db)
        with db:
            db.execute("DELETE FROM telemetry_events")
            db.execute("DELETE FROM telemetry_weekly_rollups")
        return {"ok": True}
    finally:
        db.close()


def _ensure_install_id(db):
    if not _state(db, STATE_INSTALL, ""):
        _set_state(db, STATE_INSTALL, str(uuid.uuid4()))


def _iso_week(when=None):
    when = when or dt.datetime.now(dt.timezone.utc)
    y, w, _ = when.isocalendar()
    return f"{y}-W{w:02d}"


def _clean_props(event, props):
    allowed = PROPS.get(event)
    if allowed is None:
        raise ValueError(f"unknown event {event}")
    props = props or {}
    if set(props) - set(allowed):
        raise ValueError("unknown property")
    out = {}
    for key, rule in allowed.items():
        if key not in props:
            continue
        val = props[key]
        if rule is None:
            if not isinstance(val, bool):
                raise ValueError(f"{key} must be bool")
            out[key] = val
        elif isinstance(val, str) and val in rule:
            out[key] = val
        else:
            raise ValueError(f"bad value for {key}")
    text = json.dumps(out, sort_keys=True, separators=(",", ":"))
    if _CANARY.search(text):
        raise ValueError("payload failed canary check")
    return out


def record(cfg, event, props=None, *, job_key=None, now=None):
    """Record one allowlisted event. No-op when local logging is off. Never raises to callers."""
    if event not in EVENT_NAMES:
        return False
    try:
        clean = _clean_props(event, props)
    except ValueError:
        return False
    now = now or dt.datetime.now(dt.timezone.utc)
    db = connect(cfg)
    try:
        ensure_schema(db)
        if _state(db, STATE_LOCAL, "1") == "0":
            return False
        with db:
            if _state(db, STATE_FIRST, "") == "":
                _set_state(db, STATE_FIRST, now.date().isoformat())
            db.execute(
                "INSERT INTO telemetry_events(ts_utc, iso_week, event_name, props_json, local_job_key) "
                "VALUES (?, ?, ?, ?, ?)",
                (now.isoformat(), _iso_week(now), event, json.dumps(clean, sort_keys=True),
                 (job_key or "")[:300] or None))
            if event == "job_opened_from_pathfinder":
                n = int(_state(db, STATE_OPEN_COUNT, "0") or 0) + 1
                _set_state(db, STATE_OPEN_COUNT, str(n))
            _prune(db, now)
        return True
    except Exception:
        return False
    finally:
        db.close()


def _prune(db, now):
    cutoff = (now - dt.timedelta(days=EVENTS_KEEP_DAYS)).isoformat()
    db.execute("DELETE FROM telemetry_events WHERE ts_utc < ?", (cutoff,))


def record_job_open(cfg, place, job_key=None):
    screen = PLACE_SCREEN.get((place or "").lower(), "jobs_matches")
    record(cfg, "job_opened_from_pathfinder", {"screen": screen}, job_key=job_key)


def record_status(cfg, from_status, to_status, *, had_prior_open=False, source="table", job_key=None):
    fr, to = STATUS_MAP.get(from_status), STATUS_MAP.get(to_status)
    if not fr or not to or fr == to:
        return
    record(cfg, "job_status_changed", {
        "from_status": fr, "to_status": to, "had_prior_open": bool(had_prior_open), "source": source,
    }, job_key=job_key)


def _bucket_count(n):
    if n <= 0:
        return "0"
    if n <= 10:
        return "1_to_10"
    if n <= 50:
        return "11_to_50"
    return "51_plus"


def _age_bucket(first_seen):
    if not first_seen:
        return "0_to_1d"
    try:
        start = dt.date.fromisoformat(first_seen[:10])
    except ValueError:
        return "0_to_1d"
    days = (dt.datetime.now(dt.timezone.utc).date() - start).days
    if days <= 1:
        return "0_to_1d"
    if days <= 7:
        return "2_to_7d"
    if days <= 30:
        return "8_to_30d"
    return "31d_plus"


def build_weekly_rollup(cfg, iso_week=None, *, now=None):
    """Build the inspectable weekly JSON (local only for T1)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    week = iso_week or _iso_week(now)
    db = connect(cfg)
    try:
        ensure_schema(db)
        rows = list(db.execute(
            "SELECT event_name, props_json, ts_utc, local_job_key FROM telemetry_events WHERE iso_week=?",
            (week,)))
        install = _state(db, STATE_INSTALL, "") or None
        first = _state(db, STATE_FIRST, "")
        active_days = sorted({(r["ts_utc"] or "")[:10] for r in rows if r["ts_utc"]})
        screen_views = Counter()
        event_counts = Counter()
        opens_total = 0
        opens_keys = set()
        opens_by_screen = Counter()
        sessions = 0
        session_buckets = Counter()
        for r in rows:
            name, props = r["event_name"], json.loads(r["props_json"] or "{}")
            if name == "screen_viewed":
                screen_views[props.get("screen") or "jobs"] += 1
            elif name == "app_session_started":
                sessions += 1
            elif name == "app_session_ended":
                session_buckets[props.get("duration_bucket") or "under_1m"] += 1
            elif name == "job_opened_from_pathfinder":
                opens_total += 1
                if r["local_job_key"]:
                    opens_keys.add(r["local_job_key"])
                opens_by_screen[props.get("screen") or "jobs_matches"] += 1
            # Flatten enum props into count keys for the rollup (research shape).
            if name in ("jobs_tab_switched", "jobs_filter_applied", "scan_run_started", "scan_run_completed",
                        "claude_fit_scored", "resume_tailor_started", "resume_tailor_completed",
                        "resume_tailor_exported", "pipeline_card_moved", "pipeline_followup_acted",
                        "outreach_contacts_fetched", "outreach_draft_generated", "settings_saved",
                        "job_bulk_action_used", "beta_flag_toggled"):
                parts = [name] + [str(props[k]) for k in sorted(props)]
                event_counts[":".join(parts)] += 1
            elif name == "outreach_marked_sent":
                event_counts[name] += 1
            elif name == "analytics_exported_locally":
                event_counts[f"{name}:{props.get('format', 'json')}"] += 1

        # Beta flags currently on (from config when present).
        betas = []
        if (cfg.get("resume") or {}).get("gap_list_beta"):
            betas.append("gap_list_beta")

        rollup_id = f"{week}:{hashlib.sha256(((install or 'local') + week).encode()).hexdigest()[:8]}"
        payload = {
            "schema_version": SCHEMA_VERSION,
            "rollup_id": rollup_id,
            "install_id": install,
            "iso_week": week,
            "app_version": None,  # filled by caller if desired
            "os_family": platform.system().lower()[:16] or "unknown",
            "os_arch": (platform.machine() or "unknown")[:16],
            "install_age_bucket": _age_bucket(first),
            "setup_state": {
                "has_resume": bool((BASE / "resume" / "resume.pdf").is_file() or (BASE / "resume" / "resume.tex").is_file()),
                "resume_format": "tex" if (BASE / "resume" / "resume.tex").is_file() else (
                    "pdf" if (BASE / "resume" / "resume.pdf").is_file() else "none"),
                "has_claude_key": bool(os.environ.get("ANTHROPIC_API_KEY")),
                "has_gemini_key": bool(os.environ.get("GEMINI_API_KEY")),
                "has_hunter_key": bool(os.environ.get("HUNTER_API_KEY")),
                "has_serper_key": bool(os.environ.get("SERPER_API_KEY") or os.environ.get("BRAVE_API_KEY")),
                "watched_companies_bucket": "unknown",
                "active_matches_bucket": "unknown",
            },
            "beta_flags_enabled": betas,
            "usage_summary": {
                "active_days_in_week": len([d for d in active_days if d]),
                "sessions_total": sessions,
                "sessions_tray_wake": 0,
                "session_duration_buckets": dict(session_buckets),
            },
            "screen_views": dict(screen_views),
            "event_counts": dict(event_counts),
            "jobs_funnel_week": {
                "opens_total": opens_total,
                "opens_distinct_jobs": len(opens_keys),
                "opens_by_screen": dict(opens_by_screen),
            },
        }
        # Fill version lazily to avoid circular imports at module load.
        try:
            from jobwatcher import __version__
            payload["app_version"] = __version__
        except Exception:
            payload["app_version"] = "unknown"
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        if _CANARY.search(text):
            raise ValueError("rollup failed canary check")
        with db:
            db.execute(
                "INSERT INTO telemetry_weekly_rollups(iso_week, rollup_id, payload_json, status) "
                "VALUES (?, ?, ?, 'local_only') ON CONFLICT(iso_week) DO UPDATE SET "
                "rollup_id=excluded.rollup_id, payload_json=excluded.payload_json, status='local_only'",
                (week, rollup_id, text))
        return json.loads(text)
    finally:
        db.close()


def preview(cfg):
    return build_weekly_rollup(cfg)


def export_json(cfg):
    data = build_weekly_rollup(cfg)
    record(cfg, "analytics_exported_locally", {"format": "json"})
    return data


# Friendly labels for Analytics charts (enums only — never free text from events).
_SCREEN_LABELS = {
    "today": "Today", "jobs": "Jobs", "companies": "Companies", "pipeline": "Pipeline",
    "outreach": "Outreach", "analytics": "Analytics", "activity": "Activity", "settings": "Settings",
}
_OPEN_SCREEN_LABELS = {
    "today": "Today", "jobs_matches": "Jobs · matches", "jobs_applied": "Jobs · applied",
    "jobs_all_saved": "Jobs · all saved", "pipeline": "Pipeline", "outreach": "Outreach",
}
_DURATION_LABELS = {
    "under_1m": "Under 1 min", "1m_to_5m": "1–5 min", "5m_to_20m": "5–20 min", "over_20m": "Over 20 min",
}
_DURATION_ORDER = ("under_1m", "1m_to_5m", "5m_to_20m", "over_20m")
# Feature buckets for the hot/cold actions chart (event name → display label).
_ACTION_GROUPS = (
    ("Status changes", frozenset({"job_status_changed", "job_bulk_action_used"})),
    ("Scans", frozenset({"scan_run_started", "scan_run_completed"})),
    ("Fit scores", frozenset({"claude_fit_scored"})),
    ("Resume tailor", frozenset({"resume_tailor_started", "resume_tailor_completed", "resume_tailor_exported"})),
    ("Pipeline", frozenset({"pipeline_card_moved", "pipeline_followup_acted"})),
    ("Outreach", frozenset({"outreach_contacts_fetched", "outreach_draft_generated", "outreach_marked_sent"})),
    ("Filters & tabs", frozenset({"jobs_filter_applied", "jobs_tab_switched"})),
    ("Settings", frozenset({"settings_saved", "beta_flag_toggled"})),
)


def _week_days(iso_week: str):
    """Seven local calendar dates (Mon–Sun) for an ISO week string like 2026-W51."""
    year_s, week_s = iso_week.split("-W")
    year, week = int(year_s), int(week_s)
    monday = dt.date.fromisocalendar(year, week, 1)
    return [(monday + dt.timedelta(days=i)).isoformat() for i in range(7)]


def _bars_from(counter, order=None, labels=None):
    labels = labels or {}
    keys = order if order is not None else [k for k, _ in counter.most_common() if counter[k]]
    return [{"label": labels.get(k, k), "value": counter.get(k, 0)} for k in keys
            if order is not None or counter.get(k)]


def _span_days(now, count):
    """Local-calendar dates for the last `count` days, oldest first, ending today (UTC date of `now`)."""
    today = now.date() if isinstance(now, dt.datetime) else now
    return [(today - dt.timedelta(days=i)).isoformat() for i in range(count - 1, -1, -1)]


def usage_for_analytics(cfg, *, now=None, iso_week=None, days=None):
    """Chart-ready aggregates from telemetry_events for Analytics.

    Powers the in-app usage charts. Never includes local_job_key,
    résumé text, company names, URLs, or keys: only allowlisted event names and
    enum/bucket props already stored. When local logging is off, returns empty
    charts and local_logging=False so the UI can explain why.

    `days` omitted keeps the current ISO week (7 days) for existing callers.
    A day count uses that many calendar days ending today, including events from
    earlier ISO weeks in the same window.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    week = iso_week or _iso_week(now)
    span = None if days is None else max(7, min(int(days), 90))
    day_list = _span_days(now, span) if span else _week_days(week)
    empty = {
        "local_logging": True,
        "iso_week": week,
        "has_events": False,
        "days": day_list,
        "span_days": span or 7,
        "totals": {"sessions": 0, "active_days": 0, "opens": 0, "screen_views": 0,
                   "status_changes": 0, "scans": 0, "events": 0},
        "events_by_day": [{"day": d, "value": 0} for d in day_list],
        "opens_by_day": [{"day": d, "value": 0} for d in day_list],
        "screens": [],
        "opens_by_screen": [],
        "actions": [{"label": label, "value": 0} for label, _ in _ACTION_GROUPS],
        "session_durations": [{"label": _DURATION_LABELS[k], "value": 0} for k in _DURATION_ORDER],
    }
    db = connect(cfg)
    try:
        ensure_schema(db)
        logging_on = _state(db, STATE_LOCAL, "1") != "0"
        empty["local_logging"] = logging_on
        if not logging_on:
            return empty

        if span:
            rows = list(db.execute(
                "SELECT ts_utc, event_name, props_json FROM telemetry_events "
                "WHERE substr(ts_utc, 1, 10) >= ? AND substr(ts_utc, 1, 10) <= ?",
                (day_list[0], day_list[-1])))
        else:
            rows = list(db.execute(
                "SELECT ts_utc, event_name, props_json FROM telemetry_events WHERE iso_week=?",
                (week,)))
        if not rows:
            return empty

        allowed = set(day_list)
        events_day, opens_day = Counter(), Counter()
        screens, open_screens, durations = Counter(), Counter(), Counter()
        action_counts = Counter()
        sessions = opens = screen_views = status_changes = scans = 0
        active = set()
        counted = 0

        for r in rows:
            name = r["event_name"]
            props = json.loads(r["props_json"] or "{}")
            day = (r["ts_utc"] or "")[:10]
            if span and day not in allowed:
                continue
            counted += 1
            if day:
                events_day[day] += 1
                active.add(day)
            if name == "app_session_started":
                sessions += 1
            elif name == "app_session_ended":
                durations[props.get("duration_bucket") or "under_1m"] += 1
            elif name == "screen_viewed":
                screen_views += 1
                screens[props.get("screen") or "jobs"] += 1
            elif name == "job_opened_from_pathfinder":
                opens += 1
                if day:
                    opens_day[day] += 1
                open_screens[props.get("screen") or "jobs_matches"] += 1
            elif name == "job_status_changed":
                status_changes += 1
            elif name in ("scan_run_started", "scan_run_completed"):
                scans += 1
            for label, names in _ACTION_GROUPS:
                if name in names:
                    action_counts[label] += 1
                    break

        if not counted:
            return empty

        screen_order = [k for k, _ in screens.most_common()]
        open_order = [k for k, _ in open_screens.most_common()]
        return {
            "local_logging": True,
            "iso_week": week,
            "has_events": True,
            "days": day_list,
            "span_days": span or 7,
            "totals": {
                "sessions": sessions,
                "active_days": len(active),
                "opens": opens,
                "screen_views": screen_views,
                "status_changes": status_changes,
                "scans": scans,
                "events": counted,
            },
            "events_by_day": [{"day": d, "value": events_day[d]} for d in day_list],
            "opens_by_day": [{"day": d, "value": opens_day[d]} for d in day_list],
            "screens": _bars_from(screens, screen_order, _SCREEN_LABELS),
            "opens_by_screen": _bars_from(open_screens, open_order, _OPEN_SCREEN_LABELS),
            "actions": [{"label": label, "value": action_counts[label]} for label, _ in _ACTION_GROUPS],
            "session_durations": [
                {"label": _DURATION_LABELS[k], "value": durations[k]} for k in _DURATION_ORDER],
        }
    finally:
        db.close()


def _active_days(db):
    rows = db.execute("SELECT DISTINCT substr(ts_utc, 1, 10) AS d FROM telemetry_events WHERE ts_utc != ''")
    return sum(1 for r in rows if r["d"])


# Soft-invite helper for the UI (3rd active day or 5th job open; dismissible forever).
def should_prompt(cfg):
    db = connect(cfg)
    try:
        ensure_schema(db)
        if _state(db, STATE_SHARE, "0") == "1" or _state(db, STATE_PROMPT, "0") == "1":
            return False
        opens = int(_state(db, STATE_OPEN_COUNT, "0") or 0)
        if opens >= 5:
            return True
        return _active_days(db) >= 3
    finally:
        db.close()


def screen_for_route(screen: str) -> str | None:
    """Map a UI route name to a screen_viewed enum, or None if not tracked."""
    return {
        "dashboard": "today", "jobs": "jobs", "applied": "jobs", "postings": "jobs", "google": "jobs",
        "companies": "companies", "pipeline": "pipeline", "outreach": "outreach",
        "analytics": "analytics", "activity": "activity", "settings": "settings",
    }.get((screen or "").lower())


def jobs_tab_for_route(screen: str) -> str | None:
    return {
        "jobs": "your_matches", "applied": "applied", "postings": "all_saved", "google": "google",
    }.get((screen or "").lower())


__all__ = [
    "EVENT_NAMES", "build_weekly_rollup", "clear_history", "export_json", "jobs_tab_for_route",
    "local_logging_on", "preview", "record", "record_job_open", "record_status", "reset_install_id",
    "screen_for_route", "set_options", "should_prompt", "share_on", "status", "usage_for_analytics",
]
