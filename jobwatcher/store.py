"""The local store of every posting from every board (postings.db)."""
from __future__ import annotations

import hashlib
import uuid

from .base import *  # noqa: F401,F403
from .spreadsheet import csv_text


POSTINGS_SCHEMA = """
    CREATE TABLE IF NOT EXISTS inventory_revision (id INTEGER PRIMARY KEY, token TEXT);
    CREATE TABLE IF NOT EXISTS posting_alias (
        board TEXT, native_key TEXT, posting_key TEXT UNIQUE, PRIMARY KEY(board, native_key));
    CREATE TABLE IF NOT EXISTS postings (
        key TEXT PRIMARY KEY, board TEXT, company TEXT, provider TEXT, title TEXT,
        locations TEXT, url TEXT, posted TEXT, first_seen TEXT, last_seen TEXT,
        closed TEXT, open INTEGER, baseline INTEGER, text BLOB, detail_checked TEXT);
    CREATE INDEX IF NOT EXISTS postings_board ON postings(board);
    CREATE INDEX IF NOT EXISTS postings_open ON postings(open);
    CREATE INDEX IF NOT EXISTS postings_open_posted ON postings(open, posted);
    CREATE INDEX IF NOT EXISTS postings_open_seen ON postings(open, first_seen);
"""


# ----------------------------------------------------------------- local postings store
# The parts of a posting's facts that decide its review outcome. Others, such as a relative
# posting date, change on every read and must not make the saved decision stale.
DECISION_FACTS = ("locations", "remote_regions", "workplace")


def _merged_facts(before, fresh, described):
    """Newer facts win, except that a guess from text never replaces what the provider stated."""
    facts = dict(before)
    for field, value in fresh.items():
        if field == "authorization" and described:
            facts[field] = value  # a newly read description can withdraw a requirement
        elif not value or value == "unknown" or field == "workplace_source":
            continue
        elif (field == "workplace" and before.get("workplace_source") == "provider"
              and fresh.get("workplace_source") != "provider"):
            continue
        elif (field == "compensation" and (before.get(field) or {}).get("source") == "provider"
              and value.get("source") != "provider"):
            continue
        else:
            facts[field] = value
            if field == "workplace":
                facts["workplace_source"] = fresh.get("workplace_source")
    return facts


UPGRADE_COLUMNS = ("detail_checked", "facts", "evicted_at", "availability", "relevance", "decision", "decision_key")


class UpgradeBlocked(RuntimeError):
    """postings.db needs this version's additions, and the update has not backed it up yet."""


class PostingStore:
    """Every posting from every board, kept locally in SQLite. Filtering reads from here,
    so changing your rules or re-running the filters never touches the job boards."""

    def __init__(self, path, keep_days=5, open_text_budget_bytes=None):
        self.keep_days = keep_days
        # None retains the explicit legacy age policy for low-level callers.
        self.open_text_budget_bytes = open_text_budget_bytes
        self.db = sqlite3.connect(path, timeout=30)  # the app may be saving an edit
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA synchronous=NORMAL")  # safe with the write-ahead log, and far fewer waits on the disk
        self._refuse_unbacked_upgrade(path)
        self.db.executescript(POSTINGS_SCHEMA)
        columns = {r["name"] for r in self.db.execute("PRAGMA table_info(postings)")}
        for name, kind in (("detail_checked", "TEXT"), ("facts", "TEXT"), ("evicted_at", "TEXT"),  # UPGRADE_COLUMNS
                           ("availability", "TEXT DEFAULT 'unverified'"), ("relevance", "INTEGER DEFAULT 0"),
                           ("decision", "TEXT"), ("decision_key", "TEXT")):
            if name not in columns:
                try:
                    self.db.execute(f"ALTER TABLE postings ADD COLUMN {name} {kind}")
                except sqlite3.OperationalError as exc:
                    if "duplicate column" not in str(exc).lower():
                        raise
        # Covers the review counts and page order, so neither reads the compressed descriptions.
        self.db.execute("CREATE INDEX IF NOT EXISTS postings_review ON postings"
                        "(open, first_seen DESC, key, company, decision_key, decision)")
        if not self.db.execute("SELECT 1 FROM inventory_revision WHERE id=1").fetchone():
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO inventory_revision VALUES(1,?)", (uuid.uuid4().hex,))
        self.last_save = {}

    def _refuse_unbacked_upgrade(self, path):
        """An existing postings.db that this version would change (new tables or columns) is changed only once the
        update that brought this version has backed it up (jobwatcher/maintenance.py). New and current files open."""
        tables = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "postings" not in tables:
            return
        columns = {r[1] for r in self.db.execute("PRAGMA table_info(postings)")}
        if {"inventory_revision", "posting_alias"} <= tables and set(UPGRADE_COLUMNS) <= columns:
            return
        from . import maintenance
        blocked = maintenance.migration_blocked()
        if blocked:
            self.db.close()
            raise UpgradeBlocked(f"{blocked} ({Path(path).name} was not changed.)")

    def revision(self):
        return self.db.execute("SELECT token FROM inventory_revision WHERE id=1").fetchone()[0]

    def _touch(self):
        self.db.execute("UPDATE inventory_revision SET token=? WHERE id=1", (uuid.uuid4().hex,))

    def _resolve_keys(self, board, postings, company):
        """Pin legacy keys on first observation. Split only actual cross-board collisions.

        Never re-key jobs, opens or notes. The alias survives pruning so a later
        reappearance cannot inherit a different tenant's application. A posting whose own
        company now reads it from another board has moved: it keeps its key and history.
        """
        unique = {}
        collisions = 0
        for p in postings:
            native = p.get("key")
            if isinstance(native, str) and native.strip():
                unique[native] = p
        mapped = {}
        keys = list(unique)
        for i in range(0, len(keys), 400):
            batch = keys[i:i+400]
            args = ",".join("?" * len(batch))
            rows = self.db.execute(f"SELECT key, board, company FROM postings WHERE key IN ({args})", batch).fetchall()
            owners = {r["key"]: r["board"] for r in rows}
            moved = {r["key"] for r in rows if (r["company"] or "").casefold() == (company or "").casefold()}
            owners.update(self.db.execute(f"SELECT posting_key,board FROM posting_alias WHERE posting_key IN ({args})", batch))
            aliases = dict(self.db.execute(f"SELECT native_key,posting_key FROM posting_alias WHERE board=? AND native_key IN ({args})",
                                           (board, *batch)))
            for key in batch:
                alias = aliases.get(key, key)
                if owners.get(key, board) != board and key in moved and key not in aliases:
                    self.db.execute("UPDATE posting_alias SET board=? WHERE posting_key=? AND native_key=?", (board, key, key))
                elif owners.get(key, board) != board:
                    collisions += 1
                    alias = aliases.get(key) or "source:" + hashlib.sha256((board + "\0" + key).encode()).hexdigest()
                    self.db.execute("INSERT OR IGNORE INTO posting_alias VALUES(?,?,?)", (owners[key], key, key))
                    self.db.execute("INSERT OR IGNORE INTO posting_alias VALUES(?,?,?)", (board, key, alias))
                mapped[alias] = dict(unique[key], key=alias)
        return mapped, collisions

    def refresh_projection(self, jobs):
        """Only source-owned fields, never tracker decisions or application dates."""
        keys = list(jobs)
        for i in range(0, len(keys), 400):
            batch = keys[i:i+400]
            for r in self.db.execute("SELECT key,title,locations,url,posted,availability,last_seen FROM postings "
                                     f"WHERE key IN ({','.join('?' * len(batch))})", batch):
                job = jobs[r["key"]]
                for field in ("title", "url", "posted", "availability", "last_seen"):
                    if r[field]:
                        job[field] = r[field]
                if places := json.loads(r["locations"] or "[]"):
                    job["locations"] = places

    def keys_with_text(self):
        return {r[0] for r in self.db.execute("SELECT key FROM postings WHERE text IS NOT NULL")}

    def detail_states(self):
        """Plain tuples for fetch workers: first seen, posted, last detail check, and whether text is saved."""
        return {r["key"]: (r["first_seen"], r["posted"], r["detail_checked"], bool(r["has_text"]), r["evicted_at"])
                for r in self.db.execute(
                    "SELECT key, first_seen, posted, detail_checked, evicted_at, length(text) > 0 AS has_text FROM postings")}

    def boards(self):
        return {r[0] for r in self.db.execute("SELECT DISTINCT board FROM postings")}

    def board_first_seen(self):
        """Earliest first_seen for each board, used to tell a newly readable company from one already watched."""
        return {r["board"]: parse_date(r["first"]) for r in self.db.execute(
            "SELECT board, MIN(first_seen) AS first FROM postings GROUP BY board")}

    def save_board(self, board, company, provider, postings, now, complete, first_time, commit=True, closes=None,
                   keep_keys=()):
        """Save one board's list. commit=False leaves it to the caller, to save many boards in one go.
        closes(locations): whether a posting missing from a complete list is really gone (None = always)."""
        stamp = now.isoformat()
        # Look up by posting key, including a posting that has moved between board URLs.
        unique, collisions = self._resolve_keys(board, postings, company)
        complete = complete and len(unique) == len(postings)
        reopened = 0
        gone = []
        keys, existing = list(unique), {}
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            existing.update({r["key"]: r for r in self.db.execute(
                f"SELECT key, title, locations, posted, first_seen, open, facts FROM postings WHERE key IN ({','.join('?' * len(chunk))})", chunk)})
        cutoff = now - dt.timedelta(days=self.keep_days) if self.keep_days and self.keep_days > 0 else None
        new = 0
        for p in unique.values():
            locations = json.dumps(p.get("locations") or [])
            posted = p["posted"].isoformat() if p.get("posted") else None
            old = existing.get(p["key"])
            body = p.get("text")
            first_seen = parse_date(old["first_seen"]) if old and cutoff else None
            retain = self.open_text_budget_bytes is not None or not (first_seen and first_seen < cutoff) or p["key"] in keep_keys
            # An omitted or blank description isn't evidence that the old one was withdrawn.
            text = zlib.compress(body[:50000].encode("utf-8")) if retain and isinstance(body, str) and body.strip() else None
            checked = stamp if p.get("detail_attempted") else None
            before = json.loads(old["facts"] or "{}") if old else {}
            facts = _merged_facts(before, p.get("facts") or {}, described=bool(text))
            saved_facts = json.dumps(facts, default=str) if facts else None
            relevance = p.get("relevance", 0)
            if old:
                reopened += not old["open"]
                if not p.get("locations"):
                    locations = old["locations"]  # keep locations learned from a detail page
                changed = ((p["title"] or old["title"]) != old["title"] or locations != old["locations"]
                           or bool(posted) > bool(old["posted"])
                           or any(before.get(k) != facts.get(k) for k in DECISION_FACTS))
                # SQLite evaluates every right-hand side against the old row. Compare
                # the incoming blob here instead of issuing another SELECT per job.
                self.db.execute(
                    "UPDATE postings SET board=:board, company=:company, provider=:provider,"
                    " title=COALESCE(NULLIF(:title,''),title), locations=:locations, url=COALESCE(:url,url),"
                    " posted=COALESCE(:posted,posted), last_seen=:stamp, open=1, closed=NULL,"
                    " text=COALESCE(:text,text), detail_checked=COALESCE(:checked,detail_checked),"
                    " decision_key=CASE WHEN :changed OR (:text IS NOT NULL AND text IS NOT :text)"
                    " THEN NULL ELSE decision_key END,"
                    " facts=:facts, availability='open', relevance=:relevance,"
                    " evicted_at=CASE WHEN :text IS NULL AND text IS NULL THEN evicted_at END WHERE key=:key",
                    dict(board=board, company=company, provider=provider, title=p["title"], locations=locations,
                         url=p["url"] or None, posted=posted, stamp=stamp, text=text, checked=checked,
                         changed=changed, facts=saved_facts, relevance=relevance, key=p["key"]))
            else:
                new += 1
                self.db.execute(
                    "INSERT INTO postings (key, board, company, provider, title, locations, url,"
                    " posted, first_seen, last_seen, open, baseline, text, detail_checked, facts, availability, relevance)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,'open',?)",
                    (p["key"], board, company, provider, p["title"], locations, p["url"], posted,
                     stamp, stamp, 1 if first_time else 0, text, checked, saved_facts, relevance))
        if complete:  # a full list proves anything missing from it was taken down
            gone = [r["key"] for r in self.db.execute(
                "SELECT key, locations FROM postings WHERE board=? AND open=1 AND last_seen<?", (board, stamp))
                if closes is None or closes(json.loads(r["locations"] or "[]"))]
            self.db.executemany("UPDATE postings SET open=0, availability='closed', closed=? WHERE key=?", [(stamp, k) for k in gone])
        if not complete or closes:
            self.mark_unverified(board, stamp)
        self.last_save = dict(new=new, updated=len(unique)-new, closed=len(gone), reopened=reopened,
                              cross_source=collisions, normalized=len(unique))
        self._touch()
        if commit:
            self.db.commit()
        return new

    def unverified_postings(self, before, per_board=5, total=200, provider="website"):
        """S02: careers-site postings a list stopped showing, not seen since `before`: {board: [(key, url)]}, oldest
        first, at most per_board each and total overall, so the recheck stays bounded on a large store."""
        out = {}
        for r in self.db.execute(
                "SELECT key, board, url FROM (SELECT key, board, url, last_seen, ROW_NUMBER() OVER"
                " (PARTITION BY board ORDER BY last_seen, key) AS n FROM postings WHERE open=1 AND provider=?"
                " AND availability='unverified' AND last_seen<? AND url LIKE 'http%') WHERE n<=? ORDER BY last_seen, key LIMIT ?",
                (provider, before, per_board, total)):
            out.setdefault(r["board"], []).append((r["key"], r["url"]))
        return out

    def resolve_unverified(self, board, states, stamp):
        """Apply what postings' own pages said: "gone" closes (positive evidence), "present" makes it open again.
        Anything else leaves it unverified. Only this board's open, unverified rows are touched."""
        changed = 0
        for key, state in states.items():
            if state == "gone":
                changed += self.db.execute("UPDATE postings SET open=0, availability='closed', closed=? WHERE key=?"
                                           " AND board=? AND open=1 AND availability='unverified'", (stamp, key, board)).rowcount
            elif state == "present":
                changed += self.db.execute("UPDATE postings SET availability='open' WHERE key=? AND board=? AND open=1"
                                           " AND availability='unverified'", (key, board)).rowcount
        if changed:
            self._touch()
        return changed

    def mark_unverified(self, board, stamp):
        if self.db.execute("UPDATE postings SET availability='unverified' WHERE board=? AND open=1 "
                           "AND last_seen<? AND availability='open'", (board, stamp)).rowcount:
            self._touch()

    def open_postings(self, boards=None):
        """Open postings, from these boards only when given."""
        q = ("SELECT key, board, company, provider, title, locations, url, posted, first_seen, baseline, facts, availability, last_seen,"
             " text IS NOT NULL AS has_text FROM postings WHERE open=1")
        if boards is None:
            return self.db.execute(q).fetchall()
        boards = list(boards)
        return [r for i in range(0, len(boards), 500) for r in self.db.execute(
            f"{q} AND board IN ({','.join('?' * len(boards[i:i + 500]))})", boards[i:i + 500])]

    def open_recent_postings(self, since):
        """Open postings that can still fall inside a close-match window starting at `since`.

        `appeared` is posted when present, otherwise first_seen for non-baseline rows. Rows whose
        dates are not ISO stay in the result so Python can apply the same parse_date window.
        """
        stamp = since.isoformat() if hasattr(since, "isoformat") else str(since)
        return self.db.execute(
            "SELECT key, board, company, provider, title, locations, url, posted, first_seen, baseline, facts, availability, last_seen,"
            " text IS NOT NULL AS has_text FROM postings WHERE open=1 AND ("
            " (posted IS NOT NULL AND posted != '' AND (posted >= ? OR posted NOT GLOB '[0-9][0-9][0-9][0-9]-*'))"
            " OR ((posted IS NULL OR posted = '') AND (first_seen >= ? OR first_seen IS NULL"
            " OR first_seen NOT GLOB '[0-9][0-9][0-9][0-9]-*')))",
            (stamp, stamp),
        ).fetchall()

    def open_inventory_page(self, offset=0, limit=100):
        """Stable order for a live page of saved open rows."""
        return self.db.execute(
            "SELECT key, board, company, provider, title, locations, url, posted, first_seen, baseline, facts, availability, last_seen,"
            " text IS NOT NULL AS has_text FROM postings WHERE open=1"
            " ORDER BY first_seen DESC, key LIMIT ? OFFSET ?", (limit, offset)).fetchall()

    def posting(self, key):
        return self.db.execute(
            "SELECT key, board, company, provider, title, locations, url, posted, first_seen, baseline, facts, availability, last_seen,"
            " text IS NOT NULL AS has_text FROM postings WHERE key=?",
            (key,),
        ).fetchone()

    def text_of(self, key):
        row = self.db.execute("SELECT text FROM postings WHERE key=?", (key,)).fetchone()
        return zlib.decompress(row[0]).decode("utf-8") if row and row[0] is not None else None

    def texts_of(self, keys):
        found = {}
        keys = list(keys)
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            for row in self.db.execute(
                f"SELECT key, text FROM postings WHERE key IN ({','.join('?' * len(chunk))})", chunk
            ):
                found[row["key"]] = zlib.decompress(row["text"]).decode("utf-8") if row["text"] is not None else None
        return found

    def status_of(self, keys):
        found = {}
        keys = list(keys)
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            q = f"SELECT key, open FROM postings WHERE key IN ({','.join('?' * len(chunk))})"
            found.update({r["key"]: bool(r["open"]) for r in self.db.execute(q, chunk)})
        return found

    def counts(self):
        r = self.db.execute("SELECT COUNT(*), SUM(open) FROM postings").fetchone()
        return r[0] or 0, r[1] or 0

    def prune(self, keep_days, keep_keys=(), now=None):
        """Bound untracked posting detail. Postings taken down more than keep_days ago are
        deleted. Open postings first seen more than keep_days ago lose their saved description but
        keep their row, so the next read still knows them and they never come back as new. Jobs
        in your tracker keep everything. Returns (deleted, descriptions dropped)."""
        if not keep_days or keep_days <= 0:
            return 0, 0
        since = ((now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=keep_days)).isoformat()
        self.db.execute("CREATE TEMP TABLE IF NOT EXISTS keep (key TEXT PRIMARY KEY)")
        self.db.execute("DELETE FROM keep")
        self.db.executemany("INSERT OR IGNORE INTO keep (key) VALUES (?)", ((k,) for k in keep_keys))
        gone = self.db.execute("DELETE FROM postings WHERE open=0 AND closed IS NOT NULL AND closed < ?"
                               " AND key NOT IN (SELECT key FROM keep)", (since,)).rowcount
        if self.open_text_budget_bytes is None:
            dropped = self.db.execute("UPDATE postings SET text=NULL WHERE text IS NOT NULL AND first_seen < ?"
                                      " AND key NOT IN (SELECT key FROM keep)", (since,)).rowcount
        else:
            # The budget covers compressed open text, excluding tracked records.
            dropped = self.db.execute("UPDATE postings SET text=NULL WHERE open=0 AND text IS NOT NULL"
                                      " AND first_seen < ? AND key NOT IN (SELECT key FROM keep)", (since,)).rowcount
            evict = [r["key"] for r in self.db.execute(
                "SELECT key FROM (SELECT key, SUM(length(text)) OVER ("
                " ORDER BY relevance DESC, julianday(last_seen) DESC, julianday(first_seen) DESC, key"
                " ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS used"
                " FROM postings WHERE open=1 AND text IS NOT NULL AND key NOT IN (SELECT key FROM keep))"
                " WHERE used > ?", (max(0, self.open_text_budget_bytes),))]
            stamp = (now or dt.datetime.now(dt.timezone.utc)).isoformat()
            self.db.executemany("UPDATE postings SET text=NULL, decision_key=NULL, evicted_at=? WHERE key=?", ((stamp, key) for key in evict))
            dropped += len(evict)
        if gone or dropped:
            self._touch()
        self.db.commit()
        # Dropped descriptions can leave a large WAL after the last reader lets go. Truncate it
        # when the checkpoint can finish immediately; a busy app or reader keeps the WAL for later.
        previous_timeout = self.db.execute("PRAGMA busy_timeout").fetchone()[0]
        self.db.execute("PRAGMA busy_timeout=0")
        try:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        finally:
            self.db.execute(f"PRAGMA busy_timeout={int(previous_timeout)}")
        return gone, dropped

    def free_share(self):
        """How much of the file is space freed by deletions: (share, megabytes)."""
        pages = self.db.execute("PRAGMA page_count").fetchone()[0] or 1
        free = self.db.execute("PRAGMA freelist_count").fetchone()[0]
        size = self.db.execute("PRAGMA page_size").fetchone()[0]
        return free / pages, free * size / 1e6

    def forget_providers(self, providers):
        """Delete every saved posting from these sources. Returns how many went."""
        marks = ",".join("?" * len(providers))
        n = self.db.execute(f"DELETE FROM postings WHERE provider IN ({marks})", tuple(providers)).rowcount
        self.db.commit()  # always: an open transaction would block edits made while a run goes
        return n

    def export_csv(self, path, tracked, hours=24, now=None):
        """The 'all postings' list for Excel: open postings first seen in the last `hours` hours
        (0 for every open posting), newest first. Each run rewrites it, so it never grows past a
        day's worth. Older postings stay in postings.db, which needs them to tell new from seen."""
        where, params = "open=1", ()
        if hours:
            since = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(hours=hours)
            where += " AND julianday(first_seen) >= julianday(?)"
            params = (since.isoformat(),)
        tmp = path.with_name(path.stem + ".saving.csv")
        try:
            with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["First seen", "Posted", "Company", "Title", "Location", "Board",
                            "In your tracker", "Link"])
                # Filter before sorting and iterate the cursor without holding every output row in memory.
                for r in self.db.execute(
                    "SELECT first_seen, posted, company, title, locations, provider, url, key FROM postings"
                    f" WHERE {where} ORDER BY COALESCE(posted, first_seen) DESC", params
                ):
                    first, posted = to_local_naive(r["first_seen"]), to_local_naive(r["posted"])
                    w.writerow([f"{first:%Y-%m-%d %H:%M}" if first else "",
                                f"{posted:%Y-%m-%d}" if posted else "", csv_text(r["company"]),
                                csv_text(r["title"]), csv_text("; ".join(json.loads(r["locations"] or "[]"))),
                                csv_text(r["provider"]), "yes" if r["key"] in tracked else "", csv_text(r["url"])])
            replace_file(tmp, path)
        except PermissionError:
            log.warning("%s is open in another program; it will be updated next run.", path.name)
            tmp.unlink(missing_ok=True)

    def close(self):
        self.db.close()


__all__ = [n for n in list(globals()) if not n.startswith("__")]
