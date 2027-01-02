"""What a run changed in the company list, kept apart from the list itself.

The list (my_companies.csv) is yours: you can have it open or change it in another program while a run is going. So a
run never writes back the copy that it started with. It works out what it changed itself, and puts only that into the
list as it is now. When the list can't be saved, the changes wait in the run state and go in with the next run.
Without that, a company was found, marked as known, never saved, and never found again.

No files and no network here. runner.py loads and saves."""
from __future__ import annotations

import hashlib
import os
import re

from .base import norm_name
from .boards import FETCHERS, board_key
from .companies import is_enabled

WAITING = "company_changes_waiting"  # in the run state, only while there are any
FROM_CONFIG = "From config file"  # these live in the settings, not in the list
LINKS = ("board", "slug", "careers_url")
# Worked out again by every run, so not worth keeping for the next one.
WORKED_OUT = frozenset(("score", "tier", "status", "verified"))


def _by_name(rows):
    """{(company, which one of that name): row}, for the rows that are in the list."""
    out, seen = {}, {}
    for r in rows:
        if r.get("region") != FROM_CONFIG:
            name = r["company"]
            seen[name] = seen.get(name, 0) + 1
            out[name, seen[name]] = r
    return out


def snapshot(rows):
    """The list as it is now, to compare with later."""
    return {key: dict(r) for key, r in _by_name(rows).items()}


def _differences(before, now, skip=()):
    return [f for f in dict.fromkeys((*before, *now))
            if f not in skip and not f.startswith("_pipeline_") and (before.get(f) or "") != (now.get(f) or "")]


def made_by_run(before, rows):
    """{"added": [row], "changed": [{company, was, now}]} since the snapshot, or {} when nothing was."""
    added, changed = [], []
    for key, r in _by_name(rows).items():
        old = before.get(key)
        if old is None:
            added.append({k: v for k, v in r.items() if not k.startswith("_pipeline_") and v not in (None, "")})
        elif fields := _differences(old, r, WORKED_OUT):
            changed.append({"company": key[0], "was": {f: old.get(f) or "" for f in (*fields, *LINKS)},
                            "now": {f: r.get(f) or "" for f in fields}})
    return {k: v for k, v in (("added", added), ("changed", changed)) if v}


def names(waiting):
    """Companies with changes that wait to be saved."""
    return [r["company"] for r in (waiting or {}).get("added", ())] + [
        c["company"] for c in (waiting or {}).get("changed", ())]


def replacement(waiting, path):
    """The file with the new list that a run noted together with these changes, or None.
    Only a name that companies.save_company_rows makes, and only for this list: nothing else is ever looked for or
    deleted, whatever it's called. Windows doesn't tell Jobs.csv from jobs.csv, so this doesn't either, there."""
    name, noted = (waiting.get("saving"), waiting.get("list")) if isinstance(waiting, dict) else (None, None)
    same = os.path.normcase
    if isinstance(name, str) and isinstance(noted, str) and same(noted) == same(str(path)) \
            and re.fullmatch(re.escape(same(path.stem)) + r"\.[0-9a-f]{8}\.saving\.csv", same(name)):
        return path.with_name(name)
    return None


def checksum(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def left_behind(waiting, path):
    """That file, when it is still there just as the run wrote it, or None. Its name alone doesn't make it ours."""
    file = replacement(waiting, path)
    try:
        return file if file is not None and checksum(file) == waiting.get("sum") else None
    except OSError:  # gone, or open in another program
        return None


def went_in(waiting, path):
    """Whether the list was replaced with these changes in it, by a run that ended before it could save that it did.
    The new list takes the old one's place in one step, which uses up its file. Gone means that it did. Then whatever
    you did to the list since, like removing a company that was just added, isn't undone."""
    file = replacement(waiting, path)
    return file is not None and not file.exists()


def put_back(rows, waiting, *, review=False):
    """Make the changes that waited, in rows. What you did to the list since then counts more: a company that is there
    by now isn't added twice, and a link that you changed stays. review: added companies wait for your yes.
    Doing it again changes nothing. Returns the companies that it changed."""
    waiting = waiting if isinstance(waiting, dict) else {}
    boards = {board_key(r["board"], r["slug"]) for r in rows
              if r.get("slug") and (r.get("board") or "").lower() in FETCHERS}
    taken, done = {norm_name(r["company"]) for r in rows}, []
    for r in waiting.get("added") or ():
        if not isinstance(r, dict) or not r.get("company") or norm_name(r["company"]) in taken \
                or (r.get("slug") and board_key(r.get("board"), r["slug"]) in boards):
            continue
        row = {k: str(v) for k, v in r.items()}
        if review and is_enabled(row):
            row["enabled"] = "no"
        rows.append(row)
        taken.add(norm_name(row["company"]))
        if row.get("slug"):
            boards.add(board_key(row.get("board"), row["slug"]))
        done.append(row["company"])
    listed = _by_name(rows)
    for change in waiting.get("changed") or ():
        row = listed.get((change.get("company"), 1))
        was, now = change.get("was") or {}, change.get("now") or {}
        if row is None or any((row.get(f) or "") != was.get(f, "") for f in LINKS):
            continue
        fresh = {f: v for f, v in now.items() if (row.get(f) or "") == was.get(f, "") != v}
        if not fresh:
            continue
        row.update(fresh)
        if any(f in LINKS for f in fresh):
            row.update(status="", verified="")
        done.append(row["company"])
    return done


def take_in(rows, before, now):
    """Bring what somebody else changed in the list since the snapshot (now: the list as it is) into rows, in place.
    Theirs counts more than what the run did to the same field. Returns whether there was anything."""
    theirs, mine, changed = _by_name(now), _by_name(rows), False
    gone = {id(mine[key]) for key in before if key not in theirs and key in mine}
    if gone:
        rows[:] = [r for r in rows if id(r) not in gone]
        changed = True
    for key, r in theirs.items():
        old, own = before.get(key), mine.get(key)
        if old is None and own is None:
            rows.append(r)
            changed = True
            continue
        if own is None:
            continue
        # You and the run added the same company: what you wrote counts, and the run fills in the rest.
        fields = [f for f in _differences(own, r) if r.get(f)] if old is None else _differences(old, r)
        if not fields:
            continue
        if any(f in LINKS for f in fields):
            own.update({f: r.get(f) or "" for f in LINKS}, status="", verified="")
        own.update({f: r.get(f) or "" for f in fields})
        changed = True
    return changed
