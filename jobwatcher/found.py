"""Found on Google: every job the latest web searches returned, and what became of each one.

Web search only tells Pathfinder which companies to read; your settings then decide which of
their jobs you see. This puts the two together, so a job you can find in Google yourself is never
missing here without a reason."""
from __future__ import annotations

from collections import defaultdict
from functools import cache, cached_property
import re
from urllib.parse import parse_qs, unquote, urlparse
import zlib

from .base import norm_name, parse_date
from .boards import board_from_url, board_key
from .companies import is_enabled
from .discovery import is_google_redirect
from .filters import check_posting, why_not


def job_in_link(url):
    """The job's own id in a job-board link, lower case, or "" for a link to the whole board."""
    return _job_id(url, board_from_url(url))


def _job_id(url, board):
    if not board:
        return ""
    p = urlparse(url)
    segs = [unquote(x) for x in p.path.split("/") if x]
    low = [x.lower() for x in segs]

    def after(word):
        return low[low.index(word) + 1] if word in low and low.index(word) + 1 < len(low) else ""

    provider = board[0]
    if provider == "greenhouse":
        query = parse_qs(p.query)
        found = re.match(r"\d+", after("jobs") or (query.get("gh_jid") or query.get("token") or [""])[0])
        return found.group(0) if found else ""
    if provider in ("ashby", "lever", "gem"):
        return low[1] if len(low) > 1 else ""
    if provider == "workable":
        return after("j")
    if provider == "smartrecruiters":
        return low[1].split("-")[0] if len(low) > 1 else ""
    if provider == "workday":
        path = low[low.index("job") + 1:] if "job" in low else []
        path = path[:path.index("apply")] if "apply" in path else path  # .../Developer_R1/apply/applyManually
        return _workday_id(path[-1]) if path else ""
    if provider == "bamboohr":
        return next((x for x in low if x.isdigit()), "")
    if provider == "breezy":
        return after("p").split("-")[0]
    if provider == "rippling":
        return after("jobs")
    return ""


def _workday_id(name):
    """Workday adds -1, -2 to a job's address when it's posted again: the same job."""
    return re.sub(r"(_[\w-]*\d)-\d{1,2}$", r"\1", name)


class _UnreadableDescription(Exception):
    """A saved posting has text, but the local copy cannot be decoded."""


class Saved:
    """Index only boards referenced by a job link, for this response alone."""

    def __init__(self, db, requested=None):
        self.requested = requested
        self.db, self.rows = db, {}

    @cached_property
    def boards(self):
        names = defaultdict(list)
        for (board,) in self.db.execute("SELECT DISTINCT board FROM postings") if self.db else []:
            provider, _, slug = (board or "").partition(":")
            if slug and provider != "website":
                identity = board_key(provider, slug)
                if self.requested is None or identity in self.requested:
                    names[identity].append(board)
        return names

    def find(self, board, job):
        if board not in self.rows:
            names = self.boards.get(board)
            if not names:
                return None
            index = self.rows[board] = {}
            wanted = self.requested[board] if self.requested is not None else None
            for i in range(0, len(names), 500):
                batch = names[i:i + 500]
                for row in self.db.execute(
                    "SELECT key, company, provider, title, locations, url, posted, first_seen, baseline, open,"
                    f" text IS NOT NULL AS has_text FROM postings WHERE board IN ({','.join('?' * len(batch))})"
                    " ORDER BY open DESC", batch):
                    key = row["key"].lower()
                    ident = _workday_id(key.rsplit("/", 1)[-1]) if board[0] == "workday" else key.split(":", 2)[-1]
                    if wanted is not None and ident not in wanted:
                        continue
                    # A later alias batch may contain the open copy of a closed posting.
                    if ident not in index or (row["open"] and not index[ident]["open"]):
                        index[ident] = row
                    if len(names) <= 500 and wanted is not None and len(index) == len(wanted):
                        break
        return self.rows[board].get(job)

    def text_of(self, key):
        row = self.db.execute("SELECT text FROM postings WHERE key=?", (key,)).fetchone()
        if row and row[0] is not None:
            try:
                return zlib.decompress(row[0]).decode("utf-8")
            except (zlib.error, UnicodeDecodeError, TypeError) as exc:
                raise _UnreadableDescription from exc
        return None


def found_on_google(history, db, tracked, rows, companies, rules, now):
    """[{title, company, url, at, kind, why, key}], newest search first, each job once.
    kind: "match" (it's in your matches, or will be), "filtered" (your settings left it out) or
    "unread" (Pathfinder couldn't look at it)."""
    requested = defaultdict(set)
    linked = []
    watched, named = {}, {}
    for r in rows:
        named.setdefault(norm_name(r["company"]), r)
        if r.get("slug") and r.get("board"):
            watched.setdefault(board_key(r["board"].lower(), r["slug"]), r)
            named.setdefault(norm_name(r["slug"]), r)
    out, seen, titles, hidden = [], set(), set(), []
    for run in reversed(history):
        at = parse_date(run.get("at")) or now
        for search in run.get("searches", []):
            for hit in search.get("results", []):
                url, title = hit.get("url") or "", " ".join((hit.get("title") or "").split())
                if is_google_redirect(url):
                    hidden.append((url, title, run.get("at")))
                    continue
                provider_slug = board_from_url(url)
                job = _job_id(url, provider_slug)
                board = board_key(*provider_slug) if provider_slug else None
                same = (board, job) if job else url.split("?")[0].rstrip("/").lower()
                if same in seen:
                    continue
                seen.add(same)
                titles.add(title.lower())
                entry = {"title": title or url, "company": "", "url": url, "at": run.get("at"), "key": None}
                if board and job:
                    requested[board].add(job)
                linked.append((entry, board, job, at))

    # Group requested IDs before touching SQLite. A large board may have just one hit.
    saved = Saved(db, requested)
    for entry, board, job, at in linked:
        entry.update(_verdict(saved, board, job, tracked, watched, named, companies, rules, at, now))
        out.append(entry)
    for url, title, at in hidden:  # Google hid the address; its title may also be on a result that has one
        if title.lower() not in titles:
            titles.add(title.lower())
            out.append({"title": title or "Untitled result", "company": "", "url": url, "at": at, "key": None,
                        "kind": "unread", "why": "Google hid its address, so Pathfinder couldn't tell which job it is"})
    out.sort(key=lambda j: j["at"] or "", reverse=True)
    return out


def _verdict(saved, board, job, tracked, watched, named, companies, rules, at, now):
    if not board:
        return {"kind": "unread", "why": "Pathfinder can't read this job site"}
    row = watched.get(board)
    company = row["company"] if row else ""
    r = saved.find(board, job) if job else None
    if r is not None:
        known = {"title": r["title"], "company": r["company"], "key": r["key"]}
        if r["key"] in tracked:
            return {**known, "kind": "match", "why": "In your matches"}
        if not r["open"]:
            return {**known, "kind": "filtered", "why": "Taken down by the company"}
        # Judged as of its search, so a job that was fresh then isn't called old only because time passed.
        text_of = cache(saved.text_of)  # At most one description, shared only between these two checks.
        try:
            code, detail, _ = check_posting(r, text_of, rules, at, rules.max_age)
            if code is None and at != now:
                code, detail, _ = check_posting(r, text_of, rules, now, rules.max_age)
        except _UnreadableDescription:
            return {**known, "kind": "unread", "why": "Pathfinder couldn't read its saved description"}
        if code is None:
            return {**known, "kind": "match", "why": "Fits your settings, so your next run adds it"}
        return {**known, "kind": "unread" if code == "no_text" else "filtered",
                "why": why_not(code, detail, rules, rules.max_age)}
    if not job:
        return {"company": company, "kind": "unread", "why": "A link to the company's job list, not to one job"}
    if row is None:
        other = named.get(norm_name(board[1]))
        if other is not None and other.get("slug") and is_enabled(other):
            return {"company": other["company"], "kind": "unread",
                    "why": f"Pathfinder reads this company's {other['board'].title()} board, not its {board[0].title()} one"}
        return {"kind": "unread", "why": "Its company isn't in your list yet"}
    if not is_enabled(row):
        return {"company": company, "kind": "unread", "why": "You aren't watching this company (it's turned off)"}
    health = companies.get(company) or {}
    result, coverage = health.get("result"), health.get("coverage")
    if coverage and coverage not in ("complete", "empty_verified", "verified_empty"):
        return {"company": company, "kind": "unread", "why": "Coverage was incomplete. Availability is unverified."}
    if result in ("OK", "SAME BOARD"):
        if not coverage and board[0] in ("workday", "smartrecruiters"):
            return {"company": company, "kind": "unread", "why": "No verified full read. Availability is unknown."}
        return {"company": company, "kind": "filtered", "why": "No longer on the company's job board"}
    return {"company": company, "kind": "unread", "why": "Pathfinder hasn't been able to read this company's jobs yet"}


__all__ = ["found_on_google", "job_in_link"]
