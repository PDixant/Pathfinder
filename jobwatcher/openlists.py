"""Open company lists: thousands of companies' job boards, from a public list kept on GitHub
(jayraj0975/public-ats-job-feeds, checked live by its author). Most of those companies hire
nowhere near you, so each run reads a batch of boards once and keeps a company only when it has
an open job with one of your titles in one of your regions. The rest are looked at again after
a couple of months. Kept companies are added to your company list like ones found by search.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .base import *  # noqa: F401,F403
from .boards import *  # noqa: F401,F403
from .discovery import merge_found_boards
from .filters import location_unclear

LIST_URL = "https://raw.githubusercontent.com/jayraj0975/public-ats-job-feeds/main/data/seed_slugs.json"
LIST_FILE = "open_company_list.json"
REFRESH_LIST = dt.timedelta(days=7)
# The boards in the list that Pathfinder can read. Workable is left out: it allows the fewest
# requests, and your own companies on it need that allowance.
READABLE = ("greenhouse", "ashby", "lever", "bamboohr", "breezy")


def download_list():
    """The list from GitHub, which serves it as plain text (so the JSON-only reader would refuse it)."""
    from .website import get_page  # website.py imports the job boards, which this module imports too
    try:
        got = get_page(LIST_URL, accept="application/json,text/plain;q=0.9,*/*;q=0.5", max_bytes=20_000_000)
        return json.loads(got[1]) if got else None
    except (ValueError, RateLimited, requests.RequestException) as exc:
        log.info("Open company list: download failed (%s).", exc.__class__.__name__)
        return None


def load_list(state, now):
    """[(provider, slug)] from the open list, downloaded once a week and kept in the folder."""
    path = BASE / LIST_FILE
    st = state.setdefault("explore", {})
    fetched = parse_date(st.get("list_downloaded"))
    data = None
    if not path.exists() or not fetched or now - fetched > REFRESH_LIST:
        data = download_list()
        if isinstance(data, dict) and isinstance(data.get("boards"), dict):
            tmp = path.with_name(path.stem + ".saving.json")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            replace_file(tmp, path)
            st["list_downloaded"] = now.isoformat()
        else:
            data = None
    if data is None and path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            data = None
    boards = (data or {}).get("boards") or {}
    by_provider = {p: [s for s in boards.get(p) or [] if isinstance(s, str) and s.strip()] for p in READABLE}
    # Interleave the providers so one batch spreads its requests over several sites at once.
    out, longest = [], max((len(v) for v in by_provider.values()), default=0)
    for i in range(longest):
        for p in READABLE:
            if i < len(by_provider[p]):
                out.append((p, by_provider[p][i].strip()))
    return out


# Boards a job system keeps for demos and tests, not a real company: "blankexampleinstance", "acme-sandbox".
TEST_BOARD = re.compile(r"example|sandbox|dummy|staging|^(demo|test)([-_]|$)|[-_](demo|test)$", re.I)


def worth_keeping(rules, jobs):
    """True when the board has an open job with one of your titles in one of your regions."""
    for j in jobs:
        if rules.title_ok(j.get("title", "")) and rules.region_for(j.get("locations") or []):
            return True
    return False


DETAILS_PER_BOARD = 3


def place_from_details(rules, jobs):
    """For a board whose list doesn't say where its likely jobs are: read a few of them. True when
    one is in your places, False when none is, None when that is still unknown."""
    unclear = [j for j in jobs if rules.title_ok(j.get("title", "")) and j.get("load_detail")
               and (j.get("ambiguous_location") or location_unclear(j.get("locations") or [], rules))]
    if not unclear:
        return False
    known = 0
    for job in unclear[:DETAILS_PER_BOARD]:
        if stopping():
            raise Stopped
        places = (job["load_detail"]() or {}).get("locations") or []
        known += bool(places)
        if places and rules.region_for(places):
            return True
    return False if known == len(unclear) else None


RETRY_FIRST = dt.timedelta(hours=6)  # a board that didn't answer; doubled each time, up to recheck_days


def _fits_by(cfg):
    """A short mark of the settings that decide whether a board has a job for you."""
    return hashlib.sha256(json.dumps([cfg.get(k) for k in (
        "titles_include", "titles_exclude", "regions", "locations_exclude", "onsite_cities", "remote_regions")],
        sort_keys=True, default=str).encode()).hexdigest()[:16]


def _in_turn(queues, limit):
    """Up to limit of them, one job site after the other, so one batch spreads its requests."""
    out, queues = [], [iter(q) for q in queues]
    while queues and len(out) < limit:
        for q in list(queues):
            item = next(q, None)
            if item is None:
                queues.remove(q)
            elif len(out) < limit:
                out.append(item)
    return out


def next_boards(cfg, state, rows, boards, now):
    """The batch of this run. First the boards that failed and are due (at most a quarter of it, so boards that are
    gone can't crowd out the rest), then the ones that were never read, then the ones read longest ago.

    There is no place in the list to remember. A board that was skipped, because its site asked to slow down or you
    stopped the run, is simply still unread. With a place, the next time that it came up was after the whole list."""
    ex, st = cfg["explore"], state["explore"]
    limit, again = int(ex.get("boards_per_run", 0)), dt.timedelta(days=int(ex.get("recheck_days", 60)))
    checked, retry, failures = st["checked"], st.setdefault("retry", {}), st.setdefault("failures", {})
    watched = {board_key(r.get("board"), r.get("slug")) for r in rows if r.get("slug")}
    watched |= {board_key(c["provider"], c["slug"]) for c in state.get("resolved", {}).values()}
    # Other boards of your companies are read with them, whether or not you let them in.
    watched |= {board_key(s.get("provider"), s.get("slug")) for sources in state.get("additional_sources", {}).values()
                for s in sources.values()}
    failed, unread, old, listed = [], defaultdict(list), defaultdict(list), set()
    for provider, slug in boards:
        k = f"{provider}:{slug.lower()}"
        if k in listed or board_key(provider, slug) in watched or TEST_BOARD.search(slug):
            continue
        listed.add(k)
        due, last = parse_date(retry.get(k)), checked.get(k)
        if due:
            if now >= due:
                failed.append((due, (provider, slug)))
        elif not last:
            unread[provider].append((provider, slug))
        elif now - dt.datetime.fromisoformat(last).replace(tzinfo=dt.timezone.utc) >= again:
            old[provider].append((last, (provider, slug)))
    for gone in [k for k in retry if k not in listed]:  # left the list, or watched by now
        retry.pop(gone)
        failures.pop(gone, None)
    todo = [b for _, b in sorted(failed)[:max(1, limit // 4)]]
    todo += _in_turn(unread.values(), limit - len(todo))
    return todo + _in_turn([[b for _, b in sorted(q)] for q in old.values()], limit - len(todo))


def explore(cfg, state, rows, rules, now):
    """Check the next batch of boards from the open list. Returns True if the company list changed."""
    ex = cfg["explore"]
    per_run = int(ex.get("boards_per_run", 0))
    if not ex.get("enabled") or per_run <= 0:
        return False
    st = state.setdefault("explore", {})
    checked = st.setdefault("checked", {})
    boards = load_list(state, now)
    if not boards:
        log.info("Open company list: couldn't download it; trying again next run.")
        return False
    st.pop("next_board", None)  # the place in the list, which older versions kept: what was checked says it better
    made = _fits_by(cfg)
    if st.get("fits_by", made) != made:
        # "Nothing for you" was true for the titles and places of then.
        log.info("Open company list: your titles or places changed, so its boards are looked at again.")
        checked.clear()
    st["fits_by"] = made
    todo = next_boards(cfg, state, rows, boards, now)
    if not todo:
        st["done_at"] = now.isoformat()
        return False
    paused, retry, failures = set(), st.setdefault("retry", {}), st.setdefault("failures", {})

    def read(board):
        provider, slug = board
        if provider in paused or CANCEL.is_set():
            return board, None, "skipped"
        try:
            res = FETCHERS[provider](slug, None, False)
            jobs = (res or {}).get("jobs") or []
            if jobs and not worth_keeping(rules, jobs):
                res["place_found"] = place_from_details(rules, jobs)
        except RateLimited:
            paused.add(provider)
            return board, None, "skipped"
        except Stopped:
            return board, None, "skipped"
        except Exception:
            return board, None, "failed"
        return board, res, "read"

    log.info("Open company list: checking %d of %d boards for jobs in your places...", len(todo), len(boards))
    found, read_count, today = [], 0, now.astimezone().date().isoformat()
    started = last_note = time.monotonic()
    with ThreadPoolExecutor(max_workers=max(1, int(cfg.get("parallel_requests", 8))), initializer=part_of_run,
                            initargs=(True, run_event_id())) as pool:
        for done, ((provider, slug), res, outcome) in enumerate(pool.map(read, todo), 1):
            if done % 10 == 0 or done == len(todo):
                emit("step_progress", name="explore", done=done, total=len(todo))
            if time.monotonic() - last_note >= 30:
                last_note = time.monotonic()
                log.info("  ...%d of %d boards checked, %d with jobs for you (%.1f min)", done, len(todo),
                         len(found), (last_note - started) / 60)
            if outcome == "skipped":
                continue  # asked to slow down, or the run was stopped: tried next run
            k = f"{provider}:{slug.lower()}"
            if (not res or res.get("partial") or not res.get("complete", True)
                    or res.get("place_found", False) is None):
                # A failed or unclear read is not a "no": look again soon, not after recheck_days. Each time that it
                # fails again, wait twice as long. Boards that are gone were asked for again on every run.
                times = failures[k] = min(12, int(failures.get(k) or 0) + 1)
                wait = min(RETRY_FIRST * 2 ** (times - 1), dt.timedelta(days=max(1, int(ex.get("recheck_days", 60)))))
                retry[k] = (now + wait).isoformat()
                if not res:
                    continue
            else:
                retry.pop(k, None)
                failures.pop(k, None)
                checked[k] = today
            read_count += 1
            if res.get("place_found") or worth_keeping(rules, res.get("jobs") or []):
                found.append((provider, res["slug"], "", ""))
    added, updated = merge_found_boards(state, rows, found, today, mode=cfg["search"]["new_companies"],
                                        region="From open company lists", how="open company list")
    st["last_run"] = now.isoformat()
    st["kept"] = int(st.get("kept", 0)) + len(added) + len(updated)
    st["total"] = len(boards)
    history = st.setdefault("history", [])
    history.append({"at": now.isoformat(), "checked": read_count, "added": len(added) + len(updated)})
    del history[:-30]
    log.info("Open company list: read %d boards, %d with jobs for you added%s.", read_count,
             len(added) + len(updated), f" ({', '.join(sorted(paused))} asked to slow down)" if paused else "")
    for r in added:
        log.info("  ADDED  %s (%s: %s)", r["company"], r["board"], r["slug"])
    return bool(added or updated)


def progress(state, cfg):
    """How far through the open list you are, for the Companies screen."""
    st = state.get("explore", {})
    checked = st.get("checked", {})
    return {"enabled": bool(cfg["explore"].get("enabled")), "per_run": int(cfg["explore"].get("boards_per_run", 0)),
            "checked": len(checked), "total": int(st.get("total", 0)), "kept": int(st.get("kept", 0)),
            "last_run": st.get("last_run"), "history": st.get("history", [])[-10:]}


__all__ = [n for n in list(globals()) if not n.startswith("__")]
