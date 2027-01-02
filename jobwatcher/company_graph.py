"""How companies, their job boards, where they were found, scans and matches belong together.

Everything here is worked out from what Pathfinder saves already: the company list, the run state, your matches and
the run history. Nothing of it is stored again, so it can't get out of step, and there is no second database.
No files and no network. docs/architecture/graph.py reads RELATIONS for the architecture graph."""
from __future__ import annotations

import datetime as dt

from .base import norm_name, parse_date
from .boards import FETCHERS, board_key
from .companies import is_enabled, is_manual
from .company_changes import WAITING, names as waiting_names, put_back

# (from, relation, to, where it is saved: an id in contracts.py)
RELATIONS = (
    ("company", "found-by", "source", "company-list"),
    ("company", "reads", "board", "company-list"),
    ("company", "also-reads", "board", "run-state"),
    ("company", "waits-to-be-saved", "source", "run-state"),
    ("board", "last-read-in", "scan", "run-state"),
    ("board", "lists", "posting", "postings"),
    ("posting", "becomes", "match", "tracked-jobs"),
    ("match", "belongs-to", "company", "tracked-jobs"),
    ("scan", "adds", "company", "run-history"),
)

SOURCES = {"Found by search": "search", "From open company lists": "list"}  # region -> how a run found it
NOT_READ = {"snoozed": "No jobs in your places lately", "shared": "Same board as another company",
            "manual": "You check it yourself", "no_board": "No readable job board", "paused": "Paused or didn't answer",
            "waiting": "Not read yet"}


def _board_links(row, other):
    """Identity, source key (None for the primary board) and activity, in display order."""
    provider = (row.get("board") or "").lower()
    if row.get("slug") and provider in FETCHERS:
        yield board_key(provider, row["slug"]), None, True
    for key, source in (other.get(row["company"]) or {}).items():
        yield board_key(source.get("provider"), source.get("slug")), key, bool(source.get("active"))


def nodes(rows, state, jobs, now=None):
    """One entry for each company in the list: {company, source, enabled, boards, read, why, matches, open}."""
    health, other = state.get("companies") or {}, state.get("additional_sources") or {}
    other_health = state.get("source_health") or {}
    now = now or dt.datetime.now(dt.timezone.utc)
    matches, still_open = {}, {}
    for j in jobs.values():
        name = norm_name(j.get("company", ""))
        matches[name] = matches.get(name, 0) + 1
        still_open[name] = still_open.get(name, 0) + bool(j.get("open"))
    out = []
    for r in rows:
        company, last = r["company"], health.get(r["company"]) or {}
        boards = []
        for identity, key, active in _board_links(r, other):
            seen = last if key is None else (other_health.get(company) or {}).get(key) or {}
            boards.append({"id": identity, "active": active, "last_ok": seen.get("last_ok")})
        name, on = norm_name(company), is_enabled(r)
        out.append({"company": company, "source": SOURCES.get(r.get("region"), "yours"), "enabled": on, "boards": boards,
                    "read": max((b["last_ok"] for b in boards if b["last_ok"]), default=last.get("last_ok")),
                    "why": _why_not_read(r, last, now) if on else "", "matches": matches.get(name, 0),
                    "open": still_open.get(name, 0)})
    return out


def _why_not_read(row, last, now):
    """Why a company that you watch isn't read at the moment, or "" when it is."""
    result = last.get("result")
    if is_manual(row):
        return "manual"
    if result == "SAME BOARD":
        return "shared"
    until = parse_date(last.get("snoozed_until"))
    if until and until > now:
        return "snoozed"
    if result == "OK":
        return ""
    return {"RETRY": "paused", "ERROR": "paused", "NOT FOUND": "no_board", "NO JOBS READ": "no_board"}.get(result, "waiting")


def growth(rows, state, jobs, runs, now=None):
    """The Analytics numbers about companies. runs: newest first, from the run history. A number that older runs
    didn't save is None, never a guess."""
    graph = nodes(rows, state, jobs, now)
    found = [c for c in graph if c["source"] != "yours"]
    # A crash after CSV replacement may leave its acknowledgement pending.
    # Count only additions that replay would actually enroll, without changing rows.
    waiting = state.get(WAITING) or {}
    pending = None if waiting.get("saving") else waiting.get("added")
    unsaved = put_back(list(rows), {"added": pending}) if pending else []
    steps = [("Found", len(found) + len(unsaved)), ("Saved in your list", len(found)),
             ("Watched", sum(c["enabled"] for c in found)),
             ("Read at least once", sum(c["enabled"] and bool(c["read"]) for c in found)),
             ("With a match", sum(c["enabled"] and bool(c["matches"]) for c in found))]
    why = {}
    for c in graph:
        if c["why"]:
            why[c["why"]] = why.get(c["why"], 0) + 1
    each = []
    for r in reversed(runs):
        s = r.get("summary") or {}
        if r.get("status") != "finished" or s.get("offline") or s.get("companies"):
            continue  # a run that only sorts again, or reads the companies you asked for, can't find any
        d = s.get("discovery") or {}
        each.append({"at": r.get("started"), "added": len(s.get("companies_added") or []),
                     **{k: d.get(k) for k in ("watched", "requests", "searches", "boards_seen", "boards_known")}})
    measured = [e for e in each if e["requests"] is not None]
    new = sum(e["added"] for e in measured)
    asked = sum(e["requests"] for e in measured)
    coverage = [e for e in measured if e["boards_seen"] is not None and e["boards_known"] is not None]
    seen = sum(e["boards_seen"] for e in coverage)
    return {"steps": [{"label": k, "value": v} for k, v in steps],
            "boards": sum(len(c["boards"]) for c in graph), "companies": len(graph),
            "unsaved": names_waiting(state),
            "not_read": [{"label": NOT_READ[k], "value": v} for k, v in sorted(why.items(), key=lambda x: (-x[1], x[0]))],
            "runs": each,
            "efficiency": {"runs": len(measured), "added": new, "requests": asked,
                           "requests_per_company": round(asked / new, 1) if new else None,
                           "known_share": round(100 * sum(e["boards_known"] for e in coverage) / seen) if seen else None}}


def names_waiting(state):
    """Companies whose changes aren't in the list yet, because it couldn't be saved."""
    waiting = state.get(WAITING) or {}
    return [] if waiting.get("saving") else waiting_names(waiting)  # being saved at this moment


def run_figures(state, rows, now, requests, known):
    """What one run did to find companies, for the run history. known: the boards in the list when it started."""
    search, listed = state.get("search") or {}, state.get("explore") or {}
    last = (search.get("history") or [{}])[-1]
    last = last if last.get("at") == now.isoformat() else {}
    seen = {tuple(h["board"]) for p in last.get("searches", ()) for h in p.get("results", ()) if h.get("board")}
    looked = (listed.get("history") or [{}])[-1]
    looked = looked if looked.get("at") == now.isoformat() else {}
    return {"requests": requests, "searches": last.get("queries", 0), "boards_looked_at": looked.get("checked", 0),
            "boards_seen": len(seen), "boards_known": len(seen & known),
            "watched": sum(1 for r in rows if is_enabled(r))}


def known_boards(state, rows):
    """Every board of a company in the list, its other boards included."""
    other = state.get("additional_sources") or {}
    return {identity for row in rows for identity, _, _ in _board_links(row, other)}
