"""Finding new companies: web search, careers-page lookup, --add and --import."""
from __future__ import annotations

import contextlib

from .base import *  # noqa: F401,F403
from .config import *  # noqa: F401,F403
from .boards import *  # noqa: F401,F403
from .website import *  # noqa: F401,F403
from .companies import *  # noqa: F401,F403
from .ranking import AGENCY_NAME
from .sources import register_source
from .tracked import STATE_EDIT_LOCK, CountUnknown, Meter, latest_state


# ----------------------------------------------------------------- finding new companies
# A web search for fresh postings on the job-board sites, the same as typing
#   site:jobs.ashbyhq.com (intitle:"Software Engineer" OR ...) ("Toronto" OR ...)
# into Google. Each result link names the company's board, and any board you are not
# already watching is added to companies.csv. From then on the whole board is read through
# its own feed, which gives exact posting dates and full descriptions.

def is_google_redirect(url):
    """Google's own link to a result (google.com/goto?url=...), which hides where it goes."""
    try:
        p = urlparse(url or "")
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    return p.path == "/goto" and (host == "google.com" or host.endswith(".google.com"))


RESOLVE_SECONDS = 60  # the longest a run spends turning hidden links back; past that they're left hidden
_resolving = {"spent": 0.0}


def resolve_google_links(key, links):
    """Where Google's redirect links really go, as {redirect: address}. Since 30 October 2026 Google
    gives results past the top three as redirects; Serper turns them back at no charge. Links it
    can't turn back are left out, so a search never fails because of this step."""
    left, out = list(dict.fromkeys(links)), {}
    if not left:
        return {}
    endpoint = "https://google.serper.dev/resolve"
    for attempt in range(2):
        if _resolving["spent"] >= RESOLVE_SECONDS:
            break
        LIMITER.wait(urlparse(endpoint).hostname)
        web, body, asked_at = session(), {"organic": [{"link": u} for u in left]}, time.monotonic()
        try:
            r = unless_stopped(lambda: web.post(endpoint, json=body, timeout=10, allow_redirects=False,
                                                headers={"X-API-KEY": key, "Content-Type": "application/json"}))
            if r.status_code in (401, 402, 403):
                break  # asking again won't change the answer
            got = r.json().get("organic") if r.status_code < 300 else None
        except (requests.RequestException, ValueError, AttributeError):
            got = None
        finally:
            _resolving["spent"] += time.monotonic() - asked_at
        if isinstance(got, list) and len(got) == len(left):  # answers come back in the order sent
            for asked, item in zip(left, got):
                real = item.get("link") if isinstance(item, dict) else None
                if isinstance(real, str) and real.startswith(("http://", "https://")) and not is_google_redirect(real):
                    out[asked] = real
            left = [u for u in left if u not in out]
            if not left:
                return out
    log.info("Web search: %d of %d result links stayed hidden behind Google redirects.", len(left), len(left) + len(out))
    return out


_meter = None  # notes the paid searches of the run that looks for companies. Runs never overlap in one process.


@contextlib.contextmanager
def counted_searches():
    """Note every paid search of a run as it is sent, so that a run that is killed has still counted it."""
    global _meter
    _meter = meter = Meter("search")
    try:
        yield
    finally:
        _meter = None
        try:
            meter.close()
        except OSError as exc:  # each of them was noted when it was sent
            log.warning("Couldn't close the count of searches: %s", exc)


def paid_search(month, limit, *request):
    """search_page, reserved under the month's limit before it is sent. Taken back only when it certainly cost nothing."""
    meter = _meter
    try:
        if meter and not meter.reserve(month, 1, limit):
            raise SearchError("this month's search limit is used up")
    except CountUnknown as exc:
        raise SearchError(f"this month's count isn't known: {exc}") from exc
    except OSError as exc:
        raise SearchError(f"couldn't note the search before paying for it ({exc.__class__.__name__})") from exc
    try:
        return search_page(*request)
    except (SearchError, Stopped) as exc:
        if meter and not exc.sent:
            meter.take_back(month, 1)
        raise


def search_page(provider, key, query, page, look_back, country=""):
    """One page of results as [(url, title)]."""
    tbs, freshness = LOOK_BACK[look_back]
    endpoint = {"serper": "https://google.serper.dev/search",
                "brave": "https://api.search.brave.com/res/v1/web/search",
                "serpapi": "https://serpapi.com/search.json"}[provider]
    LIMITER.wait(urlparse(endpoint).hostname)
    web = session()
    try:
        if provider == "serper":
            body = {"q": query, "num": 10, "page": page}
            if tbs:
                body["tbs"] = tbs
            if country:
                body["gl"] = country
            r = unless_stopped(lambda: web.post(endpoint, json=body, timeout=30, allow_redirects=False,
                                                headers={"X-API-KEY": key, "Content-Type": "application/json"}))
        elif provider == "brave":
            params = {"q": query, "count": 20, "offset": page - 1}
            if freshness:
                params["freshness"] = freshness
            if country:
                params["country"] = country
            r = unless_stopped(lambda: web.get(endpoint, params=params, timeout=30, allow_redirects=False,
                                               headers={"X-Subscription-Token": key, "Accept": "application/json"}))
        else:
            params = {"engine": "google", "q": query, "num": 10, "start": (page - 1) * 10, "api_key": key}
            if tbs:
                params["tbs"] = tbs
            if country:
                params["gl"] = country
            r = unless_stopped(lambda: web.get(endpoint, params=params, timeout=45, allow_redirects=False))
    except requests.RequestException as exc:
        raise SearchError(f"could not reach {provider} ({exc.__class__.__name__})", sent=not never_sent(exc)) from None
    if r.status_code in (401, 403):
        raise SearchError(f"{provider} rejected the API key; check {SEARCH_KEYS[provider]} in .env")
    if r.status_code in (402, 429):
        raise SearchError(f"{provider} says the plan's query limit or rate limit was reached")
    if r.status_code >= 300:
        raise SearchError(f"{provider} answered HTTP {r.status_code}: {r.text[:150]}", sent=r.status_code >= 500)
    try:
        data = r.json()
    except ValueError:
        raise SearchError(f"{provider} sent a reply that is not JSON", sent=True) from None
    if provider == "serper":
        items = [(o.get("link"), o.get("title", "")) for o in data.get("organic") or []]
        try:
            real = resolve_google_links(key, [u for u, _ in items if is_google_redirect(u)])
        except Stopped:  # this search is done and paid for, so keep what it did show
            real = {}
        items = [(real.get(u, u), t) for u, t in items]
    elif provider == "brave":
        items = [(o.get("url"), o.get("title", "")) for o in (data.get("web") or {}).get("results") or []]
    else:
        if data.get("error") and "hasn't returned any results" not in data["error"]:
            raise SearchError(f"serpapi: {data['error']}")
        items = [(o.get("link"), o.get("title", "")) for o in data.get("organic_results") or []]
    return [(u, html.unescape(t or "")) for u, t in items if u]



def company_name_for(provider, slug, title=""):
    """A readable company name: from the result title when it agrees with the slug,
    otherwise from the slug ('rose-rocket' -> 'Rose Rocket')."""
    if provider == "workday":
        base = parse_workday(slug)[0].replace("-", " ").title()
        key = norm_name(base)
    else:
        base, key = display_name(slug), norm_name(slug)
    t = " ".join((title or "").split())
    m = {"greenhouse": re.search(r"\bat\s+(.+?)\s*$", t),
         "ashby": re.search(r"@\s*(.+?)\s*$", t),
         "lever": re.match(r"(.+?)\s+[-|]\s+", t),
         "workable": re.search(r"[-|]\s+([^-|]+?)\s*$", t),
         "smartrecruiters": re.search(r"[-|]\s+([^-|]+?)\s*$", t)}.get(provider)
    guess = m.group(1).strip(" -|") if m else ""
    if guess and len(guess) <= 60 and key and (key in norm_name(guess) or norm_name(guess) in key):
        return guess
    return base


def _append_note(old, text):
    old = (old or "").strip()
    return f"{old}; {text}" if old else text


def merge_found_boards(state, rows, found, today, mode="watch", region="Found by search",
                       how="search", credit=None):
    """Add boards to the company list. found: [(provider, slug, title, link)].
    A board already watched is skipped. A company already listed without a working board
    is given this one. Anything else becomes a new row. Returns (added, updated) rows.
    credit: a dict that gets {board: company} for every board that is read from now on because of this, including
    another board of a company that has one already (the row names only its first board)."""
    credit = {} if credit is None else credit
    by_board, by_name = {}, {}
    for r in rows:
        b = (r.get("board") or "").lower()
        if b in FETCHERS and b != "website" and r.get("slug"):
            by_board[board_key(b, r["slug"])] = r
        if r.get("region") == "From config file":
            continue  # lives in config.toml, not companies.csv
        by_name.setdefault(norm_name(r["company"]), r)
        if r.get("slug") and b not in ("workday", "website"):
            by_name.setdefault(norm_name(r["slug"]), r)
    for c in state.get("resolved", {}).values():  # boards found earlier by auto-detection
        by_board.setdefault(board_key(c["provider"], c["slug"]), None)

    names_taken = {norm_name(r["company"]) for r in rows}
    tenants = {k[:2]: r for k, r in by_board.items() if r and k[0] == "workday"}
    added, updated = [], []
    for provider, slug, title, link in found:
        k = board_key(provider, slug)
        if k in by_board:
            continue
        name = company_name_for(provider, slug, title)
        if AGENCY_NAME.search(name):
            log.info("  SKIPPED  %s: a recruiting agency, not an employer.", name)
            continue
        r = by_name.get(norm_name(name)) or (by_name.get(norm_name(slug)) if provider != "workday" else None)
        if provider == "workday":
            r = tenants.get(k[:2], r)
        if r is not None:
            b = (r.get("board") or "").lower()
            has_board = (b in FETCHERS and b != "website" and r.get("slug")
                         and r.get("status") != "not_found")
            by_board[k] = r
            if has_board or (b == "website" and r.get("careers_url") and r.get("status") == "ok"):
                if register_source(state, r, provider, slug, active=mode == "watch", origin=how):
                    updated.append(r)
                    credit[k] = r["company"]
                continue
            r.update(board=provider, slug=slug, status="", verified="")
            r["notes"] = _append_note(r.get("notes"), f"{provider.title()} board found by {how} {today}")
            state.get("companies", {}).pop(r["company"], None)  # forget an old NOT FOUND
            updated.append(r)
            credit[k] = r["company"]
            emit("company_added", company=r["company"], board=provider, how=how, new=False)
            continue
        if norm_name(name) in names_taken:
            name = f"{name} ({provider.title()})"
        row = {"priority": "8", "region": region, "company": name, "board": provider, "slug": slug,
               "enabled": "no" if mode == "review" else "yes",
               "notes": f"Found by {how} {today}" + (f": {title}" if title else "")}
        row["notes"] = row["notes"][:200]
        rows.append(row)
        added.append(row)
        credit[k] = name
        emit("company_added", company=name, board=provider, how=how, new=True)
        by_board[k] = row
        if provider == "workday":
            tenants[k[:2]] = row
        by_name[norm_name(name)] = row
        names_taken.add(norm_name(name))
    return added, updated


def _search_key(cfg):
    provider = cfg["search"]["provider"]
    key = os.environ.get(SEARCH_KEYS[provider], "").strip()
    if not key:
        log.warning("Web search skipped: %s is not set. Put it in a .env file next to job_watcher.py "
                    "(see .env.example), or turn the web search off in Settings.",
                    SEARCH_KEYS[provider])
    return provider, key


def _queries_left(cfg, state, now):
    month = now.astimezone().strftime("%Y-%m")
    used = state.setdefault("search", {}).setdefault("queries_by_month", {})
    for old in sorted(m for m in used if m < month)[:-2]:
        used.pop(old, None)  # keep a few months of history
    return int(cfg["search"]["monthly_query_limit"]) - used.get(month, 0), month, used


def search_due(cfg, state, now):
    s = cfg["search"]
    if not s["enabled"]:
        return False
    last = parse_date(state.get("search", {}).get("last_run"))
    gap = dt.timedelta(hours=24 / max(0.1, float(s["runs_per_day"]))) - dt.timedelta(minutes=10)
    return last is None or now - last >= gap


HISTORY_KEPT = 90  # search runs remembered, for the Finding companies chart
RESULTS_KEPT = 5   # of those, the latest few keep every result link, to show what each search found
RESULTS_PER_SEARCH = 50


def _skipped(state, now, reason):
    """Why the last search didn't run, so Today can say it instead of showing a silent 0."""
    state.setdefault("search", {})["last_skip"] = {"at": now.isoformat(), "reason": reason}


STOPPED_SEARCH = "you stopped the run"


def add_found_earlier(cfg, state, rows, now):
    """Add what a run had found when it was killed between two searches. They were paid for, so nothing is asked again.
    Returns True if the company list changed."""
    found = (state.get("search") or {}).get("found")
    if not isinstance(found, list) or not found:
        return False
    boards = [b for b in found if isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(part, str) for part in b)
              and b[0] in FETCHERS and b[1]]
    added, updated = merge_found_boards(state, rows, boards, now.astimezone().date().isoformat(),
                                        mode=cfg["search"]["new_companies"])
    state["search"].pop("found")
    log.info("The last run ended during its web search. %d of the %d job boards it had found are new.",
             len(added) + len(updated), len(boards))
    return bool(added or updated)


def run_search(cfg, state, rows, now, look_back=None, charged=lambda: None):
    """Search for fresh postings and add their companies. Returns True if companies.csv changed.
    Each run is remembered (search.history): what every search found, so dead searches can be
    removed with evidence and a drop in new companies shows at once.
    charged: called before each search is sent, to keep what the ones before it found."""
    s = cfg["search"]
    provider, key = _search_key(cfg)
    if not key:
        _skipped(state, now, "no_key")
        return False
    left, month, used = _queries_left(cfg, state, now)
    if left <= 0:
        log.info("Web search skipped: this month's limit of %s queries is used up "
                 "(Monthly search limit in Settings).", s["monthly_query_limit"])
        _skipped(state, now, "limit")
        return False
    look_back = look_back or s["look_back"]
    queries, failed, started = 0, None, time.monotonic()
    used.setdefault(month, 0)
    _resolving["spent"] = 0.0
    retired = state.setdefault("search", {}).get("retired") or {}
    searches = search_queries(cfg, retired=retired)
    pages = int(s["pages_per_query"])
    # One that was taken out gets another chance now and then, only with searches that the others leave over.
    again = search_to_try_again(cfg, retired, now) if left > most_queries(s, len(searches)) else None
    if not searches and not again:
        if any(q.get("retired") is not None for q in search_queries(cfg, include_removed=True, retired=retired)):
            log.info("Web search skipped: every search was taken out for not paying off. The next one is tried again "
                     "by itself, and you can bring one back in Settings, Finding companies.")
            _skipped(state, now, "all_retired")
        else:
            log.info("Web search skipped: no searches to run (pick a job site under [search], or add my_queries).")
            _skipped(state, now, "no_searches")
        return False
    # Longest ago first. In your order, a limit or a refusal would cut off the same last searches every time.
    asked = state["search"].setdefault("asked", {})
    wanted = [q["query"] for q in searches]
    for gone in set(asked) - set(wanted):
        del asked[gone]
    searches = sorted(searches, key=lambda q: asked.get(q["query"], 0))
    turn = max(asked.values(), default=0)
    if again:
        log.info("Trying a search again that was taken out: %s", again)
        searches.append({"query": again, "mine": False, "again": True})
    for search in searches:
        if not query_fits(search["query"], provider):
            log.warning("This search is longer than %s reads, so the end of it is ignored. Shorten it in Settings, "
                        "Finding companies: %s", "Brave" if provider == "brave" else "Google", search["query"][:160])
    known = {board_key(r["board"], r["slug"]) for r in rows if r.get("board") and r.get("slug")}

    def read_on(page, results, fresh, waiting):
        """Whether to ask for another page. Google sometimes leaves a result or two off a page that isn't
        the last, so only a clearly short one ends a search."""
        if len(results) < SEARCH_PAGE_SIZE[provider] * 0.7:
            return False
        if page < pages:
            return True
        # All results: past the usual pages, go on while a page still finds a company you don't have, and
        # never at the cost of the searches still waiting.
        return bool(s.get("all_results") and fresh and page < ALL_RESULTS_PAGES
                    and queries + waiting * pages < ALL_RESULTS_PER_RUN)
    found, kept = {}, []
    state["search"]["found"] = kept  # until it is in the company list (add_found_earlier)
    per_search = []  # what each search turned up: its queries, and the boards it saw first
    for nth, search in enumerate(searches, start=1):
        query = search["query"]
        mine = {"query": query, "mine": bool(search.get("mine")), "queries": 0, "boards": 0, "first": [],
                "results": []}
        per_search.append(mine)
        for page in range(1, 2 if search.get("again") else max(pages, ALL_RESULTS_PAGES) + 1):
            if queries >= left or failed:
                break
            if page == 1 and not search.get("again"):
                turn += 1
                asked[query] = turn  # also when it is refused, so that it can't hold up the others
            charged()
            try:
                results = paid_search(month, s["monthly_query_limit"], provider, key, query, page, look_back,
                                      s.get("country", ""))
            except SearchError as exc:
                failed = str(exc)
                queries += exc.sent  # no refusal came back, so it may have been charged
                used[month] += exc.sent
                break
            except Stopped as exc:
                failed = STOPPED_SEARCH
                queries += exc.sent  # it had gone out, so count it as used
                used[month] += exc.sent
                break
            queries += 1
            used[month] += 1  # counted_searches has it on the disk already, from before it was sent
            mine["queries"] += 1
            fresh = False
            for link, title in results:
                b = board_from_url(link)
                hit = {"url": link, "title": (title or "")[:140], "board": board_key(*b) if b else ""}
                if b:
                    mine["boards"] += 1
                    if board_key(*b) not in found:
                        found[board_key(*b)] = (b[0], b[1], title or "", link)
                        kept.append(found[board_key(*b)])
                        mine["first"].append(board_key(*b))
                        fresh = fresh or board_key(*b) not in known
                    else:
                        hit["outcome"] = "repeat"  # an earlier search in this run already had it
                else:
                    hit["outcome"] = "hidden" if is_google_redirect(link) else "not_board"
                    # A custom search hit needs human verification before any site visit.
                    if (hit["outcome"] == "not_board" and link.startswith("https://")
                            and not any(site in (urlparse(link).hostname or "") for site in NOT_CAREER_SITES)):
                        candidates = state.setdefault("site_candidates", {})
                        if clean_url(link) in candidates:
                            pass  # already waiting, or dismissed by you
                        elif len(candidates) < 500 and len(link) <= 2048:
                            candidates[clean_url(link)] = now.isoformat()
                        else:
                            state["site_candidates_limited"] = state.get("site_candidates_limited", 0) + 1
                if len(mine["results"]) < RESULTS_PER_SEARCH:
                    mine["results"].append(hit)
            if not read_on(page, results, fresh, len(searches) - nth):
                break
    if failed:
        log.warning("Web search stopped: %s.", failed)
    if queries and failed != STOPPED_SEARCH:  # stopped part way: still due next run
        state["search"]["last_run"] = now.isoformat()
    log.info("Web search took %.0f s, %.0f s of it turning Google's hidden links back.",
             time.monotonic() - started, _resolving["spent"])
    today = now.astimezone().date().isoformat()
    new_names = {}
    added, updated = merge_found_boards(state, rows, list(found.values()), today,
                                        mode=s["new_companies"], credit=new_names)
    per_search.sort(key=lambda p: wanted.index(p["query"]) if p["query"] in wanted else len(wanted))  # your order again
    state["search"].pop("found")
    log.info("Web search (%s, past %s): %d queries, %d used in %s of %s allowed. %d job boards in "
             "the results, %d new compan%s added, %d listed compan%s given a board.",
             provider, look_back, queries, used[month], month, s["monthly_query_limit"], len(found),
             len(added), "y" if len(added) == 1 else "ies", len(updated), "y" if len(updated) == 1 else "ies")
    for r in added:
        log.info("  ADDED  %s (%s: %s)%s", r["company"], r["board"], r["slug"],
                 "  [enabled = no, for review]" if r["enabled"] == "no" else "")
    for r in updated:
        log.info("  BOARD  %s now uses %s: %s", r["company"], r["board"], r["slug"])
    if queries or failed:
        for p in per_search:
            for hit in p["results"]:
                if "outcome" not in hit:
                    hit["outcome"] = "added" if hit["board"] in new_names else "watched"
                if hit["board"] in new_names:
                    hit["company"] = new_names[hit["board"]]
        history = state["search"].setdefault("history", [])
        history.append({
            "at": now.isoformat(), "provider": provider, "look_back": look_back, "queries": queries,
            "boards": len(found), "added": len(added), "updated": len(updated), "failed": failed or "",
            "searches": [{"query": p["query"], "mine": p["mine"], "queries": p["queries"], "boards": p["boards"],
                          "added": sum(1 for k in p["first"] if k in new_names), "results": p["results"]}
                         for p in per_search],
        })
        del history[:-HISTORY_KEPT]
        for old in history[:-RESULTS_KEPT]:
            for p in old.get("searches", []):
                p.pop("results", None)
        if not failed:  # a search cut short by an error isn't judged on that run
            judge_second_chance(state, [p for p in per_search if p["query"] == again], new_names, now)
            score_searches(state, [p for p in per_search if p["query"] not in retired], new_names, now)
            retire_weak_searches(cfg, state, now)
        state["search"].pop("last_skip", None)
    return bool(added or updated)


def score_searches(state, per_search, new_names, now):
    """Keep a running record per search: runs, result links, job boards, new companies, boards
    you already watch (overlap), and the companies it found, so its matches can be counted."""
    scores = state["search"].setdefault("scores", {})
    for p in per_search:
        if not p["queries"]:
            continue  # didn't get to run (monthly limit)
        s = scores.setdefault(p["query"], {"runs": 0, "results": 0, "boards": 0, "new": 0, "overlap": 0,
                                           "recent": [], "companies": [], "first_run": now.isoformat()})
        outcomes = Counter(h["outcome"] for h in p["results"])
        new = [new_names[k] for k in p["first"] if k in new_names]  # also past the results that are kept to show
        s["runs"] += 1
        s["queries"] = s.get("queries", 0) + p["queries"]  # web searches it used, for what it cost
        s["results"] += len(p["results"])
        s["boards"] += p["boards"]
        s["new"] += len(new)
        s["overlap"] += outcomes["watched"] + outcomes["repeat"]
        s["recent"] = (s.get("recent") or [])[-23:] + [len(new)]
        s["companies"] = list(dict.fromkeys((s.get("companies") or []) + new))[-200:]
        s["last_run"] = now.isoformat()


def search_matches(state, score):
    """Matches in your tracker from companies a search found."""
    names = {norm_name(c) for c in score.get("companies") or []}
    return sum(1 for j in state.get("jobs", {}).values() if norm_name(j.get("company", "")) in names) if names else 0


def search_funnel(score, jobs, ranks, opened, companies, rows):
    """How far a search's companies got: added, readable, matches, good matches, opened, applied."""
    names = {norm_name(c) for c in score.get("companies") or []}
    if not names:
        return {"readable": 0, "matches": 0, "open_matches": 0, "good": 0, "opened": 0, "applied": 0, "last_match": None}
    enabled = {norm_name(r["company"]) for r in rows if is_enabled(r)}
    readable = sum(1 for c in score.get("companies") or []
                   if norm_name(c) in enabled and (companies.get(c) or {}).get("result") in ("OK", "RETRY"))
    mine = [j for j in jobs.values() if norm_name(j.get("company", "")) in names]
    wanted = {"Applied", "Interviewing", "Offer", "Rejected"}
    return {"readable": readable, "matches": len(mine), "open_matches": sum(1 for j in mine if j.get("open")),
            "good": sum(1 for j in mine if ((ranks.get(j["key"]) or {}).get("score") or 0) >= GOOD_MATCH),
            "opened": sum(1 for j in mine if j["key"] in opened),
            "applied": sum(1 for j in mine if j.get("status") in wanted),
            "last_match": max((j.get("found") or "" for j in mine), default=None) or None}


GOOD_MATCH = 4.5  # a Good or Strong match on the Match score


def weak_reason(cfg, state, score):
    """Why a search should come out, or None. A search gets judge_after_runs runs to find new
    companies; one whose companies never had a job for you gets twice that before it goes."""
    n = max(2, int(cfg["search"].get("judge_after_runs", 6)))
    runs = score.get("runs", 0)
    if runs < n:
        return None
    matches = search_matches(state, score)
    if matches:
        return None
    if not score.get("companies"):
        share = score["overlap"] / score["results"] if score.get("results") else 0
        return (f"No new companies in {runs} runs"
                + (f": {round(share * 100)}% of its results were companies you already watch" if share >= 0.5 else ""))
    if runs >= 2 * n:
        found = len(score["companies"])
        return (f"The {found} compan{'y' if found == 1 else 'ies'} it found haven't had a job for you "
                f"in {runs} runs")
    return None


def retire_weak_searches(cfg, state, now):
    """Take out searches that stopped paying off (remove_weak_searches). They wait under Removed
    searches in Settings with the reason, and come back with Bring back."""
    if not cfg["search"].get("remove_weak_searches", True):
        return []
    retired = state["search"].setdefault("retired", {})
    gone = []
    for query, score in (state["search"].get("scores") or {}).items():
        if query in retired:
            continue
        reason = weak_reason(cfg, state, score)
        if reason:
            retired[query] = {"at": now.isoformat(), "reason": reason}
            gone.append(query)
            log.info("  REMOVED SEARCH  %s (%s)", query, reason)
    return gone


TRY_AGAIN_AFTER = dt.timedelta(days=14)  # then 28, 56 and at most 112 days, while it keeps finding nothing


def try_again_at(entry):
    """When a search that was taken out gets its next chance, or None when that isn't known."""
    last = parse_date(entry.get("tried") or entry.get("at"))
    return last + TRY_AGAIN_AFTER * 2 ** min(3, int(entry.get("misses") or 0)) if last else None


def search_to_try_again(cfg, retired, now):
    """The search that was taken out and has waited longest past its time, or None. At most one each run, with one web
    search. A search stops finding new companies once you watch all that it shows. New ones start hiring later, and
    without this nothing looked for them: in the end every search was out, and no run searched again.
    Searches that you took out yourself, or that your settings don't make any more, never come back this way."""
    due = []
    for q in search_queries(cfg, include_removed=True, retired=retired):
        when = try_again_at(retired[q["query"]]) if q.get("retired") is not None else None
        if when and when <= now:
            due.append((when, q["query"]))
    return min(due)[1] if due else None


def judge_second_chance(state, tried, new_names, now):
    """A search that found a new company runs again from now on. One that didn't waits twice as long."""
    for p in tried:
        if not p["queries"]:
            continue
        if any(k in new_names for k in p["first"]):
            log.info("  SEARCH BACK  %s: it found a new company.", p["query"])
            bring_back_search(state, p["query"])
        else:
            entry = state["search"]["retired"][p["query"]]
            entry.update(tried=now.isoformat(), misses=int(entry.get("misses") or 0) + 1)


def bring_back_search(state, query):
    """Undo a removal: the search runs again and is judged afresh."""
    st = state.setdefault("search", {})
    st.setdefault("retired", {}).pop(query, None)
    st.setdefault("scores", {}).pop(query, None)


CAREERS_SEGMENT = re.compile(r"^(careers?|jobs?|join(-us|-our-team)?|work-(with|at)-us|workwithus|hiring|"
                             r"openings|open-positions|opportunities|vacancies|current-openings)(\.html?|\.aspx)?$", re.I)
NOT_CAREERS = re.compile(r"/(blog|learn|news|article|press|support|help|resources|insights|events)/", re.I)


def looks_like_company_site(link, company):
    """True when a search result is this company's own careers page: a site named after the company
    (careers.acme.com, acme.com/careers), at a careers address rather than a blog post or home page."""
    p = urlparse(link)
    host = (p.hostname or "").lower()
    if not host or any(bad in host for bad in NOT_CAREER_SITES) or NOT_CAREERS.search(p.path + "/"):
        return False
    labels = [x for x in host.split(".") if x not in ("www", "www2")]
    if len(labels) < 2:
        return False
    on_careers_host = labels[0] in ("careers", "career", "jobs", "join", "work")
    site_label = labels[-2] if len(labels[-1]) <= 3 and len(labels) >= 2 else labels[-1]
    if len(labels) >= 3 and labels[-2] in ("co", "com", "org", "net", "gc"):
        site_label = labels[-3]
    if not _is_name_of(norm_name(site_label), _names_for(company)):
        return False
    return on_careers_host or any(CAREERS_SEGMENT.match(seg) for seg in p.path.split("/") if seg)


NAME_ENDINGS = re.compile(r"\b(inc|ltd|llc|corp|corporation|co|company|technologies|technology|labs|hq|group|"
                          r"software|systems|canada|global)\.?$", re.I)


def system_on_page(url, html):
    """The job system a careers page uses, by name, when it's one Pathfinder can't read."""
    from .systems import system_name
    return system_name(url, html)


# What a company's own board name may add to the company's name: "medtroniccareers", "datavant2",
# "levistraussandco". Anything else ("doordashindia", "citadel-aviation") is a different board.
NAME_EXTRAS = {"", "inc", "hq", "jobs", "job", "careers", "career", "careersite", "external", "externalsite",
               "externalcareers", "externalcareersite", "site", "usa", "us", "ca", "canada", "global", "group",
               "corp", "co", "andco", "labs", "tech", "technologies", "team", "digital", "io", "ai", "app",
               "software", "official", "talent", "hiring", "recruiting", "ext", "the", "get", "try", "join", "use"}


def _names_for(company):
    """The company's name, normalised, with and without endings like Labs or Inc, and with & as and."""
    base = re.sub(r"\(.*?\)", "", company).strip()
    base = re.sub(r"\s+(vancouver|toronto|ottawa|seattle|montreal|calgary|kelowna|waterloo|bc|na|us|usa|canada|"
                  r"north america)$", "", base, flags=re.I) or base  # "Animal Logic Vancouver" is Animal Logic
    names = {norm_name(base), norm_name(base.replace("&", "and"))}
    short = norm_name(NAME_ENDINGS.sub("", base))
    if len(short) >= 4:
        names.add(short)
    return {n for n in names if n}


def _is_name_of(token, names):
    """True when token is the company's name, maybe with a common word or a number added."""
    for name in names:
        if token == name:
            return True
        if name in token and len(name) >= 3:
            rest = token.replace(name, "", 1)
            if rest.isdigit() or rest in NAME_EXTRAS:
                return True
    return False


def board_fits_company(provider, slug, title, company):
    """True when a job board found by search belongs to this company: the board's own name has to
    be the company's (for Workday, the tenant or the site name). A result's title doesn't count:
    "Applied Systems Engineer at NVIDIA" isn't Applied Systems' board."""
    names = _names_for(company)
    if provider == "workday":
        p = urlparse(slug if "://" in slug else f"https://{slug}")
        tokens = [norm_name((p.hostname or "").split(".")[0])] + [norm_name(x) for x in p.path.split("/") if x]
    else:
        tokens = [norm_name(slug)]
    return any(t and _is_name_of(t, names) for t in tokens)


# Hosts that are job systems, not a company's own site: no home page can be worked out from them.
JOB_SYSTEM_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "smartrecruiters.com",
                    "workable.com", "bamboohr.com", "breezy.hr", "rippling.com", "gem.com", "icims.com", "taleo.net",
                    "successfactors", "jobvite.com", "oraclecloud.com", "eightfold.ai", "phenompeople.com",
                    "adp.com", "ultipro.com", "paylocity.com", "dayforcehcm.com", "avature.net", "applytojob.com",
                    "recruitee.com", "teamtailor.com", "personio.", "pinpointhq.com", "linkedin.com", "indeed.com")
CAREER_SUBDOMAINS = {"careers", "career", "jobs", "job", "join", "work", "apply", "talent", "recruiting", "hiring", "hire"}


def home_page(row):
    """The company's own website, to look for its careers page yourself: its domain if the list
    has one, else the site its careers page is on. Empty when only a job system's address is known."""
    domain = (row.get("domain") or "").strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
    if domain and "." in domain and not any(h in domain for h in JOB_SYSTEM_HOSTS):
        return f"https://{domain.split('/')[0]}/"
    url = (row.get("careers_url") or "").strip()
    host = (urlparse(url if "://" in url else f"https://{url}").hostname or "").lower() if url else ""
    if not host or any(h in host for h in JOB_SYSTEM_HOSTS):
        return ""
    labels = host.split(".")
    if len(labels) > 2 and labels[0] in CAREER_SUBDOMAINS:
        labels = labels[1:]
    return f"https://{'.'.join(labels)}/"


WHY_TEXT = {"no_page": "No job board or careers page found yet",
            "no_jobs": "Its careers page shows nothing Pathfinder can read"}


def companies_without_boards(rows, state):
    """Every watched company Pathfinder can't read jobs from, with what's known about each:
    for the Companies screen, and the spreadsheet you can work through yourself."""
    looked = state.get("missing_boards") or {}
    out = []
    for r in rows:
        why = _missing(r, state)
        if not why:
            continue
        info = looked.get(r["company"], {})
        system = info.get("system") or ((state.get("companies") or {}).get(r["company"]) or {}).get("system", "")
        out.append({"company": r["company"], "region": r.get("region", ""), "priority": r.get("priority", ""),
                    "reason": why, "why": WHY_TEXT[why], "system": system,
                    "looked_up": info.get("looked_up", ""), "careers_url": r.get("careers_url", ""),
                    "home_page": home_page(r)})
    return sorted(out, key=lambda m: m["company"].lower())


def _missing(row, state):
    """Why a company needs a board looked up, or None."""
    board = (row.get("board") or "auto").lower()
    last = (state.get("companies") or {}).get(row["company"], {})
    result = last.get("before") if last.get("result") == "RETRY" else last.get("result")  # a paused board keeps its last
    if board in MANUAL_BOARDS or row.get("region") == "From config file" or not is_enabled(row):
        return None
    if result == "NO JOBS READ":
        return "no_jobs"  # a careers page that shows nothing Pathfinder can read
    if result == "NOT FOUND" or row.get("status") == "not_found" or (board in ("auto", "") and result is None
                                                                      and not row.get("careers_url")):
        return "no_page" if not row.get("careers_url") else "no_jobs"
    return None  # read fine, or not tried yet: a run reads its careers page first


OPEN_LIST_RECHECK = dt.timedelta(days=60)  # a name settled against the list; a new list download re-opens it
OPEN_LIST_RETRY = dt.timedelta(hours=6)  # a candidate board did not answer


def boards_from_open_list(state, rows, now, todo, limit=100):
    """Companies whose name is a board in the open company list: checked with one request each,
    no search needed. Returns the rows given a board."""
    try:
        from .openlists import load_list
        listed = load_list(state, now)
    except Exception as exc:
        log.debug("Open company list not available: %s", exc)
        return []
    by_name = {}
    for provider, slug in listed:
        by_name.setdefault(norm_name(slug), []).append((provider, slug))
    watched = {board_key(r.get("board"), r.get("slug")) for r in rows if r.get("slug")}
    checked = state.setdefault("open_list_checked", {})
    # D05: a lookup that could not finish (a board did not answer) is retried in hours, not in 60 days, and a newly
    # downloaded list is looked through again, since the company may have joined it.
    retry = state.setdefault("open_list_retry", {})
    listed_at = parse_date((state.get("explore") or {}).get("list_downloaded"))
    found = []
    for r in todo:
        if len(found) >= limit:
            break
        company = r["company"]
        last = parse_date(checked.get(company))
        wait = parse_date(retry.get(company))
        if wait and now < wait:
            continue
        if last and now - last < OPEN_LIST_RECHECK and not (listed_at and listed_at.date() > last.date()):
            continue
        # Only the full name: a shortened one ("Phoenix" for Phoenix Labs) is too often another company.
        name = norm_name(re.sub(r"\(.*?\)", "", company))
        unanswered = False
        for provider, slug in (by_name.get(name, []) if len(name) >= 5 else []):
            if board_key(provider, slug) in watched:
                continue
            try:
                res = FETCHERS[provider](slug, None, False)
            except (RateLimited, Stopped):
                return found  # not checked after all: nothing is recorded for this company
            except Exception:
                res, unanswered = None, True
            if res is not None:
                checked[company] = now.astimezone().date().isoformat()
                retry.pop(company, None)
                r.update(board=provider, slug=res["slug"], status="", verified="")
                r["notes"] = _append_note(r.get("notes"), f"{provider.title()} board found in the open company list "
                                                         f"{now.astimezone().date().isoformat()}")
                state["companies"].pop(company, None)
                state.setdefault("missing_boards", {}).pop(company, None)
                emit("company_added", company=company, board=provider, how="open company list", new=False)
                log.info("  BOARD  %s: %s %s (open company list)", company, provider, res["slug"])
                found.append(r)
                break
        else:
            if unanswered:  # a candidate board failed to answer: the name is not settled either way
                retry[company] = (now + OPEN_LIST_RETRY).isoformat()
            else:
                checked[company] = now.astimezone().date().isoformat()
                retry.pop(company, None)
    return found


def find_career_pages(cfg, state, rows, now, all_now=False):
    """Find a job board or careers page for companies that have none, so their jobs get read:
    1. the open company list, by name (no search needed);
    2. a web search: for a company with no careers page, '"Company" careers jobs', taking the
       first job board link or the company's own careers page; for a company whose careers page
       shows nothing readable, '"Company"' on the job board sites, taking a board that belongs to it.
    A company that gets a board or page leaves the queue for good, and its jobs are read in this
    same run. One that gets nothing is tried again after seven days. all_now looks up every company
    left (up to the month's search limit) instead of career_page_lookups_per_run.
    Returns True if rows changed."""
    tried = state.setdefault("career_page_lookups", {})
    missing = state.setdefault("missing_boards", {})
    today = now.astimezone().date().isoformat()
    waiting = []
    for r in rows:
        why = _missing(r, state)
        if not why:
            missing.pop(r["company"], None)
            continue
        missing.setdefault(r["company"], {})["reason"] = why
        waiting.append(r)
    changed = bool(cfg["explore"].get("enabled") and boards_from_open_list(state, rows, now, waiting))
    if stopping():
        return changed
    waiting = [r for r in waiting if _missing(r, state)]

    provider = cfg["search"]["provider"]
    key = os.environ.get(SEARCH_KEYS[provider], "").strip()
    if not key:
        return changed
    limit = int(cfg["search"]["career_page_lookups_per_run"])
    left, month, used = _queries_left(cfg, state, now)
    waiting.sort(key=lambda r: tried.get(r["company"], ""))
    todo = [r for r in waiting
            if all_now or not ((last := parse_date(tried.get(r["company"]))) and now - last < dt.timedelta(days=7))]
    todo = todo[:max(0, left if all_now else min(limit, left))]
    if not todo:
        log.info("Board lookup: nothing to look up (or this month's search limit is used up).")
        return changed
    log.info("Looking up job boards and careers pages for %d companies...", len(todo))
    board_sites = " OR ".join(f"site:{h}" for h in SEARCH_SITES.values())
    stop = threading.Event()

    def look_up(r):
        """One company's search (and, when nothing fits, a look at its careers page). Never raises:
        one company's trouble (a slow site, a refusal) mustn't stop the rest."""
        if stop.is_set() or CANCEL.is_set():
            return r, None, None, None
        board_only = bool(r.get("careers_url"))  # it has a careers page; look for its job board
        query = f'"{r["company"]}" ({board_sites})' if board_only else f'"{r["company"]}" careers jobs'
        try:
            results = paid_search(month, cfg["search"]["monthly_query_limit"], provider, key, query, 1, "any", cfg["search"].get("country", ""))
        except SearchError as exc:
            stop.set()
            return r, "stopped", exc.sent, str(exc)
        except Stopped as exc:
            return r, "stopped", exc.sent, None
        except Exception as exc:
            log.info("  SKIP   %s: %s", r["company"], exc)
            return r, None, None, None
        hit = None
        for link, title in results[:25]:
            b = board_from_url(link)
            if b and board_fits_company(b[0], b[1], title, r["company"]):
                hit = ("board", b, link)
                break
            if not b and not board_only and looks_like_company_site(link, r["company"]):
                hit = ("site", None, link)
                break
        system = None
        if hit is None and board_only:
            try:
                page = get_page(r["careers_url"]) if robots_allow(r["careers_url"]) else None
                system = system_on_page(*(page or (r["careers_url"], "")))
            except (Exception, Stopped):  # slow or refusing site: the system just goes unnamed
                pass
        return r, ("hit", hit, system), True, None

    queries = 0
    with ThreadPoolExecutor(max_workers=4, initializer=part_of_run, initargs=(True, run_event_id())) as pool:
        for done, (r, outcome, searched, failed) in enumerate(pool.map(look_up, todo), 1):
            emit("step_progress", name="career_pages", done=done, total=len(todo))
            if failed:
                log.warning("Board lookup stopped: %s.", failed)
            if not searched:
                continue
            queries += 1
            if outcome == "stopped":
                continue  # used a search, but its answer never came: looked up again next run
            tried[r["company"]] = today
            info = missing.setdefault(r["company"], {})
            info["looked_up"] = today
            _, hit, system = outcome
            if hit is None:
                if system:
                    info["system"] = system
                log.info("  NONE   %s: no confident match%s", r["company"],
                         f" (its careers page uses {system})" if system else "")
                continue
            if hit[0] == "board":
                r.update(board=hit[1][0], slug=hit[1][1], status="", verified="")
                log.info("  BOARD  %s: %s %s", r["company"], hit[1][0], hit[1][1])
                emit("company_added", company=r["company"], board=hit[1][0], how="board lookup", new=False)
            else:
                r.update(careers_url=clean_url(hit[2]), board="website", slug="", status="", verified="")
                log.info("  PAGE   %s: %s", r["company"], r["careers_url"])
                tried.pop(r["company"], None)  # if the page turns out unreadable, its board is searched for next run
            r["notes"] = _append_note(r.get("notes"), f"{'job board' if hit[0] == 'board' else 'careers page'} found by search {today}")
            state["companies"].pop(r["company"], None)
            missing.pop(r["company"], None)
            changed = True
    used[month] = used.get(month, 0) + queries
    return changed


def add_company(cfg, link, name=None):
    """--add: watch a company from any job posting, board or careers page link.
    Returns a sentence saying what changed (also printed by the command line)."""
    with STATE_EDIT_LOCK:  # files only: no request is made here
        return _add_company(cfg, link, name)


def _add_company(cfg, link, name):
    now = dt.datetime.now(dt.timezone.utc)
    today = now.astimezone().date().isoformat()
    state = latest_state(STATE_PATH) or {"jobs": {}}
    state.setdefault("resolved", {})
    state.setdefault("companies", {})
    rows = load_company_rows(cfg)
    b = board_from_url(link)
    if b:
        added, updated = merge_found_boards(state, rows, [(b[0], b[1], "", link)], today,
                                            region="Added by you", how="you")
        if added and name:
            owner = next((r for r in rows if r is not added[0] and norm_name(r["company"]) == norm_name(name)), None)
            if owner:
                rows.remove(added.pop())
                register_source(state, owner, *b, origin="you")
                updated.append(owner)
            else:
                added[0]["company"] = name
        if not (added or updated):
            return f"Already watching that board ({b[0]}: {b[1]})."
        r = (added or updated)[0]
        message = f"{'Added' if added else 'Updated'} {r['company']}: {r['board']} board '{r['slug']}'."
    else:
        if "://" not in link:
            link = "https://" + link
        host = (urlparse(link).hostname or "").lower()
        label = name or next((p for p in host.split(".") if p not in ("www", "careers", "jobs", "join",
                                                                       "work", "apply", "boards")),
                             host).replace("-", " ").title()
        existing = next((r for r in rows if norm_name(r["company"]) == norm_name(label)
                         and r.get("region") != "From config file"), None)
        if existing and existing.get("status") == "ok" and not is_manual(existing):
            register_source(state, existing, "website", clean_url(link), origin="you")
            message = f"Saved careers page alongside the existing board for {existing['company']}."
        elif existing:
            existing.pop("allow_public", None)
            no_board = ((existing.get("board") or "auto").lower() in ("auto", "", "other")
                        or existing.get("status") != "ok")
            existing.update(careers_url=clean_url(link), status="", verified="")
            if no_board:
                existing.update(board="website", slug="")
            state["companies"].pop(existing["company"], None)
            message = f"Updated {existing['company']}: careers page {existing['careers_url']}."
        else:
            rows.append({"priority": "8", "region": "Added by you", "company": label, "board": "website",
                         "careers_url": clean_url(link), "enabled": "yes", "notes": f"Added by you {today}"})
            message = (f"Added {label}: careers page {clean_url(link)}. "
                       "The next run checks whether it uses a job board and reads it.")
    state.get("site_candidates", {}).pop(clean_url(link), None)
    require_company_rows_saved(cfg, rows)
    save_json(STATE_PATH, state)
    return message


def site_candidates(state):
    """Web search results that aren't a job board Pathfinder knows. Nothing is requested from them
    until you add one. An empty date marks one you dismissed."""
    waiting = [(seen, url) for url, seen in (state.get("site_candidates") or {}).items() if seen]
    return [{"url": url, "host": urlparse(url).hostname or "", "seen": seen}
            for seen, url in sorted(waiting, reverse=True)]


def dismiss_site_candidate(url):
    with STATE_EDIT_LOCK:
        state = latest_state(STATE_PATH)
        if not (state.get("site_candidates") or {}).get(url):
            return False
        state["site_candidates"][url] = ""  # kept, so the next search doesn't bring it back
        save_json(STATE_PATH, state)
        return True


# ----------------------------------------------------------------- importing company lists
# --import reads any spreadsheet (.xlsx or .csv) that has a "Company" column, and ideally a
# careers page column, and adds every company you are not watching yet to companies.csv.
AGGREGATOR_HOSTS = NOT_CAREER_SITES + ("communitech.", "edtech.com", "builtinvancouver", "builtintoronto")
NAME_STOPWORDS = {"digital", "canada", "remote", "us", "usa", "inc", "the"}


def name_keys(name):
    """Every name a company might be listed under: 'Jane (Jane App)' -> jane, janeapp."""
    base = re.sub(r"\s*\(.*?\)\s*", " ", name).strip()
    keys = {norm_name(name), norm_name(base)}
    keys |= {norm_name(p) for p in re.findall(r"\((.*?)\)", name) if p.strip().lower() not in NAME_STOPWORDS}
    if " / " in base:
        keys |= {norm_name(x) for x in base.split(" / ")}
    stripped = re.sub(r"\b(inc|ltd|llc|corp|corporation|limited|technologies|technology|software|labs|group)\b\.?",
                      "", base, flags=re.I)
    keys.add(norm_name(stripped))
    return {k for k in keys if len(k) >= 2}


def site_domain(url):
    host = (urlparse(url if "://" in (url or "") else "https://" + (url or "")).hostname or "").lower()
    return _site_of(host) if host and "." in host else ""


def guess_region(text):
    t = f" {text or ''} "
    checks = [("Vancouver / BC", r"Vancouver|\bBC\b|British Columbia|Burnaby|Victoria|Richmond|Surrey|Kelowna|"
                                 r"Kamloops|Langley|Coquitlam|New Westminster"),
              ("Toronto / GTA", r"Toronto|\bGTA\b|Mississauga|Markham|Kitchener|Waterloo|Guelph|Hamilton|Oakville"),
              ("Ottawa", r"Ottawa"),
              ("Seattle", r"Seattle|Bellevue|Redmond|Kirkland|,\s*WA\b"),
              ("California", r"California|,\s*CA\b|San Francisco|Bay Area|Los Angeles|San Diego|Palo Alto|San Jose"),
              ("Rest of Canada", r"Canada|Montr[eé]al|Calgary|Edmonton|Halifax|Winnipeg|Quebec|Ontario|Alberta")]
    for region, pattern in checks:
        if re.search(pattern, t, re.I):
            return region
    return "Remote / other US"


def _sheet_rows(path):
    """(sheet name, header, rows) for every sheet or CSV that has a Company column."""
    if path.suffix.lower() == ".csv":
        with open(path, newline="", encoding="utf-8-sig") as f:
            tables = [(path.stem, list(csv.reader(f)))]
    else:
        wb = load_workbook(path, read_only=True, data_only=True)
        tables = [(ws.title, [list(r) for r in ws.iter_rows(values_only=True)]) for ws in wb.worksheets]
        wb.close()
    out = []
    for title, rows in tables:
        for i, row in enumerate(rows[:15]):
            cells = [str(c or "").strip().lower() for c in row]
            if "company" in cells:
                header = [str(c or "").strip() for c in row]
                body = [r for r in rows[i + 1:] if r and any(c not in (None, "") for c in r)]
                out.append((title, header, body))
                break
    return out


def _column(header, *words, avoid=()):
    for i, h in enumerate(header):
        low = h.lower()
        if any(w in low for w in words) and not any(a in low for a in avoid):
            return i
    return None


def import_companies(cfg, paths, save=True):
    """--import: add companies from spreadsheets to companies.csv. Returns (added, updated, rows
    read). save=False only previews: nothing is written."""
    rows = load_company_rows(cfg)
    file_rows = [r for r in rows if r.get("region") != "From config file"]
    by_key, by_site, by_board = {}, {}, {}
    for r in file_rows:
        for k in name_keys(r["company"]):
            by_key.setdefault(k, r)
        if r.get("slug") and (r.get("board") or "").lower() in FETCHERS:
            by_board[board_key(r["board"], r["slug"])] = r
            by_key.setdefault(norm_name(r["slug"]), r)
        if site_domain(r.get("careers_url")) and not any(a in r.get("careers_url", "") for a in AGGREGATOR_HOSTS):
            by_site.setdefault(site_domain(r["careers_url"]), r)
    priority_of_region = {}
    for r in file_rows:
        priority_of_region.setdefault(r.get("region", ""), Counter())[priority_of(r)] += 1
    today = dt.date.today().isoformat()
    added, updated, seen = [], [], 0
    for path in paths:
        path = Path(path)
        if not path.exists():
            raise ConfigError(f"{path} not found")
        for title, header, body in _sheet_rows(path):
            ci = header.index(next(h for h in header if h.lower() == "company"))
            ui = _column(header, "careers url", "careers / job", "career", "job board", "url", "link",
                         avoid=("role title", "job link"))
            ai = _column(header, "ats")
            loc_i = _column(header, "location", "geography", "hq", "city")
            info = [i for i in (_column(header, "sector", "industry", "category"),
                                _column(header, "remote policy", "work model"),
                                _column(header, "hires in canada", "work auth"),
                                _column(header, "stack")) if i is not None]
            for raw in body:
                cell = str(raw[ci] or "").strip() if ci < len(raw) else ""
                if not cell or cell.lower() in ("company", "example"):
                    continue
                names = [x.strip() for x in cell.split(" / ")] if cell.count(" / ") >= 2 else [cell]
                url = str(raw[ui] or "").strip() if ui is not None and ui < len(raw) else ""
                url = url if url.startswith("http") and not any(a in url for a in AGGREGATOR_HOSTS) else ""
                ats = str(raw[ai] or "").strip() if ai is not None and ai < len(raw) else ""
                place = str(raw[loc_i] or "").strip() if loc_i is not None and loc_i < len(raw) else ""
                extra = "; ".join(str(raw[i]).strip() for i in info if i < len(raw) and raw[i])
                for name in names:
                    seen += 1
                    board = board_from_url(url) if url and len(names) == 1 else None
                    match = (by_board.get(board_key(*board)) if board else None) \
                        or next((by_key[k] for k in name_keys(name) if k in by_key), None) \
                        or (by_site.get(site_domain(url)) if url and not board and len(names) == 1 else None)
                    if match is not None:
                        changed = False
                        if url and not board and not match.get("careers_url"):
                            match["careers_url"] = url
                            changed = True
                        if board and (match.get("board") or "auto").lower() in ("auto", "", "other") \
                                and match.get("status") != "ok":
                            match.update(board=board[0], slug=board[1], status="")
                            changed = True
                        if ats and not match.get("ats"):
                            match["ats"] = ats.lower()
                            changed = True
                        if changed and match not in updated and match not in added:
                            updated.append(match)
                        continue
                    region = guess_region(place) if place else "Rest of Canada"
                    counts = priority_of_region.get(region)
                    row = {"priority": str(counts.most_common(1)[0][0]) if counts else "7", "region": region,
                           "company": name, "board": board[0] if board else "auto",
                           "slug": board[1] if board else "", "careers_url": "" if board else url,
                           "ats": ats.lower(), "hubs": place[:80], "enabled": "yes",
                           "notes": f"Imported {today}" + (f": {extra}" if extra else "")}
                    row["notes"] = row["notes"][:220]
                    rows.append(row)
                    added.append(row)
                    for k in name_keys(name):
                        by_key.setdefault(k, row)
                    if board:
                        by_board[board_key(*board)] = row
                    elif url:
                        by_site.setdefault(site_domain(url), row)
    if not save:
        return added, updated, seen
    if not (added or updated):
        print(f"Read {seen} company rows. No changes were needed.")
        return added, updated, seen
    require_company_rows_saved(cfg, rows)
    print(f"Read {seen} company rows. Added {len(added)} new companies and filled in missing details "
          f"for {len(updated)} you already had. Saved to {companies_path(cfg).name}.")
    regions = Counter(r["region"] for r in added)
    if regions:
        print("New companies by region: " + ", ".join(f"{k} {v}" for k, v in regions.most_common()))
    return added, updated, seen


__all__ = [n for n in list(globals()) if not n.startswith("__")]
