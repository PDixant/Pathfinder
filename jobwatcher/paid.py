"""What was paid for: web searches and Hunter credits. Each is counted here before its request is sent.

One small SQLite file, .app_window/paid.db, that only this module opens. Checking the month's limit and counting is one
transaction, so several processes can't go over it together, and one that is killed has counted what it sent. A count
that can't be known is never taken for 0: then nothing more is paid for in that month.

The run state (job_watcher_state.json) has a copy of the counts, saved before each request is sent (tracked.count_paid)
and with everything else. Older versions count there, and go on from it. It can be behind while the state is busy, so
docs/GUIDE.md says what to check before going back to one. Nothing else reads the copy, except when this
file has to be made, or to see that it is older than the copy."""
from __future__ import annotations

import contextlib
import secrets
import sqlite3
import sys
import time

from . import base
from .base import RunLock, dt, json, log, re, read_steadily

FIELDS = {"search": "queries_by_month", "hunter": "credits_by_month"}  # where the run state has them
COPIED = "paid_copied"  # in the run state: the counts that were copied there. More than that, an older version paid for
ASKED = "asked"  # and in that: the same with what was taken back. It only ever grows, so less in paid.db says that it is an old one
UNKNOWN = 1_000_000  # the copy of a count that was lost. An older version pays for nothing then
PATIENCE = 10.0  # seconds to wait for another process
_MONTH = "month GLOB '20[0-9][0-9]-[01][0-9]' AND substr(month, 6) BETWEEN '01' AND '12'"
TABLES = {
    "paid": "CREATE TABLE paid (id TEXT PRIMARY KEY NOT NULL, service TEXT NOT NULL CHECK (service IN ('search', 'hunter')), "
            f"month TEXT NOT NULL CHECK ({_MONTH}), amount REAL NOT NULL CHECK (typeof(amount) = 'real' AND amount > 0 AND amount < {UNKNOWN}), "
            "free INTEGER NOT NULL DEFAULT 0 CHECK (free IN (0, 1)))",  # free: taken back
    "lost": f"CREATE TABLE lost (month TEXT PRIMARY KEY NOT NULL CHECK ({_MONTH}))",
}


class CountUnknown(OSError):
    """What was paid for this month isn't known, so nothing more may be paid for. The message says why."""


def this_month():
    return dt.datetime.now().astimezone().strftime("%Y-%m")


def _file():
    return base.STATE_PATH.parent / ".app_window" / "paid.db"


def counts(value):
    """{month: amount above 0}, or None when it isn't that."""
    if not isinstance(value, dict) or not all(
            isinstance(month, str) and re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month) and isinstance(n, (int, float))
            and not isinstance(n, bool) and 0 <= n < 1e9 for month, n in value.items()):
        return None
    return {month: float(n) for month, n in value.items() if n}


def _part(state, service):
    """What the run state has about it. {} when that is something else."""
    part = state.get(service)
    return part if isinstance(part, dict) else {}


def _in_state(state):
    """(the counts in this state, those that were copied there, and with what was taken back), or None when one of them
    isn't a count."""
    copied = state.get(COPIED, {})
    asked = copied.get(ASKED, {}) if isinstance(copied, dict) else None
    if not isinstance(asked, dict) or not all(isinstance(state.get(s) or {}, dict) for s in FIELDS):
        return None
    out = ({s: counts(_part(state, s).get(field) or {}) for s, field in FIELDS.items()},
           *({s: counts(part.get(s) or {}) for s in FIELDS} for part in (copied, asked)))
    return None if any(None in part.values() for part in out) else out


def _state_file():
    """The run state on the disk. None: it is damaged, or it is missing and something beside it says that there was one
    (a damaged copy, or a run that waits with counts in it)."""
    path = base.STATE_PATH
    try:
        state = json.loads(read_steadily(path).decode("utf-8"))
        return state if isinstance(state, dict) else None
    except ValueError:
        return None
    except FileNotFoundError:
        was_there = any(path.parent.glob(f"{path.stem}.damaged-*.json")) or any(
            f'"{name}"'.encode() in read_steadily(f) for f in path.parent.glob(f"{path.stem}.waiting-*.json")
            for name in (COPIED, *FIELDS.values()))
        return None if was_there else {}


def _marker():
    """A file that is there from the first paid.db on."""
    return _file().with_suffix(".made")


def _was_counted_before(state):
    """Whether there was a paid.db, or a count that can't be read: when there is no paid.db now, this month's is lost.
    The last line is for what only drafts of this had (pull request 258). Nobody ever got those, so they aren't read."""
    return (state is None or COPIED in state or _in_state(state) is None or _marker().exists()
            or "paid_counts_lost" in state or _file().with_name("paid-counts.json").exists() or any(
                kind in read_steadily(f) for kind in (b'"kind": "count"', b'"kind": "credits"')
                for f in base.STATE_PATH.parent.glob(f"{base.STATE_PATH.stem}.waiting-*.json")))


def _update_on_trial():
    """Whether the packaged app was just updated and hasn't confirmed yet that it works with your data. When it ends with
    an error before that, the version before is put back by itself (packaged.py), and nobody can check first whether that
    one knows the count. It takes a moment after the app opens."""
    if not getattr(sys, "frozen", False):
        return False
    try:
        plan = json.loads(read_steadily(_file().with_name("packaged-update.json")).decode("utf-8"))
    except (FileNotFoundError, ValueError):
        return False
    except OSError:
        return True  # it is there, and can't be read right now
    return isinstance(plan, dict) and plan.get("state") in ("swapping", "installing", "installed")


def _healthy(db):
    """Whether this is the file that this module makes, whole. Also false for an empty one."""
    made = dict(db.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"))
    return made == TABLES and [tuple(r) for r in db.execute("PRAGMA quick_check")] == [("ok",)]


def _connect(path):
    return sqlite3.connect(path, timeout=PATIENCE, isolation_level=None)


def _open(make=lambda: True):
    """The open database. Made when there is none, and made again when it is damaged: the old one is kept beside it, and
    this month's count is lost. None when make() says not to."""
    path = _file()
    try:
        if path.exists():
            db = _connect(path)
            with contextlib.suppress(sqlite3.DatabaseError):
                try:
                    if _healthy(db):
                        return db
                except sqlite3.OperationalError:  # locked, or the disk doesn't answer: says nothing about what is in it
                    db.close()
                    raise OSError("it can't be read right now") from None
            db.close()
        if not make():
            return None
        path.parent.mkdir(exist_ok=True)
        lock = RunLock(path.with_suffix(".lock"))
        until = time.monotonic() + PATIENCE
        while not lock.acquire():
            if time.monotonic() > until:
                raise OSError("another Pathfinder is working on it")
            time.sleep(0.02)
        try:
            return _make(path)
        finally:
            lock.release()
    except (OSError, sqlite3.Error) as exc:
        raise CountUnknown(f"{path.name}: {exc}") from exc


def _make(path):
    if path.exists():
        db = _connect(path)
        with contextlib.suppress(sqlite3.DatabaseError):
            if _healthy(db):
                return db  # another process was faster
        empty = not path.stat().st_size
        db.close()
        if not empty:
            _marker().touch()  # first, so that a process that ends here leaves a sign
            aside = path.with_name(f"{path.stem}.damaged-{time.time_ns()}.db")
            path.replace(aside)
            log.warning("%s was damaged, so Pathfinder can't know what was paid for this month. The old one is kept as %s.",
                        path.name, aside.name)
        path.with_name(path.name + "-journal").unlink(missing_ok=True)  # of the old one
    state = _state_file()
    known, lost = _in_state(state or {}), _was_counted_before(state)
    db = _connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        for sql in TABLES.values():
            db.execute(sql)
        for service, months in (known[0] if known else {}).items():
            for month, n in months.items():
                _add(db, f"state:{service}:{month}", service, month, n)
        if lost:
            _lose(db, this_month())
        db.execute("COMMIT")
        _marker().touch()
    except BaseException:
        db.close()
        raise
    return db


def _lose(db, month):
    db.execute("INSERT OR IGNORE INTO lost VALUES (?)", (month,))


def _add(db, name, service, month, n):
    """Count what was paid for somewhere else, once under this name."""
    if n >= UNKNOWN:
        return _lose(db, month)
    db.execute("INSERT INTO paid VALUES (?, ?, ?, ?, 0) ON CONFLICT (id) DO UPDATE SET amount = max(amount, excluded.amount)",
               (name, service, month, n))


def _compare(db):
    """With the copy in the run state. An older version counts there: take over what is more than the copy, once for each
    copy. And when the copy has seen more than this file, this is an old one that somebody put back."""
    state = _state_file() or {}
    known = _in_state(state)
    if not known:
        return
    found, copied, asked = known
    if COPIED not in state:  # a state that was there before this file, or one that an older version started over
        copied = _totals(db)
    for service in FIELDS:
        for month, n in found[service].items():
            if n > (had := float(copied[service].get(month, 0))):
                _add(db, f"older:{service}:{month}:{had}", service, month, round(n - had, 1))
        here = _totals(db, taken_back=True)[service]
        for month, n in asked[service].items():
            if n > here.get(month, 0):
                _lose(db, month)


def _totals(db, taken_back=False):
    out = {service: {} for service in FIELDS}
    for service, month, n in db.execute("SELECT service, month, sum(amount) FROM paid WHERE free <= ? GROUP BY service, month "
                                        "ORDER BY month", (int(taken_back),)):
        out[service][month] = _whole(n)
    return out


def _whole(n):
    """Hunter charges half a credit for some things. The others stay whole numbers."""
    return int(n) if n == int(n) else round(n, 1)


def reserve(service, amount, limit):
    """Count this before it is sent, in the month that it is now. Returns what take_back needs, or None when the month's
    limit has no room for it. Raises CountUnknown when that can't be known or written down."""
    if _update_on_trial():
        raise CountUnknown("this version is new and has to open your data once before it pays for anything. Open Pathfinder")
    db = _open()
    try:
        db.execute("BEGIN IMMEDIATE")
        month = this_month()
        _compare(db)
        if db.execute("SELECT 1 FROM lost WHERE month = ?", (month,)).fetchone():
            db.execute("COMMIT")
            raise CountUnknown("the count was lost with a damaged or missing file. Paid requests start again next month")
        mine = None
        if _totals(db)[service].get(month, 0) + amount <= float(limit):
            mine = secrets.token_hex(8)
            db.execute("INSERT INTO paid VALUES (?, ?, ?, ?, 0)", (mine, service, month, float(amount)))
        db.execute("COMMIT")
        return mine
    except CountUnknown:
        raise
    except (OSError, sqlite3.Error) as exc:  # of this file, or the run state can't be read right now
        raise CountUnknown(f"{_file().name}: {exc}") from exc
    finally:
        db.close()


def take_back(mine):
    """It certainly cost nothing. When that can't be written down, it stays counted."""
    try:
        with contextlib.closing(_open()) as db:
            db.execute("UPDATE paid SET free = 1 WHERE id = ?", (mine,))
    except (OSError, sqlite3.Error) as exc:
        log.debug("A free request stays counted: %s", exc)


def used(service, month=None):
    """What was paid for in this month, as far as it is known. For the screens; only reserve decides."""
    month = month or this_month()
    try:
        db = _open(make=lambda: False)
        if db:
            with contextlib.closing(db):
                return _totals(db)[service].get(month, 0)
        known = _in_state(_state_file() or {})  # nothing was counted here yet
    except (OSError, sqlite3.Error):
        return 0
    n = known[0][service].get(month, 0) if known else 0
    return _whole(n) if n < UNKNOWN else 0


def copy_into(state):
    """The state that is about to be saved, with a copy of the counts. Everybody who saves the state calls this, because
    the state on the disk can be the only sign of a count that was lost: a new paid.db notes that first. When that can't
    be opened right now, the copy stays as it is on the disk, or says that the count is unknown. So this stops nobody from
    saving, unless the state on the disk can't be read: then nobody replaces it."""
    totals = None
    try:
        db = _open(make=lambda: _was_counted_before(_state_file()))
        if db:
            with contextlib.closing(db):
                db.execute("BEGIN IMMEDIATE")
                _compare(db)
                totals = _totals(db)
                copied = {**totals, ASKED: _totals(db, taken_back=True)}
                for (month,) in db.execute("SELECT month FROM lost ORDER BY month"):
                    for months in totals.values():
                        months[month] = UNKNOWN
                db.execute("COMMIT")
            totals["search"] = dict(sorted(totals["search"].items())[-3:])  # a few months of history are enough
    except (OSError, sqlite3.Error) as exc:
        log.warning("Couldn't read what was paid for: %s", exc)
        totals = None
    if totals is None:
        disk = _state_file()
        if disk is None or _in_state(disk) is None or "paid_counts_lost" in disk:
            totals = {s: {this_month(): UNKNOWN} for s in FIELDS}
            copied = {**totals, ASKED: {}}
        else:
            totals, copied = {s: _part(disk, s).get(f) for s, f in FIELDS.items()}, disk.get(COPIED)
    state = {k: v for k, v in state.items() if k != COPIED}
    for service, field in FIELDS.items():
        # Also when it is nothing: a number that stays from before looks like something that an older version paid for.
        part = {k: v for k, v in _part(state, service).items() if k != field}
        if totals[service]:
            part[field] = totals[service]
        if part or service in state:
            state[service] = part
    return state if copied is None else {**state, COPIED: copied}
