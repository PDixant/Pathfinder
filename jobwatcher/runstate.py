"""Durable scan, attempt, refilter and report clocks, independent of the match cohort."""
from contextlib import closing

from .base import STATE_PATH, dt, json, load_json, parse_date
from .tracked import connect, get_meta, set_meta

UTC = dt.timezone.utc
CLOCKS = ("last_scan", "last_attempt", "last_refilter", "last_check")
LEGACY_BASELINE = "schedule_legacy_baseline"


def _iso(value):
    stamp = parse_date(value)
    return stamp.astimezone(UTC).isoformat() if stamp else None


def clocks(cfg, legacy=None):
    if legacy is None:
        legacy = load_json(STATE_PATH, {})
    with closing(connect(cfg)) as db:
        saved = dict(db.execute("SELECT name, value FROM meta WHERE name IN (?, ?, ?, ?, ?)",
                                (*CLOCKS, LEGACY_BASELINE)))
    # last_run used to mean any run that saved, so don't claim it was a successful scan.
    # Use it once as the scheduling baseline for existing installations.
    return {**{name: _iso(saved.get(name)) for name in CLOCKS},
            "last_check": _iso(saved.get("last_check", legacy.get("last_check"))),
            LEGACY_BASELINE: _iso(saved.get(LEGACY_BASELINE, legacy.get("last_run")))}


def scan_baseline(cfg):
    saved = clocks(cfg)
    return parse_date(saved["last_scan"] or saved[LEGACY_BASELINE])


def record_attempt(cfg, started):
    with closing(connect(cfg)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if get_meta(db, LEGACY_BASELINE) is None:
            baseline = load_json(STATE_PATH, {}).get("last_run")
            set_meta(db, LEGACY_BASELINE, _iso(baseline) or "")
        set_meta(db, "last_attempt", started.isoformat())


def complete_run(cfg, started, *, scan=False, refilter=False, reported=None):
    stamp = started.isoformat()
    with closing(connect(cfg)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if scan:
            set_meta(db, "last_scan", stamp)
        if refilter:
            set_meta(db, "last_refilter", stamp)
        if reported is not None:
            set_meta(db, "last_check", stamp)
            # Commit the cursor and the reported flags together. Read current job rows so
            # this small transaction cannot overwrite an intervening status or notes edit.
            for key in reported:
                row = db.execute("SELECT data FROM jobs WHERE key=?", (key,)).fetchone()
                if row:
                    job = json.loads(row["data"])
                    job["reported"] = stamp
                    db.execute("UPDATE jobs SET data=? WHERE key=?", (json.dumps(job, default=str), key))
