"""Your filters: titles, regions, stack keywords and posting age."""
from __future__ import annotations

from .base import *  # noqa: F401,F403
from .signals import description_zones, work_auth, workplace, years_required
from .skills import mentioned, patterns


# Title aliases: a posting title is expanded before the include list is applied.
TITLE_ALIASES = (
    (re.compile(r"(?<![A-Za-z0-9])SWE(?![A-Za-z0-9])", re.I), "Software Engineer"),
    (re.compile(r"(?<![A-Za-z0-9])SDE(?![A-Za-z0-9])", re.I), "Software Engineer"),
    (re.compile(r"(?<![A-Za-z0-9])MTS(?![A-Za-z0-9])", re.I), "Software Engineer"),
    (re.compile(r"\bMember of Technical Staff\b", re.I), "Software Engineer"),
    (re.compile(r"\bWeb Engineer\b", re.I), "Frontend"),
    (re.compile(r"\bUI Developer\b", re.I), "Frontend"),
    (re.compile(r"\bClient Engineer\b", re.I), "Frontend"),
    (re.compile(r"\bFull[\s\-]?Stack Developer\b", re.I), "Fullstack"),
)
_COMPOUNDS = (("front end", "Frontend"), ("full stack", "Fullstack"), ("back end", "Backend"))
GENERIC_TITLES = re.compile(
    r"\b(software engineer|software developer|software engineering)\b", re.I)
SPECIFIC_TITLE = re.compile(
    r"\b(front[\s\-]?end|full[\s\-]?stack|web|ui|ux|react|product engineer)\b", re.I)
_REMOTE = re.compile(r"(?<![A-Za-z])(remote|anywhere|flexible|distributed|work from home)(?![A-Za-z])", re.I)
_REMOTE_ONLY = re.compile(
    r"^(?:fully |100% )?(?:remote|anywhere|flexible|distributed|work from home|wfh)(?: only)?$", re.I)
_CANADA = re.compile(
    r"\b(canada|canadian|toronto|vancouver|ontario|montreal|montr[eé]al|ottawa|calgary|"
    r"edmonton|winnipeg|halifax|quebec|waterloo|kitchener|mississauga|burnaby|victoria|"
    r"british columbia|alberta)\b", re.I)
_US = re.compile(
    r"\b(united states|usa|u\.s\.a?|california|san francisco|los angeles|san jose|"
    r"seattle|new york|washington|texas|bay area)\b", re.I)
CLOSE_DAYS = 7
CLOSE_CAP = 30
EXTRA_YEARS = 2


def plain_title(text):
    """Hyphens and extra spaces become ordinary spaces, so Front-End and Front End match."""
    return " ".join(re.sub(r"[-_/]+", " ", str(text or "")).split())


def expand_title(title):
    """The title plus alias and compound forms used for include matching."""
    raw = str(title or "")
    plain = plain_title(raw)
    extra = []
    for rx, canon in TITLE_ALIASES:
        if rx.search(raw) or rx.search(plain):
            extra.append(canon)
    low = plain.lower()
    for spaced, compact in _COMPOUNDS:
        if spaced in low:
            extra.append(compact)
        if compact.lower() in low.replace(" ", ""):
            extra.append(spaced)
    return " ".join([plain, *extra]).strip()


def generic_title(title):
    """Software Engineer / Developer with no frontend, full-stack, or web wording."""
    text = expand_title(title)
    return bool(GENERIC_TITLES.search(text)) and not SPECIFIC_TITLE.search(text)


# ----------------------------------------------------------------- filtering
def _plain_place(text):
    """A place with its punctuation as spaces: "Remote - US", "Remote (US)" and "Remote, US" are the same."""
    return " ".join(re.sub(r"[\s\-\u2013\u2014/,()|:;]+", " ", str(text)).split())


def unrestricted_remote(places):
    """True when every remaining place is only Remote, Anywhere, or Work from home, with no country or city."""
    return bool(places) and all(_REMOTE_ONLY.match(p) for p in places)


def split_locations(locations):
    """Boards sometimes join cities with a semicolon. Skip places apply to each city, not the whole string."""
    out = []
    for loc in locations or []:
        out.extend(part.strip() for part in re.split(r"[;|]", str(loc or "")) if part.strip())
    return out


def disambiguate_ca(places):
    """Resolve CA within each location alternative; do not borrow another city's country."""
    out = []
    for place in places:
        canada, us = bool(_CANADA.search(place)), bool(_US.search(place))
        if re.search(r"(?<![A-Za-z])CA(?![A-Za-z])", place):
            if canada and not us:
                place = re.sub(r"(?<![A-Za-z])CA(?![A-Za-z])", "Canada", place)
            elif not us:
                place = " ".join(re.sub(r"(?<![A-Za-z])CA(?![A-Za-z])", " ", place).split())
        if place:
            out.append(place)
    return out


class Places:
    """One region's places. A place starting with = has to be everything the job says about where
    it is: "=Remote" keeps a job that only says Remote, and not one that says Remote, Germany."""

    def __init__(self, terms):
        terms = [str(t).strip() for t in terms]
        self.parts = compile_terms([_plain_place(t) for t in terms if not t.startswith("=")])
        self.whole = {_plain_place(t[1:]).lower() for t in terms if t.startswith("=")} - {""}

    def match(self, places):
        return any(any_match(self.parts, p) for p in places) or bool(
            self.whole and places and all(p.lower() in self.whole for p in places))


def compile_titles(terms):
    """Whole-word title matchers after hyphen and space normalisation."""
    return compile_terms([plain_title(t) for t in terms])


class Rules:
    def __init__(self, cfg):
        self.title_in = compile_titles(cfg["titles_include"])
        self.title_out = compile_titles(cfg["titles_exclude"])
        self.stack = patterns(cfg["stack_keywords"])
        self.loc_out = compile_terms(cfg.get("locations_exclude", []))
        self.regions = [(r["name"], Places(r["match"])) for r in cfg["regions"]]
        self.require_stack = cfg.get("require_stack_match", True)
        self.my_years = float(cfg.get("years_experience") or 0)
        self.years_over = float(cfg.get("years_over_ok") or 0)
        self.skip_too_many_years = cfg.get("too_many_years", "skip") == "skip"
        resume = cfg.get("resume") or {}
        self.resume = patterns(resume.get("skills") or [])
        self.min_skills = min(int(resume.get("min_skills") or 0), len(self.resume))
        hours = cfg.get("max_posted_age_hours")
        if hours is None and cfg.get("max_posted_age_days"):
            hours = cfg["max_posted_age_days"] * 24
        self.max_age = dt.timedelta(hours=hours if hours is not None else 48)
        self.reject_clearance = bool(cfg.get("reject_clearance"))
        self.reject_no_sponsorship = bool(cfg.get("reject_no_sponsorship"))
        self.reject_on_site = bool(cfg.get("reject_on_site"))
        self.title_aliases = cfg.get("title_aliases", True)

    def _title_text(self, title):
        return expand_title(title) if self.title_aliases else plain_title(title)

    def title_word(self, title):
        """The first of your job titles found in this title: why it counted."""
        text = self._title_text(title)
        return next((t for t, p in self.title_in if p.search(text)), "")

    def title_ok(self, title):
        text = self._title_text(title)
        return any_match(self.title_in, text) and not any_match(self.title_out, text)

    def skipped_title(self, title):
        text = self._title_text(title)
        return next((t for t, p in self.title_out if p.search(text)), None)

    def region_for(self, locations):
        kept = [l for l in split_locations(locations) if l and not any_match(self.loc_out, l)]
        places = disambiguate_ca([p for p in map(_plain_place, kept) if p])
        # Some boards list "Remote" and the country apart: read together they say "Remote United States".
        others = [p for p in places if p.lower() != "remote"]
        if len(others) < len(places):
            places += [f"Remote {p}" for p in others if "remote" not in p.lower()]
        for name, region in self.regions:
            if region.match(places):
                return name
        # Unrestricted remote can be done from any watched place.
        if self.regions and unrestricted_remote(places):
            return "Remote"
        return None

    def stack_for(self, title, text):
        return mentioned(self.stack, f"{title}\n{text or ''}")

    def too_many_years(self, years):
        """True when a posting asks for more years than yours plus the allowance."""
        return bool(self.my_years and years and years > self.my_years + self.years_over)

    def years_hard(self, years):
        """More than two years past the allowance is a hard reject."""
        return bool(self.my_years and years and years > self.my_years + self.years_over + EXTRA_YEARS)


def level_for(title):
    if re.search(r"(?<![A-Za-z])(Senior|Sr\.?|Lead)(?![A-Za-z])", title, re.I):
        return "Senior/Lead"
    if re.search(r"(?<![A-Za-z0-9])(II|2|Intermediate|Level 2)(?![A-Za-z0-9])", title):
        return "Mid"
    return "Unlabelled"


def stack_in_evidence(rules, title, text):
    """Stack keywords in the title, the first 35%, or under an ask heading."""
    zones = description_zones(text)
    blob = f"{title}\n{zones['head']}\n{zones['ask']}"
    return mentioned(rules.stack, blob)


def generic_bar_ok(rules, title, text):
    """Generic titles need stack evidence in the ask, or stronger resume overlap."""
    if not generic_title(title):
        return True
    if rules.require_stack and stack_in_evidence(rules, title, text):
        return True
    if rules.min_skills > 0:
        skills = mentioned(rules.resume, f"{title}\n{text or ''}")
        if len(skills) >= rules.min_skills + 1:
            return True
    if not rules.require_stack and rules.min_skills <= 0:
        return True
    return False


def _work_reject(rules, title, locations, text):
    if not text:
        return None
    flags = {f["id"] for f in work_auth(text)}
    if rules.reject_clearance and ("clearance" in flags or "citizens_only" in flags):
        return "clearance", "Security clearance or citizenship is required"
    if rules.reject_no_sponsorship and "no_sponsorship" in flags:
        return "no_sponsorship", "The posting says it will not sponsor a visa"
    if rules.reject_on_site and workplace(title, locations, text) == "on-site":
        return "on_site", "The posting is on-site"
    return None


def inspect_posting(r, text_of, rules, now, max_age, window_start=None, catchup=False, *, review=False):
    """Every check for one posting: first fail, all misses, pending text, and a match if it fits.
    catchup: the first time a newly readable company is shown, older postings still count."""
    misses = []
    title = r["title"]
    if not rules.title_ok(title):
        if not review or rules.skipped_title(title):
            return {"code": "title", "detail": title, "match": None, "misses": [("title", title)],
                    "pending": False, "hard": True}
        if title != "Unverified job title":
            misses.append(("title", title))
    posted = parse_date(r["posted"])
    appeared = posted or (None if r["baseline"] and not catchup else parse_date(r["first_seen"]))
    if appeared is None and not review:
        return {"code": "undated", "detail": None, "match": None, "misses": [("undated", None)],
                "pending": False, "hard": True}
    older = bool(appeared and (now - appeared > max_age or (window_start and appeared < window_start)))
    if older and not catchup and not review:
        return {"code": "old", "detail": appeared, "match": None, "misses": [("old", appeared)],
                "pending": False, "hard": True}
    locations = json.loads(r["locations"] or "[]")
    kept = [l for l in split_locations(locations) if l and not any_match(rules.loc_out, l)]
    if locations and not kept:
        return {"code": "region", "detail": locations, "match": None, "misses": [("region", locations)],
                "pending": False, "hard": True}
    region = rules.region_for(locations)
    text = text_of(r["key"]) if r["has_text"] else None
    pending = text is None and (review or rules.require_stack or rules.min_skills > 0)
    if not region:
        remote = (not kept) or any(_REMOTE.search(l) for l in kept)
        misses.append(("region", locations))
        # The review inventory must not treat incomplete listing metadata as
        # conclusive evidence that the detail has no eligible alternative.
        if not remote and not (review and pending):
            return {"code": "region", "detail": locations, "match": None, "misses": misses,
                    "pending": pending, "hard": True}
    if pending:
        return {"code": "no_text", "detail": None, "match": None, "misses": misses + [("no_text", None)],
                "pending": True, "hard": False}
    stack = rules.stack_for(title, text)
    if rules.require_stack and not stack:
        misses.append(("stack", None))
    elif rules.require_stack and not generic_bar_ok(rules, title, text):
        misses.append(("generic", None))
        stack = []
    skills = mentioned(rules.resume, f"{title}\n{text}") if rules.min_skills > 0 else []
    if rules.min_skills > 0 and len(skills) < rules.min_skills:
        misses.append(("resume", skills))
    years = years_required(text)
    if not review and rules.skip_too_many_years and rules.years_hard(years):
        return {"code": "years", "detail": years, "match": None, "misses": misses + [("years", years)],
                "pending": False, "hard": True}
    if (review or rules.skip_too_many_years) and rules.too_many_years(years):
        misses.append(("years", years))
    blocked = _work_reject(rules, title, locations, text)
    if blocked:
        return {"code": blocked[0], "detail": blocked[1], "match": None, "misses": misses + [blocked],
                "pending": False, "hard": True}
    if misses:
        code, detail = misses[0]
        return {"code": code, "detail": detail, "match": None, "misses": misses,
                "pending": False, "hard": False}
    match = {"key": r["key"], "company": r["company"], "provider": r["provider"], "title": title,
             "locations": locations, "region": region, "stack": stack, "url": r["url"],
             "posted": posted}
    if catchup and older:
        match["catchup"] = True
    return {"code": None, "detail": None, "match": match, "misses": [], "pending": False, "hard": False}


def check_posting(r, text_of, rules, now, max_age, window_start=None, catchup=False):
    """One saved posting against your rules, as (why not, what decided it, match). "why not" is
    None when it fits. The one place these rules are applied, so what Found on Google says
    about a job is what a run really did with it."""
    seen = inspect_posting(r, text_of, rules, now, max_age, window_start, catchup)
    return seen["code"], seen["detail"], seen["match"]


def why_not(code, detail, rules, max_age):
    """check_posting's answer as a sentence."""
    if code == "title":
        skipped = rules.skipped_title(detail)
        return f'Its title has "{skipped}", which you skip' if skipped else "Its title has none of your job titles"
    if code == "undated":
        return "It has no posting date and was already up when Pathfinder first read this company"
    if code == "old":
        when = detail.astimezone()
        return f"Posted {when:%b} {when.day}, past your {max_age.total_seconds() / 3600:g} hour limit"
    if code == "region":
        places = [x for x in dict.fromkeys(detail) if x]
        if not places:
            return "It doesn't say where it is"
        more = f" and {len(places) - 3} more" if len(places) > 3 else ""
        return f"Not in your regions: {'; '.join(places[:3])}{more}"
    if code == "no_text":
        return "Its description is still being read"
    if code == "stack":
        return "Its description mentions none of the skills you need it to"
    if code == "generic":
        return "A general software title needs the skills in the requirements, not only a passing mention"
    if code == "resume":
        named = f"only {len(detail)} of your resume's skills ({', '.join(detail)})" if detail else "none of your resume's skills"
        return f"Its description mentions {named}, and you ask for {rules.min_skills}"
    if code == "years":
        return f"Asks for {detail:g} years and you set {rules.my_years:g}"
    if code == "clearance":
        return "It requires a security clearance or citizenship, and you asked to skip those"
    if code == "no_sponsorship":
        return "It says it will not sponsor a visa, and you asked to skip those"
    if code == "on_site":
        return "It is on-site, and you asked to skip those"
    return ""


def catchup_pending(state, board):
    """True until this board's first successful pull has been shown to the user."""
    return bool(state.get("catchup_ready")) and board not in set(state.get("catchup_shown") or ())


def prepare_catchup(state, store, now):
    """Mark boards that were already in the pool before this feature. New boards stay pending."""
    if state.get("catchup_ready"):
        return
    last_run = parse_date(state.get("last_run"))
    cutoff = (last_run - dt.timedelta(minutes=5)) if last_run else now
    shown = []
    for board, first in store.board_first_seen().items():
        if first and first < cutoff:
            shown.append(board)
    state["catchup_shown"] = sorted(shown)
    state["catchup_ready"] = True


def mark_catchup_shown(state, boards):
    shown = set(state.get("catchup_shown") or ())
    shown.update(boards)
    state["catchup_shown"] = sorted(shown)
    state["catchup_ready"] = True


def find_new_matches(store, state, rules, now, max_age, window_start, boards=None):
    """The local filter: checks every saved open posting (or just these boards') against your rules. No requests."""
    matches = []
    for r in store.open_postings(boards):
        if r["key"] in state["jobs"]:
            continue
        match = check_posting(r, store.text_of, rules, now, max_age, window_start,
                              catchup_pending(state, r["board"]))[2]
        if match:
            matches.append(match)
    return matches


def location_unclear(locations, rules):
    kept = [l for l in split_locations(locations) if l and not any_match(rules.loc_out, l)]
    if not kept:
        return not locations
    return any(_REMOTE.search(l) for l in kept) and not rules.region_for(locations)


def close_miss(rules, title, locations, text):
    """Exactly one soft miss, or None. Hard rejects never qualify."""
    if not rules.title_ok(title):
        return None
    kept = [l for l in split_locations(locations) if l and not any_match(rules.loc_out, l)]
    if locations and not kept:
        return None
    misses = []
    region = rules.region_for(locations)
    if not region:
        if locations and not location_unclear(locations, rules) and kept:
            return None
        misses.append(("region", f"Listed as {'; '.join(kept[:3])}" if kept else "No place given"))
    if text is None:
        # A missing description is not a close miss by itself. Only an unclear place can
        # qualify before the text arrives; indexing misses[0] here crashed the Close matches page.
        if len(misses) == 1 and misses[0][0] == "region" and location_unclear(locations, rules):
            return misses[0]
        return None
    if _work_reject(rules, title, locations, text):
        return None
    stack = rules.stack_for(title, text)
    skills = mentioned(rules.resume, f"{title}\n{text}") if rules.resume else []
    if rules.require_stack and not stack:
        strong = rules.min_skills > 0 and len(skills) >= max(1, rules.min_skills)
        if strong:
            misses.append(("stack", "Mentions none of your stack keywords, but several resume skills"))
        else:
            return None
    elif rules.require_stack and not generic_bar_ok(rules, title, text):
        misses.append(("generic", "A general title with skills only in passing"))
    if rules.min_skills > 0 and len(skills) == rules.min_skills - 1:
        misses.append(("resume", f"Mentions {len(skills)} of your resume's skills, and you ask for {rules.min_skills}"))
    elif rules.min_skills > 0 and len(skills) < rules.min_skills - 1:
        return None
    years = years_required(text)
    if rules.skip_too_many_years and rules.too_many_years(years):
        if rules.years_hard(years):
            return None
        misses.append(("years", f"Asks for {years:g}+ years; you set {rules.my_years:g}"))
    return misses[0] if len(misses) == 1 else None


def find_close_matches(store, tracked, rules, now, skip=(), days=CLOSE_DAYS, ranker=None, cap=CLOSE_CAP, *, disabled=()):
    """Open, untracked jobs from the last `days` days that miss Your matches by one soft check
    and would score Good or Strong if that check passed. Newest or highest counterfactual first.
    Capped. Nothing is downloaded."""
    from .ranking import Ranker
    ranker = ranker or Ranker({"ranking": {"enabled": True}, "regions": [], "resume": {}})
    skip, disabled = set(skip), set(disabled)
    window = dt.timedelta(days=days)
    out = []
    rows = store.open_recent_postings(now - window) if hasattr(store, "open_recent_postings") else store.open_postings()
    candidates = []
    for r in rows:
        key = r["key"]
        if key in tracked or key in skip or r["company"] in disabled or not rules.title_ok(r["title"]):
            continue
        posted = parse_date(r["posted"])
        appeared = posted or (None if r["baseline"] else parse_date(r["first_seen"]))
        if appeared is None or now - appeared > window:
            continue
        candidates.append((r, posted, appeared))
    texts = store.texts_of([r["key"] for r, _, _ in candidates if r["has_text"]]) if hasattr(store, "texts_of") else None
    for r, posted, appeared in candidates:
        key = r["key"]
        locations = json.loads(r["locations"] or "[]")
        text = (texts.get(key) if texts is not None else store.text_of(key)) if r["has_text"] else None
        miss = close_miss(rules, r["title"], locations, text)
        if not miss:
            continue
        region = rules.region_for(locations) or ("Remote / Unlisted" if miss[0] == "region" else "")
        job = {"key": key, "company": r["company"], "provider": r["provider"], "title": r["title"],
               "locations": locations, "url": r["url"], "region": region, "level": level_for(r["title"]),
               "stack": rules.stack_for(r["title"], text) if text else []}
        sig = {"years": years_required(text) if text else None,
               "rank": ranker.read_text(text or "", r["title"])}
        rank = ranker.score(job, sig) or {"score": 0, "reasons": []}
        if (rank.get("score") or 0) < 4.5:
            continue
        out.append({**job, "posted": posted.isoformat() if posted else None,
                    "appeared": appeared.isoformat(), "kind": miss[0], "why": miss[1],
                    "rank": rank, "described": text is not None})
    out.sort(key=lambda n: ((n.get("rank") or {}).get("score") or 0, n["appeared"]), reverse=True)
    return out[:cap]


def review_inventory_page(store, tracked, rules, now, *, offset=0, limit=100, disabled=(), skipped=()):
    """Bounded page of all saved open rows with explicit review outcomes.

    The main review cohort remains precise. Offset is over the live inventory,
    not a top-N candidate cap. No network calls or data changes.
    """
    disabled, skipped = set(disabled), set(skipped)
    offset, limit = max(0, offset), max(1, min(200, limit))
    rows = store.open_inventory_page(offset, limit)
    texts = store.texts_of([r["key"] for r in rows if r["has_text"]])
    jobs = []
    counts = Counter()
    for r in rows:
        key = r["key"]
        report = inspect_posting(r, texts.get, rules, now, rules.max_age, review=True)
        reasons = [{"code": code, "text": why_not(code, detail, rules, rules.max_age)}
                   for code, detail in report["misses"]]
        if key in tracked:
            outcome = "tracked"
        elif r["company"] in disabled or key in skipped:
            outcome = "excluded"
            reasons.append({"code": "user_choice", "text": "Company disabled or candidate skipped by you"})
        elif report["hard"]:
            outcome = "excluded"
        elif report["pending"] or r["title"] == "Unverified job title":
            outcome = "pending"
        elif report["match"]:
            outcome = "eligible"
        else:
            outcome = "review"
        counts[outcome] += 1
        jobs.append({"key": key, "company": r["company"], "title": r["title"], "provider": r["provider"],
                     "url": r["url"], "locations": json.loads(r["locations"] or "[]"), "posted": r["posted"],
                     "first_seen": r["first_seen"], "outcome": outcome, "reasons": reasons,
                     "described": bool(r["has_text"])})
    total = store.counts()[1]
    return {"jobs": jobs, "page_counts": dict(counts), "total_open": total, "scanned": len(rows),
            "offset": offset, "next_offset": offset + len(rows) if rows and offset + len(rows) < total else None}


def unacted(job):
    """A tracked job the person has not acted on: New or Old, with no notes, outreach, or tailored resume."""
    status = job.get("status") or "New"
    if status not in ("New", "Old"):
        return False
    if job.get("notes") or job.get("outreach") or job.get("tailored"):
        return False
    if job.get("match_origin") == "close_match" or job.get("nominated"):
        return False
    return True


def prune_unacted(store, jobs, rules, now, max_age):
    """Drop unacted New/Old tracked jobs that now fail the filters. Returns the removed jobs."""
    removed = {}
    rows = {r["key"]: r for r in store.open_postings()}
    for key, job in list(jobs.items()):
        if not unacted(job) or not job.get("open"):
            continue
        row = rows.get(key)
        if row is None:
            continue
        if check_posting(row, store.text_of, rules, now, max_age, catchup=bool(job.get("catchup")))[0]:
            removed[key] = job
            del jobs[key]
    return removed


def preview_counts(store, jobs, rules, now, max_age, budget=2.0, show=5):
    """D7: what a settings draft would do to To review, computed only from postings already read.
    Leaving: undecided jobs the draft would remove (the re-filter rule, prune_unacted). Appearing: saved open postings
    not yet in your list that the draft would let in on the next run. Both use check_posting, so the preview says what
    a save and a run would really do. Stops after `budget` seconds and says so rather than guess."""
    import time
    started = time.monotonic()
    rows = list(store.open_postings())
    leaving, appearing = [], []
    leaving_n = appearing_n = 0
    complete = True
    for r in rows:
        if time.monotonic() - started > budget:
            complete = False
            break
        key = r["key"]
        job = jobs.get(key)
        if job is not None:
            if not unacted(job) or not job.get("open"):
                continue
            code, detail, _ = check_posting(r, store.text_of, rules, now, max_age, catchup=bool(job.get("catchup")))
            if code:
                leaving_n += 1
                if len(leaving) < show:
                    leaving.append({"key": key, "title": r["title"], "company": r["company"],
                                    "why": why_not(code, detail, rules, max_age)})
            continue
        code, _, _ = check_posting(r, store.text_of, rules, now, max_age)
        if not code:
            appearing_n += 1
            if len(appearing) < show:
                appearing.append({"key": key, "title": r["title"], "company": r["company"], "why": "Fits the new settings"})
    before = sum(1 for j in jobs.values() if j.get("open") and unacted(j) and not j.get("same_as"))
    return {"complete": complete, "before": before, "after": max(0, before - leaving_n + appearing_n),
            "leaving": leaving_n, "appearing": appearing_n, "leaving_sample": leaving, "appearing_sample": appearing,
            "postings_read": len(rows)}


__all__ = [n for n in list(globals()) if not n.startswith("__")]
