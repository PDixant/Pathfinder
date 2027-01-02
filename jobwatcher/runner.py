"""One run: read every board and careers page, filter, update the tracker."""
from __future__ import annotations

import hashlib
import queue

from .acquisition import scan_context
from .sources import expand_sources, previous, record_health, ledger_for
import uuid
from contextlib import closing

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .boards import *  # noqa: F401,F403
from .website import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .store import *  # noqa: F401,F403
from .filters import *  # noqa: F401,F403
from .filters import _shown_boards
from .discovery import *  # noqa: F401,F403
from .tracker import *  # noqa: F401,F403
from .tracked import *  # noqa: F401,F403
from .company_graph import known_boards as boards_in_list, run_figures
from .company_changes import (WAITING, checksum, left_behind, made_by_run, names as waiting_names, put_back, snapshot,
                              went_in)
from .countries import scoping_countries
from .openlists import explore
from .runstate import clocks, complete_run, record_attempt, scan_baseline


def _detail_body(value):
    """A description worth saving, or None when the board omitted it."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


UNKNOWN_TITLES = ("", "unverified job title", "untitled", "unknown")
REVIEW_SECONDS = 60  # what a run may spend sorting saved postings for Close matches


def fetch_board(row, state, rules, detail_state, now, max_age, window_start, known_boards, detail_cap,
                tracked=(), keep_days=5, catchup_shown=None):
    """Runs in a worker thread. Downloads one board's full list (normally a single request)
    and returns every posting; filtering happens later, locally, against the saved list.

    Detail requests go first to likely matches that have no saved description, then to undated
    postings on a board's first read, then to a bounded refresh of descriptions still kept for
    ranking. The cap is per board per run."""
    entry = entry_for(row)
    careers = row.get("careers_url") if SETTINGS["career_sites"] else ""
    hint = (row.get("ats") or "").strip().lower()
    only = ATS_HINTS.get(hint.split()[0]) if hint else None  # unknown hint: guess every board
    try:
        loaded = site = None
        if (careers and not entry.startswith("website:") and entry not in state["resolved"]
                and (row.get("board") or "auto").lower() in ("auto", "")):
            # A company with no known board: its careers page usually names the board, which
            # is far cheaper than guessing board names. A careers page with readable jobs
            # needs no guessing at all.
            site = load_company(f"website:{careers}", state)
            if site and (site[0] != "website" or site[1].get("jobs")):
                loaded = site
        guessing = entry not in state["resolved"] and (
            ":" not in entry or (entry.startswith("workday:") and not parse_workday(entry[8:])[2]))
        guesses = state.setdefault("board_guesses", {})
        last_guess = parse_date(guesses.get(row["company"]))
        may_guess = (not guessing or SETTINGS["guess_every"] is None or last_guess is None
                     or now - last_guess >= SETTINGS["guess_every"])
        if loaded is None and may_guess:
            loaded = load_company(entry, state, only)
            if guessing:
                # Spread the daily retries over the day instead of doing them all in one run.
                spread = (zlib.crc32(row["company"].encode()) % 600) / 1000 * (SETTINGS["guess_every"] or dt.timedelta(0))
                guesses[row["company"]] = (now - spread).isoformat()
            if loaded is not None:
                guesses.pop(row["company"], None)
        if loaded is None and careers and not entry.startswith("website:"):
            loaded = site or load_company(f"website:{careers}", state)  # no board: read the website
    except RateLimited as exc:
        return {"row": row, "deferred": str(exc)}
    except Exception as exc:
        return {"row": row, "error": exc}
    if loaded is None:
        site = HostLimiter.site(careers) if careers else ""
        if site in LIMITER.silent and (state["companies"].get(row["company"]) or {}).get("result") in ("OK", "RETRY"):
            return {"row": row, "deferred": f"{site} took too long to answer"}  # it was fine before: not lost, just slow
        return {"row": row, "missing": True}
    provider, res = loaded
    first_check = f"{provider}:{res['slug']}" not in known_boards
    catchup = catchup_shown is not None and f"{provider}:{res['slug']}" not in catchup_shown
    if catchup:
        detail_cap = max(detail_cap, 100)
    tracked = frozenset(tracked)
    from .filters import location_unclear
    retain_for = dt.timedelta(days=keep_days) if keep_days and keep_days > 0 else None
    missing, learn_dates, refresh, investigate = [], [], [], []
    for job in res["jobs"]:
        job["text"] = _detail_body(job.get("text"))
        if job["text"] or not job.get("load_detail"):
            continue
        saved = detail_state.get(job["key"]) if isinstance(detail_state, dict) else None
        posted = job.get("posted") or (parse_date(saved[1]) if saved else None)
        too_old = (not catchup) and posted is not None and (
            now - posted > max_age or (window_start and posted < window_start))
        first_seen = parse_date(saved[0]) if saved else None
        still_kept = first_seen is None or retain_for is None or now - first_seen <= retain_for
        close_window = posted is None or now - posted <= dt.timedelta(days=7)
        has_text = bool(saved and saved[3])
        checked = parse_date(saved[2]) if saved else None
        evicted = parse_date(saved[4]) if saved and len(saved) > 4 else None
        if not has_text and ((evicted and now - evicted < dt.timedelta(days=7))
                             or (checked and now - checked < dt.timedelta(hours=6))):
            continue
        title_ok = rules.title_ok(job["title"])
        if (not title_ok or
                not (job.get("ambiguous_location") or rules.region_for(job["locations"]) is not None
                     or location_unclear(job["locations"], rules)) or
                (too_old and job["key"] not in tracked and not (still_kept and close_window))):
            # A title that plainly isn't yours needs no request: the listing alone explains it in review.
            if not has_text and (title_ok or (job.get("title") or "").strip().lower() in UNKNOWN_TITLES):
                investigate.append(job)
            continue
        if not has_text:
            (learn_dates if posted is None and first_check else missing).append(job)
            continue
        retained = job["key"] in tracked or retain_for is None or (
            first_seen is not None and now - first_seen <= retain_for)
        if retained and (checked is None or now - checked >= dt.timedelta(days=1)):
            refresh.append(job)

    missing.sort(key=lambda j: j.get("posted") or dt.datetime.min.replace(tzinfo=dt.timezone.utc), reverse=True)
    details = 0
    # Reserve a bounded fraction for uncertain or older candidates. Rotate even
    # when the first URL continually fails, without taking the only slot every run.
    spare = max(1, detail_cap // 5) if detail_cap > 1 or now.hour % 5 == 0 else 0
    extra_slots = min(spare, len(investigate))
    priority = missing + learn_dates + refresh
    if extra_slots:
        # Rotate just the reserved slots. The remaining candidates still count as pending.
        offset = int(row.get("_pipeline_offset", 0))
        split = max(0, detail_cap - extra_slots)
        priority[split:split] = [investigate[(offset + i) % len(investigate)] for i in range(extra_slots)]
    for job in priority:
        if stopping():
            break
        if details >= detail_cap:
            break
        details += 1
        try:
            extra = job["load_detail"]() or {}
        except RateLimited:
            extra, detail_cap = {}, 0  # stop asking this site for details until next run
        except Stopped:
            raise
        except Exception:
            job["detail_attempted"] = True
            extra = {}
        else:
            job["detail_attempted"] = True
        if not isinstance(extra, dict):
            extra = {}
        for field in ("workplace", "remote_regions", "compensation", "structured_locations"):
            if extra.get(field):
                job[field] = extra[field]
        if extra.get("locations"):
            job["locations"] = list(dict.fromkeys(extra["locations"] + list(job.get("locations") or [])))
        body = _detail_body(extra.get("text"))
        if body:
            job["text"] = body
        job["url"] = extra.get("url") or job["url"]
        job["posted"] = job.get("posted") or extra.get("posted")
    postings = []
    for job in res["jobs"]:
        saved = {k: job.get(k) for k in ("key", "title", "locations", "url", "posted", "text")}
        if job.get("detail_attempted"):
            saved["detail_attempted"] = True
        from .evidence import posting_facts
        saved["facts"] = posting_facts(job)
        saved["relevance"] = int(rules.title_ok(job["title"])) + int(bool(rules.region_for(job["locations"])))
        postings.append(saved)
    meta = {k: v for k, v in res.items() if k != "jobs"}
    pending_matches = sum(not j.get("text") for group in (missing, learn_dates) for j in group)
    meta["pending_details"] = pending_matches + sum(not j.get("text") for j in investigate)
    meta["pending_matches"] = pending_matches
    meta["next_detail"] = (int(row.get("_pipeline_offset", 0)) + extra_slots) % max(1, len(investigate))
    return {"row": row, "provider": provider, "res": meta, "postings": postings, "details": details}



# ----------------------------------------------------------------- main loop
def notify(count, sample):
    try:
        from plyer import notification  # optional: pip install plyer
        notification.notify(title=f"Pathfinder: {count} new match{'es' if count != 1 else ''}",
                            message=sample[:250], timeout=10)
    except Exception:
        pass


DROPPED_SOURCES = ("weworkremotely", "jobicy", "hackernews", "adzuna")  # feeds removed 2026-11-29


def notify_text(title, message):
    try:
        from plyer import notification  # optional: pip install plyer
        notification.notify(title=f"Pathfinder: {title}", message=message[:250], timeout=10)
    except Exception:
        pass


def check_window(cfg, state, now, since_check, hours):
    """Start of the look-back window for a since-last-check run, or None for a normal run."""
    if not since_check:
        return None
    if hours:
        return now - dt.timedelta(hours=hours)
    last = parse_date(state.get("last_check"))
    if last:
        # small overlap so postings published while the last check was running are not missed
        return last - dt.timedelta(minutes=cfg.get("check_overlap_minutes", 15))
    return now - dt.timedelta(hours=cfg.get("first_check_lookback_hours", 24))


# Companies added by a run rather than by you: when one reads the same board as a company of
# yours, it's the copy.
ADDED_BY_RUN = ("Found by search", "From open company lists")
CATCHUP_READS = 5  # a board that can never be read in full stops counting as new after this many
AWAY_RUNS = 3  # complete reads with no job in your places before temporarily snoozing
AWAY_SNOOZE = dt.timedelta(hours=24)


def same_board(provider, slug):
    """Workday sites under one tenant may publish distinct inventories."""
    return board_key(provider, slug)


def board_owners(readers):
    """For each board read by more than one company, the one company that keeps it:
    yours over one a run added, then one whose name is the board's, then the shortest name."""
    owners = {}
    for key, rows in readers.items():
        if len(rows) < 2:
            continue
        mine = [r for r in rows if r.get("region") not in ADDED_BY_RUN] or rows
        fits = [r for r in mine if board_fits_company(key[0], key[1], "", r["company"])] or mine
        owners[key] = min(fits, key=lambda r: (len(r["company"]), r["company"]))["company"]
    return owners


# Each job site has its own queue, so a slow one (Workday spaces its requests half a second apart) never holds
# up the rest. How many of its boards are read at once; never more than parallel_requests.
LANES = {"workday": 3, "website": 8, "other": 4}
WAITING_AFTER = 5  # seconds without any board answering before the run says who it's waiting for
ONCE_A_DAY = dt.timedelta(hours=20)  # a little under a day, so a daily run never just misses it
SAVE_EVERY = 10  # seconds between saving what was read and showing new matches


def lane_of(row, state):
    """Which queue a company waits in: its job site's, or "other" when its board isn't known yet."""
    entry = entry_for(row)
    known = state["resolved"].get(entry)
    if known:
        return known["provider"]
    prefix = entry.split(":", 1)[0] if ":" in entry else ""
    return prefix if prefix in FETCHERS else "other"


TRANSIENT_OUTCOMES = ("retryable", "rate_limited")
RECHECK_AFTER = dt.timedelta(days=2)  # unseen this long on its careers site's list before its own page is asked
RECHECK_EVERY = dt.timedelta(days=3)  # and not asked again sooner
RECHECK_PER_BOARD = 5


def recheck_missing(out, unverified):
    """S02, in the worker thread: ask the own pages of a careers site's postings its list stopped showing. Only for a
    website read that was not complete (a complete read closes them itself), at most RECHECK_PER_BOARD a board."""
    if out.get("provider") != "website" or not out.get("res") or out["res"].get("complete"):
        return
    from .website import posting_page_state
    listed = {p["key"] for p in out.get("postings") or ()}
    board = f"website:{out['res']['slug']}"
    said = {}
    for key, url in [(k, u) for k, u in unverified.get(board, ()) if k not in listed][:RECHECK_PER_BOARD]:
        if stopping():
            break
        try:
            said[key] = posting_page_state(url)
        except RateLimited:
            break
        except Stopped:
            raise
        except Exception:
            said[key] = None
    if said:
        out["rechecked"] = said  # a failure to answer, not evidence about the board


def fetch_all(cfg, state, store, rows, rules, now, max_age, window_start, verify, on_saved=None, everyone=False):
    """Step 1: download each board's full list into the local store, one board per request
    wherever possible. Boards are saved a batch at a time as they're read, and on_saved(boards)
    is called after each batch. everyone: also the companies that gave nothing earlier today (when you
    ask for one by name). Returns (companies.csv changed?, stats)."""
    check_all = cfg.get("check_all_every_run", True)
    # Companies with no board, or nothing readable, are tried once a day at most: they're slow, and rarely change
    recheck = ONCE_A_DAY if check_all else dt.timedelta(days=cfg.get("recheck_not_found_days", 14))
    cap = int(cfg.get("max_detections_per_run", 40))
    detections_left = float("inf") if check_all or cap <= 0 else cap
    stats = Counter()
    rows = expand_sources(state, rows)
    todo = []
    complete_boards = set()
    place_policy = json.dumps([cfg.get("regions", []), cfg.get("locations_exclude", []),
                               cfg.get("onsite_cities", []), cfg.get("remote_regions", [])], sort_keys=True)
    enabled_names = {r["company"] for r in rows}
    # Oldest attempts first within a priority, so a detection cap cannot starve later rows.
    for r in sorted(rows, key=lambda x: (priority_of(x), previous(state, x).get("attempted") or "")):
        prev = previous(state, r)
        base = {"checked": now.isoformat(), "priority": priority_of(r), "region": r.get("region", ""),
                "careers_url": r.get("careers_url", "")}
        if is_manual(r):
            stats["manual"] += 1
            state["companies"][r["company"]] = {**base, "result": "MANUAL", "coverage": "manual",
                                                "error": "Uses its own careers site; check it directly."}
            continue
        missing = prev.get("result") == "NOT FOUND" or (not prev and r.get("status") == "not_found")
        last = parse_date(prev.get("checked")) or parse_date(r.get("verified"))
        # asked for, or changed in your company list since it was last tried
        again = verify or everyone or (prev.get("entry") or entry_for(r)) != entry_for(r) \
            or (prev.get("careers_url") or "") != (r.get("careers_url") or "")
        retry_at = parse_date(prev.get("retry_at"))
        if not again and retry_at and now < retry_at:
            stats["backoff"] += 1
            continue
        snoozed_until = parse_date(prev.get("snoozed_until"))
        if (not again and r.get("region") in ADDED_BY_RUN and snoozed_until and now < snoozed_until
                and prev.get("snooze_policy") == place_policy):
            stats["snoozed"] += 1
            continue
        # D05: a page or board that failed to answer (a timeout, a 5xx, a rate limit) is not "not found". It follows
        # the short retry_at backoff above (5 minutes doubling to about 5 hours) instead of the daily or 14-day wait.
        transient = prev.get("coverage") in TRANSIENT_OUTCOMES
        if missing and not again and last and now - last < recheck and not transient:
            stats["skipped"] += 1
            continue
        if (prev.get("result") == "NO JOBS READ" and not again and last
                and now - last < ONCE_A_DAY and reads_website(r)):
            stats["unreadable"] += 1  # a careers site with nothing readable is tried once a day
            continue
        entry = entry_for(r)
        if (prev.get("result") == "SAME BOARD" and prev.get("entry") == entry and not again
                and prev.get("owner") in enabled_names and prev.get("provider") != "workday"):
            stats["shared"] += 1
            record_health(state, r, prev)
            stats["same_board"] += 1
            continue
        explicit = ":" in entry and entry.split(":", 1)[0] in FETCHERS
        needs_detection = entry not in state["resolved"] and (
            not explicit or (entry.startswith("workday:") and not parse_workday(entry.split(":", 1)[1])[2]))
        if needs_detection:
            if detections_left <= 0:  # finding a board takes many guesses; spread them over runs
                record_health(state, r, {**prev, **base, "result": "PENDING", "coverage": "unresolved",
                                         "error": "Board detection is spread over several runs to avoid rate limits."})
                stats["waiting"] += 1
                continue
            detections_left -= 1
        todo.append(r)

    detail_state, known_boards = store.detail_states(), store.boards()
    # S02: careers-site postings their list stopped showing, unseen for RECHECK_AFTER and not asked within RECHECK_EVERY,
    # get one bounded look at their own page while their company is read (at most RECHECK_PER_BOARD each).
    rechecks = state.setdefault("posting_rechecks", {})
    for key in [k for k, at in rechecks.items() if not (parse_date(at) and now - parse_date(at) < dt.timedelta(days=30))]:
        del rechecks[key]
    unverified = {board: [(k, u) for k, u in items if not (parse_date(rechecks.get(k))
                                                          and now - parse_date(rechecks[k]) < RECHECK_EVERY)]
                  for board, items in store.unverified_postings((now - RECHECK_AFTER).isoformat(), RECHECK_PER_BOARD * 3).items()}
    # Workers share the keys present at scan start. New matches may arrive in on_saved,
    # but catch-up state advances only once, after the last batch has been saved.
    tracked = frozenset(state.get("jobs") or ())
    shown = _shown_boards(state)
    detail_cap = int(cfg.get("max_detail_requests_per_board", 25))
    delay = cfg.get("request_delay_seconds", 0)

    reading = {}  # company -> when its board was started, for saying who a run is waiting for

    def work(row):
        if CANCEL.is_set():
            return {"row": row, "deferred": "the run was cancelled"}
        reading[row["company"]] = time.monotonic()
        try:
            prev = previous(state, row)
            row["_pipeline_offset"] = prev.get("detail_offset", 0)
            consent = row.get("allow_public") == "yes" and row.get("careers_url")
            with scan_context(prev.get("progress"), allow_public=bool(consent)) as scan:
                out = fetch_board(row, state, rules, detail_state, now, max_age, window_start, known_boards,
                                  detail_cap, tracked, store.keep_days, shown)
                scan.attach(out)
            recheck_missing(out, unverified)
            out["attempted"] = True
        except Stopped:
            return {"row": row, "deferred": "the run was cancelled"}
        finally:
            reading.pop(row["company"], None)
        if delay:
            CANCEL.wait(delay)
        return out

    log.info("Reading %d company boards (%d with no job board found yet are tried once a day, %d waiting for detection%s)...",
             len(todo), stats["skipped"], stats["waiting"],
             f", {stats['unreadable']} careers sites with nothing readable are too"
             if stats["unreadable"] else "")
    emit("boards_started", total=len(todo))
    csv_dirty, today = False, now.astimezone().date().isoformat()
    # One board, one company: two companies reading the same board list every job twice, under
    # two names (or under the wrong one). Companies known to share a board aren't read; when a run
    # finds out about a pair, the second waits until the end, when it's clear which one keeps it.
    owners, keeper, held = {}, {}, []

    def board_of(out):
        shared = out.get("provider") and out["provider"] != "website"
        return same_board(out["provider"], out["res"]["slug"]) if shared else None

    def settle(out):
        """Record what reading one company found, and save its postings."""
        nonlocal csv_dirty
        row = out["row"]
        company = row["company"]
        prev = previous(state, row)
        metrics = out.get("metrics") or {"outcome": "cancelled"}
        outcome = metrics["outcome"]
        unread = outcome == "cancelled" and not out.get("attempted") and not out.get("provider")
        if unread:
            stats["cancelled"] += 1  # never asked: its last attempt, cursor and coverage date stay as they were
        board_id = board_of(out)
        owner = owners.get(board_id)
        if owner and owner != company:
            record_health(state, row, {
                "coverage": "shared", "checked": now.isoformat(), "priority": priority_of(row), "region": row.get("region", ""),
                "careers_url": row.get("careers_url", ""), "provider": out["provider"], "slug": out["res"]["slug"],
                "result": "SAME BOARD", "owner": owner, "entry": entry_for(row), "last_ok": prev.get("last_ok"),
                "error": f"Reads the same job board as {owner}, so its jobs are listed there. "
                         f"Give it its own board in your company list if that's wrong."})
            prefix = f"{out['provider']}:{out['res']['slug']}:".lower()
            for key, job in (state.get("jobs") or {}).items():  # its tracked jobs move to the board's company
                if job.get("company") == company and key.lower().startswith(prefix):
                    job["company"] = owner
            if prev.get("result") != "SAME BOARD":
                log.info("  SAME BOARD  %s reads %s's job board (%s); listed once, under %s.",
                         company, owner, out["provider"].title(), owner)
            stats["same_board"] += 1
            return
        record = {"attempted": prev.get("attempted") if unread else now.isoformat(), "metrics": metrics, "entry": entry_for(row),
                  "progress": prev.get("progress", {}) if outcome == "cancelled" else out.get("progress", {}),
                  "detail_offset": prev.get("detail_offset", 0),
                  "checked": prev.get("checked") if unread else now.isoformat(),
                  "priority": priority_of(row),
                  "region": row.get("region", ""), "careers_url": row.get("careers_url", ""),
                  "last_ok": prev.get("last_ok"), "last_complete": prev.get("last_complete")}  # last complete unscoped read
        if outcome in ("retryable", "rate_limited", "blocked"):
            attempts = min(6, prev.get("failures", 0) + 1)
            jitter = zlib.crc32(company.encode()) % 300
            record.update(failures=attempts, retry_at=(now + dt.timedelta(minutes=5 * 2**attempts, seconds=jitter)).isoformat())
        if not unread and not out.get("provider") and prev.get("provider") and prev.get("slug"):
            store.mark_unverified(f"{prev['provider']}:{prev['slug']}", now.isoformat())
            record.update(provider=prev["provider"], slug=prev["slug"])
        if out.get("deferred"):
            record.update({k: prev[k] for k in ("provider", "slug", "open") if k in prev})
            record.update(result="RETRY", coverage=outcome, error="Read paused. Retry later.",
                          before=prev.get("before") if prev.get("result") == "RETRY" else prev.get("result"))
            record_health(state, row, record)
            stats["deferred"] += 1
            return
        if out.get("error"):
            record.update(result="ERROR", coverage=outcome, error="Board read failed. Check the source or retry.")
            record_health(state, row, record)
            log.warning("%s: %s", company, out["error"])
            return
        if out.get("missing"):
            if outcome in TRANSIENT_OUTCOMES:
                why = "The site didn't answer this time. Tried again within a few hours."
            elif reads_website(row) or (SETTINGS["career_sites"] and row.get("careers_url")):
                why = ("The careers page could not be loaded (it may be down or block scripts). "
                       "Tried again once a day.")
            else:
                why = ("No job board found yet (board names are guessed again once a day). Add the "
                       "careers_url or slug in your company list (Companies screen), or run --find-career-pages.")
            record.update(result="NOT FOUND", coverage=outcome, error=why, entry=entry_for(row))
            record_health(state, row, record)
            if row.get("status") != "not_found":
                row.update(status="not_found", verified=today)
                csv_dirty = True
            return

        provider, res = out["provider"], out["res"]
        slug = res["slug"]
        # A website is identified by its careers_url, so the slug column stays empty for it.
        csv_slug = "" if provider == "website" and row.get("careers_url") else slug
        if (row.get("board"), row.get("slug"), row.get("status")) != (provider, csv_slug, "ok"):
            if res.get("switch_to"):
                log.info("  BOARD  %s: careers page uses %s (%s); reading it directly from now on.",
                         company, provider.title(), slug)
            row.update(board=provider, slug=csv_slug, status="ok", verified=today)
            csv_dirty = True
        board = f"{provider}:{slug}"
        complete = outcome in ("complete", "empty_verified") and not stopping()
        pending = res.get("pending_details", 0)
        record.update(detail_offset=res.get("next_detail", 0))
        stats["pending_details"] += pending
        if shown is not None and board not in shown:
            # Older jobs still waiting for a description must keep their first-look exemption.
            reads = state.setdefault("catchup_reads", {})
            reads[board] = reads.get(board, 0) + 1
            if (complete and not res.get("pending_matches", 0)) or reads[board] >= CATCHUP_READS:
                complete_boards.add(board)
                del reads[board]
        store.save_board(board, company, provider, out["postings"], now, complete,
                         board not in known_boards, commit=False, keep_keys=tracked)
        if out.get("rechecked"):  # S02: what missing postings' own pages said, applied after this read's save
            store.resolve_unverified(board, out["rechecked"], now.isoformat())
            rechecks = state.setdefault("posting_rechecks", {})
            for key, said in out["rechecked"].items():
                rechecks[key] = now.isoformat()
                stats["recheck_" + (said or "unknown")] += 1
        stats.update(store.last_save)
        metrics.update(store.last_save, pending_details=pending)
        stats["new_postings"] += store.last_save["new"]
        stats["fetched"] += 1
        stats["details"] += out["details"]
        nothing_read = provider == "website" and not out["postings"]
        coverage = outcome if not stopping() else "cancelled"
        stats["coverage_" + coverage] += 1
        stats["posting_records_received"] += len(out["postings"])
        record.update(coverage=coverage, last_complete=now.isoformat() if coverage in ("complete", "empty_verified")
                      else prev.get("last_complete"))
        record.update(result="NO JOBS READ" if nothing_read else "OK", provider=provider, slug=slug,
                      open=len(out["postings"]), error=res.get("note", ""), partial=not complete,
                      last_ok=now.isoformat())
        if nothing_read:
            record["entry"] = entry_for(row)
        if res.get("system"):
            record["system"] = res["system"]
        if row.get("region") in ADDED_BY_RUN and AWAY_RUNS:
            # Only a complete, unscoped read with known non-matching locations is evidence
            # for reducing scan frequency. A partial/unknown read must not snooze a company.
            postings = out["postings"]
            placed = [p["locations"] for p in postings if p.get("locations")]
            away = 0
            if (complete and not pending
                    and placed and len(placed) == len(postings)
                    and not any(rules.region_for(l) or location_unclear(l, rules) for l in placed)):
                previous_away = prev.get("away", 0) if prev.get("snooze_policy") == place_policy else 0
                away = previous_away + 1
            record.update(away=away, snooze_policy=place_policy, entry=entry_for(row))
            if away >= AWAY_RUNS and is_enabled(row):
                record["snoozed_until"] = (now + AWAY_SNOOZE).isoformat()
                record["error"] = (record["error"] + " " if record["error"] else "") + \
                    "No jobs in your places; next automatic check in 24 hours. You can check now."
                stats["newly_snoozed"] += 1
                log.info("  SNOOZED  %s: automatic recheck in 24 hours.", company)
        record_health(state, row, record)

    def save(batch):
        """Save these boards in one go, then let the caller look for matches in them."""
        saved = []
        for out in batch:
            board_id = board_of(out)
            if board_id and keeper.setdefault(board_id, out["row"]) is not out["row"]:
                held.append(out)
                continue
            settle(out)
            if out.get("provider"):
                saved.append(f"{out['provider']}:{out['res']['slug']}")
            out["postings"] = None  # saved: no need to keep them in memory
        store.db.commit()
        if saved and on_saved:
            on_saved(saved)

    started = last_note = last_save = last_answer = time.monotonic()
    lanes = defaultdict(list)
    for row in todo:
        lanes[lane_of(row, state)].append(row)
    at_once = max(1, int(cfg.get("parallel_requests", 8)))
    answers, batch, done = queue.Queue(), [], 0
    # Each site keeps its own workers. Queue two reads per worker instead of one future for every
    # selected board; a slow site then cannot pile up the others' results.
    pools, slots = [], []

    def launch(slot, row):
        future = slot["pool"].submit(work, row)
        future.add_done_callback(lambda finished, owner=slot: answers.put((owner, finished)))
        slot["inflight"] += 1

    def fill(slot):
        rows = slot["rows"]
        while not CANCEL.is_set() and slot["inflight"] < slot["cap"] and slot["next"] < len(rows):
            launch(slot, rows[slot["next"]])
            slot["next"] += 1

    def take(out):
        nonlocal done, last_answer, last_note, batch, last_save
        done, last_answer = done + 1, time.monotonic()
        if out.get("attempted"):
            metrics = out["metrics"]
            for metric in ("pages", "raw", "invalid", "duplicates"):
                stats[metric] += metrics.get(metric) or 0
            stats["unknown_raw"] += metrics.get("raw") is None
            stats["partial"] += metrics["outcome"] not in ("complete", "empty_verified")
            if metrics.get("raw") is not None:
                stats["unclassified_raw"] += max(0, metrics["raw"] - metrics["invalid"]
                                                - metrics["duplicates"] - len(out.get("postings", [])))
        batch.append(out)
        outcome = ("error" if out.get("error") else "paused" if out.get("deferred")
                   else "missing" if out.get("missing") else "read")
        emit("board_done", done=done, total=len(todo), company=out["row"]["company"],
             ok=outcome == "read", outcome=outcome)
        if done == len(todo) or time.monotonic() - last_note >= 30:
            last_note = time.monotonic()
            log.info("  ...%d of %d boards read (%.1f min)", done, len(todo), (last_note - started) / 60)
        # Also save once a full worker window is waiting. The time interval still flushes slower
        # sites; this only stops a fast site from holding every unread result until that interval.
        pending_limit = sum(slot["cap"] for slot in slots) or 1
        if batch and done < len(todo) and not CANCEL.is_set() and (
                len(batch) >= pending_limit or time.monotonic() - last_save >= SAVE_EVERY):
            save(batch)
            batch.clear()
            last_save = time.monotonic()

    try:
        for lane, rows in lanes.items():
            workers = min(at_once, LANES.get(lane, 2))
            pool = ThreadPoolExecutor(max_workers=workers, initializer=part_of_run,
                                      initargs=(True, run_event_id()))
            pools.append(pool)
            slot = {"pool": pool, "rows": rows, "next": 0, "inflight": 0, "cap": workers * 2}
            slots.append(slot)
            fill(slot)
        while done < len(todo):
            if CANCEL.is_set():
                for slot in slots:  # boards not started are recorded without joining the worker queue
                    rows = slot["rows"]
                    while slot["next"] < len(rows):
                        take({"row": rows[slot["next"]], "deferred": "the run was cancelled"})
                        slot["next"] += 1
                if all(slot["inflight"] == 0 for slot in slots):
                    break
            try:
                slot, future = answers.get(timeout=1)
            except queue.Empty:
                if time.monotonic() - last_answer >= WAITING_AFTER and not CANCEL.is_set():
                    last_answer = time.monotonic()
                    slow = [c for c, _ in sorted(list(reading.items()), key=lambda x: x[1])]
                    if slow:
                        emit("waiting", companies=slow[:10])
                        log.info("  Waiting for %s to answer.", ", ".join(slow[:5]) + (f" and {len(slow) - 5} more" if len(slow) > 5 else ""))
                continue
            slot["inflight"] -= 1
            take(future.result())
            fill(slot)
    finally:
        for pool in pools:
            pool.shutdown(wait=True, cancel_futures=True)
    if CANCEL.is_set():
        log.info("Run cancelled: boards not read yet were left for the next run.")

    emit("phase", name="postings")  # the boards are read; saving the last of what they listed
    save(batch)
    if held:
        readers = defaultdict(list)
        for out in held:
            readers[board_of(out)] = readers[board_of(out)] or [keeper[board_of(out)]]
            readers[board_of(out)].append(out["row"])
        owners.update(board_owners(readers))
        # The winner first if it was waiting, then everyone else is listed as sharing its board.
        for out in sorted(held, key=lambda o: owners.get(board_of(o)) != o["row"]["company"]):
            settle(out)
        for board_id in readers:
            first = keeper[board_id]
            if owners.get(board_id) not in (None, first["company"]):
                was = state["companies"][first["company"]]
                settle({"row": first, "provider": was["provider"], "res": {"slug": was["slug"]}, "postings": []})
                stats["fetched"] -= 1
        store.db.commit()
        if on_saved:
            on_saved([f"{o['provider']}:{o['res']['slug']}" for o in held])
    mark_catchup_shown(state, complete_boards)
    state["scan_ledger"] = ledger_for(state, rows, stats, stopping())
    return csv_dirty, stats


RUN_LABELS = {"full": "Checked every company", "refilter": "Re-filtered saved postings",
              "since": "Checked every company, listed since last check", "search": "Searched the web, checked every company",
              "career_pages": "Found job boards", "check": "Checked one company"}


class RunControl:
    """Keep an early Stop request with the run that owns it, even before its lock is acquired."""

    def __init__(self):
        self.lock = threading.Lock()
        self.requested = self.attached = self.sealed = False
        self.cancelled = False

    def cancel(self):
        with self.lock:
            if self.sealed:
                return False
            self.requested = True
            if self.attached:
                CANCEL.set()
            return True

    def attach(self):
        with self.lock:
            self.attached = True
            CANCEL.clear()
            if self.requested:
                CANCEL.set()

    def is_cancelled(self):
        with self.lock:
            return self.cancelled or self.requested or CANCEL.is_set()

    def seal(self):
        with self.lock:
            if not self.sealed:
                self.cancelled = self.requested or CANCEL.is_set()
                self.sealed = True
            return self.cancelled

    def detach(self):
        with self.lock:
            if self.attached:
                CANCEL.clear()
            self.attached = False
            self.sealed = True


def run_once(cfg, since_check=False, hours=None, verify=False, offline=False,
             search=None, look_back=None, find_pages=False, only=None, label=None, source="command line",
             *, started=None, run_id=None, control=None, scheduled_slot=None, summary=None, raise_if_busy=False):
    """search: True runs the web search now, False skips it, None runs it when it is due.
    only: read just these companies (names), or "missing" for the ones with no board or nothing
    readable. Only one run happens at a time across the app, terminals and the scheduled task.
    Every run is recorded for the app's Activity screen."""
    run_id = run_id or uuid.uuid4().hex
    label = label or (RUN_LABELS["refilter"] if offline else RUN_LABELS["search"] if search
                      else RUN_LABELS["since"] if since_check else RUN_LABELS["full"])
    summary = {} if summary is None else summary
    companies_added = summary.setdefault("companies_added", [])

    def note_added(kind, data):
        if kind == "company_added" and data.get("run_id") == run_id:
            companies_added.append((data["company"], data.get("how", "")))

    on_event(note_added)
    try:
        return _run_lifecycle(
            cfg, label, source, offline, summary, started, run_id, control, scheduled_slot,
            lambda now, lifecycle: _run_once(cfg, since_check, hours, verify, offline, search,
                                              look_back, find_pages, only, summary, now, lifecycle),
            raise_if_busy=raise_if_busy)
    finally:
        off_event(note_added)


def _try(fn, *args):
    """Run history is a convenience: never let it stop a run."""
    try:
        return fn(*args)
    except Exception as exc:
        log.debug("Could not record the run: %s", exc)
        return None


def _run_lifecycle(cfg, label, source, offline, summary, started, run_id, control, scheduled_slot, work,
                   *, raise_if_busy=True):
    lock, control = RunLock(), control or RunControl()
    if not lock.acquire():
        emit("run_skipped", run_id=run_id, reason="busy")
        if raise_if_busy:
            raise Busy("Another Pathfinder run is in progress. Try again when it finishes.")
        log.warning("Another Pathfinder run is in progress, so this one was skipped.")
        return []
    record = None
    # These settings are shared for historical reasons; don't leave a finished run's working
    # state (including its mutable website page cache) attached to the process.
    before = SETTINGS.copy()
    try:
        if scheduled_slot is not None:
            baseline = scan_baseline(cfg)
            if baseline is None or baseline >= scheduled_slot:
                emit("run_skipped", run_id=run_id, reason="covered")
                return []
        control.attach()
        part_of_run(run_id=run_id)
        now = started or dt.datetime.now(dt.timezone.utc)
        LIMITER.reset()
        record_attempt(cfg, now)
        record = _try(start_run_record, cfg, label, source, now)
        emit("run_started", offline=offline, label=label, started=now.isoformat())
        found = work(now, control) if not stopping() else []
        status = "cancelled" if control.seal() else "finished"
        finished = dt.datetime.now(dt.timezone.utc)
        if record:
            _try(finish_run_record, cfg, record, status, summary, finished)
        emit("run_finished", status=status, finished=finished.isoformat(), new=len(found))
        return found
    except (Stopped, KeyboardInterrupt) as exc:
        finished = dt.datetime.now(dt.timezone.utc)
        if record:
            _try(finish_run_record, cfg, record, "cancelled", summary, finished)
        emit("run_finished", run_id=run_id, status="cancelled", finished=finished.isoformat(), new=0)
        if isinstance(exc, KeyboardInterrupt):
            raise
        return []
    except Exception as exc:
        finished = dt.datetime.now(dt.timezone.utc)
        if record:
            _try(finish_run_record, cfg, record, "failed", {**summary, "error": str(exc)}, finished)
        emit("run_failed", run_id=run_id, error=str(exc), finished=finished.isoformat())
        raise
    finally:
        for key in SETTINGS.keys() - before.keys():
            SETTINGS.pop(key, None)
        SETTINGS.update(before)
        part_of_run(False)
        control.detach()
        lock.release()


def _run_once(cfg, since_check=False, hours=None, verify=False, offline=False,
              search=None, look_back=None, find_pages=False, only=None, summary=None, now=None, control=None):
    started = time.monotonic()
    SETTINGS["search_terms"] = cfg.get("search_terms") or SETTINGS["search_terms"]
    SETTINGS["max_pages"] = int(cfg.get("max_pages_per_search", 10))
    SETTINGS["backoff"] = float(cfg.get("rate_limit_backoff_seconds", 30))
    SETTINGS["host_intervals"] = {**SETTINGS["host_intervals"], **cfg.get("host_min_interval_seconds", {})}
    SETTINGS["website_interval"] = float(cfg.get("website_seconds_between_requests", 1.0))
    SETTINGS["career_sites"] = bool(cfg["career_sites"]["enabled"])
    SETTINGS["site_pages_per_run"] = int(cfg["career_sites"]["max_new_pages_per_site"])
    retry = float(cfg.get("retry_board_search_hours", 24))
    SETTINGS["guess_every"] = (dt.timedelta(hours=retry) if cfg.get("check_all_every_run", True) and retry > 0
                               else None)
    with _ROBOTS_LOCK:
        _ROBOTS.clear()
    rules = Rules(cfg)
    SETTINGS["rules"] = rules
    SETTINGS["countries"], unknown = scoping_countries(cfg)
    if unknown and not offline:
        log.info("Workday companies are read in full: %s.", unknown)
    excel_path = BASE / cfg.get("excel_file", "job_tracker.xlsx")
    state = load_state(cfg)  # tracked jobs come from postings.db; Excel edits apply until the app is used
    run_times = clocks(cfg, state)
    if run_times["last_check"]:
        state["last_check"] = run_times["last_check"]
    SETTINGS["website_pages"] = state.setdefault("website_pages", {})
    state.pop("rejected", None)  # replaced by the local postings store
    since_check = since_check or (not offline and only is None and cfg.get("since_last_check_by_default", False))
    window_start = check_window(cfg, state, now, since_check, hours)
    if window_start:
        log.info("CHECK  looking for postings since %s (last check: %s)",
                 window_start.astimezone().strftime("%Y-%m-%d %H:%M"),
                 to_local_naive(state.get("last_check")) or "never")


    # How old a posting may be when first found. --hours widens it for that run only.
    max_age = rules.max_age
    if hours:
        max_age = max(max_age, dt.timedelta(hours=hours))
    SETTINGS["window_days"] = max_age.total_seconds() / 86400
    SETTINGS["unsorted_pages"] = int(cfg.get("unsorted_scan_pages", 25))

    # Legacy cleanup must honor the same user activity as settings and offline refilters.
    # Only load separate activity for legacy rows that would otherwise be removed.
    protected = None
    pruned = 0
    for key, j in list(state["jobs"].items()):
        if (j.get("status") or "New") != "New" or not unacted(j):
            continue
        dropped = key.split(":", 1)[0] in DROPPED_SOURCES
        if not dropped:
            if "allowed_age_h" in j or j.get("catchup"):
                continue
            posted, found = parse_date(j.get("posted")), parse_date(j.get("found"))
            if not posted or not found or found - posted <= rules.max_age + dt.timedelta(hours=1):
                continue
        if protected is None:
            with closing(connect(cfg)) as db:
                protected = job_action_keys(db)
        if key not in protected:
            del state["jobs"][key]
            if not dropped:
                pruned += 1
    state.pop("feeds", None)
    if pruned:
        log.info("Removed %d older postings that did not meet the %d-hour limit when found.",
                 pruned, rules.max_age.total_seconds() // 3600)

    all_rows = load_company_rows(cfg)
    summary = {} if summary is None else summary
    companies_added = summary.setdefault("companies_added", [])
    before = snapshot(all_rows)
    # Changes of an earlier run that couldn't be saved go in first, so this run reads those companies too.
    # The files with a new list that this run is responsible for: its own, and one that a killed run noted.
    replacements = [f for f in [left_behind(state.get(WAITING), companies_path(cfg))] if f]
    if went_in(state.get(WAITING), companies_path(cfg)):
        state.pop(WAITING)  # the last run was killed right after it saved the list
    recovered = put_back(all_rows, state.get(WAITING), review=cfg["search"]["new_companies"] == "review")
    if recovered:
        log.info("Adding %d change%s to the company list that couldn't be saved earlier: %s.", len(recovered),
                 "" if len(recovered) == 1 else "s", ", ".join(recovered[:10]))

    def save_list(dirty):
        """Save the company list, and what was searched and looked at. Killed at any point, the next run has each
        company once: what changed is in the state before the list is replaced, with the name of the file that
        replaces it (went_in). A list that can't be saved leaves its changes there."""
        nonlocal before

        def note(changes, file):
            replacements.append(file)
            if changes:
                state[WAITING] = {**changes, "at": now.isoformat(), "saving": file.name,
                                  "sum": checksum(file), "list": str(companies_path(cfg))}
                save_discovery(state)

        try:
            saved, _ = commit_company_rows(cfg, all_rows, dirty=dirty, before=before, note=note)
        except OSError as exc:  # the disk is full, or the folder can't be written to
            log.warning("Couldn't save the company list: %s", exc)
            saved = False
        waiting = None if saved else made_by_run(before, all_rows)
        if saved:
            before = snapshot(all_rows)
        if waiting:
            state[WAITING] = {**waiting, "at": now.isoformat()}
        else:
            state.pop(WAITING, None)
        save_discovery(state)
        # Only now. Without its file, the changes would count as saved.
        while replacements:
            drop_prepared(replacements.pop())
        return saved

    keeping = True

    def charged():
        """Save that a web search was counted before it is sent, for older versions, and keep what the ones before it
        found (search.found), so that a run that is killed doesn't lose it. Given up for this run when the state is
        busy: waiting before every search would take longer than the searches."""
        nonlocal keeping
        keeping = keeping and save_discovery(state, or_keep=False)

    targeted = only is not None and only != "missing"
    if targeted:
        search = False  # checking one company: no web search
    if only is not None:
        SETTINGS["guess_every"] = None  # asked for by name: guess board names now, not once a day
    listed_before = boards_in_list(state, all_rows)  # first: what is added next is new in this run
    csv_dirty = bool(recovered)
    if add_found_earlier(cfg, state, all_rows, now):
        csv_dirty = True
        # They wait like other unsaved changes from the next save of the state on, which no longer has search.found.
        # A run that is killed before it saves the list would lose them otherwise.
        state[WAITING] = {**(state.get(WAITING) or {}), **made_by_run(before, all_rows), "at": now.isoformat()}
    if not offline:  # step 0: look for companies you are not watching yet
        steps = []
        if search is True or (search is None and search_due(cfg, state, now)):
            steps.append(("search", lambda: run_search(cfg, state, all_rows, now, look_back, charged=charged)))
        if find_pages or (only is None and search is not False):  # companies with no job board: find one
            steps.append(("career_pages", lambda: find_career_pages(cfg, state, all_rows, now, all_now=find_pages)))
        if only is None and cfg["explore"].get("enabled"):
            steps.append(("explore", lambda: explore(cfg, state, all_rows, rules, now)))
        for name, find in steps:
            if stopping():
                break
            # Once you stop the run, the steps left are skipped and what was found so far is saved.
            emit("phase", name=name)
            try:
                csv_dirty = find() or csv_dirty
            except Stopped:
                csv_dirty = True
            finally:
                csv_dirty = not save_list(csv_dirty)
        if only is None:
            # Requests so far went into finding companies. Reading the boards comes after this.
            summary["discovery"] = run_figures(state, all_rows, now, sum(LIMITER.counts.values()), listed_before)
    csv_dirty = rescore(all_rows) or csv_dirty
    scores = {r["company"]: (r.get("score", ""), r.get("tier", "")) for r in all_rows}
    rows = sorted((r for r in all_rows if is_enabled(r)),
                  key=lambda r: (priority_of(r), r["company"].lower()))
    names = {r["company"] for r in rows}
    for stale in [e for e in state["companies"] if e not in names]:
        del state["companies"][stale]
    listed = {r["company"] for r in all_rows}
    for health, keep in ((state.get("source_health", {}), names), (state.get("additional_sources", {}), listed)):
        for stale in [e for e in health if e not in keep]:
            del health[stale]
    if only == "missing":  # just the companies with no board found or nothing readable
        rows = [r for r in rows if state["companies"].get(r["company"], {}).get("result")
                in (None, "NOT FOUND", "NO JOBS READ", "PENDING", "RETRY") or r.get("status") in ("", "not_found")]
    elif targeted:
        rows = [r for r in rows if r["company"] in set(only)]

    keep_days = float(cfg.get("keep_postings_days", 5))
    # Compressed text of untracked open postings; tracked descriptions are protected. 0 = no cap.
    text_budget = int(cfg.get("open_text_budget_mib", 64)) * 1024 * 1024 or sys.maxsize
    store = PostingStore(BASE / cfg.get("postings_db", "postings.db"), keep_days,
                         open_text_budget_bytes=text_budget)
    prepare_catchup(state, store, now)
    share = megabytes = 0
    try:
        gone = store.forget_providers(DROPPED_SOURCES)
        if gone:
            log.info("Removed %d saved postings from job feeds Pathfinder no longer reads.", gone)
        stats, new_jobs = Counter(), []

        def track_new(boards=None):
            """Put new matches in your tracker. During a run (boards given) they're saved at once, so
            you can open them and apply while the rest is still being read."""
            fresh = {}
            for m in find_new_matches(store, state, rules, now, max_age, window_start, boards):
                age_h = round(max_age.total_seconds() / 3600, 1)
                if m.get("catchup"):
                    age_h = max(age_h, 24 * 365)
                fresh[m["key"]] = state["jobs"][m["key"]] = {
                    **m, "found": now.isoformat(), "status": "New", "notes": "", "open": True,
                    "level": level_for(m["title"]), "posted": m["posted"].isoformat() if m["posted"] else None,
                    "allowed_age_h": age_h}
                new_jobs.append(f"{m['company']}: {m['title']} ({m['region']})")
                summary.setdefault("new_keys", []).append(m["key"])
            if fresh and boards is not None:
                add_found(cfg, fresh)
            for line in new_jobs[len(new_jobs) - len(fresh):]:
                emit("new_match", text=line)
            if fresh and boards is not None:
                emit("matches_saved", count=len(fresh))

        if not offline:  # step 1: download
            changed, stats = fetch_all(cfg, state, store, rows, rules, now, max_age, window_start, verify, track_new,
                                       everyone=only is not None)
            csv_dirty = changed or csv_dirty
        save_list(csv_dirty)
        unsaved = waiting_names(state.get(WAITING))
        if unsaved:
            # Don't say that a company was added while it isn't in the list yet.
            summary["companies_unsaved"] = unsaved
            companies_added[:] = [c for c in companies_added if c[0] not in unsaved]
            log.warning("%d found compan%s not in %s yet: it couldn't be saved. The next run tries again. Close it if "
                        "it's open in another program.", len(unsaved), "y is" if len(unsaved) == 1 else "ies are",
                        companies_path(cfg).name)
            emit("companies_unsaved", count=len(unsaved))
        elif recovered:
            summary["companies_recovered"] = recovered
            emit("companies_recovered", count=len(recovered))

        # Step 2: filter locally against everything saved.
        emit("phase", name="filter")
        if offline:
            from .filters import prune_unacted, set_aside, take_off
            candidates = prune_unacted(store, state["jobs"], rules, now, max_age)
            # The run has changed its copy of the jobs by now, so only what somebody did to a row counts.
            with closing(connect(cfg)) as db:
                removed = take_off(db, candidates, state["jobs"], now.isoformat(), as_read=False, add=True)
                set_aside(db, store, state["jobs"], removed, rules, now)
            if removed:
                log.info("Re-filter removed %d unacted matches that no longer pass your settings.", len(removed))
                summary["pruned"] = len(removed)
        track_new()
        # Corrected titles, places, links and dates reach your tracker; what you decided or wrote stays.
        moved = {k: j.get("locations") for k, j in state["jobs"].items()}
        store.refresh_projection(state["jobs"])
        for key, j in state["jobs"].items():
            if j.get("locations") != moved[key]:
                j["region"] = rules.region_for(j["locations"]) or j.get("region", "")
        status = store.status_of(state["jobs"].keys())  # keep open/closed in step with the boards
        for key, j in state["jobs"].items():
            if key in status:
                if j.get("open") and not status[key]:
                    j["closed"] = now.isoformat()
                j["open"] = status[key]
        tracked_open = Counter(j["company"] for j in state["jobs"].values() if j.get("open"))
        for name, c in state["companies"].items():
            c["matches"] = tracked_open.get(name, 0)
        emit("phase", name="export")
        csv_name = cfg.get("all_postings_csv", "all_postings.csv")
        if csv_name:  # "" turns the spreadsheet copy off
            hours_kept = float(cfg.get("all_postings_hours", 24))
            previous = parse_date(run_times["last_scan"] or run_times["schedule_legacy_baseline"])
            if hours_kept and previous:  # never shorter than the gap since the last run
                hours_kept = max(hours_kept, (now - previous).total_seconds() / 3600 + 1)
            store.export_csv(BASE / csv_name, state["jobs"], hours=hours_kept, now=now)
        gone, dropped = store.prune(keep_days, state["jobs"], now)
        if gone or dropped:
            log.info("Saved postings cleanup: %d taken-down postings deleted, %d descriptions evicted "
                     "under the retention policy (open posting records remain).", gone, dropped)
        if not offline:
            from .filters import decide_postings, review_counts
            decide_postings(store, rules, now, budget=REVIEW_SECONDS, stop=stopping)
            try:
                with closing(connect(cfg)) as db:
                    skipped = json.loads(get_meta(db, "close_matches_skipped", "[]") or "[]")
            except (ValueError, sqlite3.Error):
                skipped = []
            found, _ = review_counts(store, state["jobs"], rules,
                                     {r["company"] for r in all_rows if not is_enabled(r)},
                                     skipped if isinstance(skipped, list) else [])
            excluded = found.pop("excluded", 0) + found.pop("disabled", 0) + found.pop("skipped", 0)
            state.setdefault("scan_ledger", {}).update(
                finished=now.isoformat(), evicted=dropped, tracked=len(new_jobs),
                outcomes={k: v for k, v in {**found, "excluded": excluded}.items() if v})
        share, megabytes = store.free_share()
        saved_total, saved_open = store.counts()
    finally:
        store.close()
    if megabytes >= 20 and not stopping():  # can take a while, so a stopped run leaves it for the next
        # Give the freed space back to the disk. Skipped quietly if the app is busy with the file.
        try:
            with closing(sqlite3.connect(BASE / cfg.get("postings_db", "postings.db"), timeout=5)) as db:
                db.execute("VACUUM")
            log.info("postings.db made smaller: %.0f MB given back.", megabytes)
        except sqlite3.Error as exc:
            log.info("postings.db wasn't made smaller this time (%s); trying again next run.", exc)

    report = []
    if window_start:
        # Everything that appeared in the gap, including jobs a background run already picked up.
        # Uses the board's publish time when it has one, otherwise when this script first saw it.
        # A posting shown in any earlier check is never shown again (except in an --hours look).
        for j in state["jobs"].values():
            appeared = parse_date(j.get("posted")) or parse_date(j["found"])
            if j.get("open") and appeared >= window_start and (hours or not j.get("reported")):
                report.append(j)
        report.sort(key=lambda j: j.get("posted") or j["found"], reverse=True)
        state["last_check_report"] = {"from": window_start.isoformat(), "to": now.isoformat(),
                                      "keys": [j["key"] for j in report]}
    state["last_run"] = now.isoformat()
    scan = not offline and only is None
    # Save the report cursor with this run's results. A stop or failure skips it, and the
    # database clock below is what scheduling reads.
    if scan and window_start and not hours and not control.is_cancelled():
        state["last_check"] = now.isoformat()
        for j in report:
            j["reported"] = now.isoformat()

    emit("phase", name="save")
    save_state(cfg, state, since=now)  # keeps edits made in the app during the run
    # This run is now last_run. Age New matches the run did not just present; a last-run
    # match that is already past two days waits for the app to open it.
    from .aging import age_saved_jobs
    state["jobs"] = age_saved_jobs(cfg, present=False, now=now, last_run=now)
    write_excel(excel_path, state, cfg, scores)

    if offline:
        log.info("Re-filtered %d saved open postings locally (no requests made).", saved_open)
    else:
        sites = ", ".join(f"{s} {n}" for s, n in LIMITER.counts.most_common())
        log.info("Read %d boards with %d requests (%s). %d paused by rate limits and retried next run.",
                 stats["fetched"], sum(LIMITER.counts.values()), sites or "none", stats["deferred"])
        log.info("All postings: %d open saved locally, %d new this run, %d descriptions downloaded.",
                 saved_open, stats["new_postings"], stats["details"])
    open_total = sum(1 for j in state["jobs"].values() if j.get("open"))
    summary.update(
        minutes=round((time.monotonic() - started) / 60, 1), boards_read=stats["fetched"],
        boards_paused=stats["deferred"], boards_snoozed=stats["snoozed"],
        boards_newly_snoozed=stats["newly_snoozed"], requests=sum(LIMITER.counts.values()),
        by_site=dict(LIMITER.counts.most_common(8)), new_postings=stats["new_postings"],
        posting_records_received=stats["posting_records_received"],
        board_coverage={kind: stats["coverage_" + kind] for kind in ("complete", "empty_verified", "scoped", "partial")},
        new_matches=new_jobs, open_matches=open_total, saved_open=saved_open, offline=offline,
        companies=sorted(only) if only is not None and only != "missing" else None)
    log.info("%d new matches, %d open matches in your tracker. Run took %.1f minutes.",
             len(new_jobs), open_total, (time.monotonic() - started) / 60)
    for line in new_jobs:
        log.info("  NEW  %s", line)
    if new_jobs and not offline:
        from .alerts import new_matches as phone_alert
        phone_alert(cfg, [state["jobs"][k] for k in summary.get("new_keys", [])] or new_jobs)
    if companies_added and cfg["alerts"].get("companies_added", True):
        from .alerts import companies_added as phone_companies, companies_message
        phone_companies(cfg, companies_added)
        if cfg.get("desktop_notifications", True):
            notify_text(*companies_message(companies_added))
    if window_start:
        log.info("CHECK  %d posting%s since your last check:", len(report), "" if len(report) == 1 else "s")
        for j in report:
            log.info("  SINCE  %s: %s (%s)  %s", j["company"], j["title"], j["region"], j.get("url", ""))
        if report and cfg.get("desktop_notifications", True):
            notify(len(report), "\n".join(f"{j['company']}: {j['title']}" for j in report[:5]))
    elif new_jobs and cfg.get("desktop_notifications", True):
        notify(len(new_jobs), "\n".join(new_jobs[:5]))
    if not control.seal() and (scan or offline):
        reported = [j["key"] for j in report] if scan and window_start and not hours else None
        complete_run(cfg, now, scan=scan, refilter=offline, reported=reported)
    return report if window_start else new_jobs


__all__ = [n for n in list(globals()) if not n.startswith("__")]
