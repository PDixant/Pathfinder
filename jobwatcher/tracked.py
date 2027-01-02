"""Your tracked jobs (the matches in your tracker) and queued company edits, kept in postings.db.

Runs, outreach.py and the desktop app all read and write jobs through load_state and
save_state. The database lets the app save an edit while a run is going: when the run saves,
any Status, Notes or Outreach you changed after it started is kept, not overwritten.

Where you edit: until the desktop app is opened, Status, Notes and Outreach typed into
job_tracker.xlsx are read on every run, as before. Once the app has been opened, the app is
where you edit and job_tracker.xlsx becomes a copy that is rewritten after every run.
"""
from __future__ import annotations

import contextlib
import secrets
import shutil
import threading

from .base import *  # noqa: F401,F403
from .companies import companies_path, load_company_rows, save_company_rows
from .company_changes import WAITING, made_by_run, snapshot, take_in
from .config import *  # noqa: F401,F403
from .store import POSTINGS_SCHEMA
from .tracker import read_excel_edits, apply_excel_edits

USER_FIELDS = ("status", "notes", "outreach", "outreach_sent", "applied", "outreach_prepared", "outreach_followup",
               "fit", "tailored", "status_changed", "application_recorded", "presented_new_at",
               "nominated", "match_origin")
BACKUP_NAME = "job_watcher_state.before-database.json"


def db_path(cfg):
    return BASE / cfg.get("postings_db", "postings.db")


def connect(cfg):
    """A connection to postings.db in WAL mode, so the app and a run can write at the same time."""
    db = sqlite3.connect(db_path(cfg), timeout=30, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=30000")
    # The app can read saved postings before the first scan creates a PostingStore.
    db.executescript(POSTINGS_SCHEMA + """
        CREATE TABLE IF NOT EXISTS jobs (key TEXT PRIMARY KEY, data TEXT NOT NULL, edited TEXT);
        CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS company_edits (
            id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT NOT NULL, fields TEXT NOT NULL, at TEXT);
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, finished TEXT, label TEXT, source TEXT,
            status TEXT, summary TEXT);
        CREATE TABLE IF NOT EXISTS drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT NOT NULL, job_keys TEXT, to_email TEXT,
            to_name TEXT, position TEXT, kind TEXT, subject TEXT, body TEXT, linkedin_note TEXT,
            attach TEXT, follow_up INTEGER DEFAULT 0, status TEXT DEFAULT 'draft', created TEXT,
            updated TEXT, sent TEXT);
        CREATE TABLE IF NOT EXISTS my_contacts (
            company TEXT NOT NULL, email TEXT NOT NULL, name TEXT, position TEXT, kind TEXT, verification TEXT,
            added TEXT, PRIMARY KEY (company, email));
        CREATE TABLE IF NOT EXISTS my_websites (company TEXT PRIMARY KEY, domain TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS readings (key TEXT PRIMARY KEY, stamp TEXT NOT NULL, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS opens (
            id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, at TEXT NOT NULL, place TEXT,
            company TEXT, title TEXT);
        CREATE INDEX IF NOT EXISTS opens_key ON opens (key);""")
    return db


# ----------------------------------------------------------------- postings you opened
def log_open(cfg, key, place, company="", title="", now=None):
    """One click on a posting's link: which posting, from which screen, and when. Its own table,
    so a run saving the tracker can't write over it."""
    now = now or dt.datetime.now(dt.timezone.utc)
    db = connect(cfg)
    try:
        with db:
            db.execute("INSERT INTO opens (key, at, place, company, title) VALUES (?, ?, ?, ?, ?)",
                       (key, now.isoformat(), place[:40], company[:200], title[:300]))
    finally:
        db.close()


def open_counts(cfg):
    """{key: (times opened, last opened)}."""
    db = connect(cfg)
    try:
        return {r["key"]: (r["n"], r["last"]) for r in db.execute(
            "SELECT key, COUNT(*) AS n, MAX(at) AS last FROM opens GROUP BY key")}
    finally:
        db.close()


def opens_since(cfg, days=30, now=None):
    """[(key, at)] for every posting you opened in the last `days` days."""
    since = ((now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=days + 1)).isoformat()
    db = connect(cfg)
    try:
        return [(r["key"], r["at"]) for r in db.execute("SELECT key, at FROM opens WHERE at >= ?", (since,))]
    finally:
        db.close()


def opens_report(cfg, days=30, now=None):
    """What you opened lately: by day, by screen, by company, and the ones still marked New."""
    now = now or dt.datetime.now(dt.timezone.utc)
    since = (now - dt.timedelta(days=days)).isoformat()
    db = connect(cfg)
    try:
        by_day, by_place, by_company, postings = Counter(), Counter(), Counter(), {}
        for r in db.execute("SELECT key, at, place, company, title FROM opens WHERE at >= ? ORDER BY at", (since,)):
            by_day[parse_date(r["at"]).astimezone().date().isoformat()] += 1
            by_place[r["place"] or ""] += 1
            by_company[r["company"] or ""] += 1
            postings.setdefault(r["key"], r)
        # Let SQLite deduplicate the keys and look them up in the jobs primary index.
        # Read the current status once per opened job, including legacy rows with no status.
        still_new = {key for key, data in db.execute(
            "SELECT key, data FROM jobs WHERE key IN (SELECT key FROM opens WHERE at >= ?)", (since,))
            if (json.loads(data).get("status") or "New") == "New"}
    finally:
        db.close()
    unmarked = [{"key": k, "company": r["company"], "title": r["title"], "opened": r["at"]}
                for k, r in postings.items() if k in still_new]
    return {"days": days, "opens": sum(by_day.values()), "postings": len(postings), "by_day": dict(sorted(by_day.items())),
            "by_place": dict(by_place.most_common()), "by_company": dict(by_company.most_common(15)),
            "still_new": unmarked[::-1]}


def get_meta(db, name, default=None):
    row = db.execute("SELECT value FROM meta WHERE name=?", (name,)).fetchone()
    return row[0] if row else default


def set_meta(db, name, value):
    db.execute("INSERT INTO meta (name, value) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
               (name, value))


def edits_in(cfg):
    """'app' once the desktop app has been opened, otherwise 'excel'."""
    db = connect(cfg)
    try:
        return get_meta(db, "edits_in", "excel")
    finally:
        db.close()


def use_app_for_edits(cfg):
    """Called when the desktop app opens. Brings in your latest Excel edits one last time."""
    db = connect(cfg)
    try:
        _migrate(db, cfg)
        if get_meta(db, "edits_in", "excel") == "app":
            return False
        excel = BASE / cfg.get("excel_file", "job_tracker.xlsx")
        edits = read_excel_edits(excel)
        now = dt.datetime.now(dt.timezone.utc)
        with db:
            for key, edit in edits.items():
                row = db.execute("SELECT data FROM jobs WHERE key=?", (key,)).fetchone()
                if not row:
                    continue
                state = {"jobs": {key: json.loads(row["data"])}}
                apply_excel_edits(state, {key: dict(edit)}, now)
                db.execute("UPDATE jobs SET data=? WHERE key=?", (json.dumps(state["jobs"][key], default=str), key))
            set_meta(db, "edits_in", "app")
        log.info("The desktop app is now where you edit Status, Notes and Outreach. job_tracker.xlsx "
                 "is still rewritten after every run, as a copy.")
        return True
    finally:
        db.close()


def _migrate(db, cfg):
    """One time: move tracked jobs out of job_watcher_state.json into the database."""
    if get_meta(db, "jobs_migrated"):
        return
    with db:  # one transaction, so two processes starting at once cannot both migrate
        db.execute("BEGIN IMMEDIATE")
        if get_meta(db, "jobs_migrated"):
            return
        state = _read(STATE_PATH)[0]
        jobs = state.get("jobs") or {}
        if jobs:
            if not (BASE / BACKUP_NAME).exists():
                shutil.copy2(STATE_PATH, BASE / BACKUP_NAME)
            excel = BASE / cfg.get("excel_file", "job_tracker.xlsx")
            apply_excel_edits(state, read_excel_edits(excel), dt.datetime.now(dt.timezone.utc))
            db.executemany("INSERT OR REPLACE INTO jobs (key, data) VALUES (?, ?)",
                           [(k, json.dumps(j, default=str)) for k, j in state["jobs"].items()])
            log.info("Moved %d tracked jobs into %s (a copy of the old state is in %s).",
                     len(jobs), db_path(cfg).name, BACKUP_NAME)
        set_meta(db, "jobs_migrated", dt.datetime.now(dt.timezone.utc).isoformat())


def load_jobs(cfg):
    db = connect(cfg)
    try:
        _migrate(db, cfg)
        return {r["key"]: json.loads(r["data"]) for r in db.execute("SELECT key, data FROM jobs")}
    finally:
        db.close()


def load_state(cfg, excel_edits=True):
    """The saved state, with tracked jobs from the database. Applies Excel edits unless the app
    is where you edit (excel_edits=False skips them either way)."""
    state = saved_state()
    for k in ("resolved", "companies"):
        state.setdefault(k, {})
    state["jobs"] = load_jobs(cfg)
    if excel_edits and edits_in(cfg) == "excel":
        excel = BASE / cfg.get("excel_file", "job_tracker.xlsx")
        apply_excel_edits(state, read_excel_edits(excel), dt.datetime.now(dt.timezone.utc))
    return state


class StateEditLock:
    """Owned while the run state is read, changed and saved again, so that no writer undoes another one's change.

    Nobody saves without owning it. When another process keeps it for too long, or its file can't be made, entering
    raises Busy before anything was read. A small edit in the app is refused then. What can't be done again, like the
    results of a scan, is kept in a file of its own (keep_for_later), which the next owner puts in first.

    The lock file is the one thing that holds processes and threads apart. The operating system lets go of it when its
    owner dies. Saving replaces the state in one step, so someone who only reads takes `threads` and never waits for
    another process. The file is in .app_window, because copies on v1.10.0 refuse to update when they don't know a file
    at the top."""
    PATIENCE = 20.0  # longer than save_json waits for a program that is reading the file
    NO_FILE_PATIENCE = 2.0  # for a lock file that can't be opened, which waiting seldom helps

    def __init__(self):
        self.threads = threading.Lock()
        self._held = None

    def __enter__(self):
        held = self._own()
        self.threads.acquire()
        self._held = held
        try:
            put_in_what_waits()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        held, self._held = self._held, None
        self.threads.release()
        held.release()

    def _own(self):
        path = BASE / ".app_window" / "run-state.lock"
        start = time.monotonic()
        while True:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                lock, problem = RunLock(path), None
                if lock.acquire():
                    return lock
            except OSError as exc:
                problem = exc
            if time.monotonic() - start >= (self.NO_FILE_PATIENCE if problem else self.PATIENCE):
                break
            time.sleep(0.01)
        if problem:
            log.warning("Couldn't open %s, so nothing is saved without it: %s", path, problem)
            raise Busy("Pathfinder can't save right now, because it can't open its lock file in the .app_window folder.")
        log.warning("Another Pathfinder has kept the saved state busy for %d seconds.", self.PATIENCE)
        raise Busy("Another Pathfinder is saving. Try again in a moment.")


# Short JSON transactions only. Never hold this lock across a scan, network
# request, RunLock acquisition or database transaction.
STATE_EDIT_LOCK = StateEditLock()

# ----------------------------------------------------------------- what couldn't be saved in time
# One file for each, next to the state: {"kind": "run", "state": {...}}, or a count of paid requests (Meter below).
# Written by someone who doesn't own the lock, so it never touches the state itself. Their names sort by time.
# The state remembers which ones went in (waiting_done), for as long as their file is there. So one that couldn't be
# deleted isn't put in twice, however many came after it.
# Of a count, the state remembers how much of it is in (waiting_counted), because it can go on afterwards.
DONE, DONE_KEPT, COUNTED = "waiting_done", 50, "waiting_counted"
LOST = "paid_counts_lost"  # the month whose count can't be known any more. Nothing more is paid for in it
COUNTS = {"search": "queries_by_month", "hunter": "credits_by_month"}
LEFT_BEHIND = 30 * 24 * 3600  # seconds after which a count that nobody closed is done: its process was killed


def _read_steadily(file):
    """On Windows, a file can't be opened for a moment while it is replaced."""
    for _ in range(50):
        try:
            return file.read_bytes()
        except PermissionError:
            time.sleep(0.01)
    return file.read_bytes()


class CountUnknown(OSError):
    """What was paid for this month can't be read, so nothing more may be paid for. The message says what to do."""


def _waiting(path, *, all_of_it=False):
    """[(id, file, what it holds)], oldest first. One that can't be used is left out with a warning, so that it stops
    nobody from saving. all_of_it: raise CountUnknown for it, for whoever must know everything that was paid."""
    out = []
    for file in sorted(path.parent.glob(f"{path.stem}.waiting-*.json")):
        try:
            entry = json.loads(_read_steadily(file))
            _check(entry)
        except FileNotFoundError:
            continue  # its owner has just put it in
        except (OSError, ValueError) as exc:
            if all_of_it:
                raise CountUnknown(f"{file.name} can't be read, and it may count something that was paid for. If this "
                                   "stays, move that file away") from exc
            log.warning("Left %s alone, it can't be used: %s", file.name, exc)
            continue
        out.append((file.stem.partition(".waiting-")[2], file, entry))
    return out


def _counts(value, kinds=(int, float)):
    """Numbers that were counted: {month: 0 or more}. Hunter charges half a credit for some things."""
    return isinstance(value, dict) and all(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month) and isinstance(n, kinds)
                                           and not isinstance(n, bool) and 0 <= n < float("inf")
                                           for month, n in value.items())


# What these fields of the state have to be. One of another kind would break whoever reads it next.
OWNED = {"jobs": dict, "resolved": dict, "companies": dict, "search": dict, "explore": dict, "hunter": dict,
         "site_candidates": dict, "additional_sources": dict, "career_page_lookups": dict, "missing_boards": dict,
         "open_list_checked": dict, "open_list_retry": dict, "website_pages": dict, "site_candidates_limited": int,
         WAITING: dict, DONE: list, COUNTED: dict, LOST: str}


OWNED_IN = {"explore": ("checked", "retry", "failures"), "search": ("scores", "retired", "asked"), "hunter": ()}


def _owned(fields):
    """Whether these fields of the state can be put in."""
    if not isinstance(fields, dict) or any(not isinstance(fields[f], OWNED[f]) for f in fields.keys() & OWNED.keys()):
        return False
    if any(not isinstance(fields.get(f, {}).get(inner, {}), dict) for f, inside in OWNED_IN.items() for inner in inside):
        return False
    return (all(isinstance(name, str) for name in fields.get(DONE, ()))
            and _counts(fields.get("hunter", {}).get("credits_by_month", {}))
            and _counts(fields.get("search", {}).get("queries_by_month", {}), int))


def _check(entry):
    """Raise ValueError for a file that can't be put in whole. Valid JSON isn't enough: an entry without its content
    would stop everybody from saving."""
    kind = entry.get("kind") if isinstance(entry, dict) else None
    if not isinstance(kind, str) or kind not in _PUT_IN:
        raise ValueError("unknown kind")
    if kind == "count" and not (entry.get("section") in tuple(COUNTS) and _counts(entry.get("months"), int if entry["section"] == "search" else (int, float))):
        raise ValueError("no count in it")
    if kind == "fields" and not (_owned(entry.get("fields")) and isinstance(entry.get("gone"), list)
                                 and all(f in DISCOVERY_FIELDS for f in (*entry["fields"], *entry["gone"]))):
        raise ValueError("no fields in it")
    # It replaces the whole state, so it has to be one: load_state makes sure that every run has these two.
    if kind == "run" and not (_owned(entry.get("state")) and {"companies", "resolved"} <= entry["state"].keys()):
        raise ValueError("no run in it")


def _put_in_run(latest, entry):
    """A whole run's state over the latest one. What the app or another process owns stays as it is there."""
    state = {**{k: v for k, v in entry["state"].items() if k not in (COUNTED, LOST)},
             **{k: latest[k] for k in (COUNTED, LOST) if k in latest}}
    keep_counts(state, latest)
    # These fields belong to the desktop routes. A long scan does not own the snapshot of them that it loaded.
    for field in ("jobs_last_seen", "google_checks_opened"):
        if field in latest:
            state[field] = latest[field]
    done = [*(latest.get(DONE) or []), *(state.get(DONE) or [])]
    if done:
        state[DONE] = sorted(set(done))  # the caller forgets the ones that it doesn't need any more
    return state


def _put_in_fields(latest, entry):
    state = {**{k: v for k, v in latest.items() if k not in entry["gone"]}, **entry["fields"]}
    keep_counts(state, latest)
    return state


def _put_in_count(latest, entry, name):
    """Add what this count has noted since it was put in last. Several processes add up, and doing it again adds nothing."""
    counted = latest.get(COUNTED) or {}
    was = counted.get(name) or {}
    if entry["months"] == was:
        return latest
    section, field = entry["section"], COUNTS[entry["section"]]
    months = dict((latest.get(section) or {}).get(field) or {})
    for month, n in entry["months"].items():
        months[month] = max(0, round(months.get(month, 0) + n - was.get(month, 0), 1))
    return {**latest, section: {**(latest.get(section) or {}), field: months},
            COUNTED: {**counted, name: entry["months"]}}


_PUT_IN = {"run": _put_in_run, "fields": _put_in_fields, "count": _put_in_count}


def _with_waiting(latest, waiting):
    """The latest state with what waits, and whether anything was new. Counts go first: a run has its own in its state
    already, and the higher number stays."""
    before = latest
    for name, _, entry in waiting:
        if entry["kind"] == "count":
            latest = _put_in_count(latest, entry, name)
    new = [w for w in waiting if w[2]["kind"] != "count" and w[0] not in (latest.get(DONE) or ())]
    for name, _, entry in new:
        latest = _PUT_IN[entry["kind"]](latest, entry)
        latest[DONE] = sorted({*(latest.get(DONE) or []), name})
    return latest, latest is not before


def _forget_done(state):
    """Keep the ids of files that are still there, and the last few. A reader can hold one that was just deleted."""
    if DONE in state:
        there = {f.stem.partition(".waiting-")[2] for f in STATE_PATH.parent.glob(f"{STATE_PATH.stem}.waiting-*.json")}
        last = set(sorted(state[DONE])[-DONE_KEPT:])
        state[DONE] = [name for name in state[DONE] if name in there or name in last]
    return state


def _paid_copy(path):
    """A second copy of what was paid for, for the day that the state is damaged."""
    return path.parent / ".app_window" / "paid-counts.json"


def _what_was_paid(state):
    paid = {section: {field: state[section][field]} for section, field in COUNTS.items()
            if (state.get(section) or {}).get(field)}
    return {**paid, **{k: state[k] for k in (COUNTED, LOST) if state.get(k)}}


def _start_over(path):
    """A new state for one that is damaged. It knows what was paid for, from the copy. Without that, it says that this
    month's count is lost, and keeps saying so: from 0, a whole month's searches would be allowed again."""
    try:
        paid = json.loads(_read_steadily(_paid_copy(path)))
        if _owned(paid):
            return paid
    except (FileNotFoundError, ValueError):
        pass
    return {LOST: dt.datetime.now().astimezone().strftime("%Y-%m")}


def _read(path):
    """(the state in this file, None), or (a new one, its bytes) when it is damaged: cut off, or full of something else."""
    try:
        raw = _read_steadily(path)
    except FileNotFoundError:
        return {}, None
    try:
        state = json.loads(raw.decode("utf-8"))
        if isinstance(state, dict):
            return state, None
    except ValueError:  # not JSON, or not text
        pass
    return _start_over(path), raw


def latest_state(path=None):
    """The state for somebody who owns the lock and will save over it. A damaged file is copied first, once for each
    content, so that what can still be read in it isn't lost. Raises when it can't be copied: then nobody saves."""
    path = path or STATE_PATH
    state, damaged = _read(path)
    if damaged is not None:
        copy = path.with_name(f"{path.stem}.damaged-{hashlib.sha256(damaged).hexdigest()[:12]}.json")
        if not copy.exists():
            tmp = copy.with_suffix(f".{secrets.token_hex(4)}.tmp")
            try:
                tmp.write_bytes(damaged)
                replace_file(tmp, copy)
            finally:
                tmp.unlink(missing_ok=True)
            log.warning("%s is damaged, so Pathfinder starts a new one. The old one is kept as %s.", path.name, copy.name)
    return state


def _save_state(state):
    """Save the state, for whoever owns it and may have changed what was paid for. The copy goes first, so that it never
    has less."""
    paid, copy = _what_was_paid(state), _paid_copy(STATE_PATH)
    try:
        same = json.loads(_read_steadily(copy)) == paid
    except (OSError, ValueError):
        same = False
    if not same:
        copy.parent.mkdir(exist_ok=True)
        save_json(copy, paid)
    save_json(STATE_PATH, _forget_done(state))


def saved_state(path=None):
    """The state as the next owner will find it: the file, with what waits. Reads only, and needs no lock."""
    path = path or STATE_PATH
    waiting = _waiting(path)  # before the state: put in meanwhile, it is in the state too, and marked as done
    return _with_waiting(_read(path)[0], waiting)[0]


def put_in_what_waits():
    """Owning the lock, save what waits into the state, before the owner reads it. Killed after the save and before
    the files are deleted, the next owner knows from waiting_done that they are in."""
    waiting = _waiting(STATE_PATH)
    if not waiting:
        return
    state, new = _with_waiting(latest_state(), waiting)
    there = {name: m for name, m in (state.get(COUNTED) or {}).items() if _waiting_file(name).exists()}
    if there != (state.get(COUNTED) or {}):
        state, new = {**state, COUNTED: there}, True
    if new:
        _save_state(state)
        if kept := [w[2]["kind"] for w in waiting if w[2]["kind"] != "count"]:
            log.info("Saved what waited for another Pathfinder: %s.", ", ".join(kept))
    _delete(file for _, file, entry in waiting if entry["kind"] != "count" or entry.get("done") or _left_behind(file))


def _left_behind(file):
    try:
        return time.time() - file.stat().st_mtime > LEFT_BEHIND
    except OSError:
        return False


def _waiting_file(name):
    return STATE_PATH.with_name(f"{STATE_PATH.stem}.waiting-{name}.json")


def _new_waiting_file():
    return _waiting_file(f"{time.time_ns():020d}-{secrets.token_hex(4)}")


def _delete(files):
    for file in files:
        try:
            file.unlink(missing_ok=True)
        except OSError as exc:  # open in another program; marked as done, so it does no harm
            log.debug("Couldn't delete %s: %s", file.name, exc)


def keep_for_later(kind, **entry):
    """Keep something that can't be done again until somebody owns the lock. Raises when even that can't be saved."""
    file = _new_waiting_file()
    save_json(file, {"kind": kind, **entry})
    log.warning("The saved state is busy. Kept this %s in %s; it goes in with the next save.",
                "run" if kind == "run" else kind, file.name)
    return file


def keep_counts(state, latest):
    """Paid requests are counted while a run works from the numbers it loaded. latest has all of them, so what the run
    knows never lowers a count."""
    for section, field in COUNTS.items():
        on_disk = (latest.get(section) or {}).get(field) or {}
        if on_disk:
            mine = (state.get(section) or {}).get(field) or {}
            # Old months of searches that the run let go of stay gone.
            kept = {m: n for m, n in on_disk.items() if section == "hunter" or m >= min(mine, default="")}
            state[section] = {**(state.get(section) or {}), field: {**mine, **{m: max(n, mine.get(m, 0)) for m, n in kept.items()}}}


def save_state(cfg, state, since):
    """Save the state. since = when this process loaded it: Status, Notes and Outreach edited in
    the app after that are kept (and copied into state, so the tracker shows them)."""
    since = since.isoformat() if hasattr(since, "isoformat") else since
    jobs = state.get("jobs") or {}
    db = connect(cfg)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            newer = {r["key"]: json.loads(r["data"]) for r in db.execute(
                "SELECT key, data FROM jobs WHERE edited IS NOT NULL AND edited > ?", (since,))}
            for key, mine in newer.items():
                if key in jobs:
                    jobs[key].update({f: mine[f] for f in USER_FIELDS if f in mine})
                    # An edit can clear a timestamp. Absence in the newer row wins for those fields;
                    # fit and tailoring stay when this row simply never had them.
                    for field in ("applied", "application_recorded", "outreach_sent", "status_changed"):
                        if field not in mine:
                            jobs[key].pop(field, None)
            db.executemany(
                "INSERT INTO jobs (key, data) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET data=excluded.data",
                [(k, json.dumps(j, default=str)) for k, j in jobs.items()])
            gone = [k for (k,) in db.execute("SELECT key FROM jobs") if k not in jobs and k not in newer]
            db.executemany("DELETE FROM jobs WHERE key=?", [(k,) for k in gone])
    finally:
        db.close()
    mine = {"state": {k: v for k, v in state.items() if k != "jobs"}}
    try:
        with STATE_EDIT_LOCK:
            _save_state(_put_in_run(latest_state(), mine))
    except (Busy, OSError) as exc:
        if not isinstance(exc, Busy):
            log.warning("Couldn't save the run state: %s", exc)
        # This run was built on what waited when it started, so its file stands for those too.
        built_on = [w for w in _waiting(STATE_PATH) if w[0] in (state.get(DONE) or ())]
        keep_for_later("run", **mine)
        _delete(w[1] for w in built_on)


class Meter:
    """Counts paid requests while they are made, in a file that waits beside the state and that only this meter writes.
    So counting needs no lock, a process that is killed a moment later has counted them, and two that pay at the same
    time add up. Several threads can use it."""

    def __init__(self, section):
        self.section, self.months, self.file = section, {}, None
        self._lock = threading.Lock()

    def _note(self, **done):
        self.file = self.file or _new_waiting_file()
        save_json(self.file, {"kind": "count", "section": self.section, "months": self.months, **done})

    def add(self, month, n=1, *, before_sending=False):
        """Raises OSError when it can't be noted, and then nothing more may be paid for. What is paid for already stays
        in the count, and close() tries again. before_sending: nothing is paid yet, so then it doesn't count."""
        with self._lock:
            was = dict(self.months)
            self.months[month] = round(self.months.get(month, 0) + n, 1)
            try:
                self._note()
            except OSError:
                if before_sending:
                    self.months = was
                raise

    def reserve(self, month, n, limit):
        """Count n before it is paid for, if the month's limit has room. Returns whether it has.
        It is counted first and the newest total is looked at after that. So two processes that ask for the last one
        at the same moment may both be refused, but never both get it. Raises OSError when it can't be noted, or when
        somebody else's count can't be read: then nobody knows what is left."""
        self.add(month, n, before_sending=True)
        fits = False
        try:
            fits = self._used(month) <= limit
        finally:
            if not fits:
                self.take_back(month, n)
        return fits

    def _used(self, month):
        waiting = _waiting(STATE_PATH, all_of_it=True)
        try:
            state = _read(STATE_PATH)[0]
        except OSError as exc:
            raise CountUnknown(f"{STATE_PATH.name} can't be read right now") from exc
        if not _owned({k: state[k] for k in (*COUNTS, COUNTED, LOST) if k in state}):
            raise CountUnknown(f"{STATE_PATH.name} is damaged")
        if state.get(LOST) == month:
            raise CountUnknown("it was lost with a damaged file. Searches and lookups that cost something start again "
                               "next month")
        return _with_waiting(state, waiting)[0].get(self.section, {}).get(COUNTS[self.section], {}).get(month, 0)

    def take_back(self, month, n):
        """It certainly cost nothing. When that can't be noted, it stays counted."""
        with contextlib.suppress(OSError):
            self.add(month, -n)

    def close(self):
        """No more will come. Puts it in the state now, if that can be owned. If not, it waits like a run does."""
        with self._lock:
            if not self.months:
                return
            self._note(done=True)
        with contextlib.suppress(Busy, OSError), STATE_EDIT_LOCK:
            pass


def add_found(cfg, jobs):
    """Matches found while a run is still going, saved so the app can show them. Never touches a job
    that's already there. The run's own save at the end keeps any edits you make to them meanwhile."""
    db = connect(cfg)
    try:
        with db:
            db.executemany("INSERT OR IGNORE INTO jobs (key, data) VALUES (?, ?)",
                           [(k, json.dumps(j, default=str)) for k, j in jobs.items()])
    finally:
        db.close()


def is_application(job):
    status = job.get("status") or "New"
    return status in APPLICATION_STATUSES or (status != "New" and bool(job.get("applied") or job.get("application_recorded")))


UNDO_FIELDS = {
    "status": ("status", "status_changed", "applied", "application_recorded"),
    "outreach": ("outreach", "outreach_sent"),
}


class JobEditConflict(ValueError):
    pass


def _edit_snapshot(job, group):
    values = {k: job.get(k) for k in UNDO_FIELDS[group]}
    values[group] = values[group] or ("New" if group == "status" else "")
    return values


def _undo_job_edit(job, undo):
    if not isinstance(undo, dict) or undo.get("group") not in tuple(UNDO_FIELDS):
        raise ValueError("Invalid job undo.")
    group = undo["group"]
    before, after = undo.get("before"), undo.get("after")
    if any(not isinstance(snapshot, dict) or snapshot.keys() != set(UNDO_FIELDS[group])
           for snapshot in (before, after)):
        raise ValueError("Invalid job undo.")
    allowed = STATUSES if group == "status" else ("", *OUTREACH)
    if before[group] not in allowed or any(
        type(before[k]) not in ((bool, type(None)) if k == "application_recorded" else (str, int, float, type(None)))
        for k in UNDO_FIELDS[group] if k != group
    ):
        raise ValueError("Invalid job undo.")
    if _edit_snapshot(job, group) != after:
        raise JobEditConflict("This job has changed since that edit; nothing was undone.")
    for k, value in before.items():
        if value is None:
            job.pop(k, None)
        else:
            job[k] = value


def _set_applied_date(job, value):
    """The date you applied, for applications made outside Pathfinder. Follow-ups count from it."""
    when = parse_date(value)
    if when is None:
        raise ValueError("Applied date must be a date like 2026-12-14.")
    if len(str(value).strip()) == 10:  # a plain date: noon UTC keeps the day the same in every time zone nearby
        when = when.replace(hour=12)
    now = dt.datetime.now(dt.timezone.utc)
    if when > now + dt.timedelta(days=1):
        raise ValueError("Applied date cannot be in the future.")
    if not is_application(job):
        raise ValueError("Mark the job applied before changing its date.")
    found = parse_date(job.get("found"))
    if found and when < found - dt.timedelta(days=60):
        raise ValueError("Applied date is more than 60 days before Pathfinder found this job.")
    job["applied"] = when.isoformat()
    changed = parse_date(job.get("status_changed"))
    if job.get("status") == "Applied" and (changed is None or changed > when):
        job["status_changed"] = when.isoformat()  # the follow-up clock starts from the real date


def edit_job(cfg, key, changes, *, undo=None, capture=None):
    """The app's edit of one job: status, notes and outreach. Returns the job."""
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    db = connect(cfg)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT data FROM jobs WHERE key=?", (key,)).fetchone()
            if not row:
                raise KeyError(key)
            job = json.loads(row["data"])
            group = next((k for k in UNDO_FIELDS if k in changes), None) or ("status" if "applied" in changes else None)
            before = _edit_snapshot(job, group) if capture is not None and group else None
            if undo is not None:
                _undo_job_edit(job, undo)
            if "status" in changes:
                status = changes["status"]
                old_status = job.get("status") or "New"
                if status not in STATUSES:
                    raise ValueError(f"Status must be one of {', '.join(STATUSES)}")
                if status == "Interested" and is_application(job):
                    raise ValueError("This job already has an application. Move it back to review instead.")
                if status == "New":
                    job.pop("applied", None)  # resetting an application returns it to matches
                    job.pop("application_recorded", None)
                elif status in APPLICATION_STATUSES and not is_application(job):
                    job["applied"] = now  # first recorded transition, including a direct move to a later stage
                elif status == "Skipped" and old_status in APPLICATION_STATUSES and not job.get("applied"):
                    job["application_recorded"] = True  # known legacy application, but its date is unknown
                if status != old_status:
                    job["status_changed"] = now
                job["status"] = status
            if "applied" in changes:
                _set_applied_date(job, changes["applied"])
            if "notes" in changes:
                job["notes"] = str(changes["notes"] or "")[:5000]
            if "outreach" in changes:
                value = changes["outreach"] or ""
                if value and value not in OUTREACH:
                    raise ValueError(f"Outreach must be empty or one of {', '.join(OUTREACH)}")
                if value == "Sent" and job.get("outreach") != "Sent" and not job.get("outreach_sent"):
                    job["outreach_sent"] = now  # starts the follow-up clock
                job["outreach"] = value
            if before is not None and before != (after := _edit_snapshot(job, group)):
                capture.update(group=group, before=before, after=after)
            db.execute("UPDATE jobs SET data=?, edited=? WHERE key=?", (json.dumps(job, default=str), now, key))
        return job
    finally:
        db.close()


# ----------------------------------------------------------------- run history
def start_run_record(cfg, label, source, started=None):
    started = started or dt.datetime.now(dt.timezone.utc)
    db = connect(cfg)
    try:
        with db:
            cur = db.execute("INSERT INTO runs (started, label, source, status) VALUES (?, ?, ?, 'running')",
                             (started.isoformat(), label, source))
            return cur.lastrowid
    finally:
        db.close()


def finish_run_record(cfg, run_id, status, summary, finished=None):
    finished = finished or dt.datetime.now(dt.timezone.utc)
    db = connect(cfg)
    try:
        with db:
            db.execute("UPDATE runs SET finished=?, status=?, summary=? WHERE id=?",
                       (finished.isoformat(), status, json.dumps(summary, default=str), run_id))
            db.execute("DELETE FROM runs WHERE id <= (SELECT MAX(id) - 200 FROM runs)")  # keep the last 200
    finally:
        db.close()


def run_history(cfg, limit=50):
    db = connect(cfg)
    try:
        return [{**dict(r), "summary": json.loads(r["summary"] or "{}")}
                for r in db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]
    finally:
        db.close()


def update_job(cfg, key, fields):
    """Set fields on one tracked job (used by the Outreach screen). Counts as an app edit, so a run
    that is going keeps it."""
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    db = connect(cfg)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT data FROM jobs WHERE key=?", (key,)).fetchone()
            if not row:
                raise KeyError(key)
            job = {**json.loads(row["data"]), **fields}
            db.execute("UPDATE jobs SET data=?, edited=? WHERE key=?", (json.dumps(job, default=str), now, key))
        return job
    finally:
        db.close()


def add_job(cfg, key, job):
    """Put one job in your tracker from the app (a Close match you chose). Counts as an app edit, so a
    run that is going keeps it. Returns False if it's already there."""
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    db = connect(cfg)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM jobs WHERE key=?", (key,)).fetchone():
                return False
            db.execute("INSERT INTO jobs (key, data, edited) VALUES (?, ?, ?)", (key, json.dumps(job, default=str), now))
        return True
    finally:
        db.close()


# ----------------------------------------------------------------- queued company edits
def queue_company_edit(cfg, company, fields):
    db = connect(cfg)
    try:
        with db:
            return db.execute("INSERT INTO company_edits (company, fields, at) VALUES (?, ?, ?)",
                              (company, json.dumps(fields), dt.datetime.now(dt.timezone.utc).isoformat())).lastrowid
    finally:
        db.close()


def pending_company_edits(cfg):
    db = connect(cfg)
    try:
        return [(r["id"], r["company"], json.loads(r["fields"]))
                for r in db.execute("SELECT id, company, fields FROM company_edits ORDER BY id")]
    finally:
        db.close()


def apply_company_edit(row, fields):
    """Change one companies.csv row. A new board, slug or careers page is checked fresh."""
    before = (row.get("board"), row.get("slug"), row.get("careers_url"))
    for k, v in fields.items():
        if k in ("enabled", "allow_public"):
            row[k] = "yes" if v in (True, "yes", "true", 1) else "no"
        else:
            row[k] = str(v if v is not None else "").strip()
    if (row.get("board"), row.get("slug"), row.get("careers_url")) != before:
        row.update(status="", verified="", link_set_by="you")  # an update of the shared list leaves it alone (config.py)
        # Consent belongs to one specific site and must never follow a changed URL. It stays only
        # when you gave it for the new address in the same save.
        if not (row.get("careers_url") != before[2] and "careers_url" in fields and "allow_public" in fields):
            row.pop("allow_public", None)


def commit_company_rows(cfg, rows, *, dirty=False, before=None, note=None):
    """Save the company list with the edits that are queued for it, with the run lock held. Returns (saved, edits):
    saved is False when the list needed saving and couldn't be, edits are the queued ones that went in with it.

    before: the snapshot that rows were loaded as (company_changes.py). What another program changed in the list since
    then is taken into rows first, and before becomes the list as it was found. Without it, rows replace the list.
    note(file): save what the run changed, before the list is replaced (companies.save_company_rows, prepared).

    An edit queued during the write or whose company was removed stays pending. Replaying a
    snapshot after a crash between replace and acknowledgement is safe: edits assign fields.
    """
    queued = pending_company_edits(cfg)
    listed = {r["company"] for r in rows if r.get("region") != "From config file"}
    if not dirty and not any(company in listed for _, company, _ in queued):
        return True, []
    if before is not None and companies_path(cfg).exists():
        try:
            now = load_company_rows({**cfg, "companies": []})
            take_in(rows, before, now)
            before.clear()  # so that what you added yourself never counts as a change of this run
            before.update(snapshot(now))
        except (OSError, ValueError, csv.Error) as exc:  # open in another program, or half written
            log.warning("Couldn't read %s before saving it (%s).", companies_path(cfg).name, exc.__class__.__name__)
            return False, []
    # What the run changed, without your queued edits: those have a queue of their own.
    note = partial(note, made_by_run(before, rows)) if note and before is not None else None
    by_name = {r["company"]: r for r in rows if r.get("region") != "From config file"}
    applied = []
    for edit_id, company, fields in queued:
        if company not in by_name:
            continue
        apply_company_edit(by_name[company], fields)
        applied.append(edit_id)
    if not save_company_rows(cfg, rows, **({"prepared": note} if note else {})):
        return False, []
    if applied:
        db = connect(cfg)
        try:
            with db:
                db.executemany("DELETE FROM company_edits WHERE id = ?", ((edit_id,) for edit_id in applied))
        finally:
            db.close()
        log.info("Saved %d pending company edit%s.", len(applied), "" if len(applied) == 1 else "s")
    return True, applied


def save_company_rows_with_edits(cfg, rows, *, dirty=False):
    """Save the list, and return only the queued edits that a successful CSV replacement included."""
    return commit_company_rows(cfg, rows, dirty=dirty)[1]


# What finding companies writes in the run state. Saved together with the company list, before the boards are read:
# a run that is killed while it reads has still counted its searches, and doesn't pay for the same ones again.
DISCOVERY_FIELDS = ("search", "explore", "career_page_lookups", "missing_boards", "open_list_checked", "open_list_retry",
                    "site_candidates", "site_candidates_limited", "additional_sources", WAITING)


def save_discovery(state, *, or_keep=True):
    """Save just those fields, and leave the rest of the file as the last finished run saved it. Returns whether they
    are in it. or_keep: when they can't be, keep them for the next owner."""
    entry = {"fields": {f: state[f] for f in DISCOVERY_FIELDS if f in state},
             "gone": [f for f in DISCOVERY_FIELDS if f not in state]}
    try:
        with STATE_EDIT_LOCK:
            _save_state(_put_in_fields(latest_state(), entry))
        return True
    except (Busy, OSError):
        if or_keep:
            keep_for_later("fields", **entry)  # the searches are paid for, and the run goes on
        return False


__all__ = [n for n in list(globals()) if not n.startswith("__")]
