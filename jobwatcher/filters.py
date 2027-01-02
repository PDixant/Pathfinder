"""Your filters: titles, regions, stack keywords and posting age."""
from __future__ import annotations

import hashlib
import threading
import time

from .base import *  # noqa: F401,F403
from .eligibility import blocked_by, can_work, place_names, profile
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
POLICY_VERSION = "review-v4"
# A posting can be ahead of `now`, which is when the run began: published since then, or a local time without its zone. Those are
# the newest ones there are. A day ahead or more is a date that says nothing about how fresh it is.
AHEAD = dt.timedelta(days=1)
POLICY_SETTINGS = ("titles_include", "titles_exclude", "title_aliases", "stack_keywords", "require_stack_match",
                   "regions", "locations_exclude", "onsite_cities", "remote_regions", "years_experience",
                   "years_over_ok", "too_many_years", "resume", "reject_clearance", "reject_no_sponsorship",
                   "reject_on_site")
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
        if rx.search(raw) or (plain != raw and rx.search(plain)):
            extra.append(canon)
    low = plain.lower()
    joined = low.replace(" ", "")
    for spaced, compact in _COMPOUNDS:
        if spaced in low:
            extra.append(compact)
        if compact.lower() in joined:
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
    """CA is Canada next to a Canadian city, and is not California on a bare Remote, CA."""
    out = []
    for place in places:
        if re.search(r"(?<![A-Za-z])CA(?![A-Za-z])", place):
            canada, us = bool(_CANADA.search(place)), bool(_US.search(place))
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
        from .ranking import Ranker
        self.ranker = Ranker(cfg)
        # Only the settings a decision reads, so changing an alert or a schedule keeps saved decisions.
        kept = {k: cfg.get(k) for k in POLICY_SETTINGS}
        if cfg.get("reject_clearance"):  # it also left out citizens-only jobs once; those decisions are made again
            kept["clearance"] = "only"
        if cfg.get("citizenship_jobs") == "skip" or cfg.get("reject_no_sponsorship"):  # nobody else's decisions change
            kept["citizenship"] = ["v2", cfg.get("citizenship_jobs"), cfg.get("eligibility")]
        self.policy_key = hashlib.sha256(json.dumps(
            [POLICY_VERSION, kept], default=str, sort_keys=True).encode()).hexdigest()[:16]
        self.office = Places(cfg["onsite_cities"]) if cfg.get("onsite_cities") else None
        self.remote = Places(cfg["remote_regions"]) if cfg.get("remote_regions") else None
        self.title_in = compile_titles(cfg["titles_include"])
        self.title_out = compile_titles(cfg["titles_exclude"])
        self.stack = patterns(cfg["stack_keywords"], unique=True)
        self.loc_out = compile_terms(cfg.get("locations_exclude", []))
        self.regions = [(r["name"], Places(r["match"])) for r in cfg["regions"]]
        self.require_stack = cfg.get("require_stack_match", True)
        self.my_years = float(cfg.get("years_experience") or 0)
        self.years_over = float(cfg.get("years_over_ok") or 0)
        self.skip_too_many_years = cfg.get("too_many_years", "skip") == "skip"
        resume = cfg.get("resume") or {}
        self.resume = patterns(resume.get("skills") or [], unique=True)
        self.min_skills = min(int(resume.get("min_skills") or 0), len(self.resume))
        hours = cfg.get("max_posted_age_hours")
        if hours is None and cfg.get("max_posted_age_days"):
            hours = cfg["max_posted_age_days"] * 24
        self.max_age = dt.timedelta(hours=hours if hours is not None else 48)
        self.reject_clearance = bool(cfg.get("reject_clearance"))
        self.reject_no_sponsorship = bool(cfg.get("reject_no_sponsorship"))
        # show: never leave a job out for citizenship. skip: leave out clear mismatches with your own lists. Skipping clearance
        # jobs used to hide citizens-only jobs too, whoever you are; now that is only ever your own choice.
        self.citizenship_jobs = cfg.get("citizenship_jobs") or "show"
        self.eligibility = profile(cfg)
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

    def region_for(self, locations, facts=None):
        facts = facts or {}
        if (self.office or self.remote or facts.get("remote_regions")
                or any(p.get("source") == "provider" for p in facts.get("locations") or ())):
            return self._alternative_region(locations, facts)
        return self._legacy_region(locations)

    def _alternative_region(self, locations, facts):
        """Provider restrictions govern remote work, not a separate office option."""
        alternatives = []
        remote = facts.get("remote_regions") or []
        for p in facts.get("locations") or ():
            if p.get("source") == "provider":
                label = ", ".join(p.get(k) or "" for k in ("city", "subdivision", "country"))
                if label.strip(", "):
                    alternatives.append((label, p.get("workplace")))
        if not alternatives:
            alternatives = [(p, None) for p in split_locations(locations)]
        explicit_remote = any(_REMOTE.search(p) for p, _ in alternatives)
        for place, mode in [*alternatives, *((f"Remote {r}", "remote") for r in remote)]:
            if any_match(self.loc_out, place):
                continue
            if not mode or mode == "unknown":
                mode = "remote" if _REMOTE.search(place) else (None if explicit_remote else facts.get("workplace"))
            if mode == "remote" and remote and place not in [f"Remote {r}" for r in remote]:
                continue
            selection = self.remote if mode == "remote" else self.office
            values = disambiguate_ca([_plain_place(place)])
            if selection and not selection.match(values):
                continue
            name = self._legacy_region([place])
            if name or selection:
                return name or ("Remote" if mode == "remote" else "Office")
        return None

    def _legacy_region(self, locations):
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


def generic_bar_ok(rules, title, text, *, skills=None):
    """Generic titles need stack evidence in the ask, or stronger resume overlap."""
    if not generic_title(title):
        return True
    if rules.require_stack and stack_in_evidence(rules, title, text):
        return True
    if rules.min_skills > 0:
        if skills is None:
            skills = mentioned(rules.resume, f"{title}\n{text or ''}")
        if len(skills) >= rules.min_skills + 1:
            return True
    if not rules.require_stack and rules.min_skills <= 0:
        return True
    return False


def _work_reject(rules, title, locations, text):
    # Description evidence for ranking is computed separately. Read it here only for active exclusions.
    check_auth = rules.reject_clearance or rules.citizenship_jobs == "skip" or rules.reject_no_sponsorship
    found = work_auth(text) if check_auth else []
    flags = {f["id"] for f in found}
    if rules.reject_clearance and "clearance" in flags:
        return "clearance", "Security clearance is required"
    if rules.citizenship_jobs == "skip":
        rule = blocked_by(found, rules.eligibility)
        if rule:
            return "citizenship", f"{rule['label']}, and you didn't list {place_names(rule['countries'])}"
    if rules.reject_no_sponsorship and "no_sponsorship" in flags and not can_work(locations, rules.eligibility):
        return "no_sponsorship", "The posting says it will not sponsor a visa"
    if rules.reject_on_site and workplace(title, locations, text) == "on-site":
        return "on_site", "The posting is on-site"
    return None


def posting_facts_of(r):
    raw = r["facts"] if "facts" in r.keys() else None
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        return {}


def inspect_posting(r, text_of, rules, now, max_age, window_start=None, catchup=False, *, review=False):
    """Classify once. The main queue also applies freshness and discovery cutoffs."""
    misses, missing = [], []
    title = (r["title"] or "").strip()
    posted = parse_date(r["posted"])
    appeared = posted or (None if r["baseline"] else parse_date(r["first_seen"]))
    older = bool(appeared and (now - appeared > max_age or (window_start and appeared < window_start)))
    evidence = {"date_source": "posted" if posted else "first_seen" if appeared else "unknown"}

    def result(code=None, detail=None, *, hard=False, match=None):
        if code and (code, detail) not in misses:
            misses.append((code, detail))
        if not code and misses:
            code, detail = misses[0]
        outcome = "excluded" if hard else "pending" if missing else "review" if code else "eligible"
        return {"code": code, "detail": detail, "match": match, "misses": misses, "pending": outcome == "pending",
                "hard": hard, "older": older, "missing": missing, "outcome": outcome, "policy_version": POLICY_VERSION,
                "confidence": "unknown" if missing else "partial" if misses and not hard else "high",
                "evidence": evidence, "action": {"pending": "Check missing details", "excluded": "Review exclusion",
                                                "review": "Compare preferences", "eligible": "Review job"}[outcome]}

    if rules.skipped_title(title):
        return result("title", title, hard=True)
    if title.lower() in ("", "unverified job title", "untitled", "unknown"):
        missing.append("title")
        misses.append(("unknown_title", None))
    elif not rules.title_word(title):
        misses.append(("title", title))
    if not review:
        # Main fast path: these rows cannot be added, but remain in Review inventory.
        if misses:
            return result()
        if appeared is None:
            missing.append("date")
            return result("undated")
        if appeared - now >= AHEAD:
            return result("future", appeared)
        # A first read can reach back before the previous scan, never beyond the age limit.
        if older and (not catchup or now - appeared > max_age):
            return result("old", appeared)
    elif not appeared:
        missing.append("date")
        misses.append(("undated", None))
    locations = json.loads(r["locations"] or "[]")
    facts = posting_facts_of(r)
    places = split_locations(locations)
    kept = [l for l in places if not any_match(rules.loc_out, l)]
    if places and not kept and not facts.get("remote_regions"):
        return result("region", locations, hard=True)
    text = text_of(r["key"]) if r["has_text"] else None
    mode = facts.get("workplace")
    if mode in (None, "unknown"):
        mode = workplace(title, locations, text)
    region = rules.region_for(locations, {**facts, "workplace": mode})
    evidence.update(region=region, workplace=mode or "unknown")
    if not region:
        misses.append(("region", locations))
        if not kept or any(_REMOTE.search(p) for p in kept):
            missing.append("location")
    if kept and all(re.fullmatch(r"(?:fully )?remote(?: ca)?", _plain_place(p), re.I) for p in kept) and not facts.get("remote_regions"):
        missing.append("remote jurisdiction")
        misses.append(("jurisdiction", None))
    if rules.reject_on_site and mode == "on-site" and not any(_REMOTE.search(p) for p in kept):
        return result("on_site", "The posting is on-site", hard=True)
    if not text and (review or rules.require_stack or rules.min_skills > 0 or
                     (rules.skip_too_many_years and rules.my_years) or
                     rules.reject_clearance or rules.citizenship_jobs != "show" or rules.reject_no_sponsorship or rules.reject_on_site):
        missing.append("description")
        return result("no_text")
    if not review and misses:
        return result()
    blocked = _work_reject(rules, title, locations, text)
    if blocked:
        return result(*blocked, hard=True)
    stack = rules.stack_for(title, text)
    skills = mentioned(rules.resume, f"{title}\n{text or ''}") if rules.min_skills else []
    if rules.require_stack and not stack:
        misses.append(("stack", None))
    elif rules.require_stack and not generic_bar_ok(rules, title, text, skills=skills):
        misses.append(("generic", None))
    if len(skills) < rules.min_skills:
        misses.append(("resume", skills))
    years = years_required(text)
    evidence.update(years=years, stack=stack, skills=skills)
    if rules.skip_too_many_years and rules.too_many_years(years):
        misses.append(("years", years))
    if misses:
        return result()
    match = {"key": r["key"], "company": r["company"], "provider": r["provider"], "title": title,
             "locations": locations, "region": region, "stack": stack, "url": r["url"], "posted": posted}
    if catchup and older:
        match["catchup"] = True
    return result(match=match)


def check_posting(r, text_of, rules, now, max_age, window_start=None, catchup=False):
    """One saved posting against your rules, as (why not, what decided it, match). "why not" is
    None when it fits. The one place these rules are applied, so what Found on Google says
    about a job is what a run really did with it."""
    seen = inspect_posting(r, text_of, rules, now, max_age, window_start, catchup)
    return seen["code"], seen["detail"], seen["match"]


def why_not(code, detail, rules, max_age):
    """check_posting's answer as a sentence."""
    if code == "unknown_title":
        return "The job title is unverified"
    if code == "jurisdiction":
        return "Remote hiring countries are unverified"
    if code == "title":
        skipped = rules.skipped_title(detail)
        return f'Its title has "{skipped}", which you skip' if skipped else "Its title has none of your job titles"
    if code == "undated":
        return "It has no posting date and was already up when Pathfinder first read this company"
    if code == "future":
        return "Its publication time has not arrived yet"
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
        return "It requires a security clearance, and you asked to skip those"
    if code == "citizenship":
        return f"{detail}"
    if code == "no_sponsorship":
        return "It says it will not sponsor a visa, and you asked to skip those"
    if code == "on_site":
        return "It is on-site, and you asked to skip those"
    return ""


def _shown_boards(state):
    """One immutable index per pass. None disables catch-up, an empty index enables it for every board."""
    return frozenset(state.get("catchup_shown") or ()) if state.get("catchup_ready") else None


def catchup_pending(state, board):
    """True until this board's first successful pull has been shown to the user."""
    shown = _shown_boards(state)
    return shown is not None and board not in shown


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
    shown = _shown_boards(state)
    for r in store.open_postings(boards):
        if r["key"] in state["jobs"]:
            continue
        match = check_posting(r, store.text_of, rules, now, max_age, window_start,
                              shown is not None and r["board"] not in shown)[2]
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
    evidence = _close_evidence(rules, title, locations, text)
    return evidence[0] if evidence else None


def _close_evidence(rules, title, locations, text):
    """After title filtering, keep the facts needed to score the single soft miss."""
    kept = [l for l in split_locations(locations) if l and not any_match(rules.loc_out, l)]
    if locations and not kept:
        return None
    misses = []
    region = rules.region_for(locations)
    if not region:
        if locations and not any(_REMOTE.search(place) for place in kept):
            return None
        misses.append(("region", f"Listed as {'; '.join(kept[:3])}" if kept else "No place given"))
    if text is None:
        # Only an unclear region can qualify without a description.
        return (misses[0], "Remote / Unlisted", [], None) if misses else None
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
    elif rules.require_stack and not generic_bar_ok(rules, title, text, skills=skills):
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
    if len(misses) != 1:
        return None
    return misses[0], region or "Remote / Unlisted", stack if text else [], years


def find_close_matches(store, tracked, rules, now, skip=(), days=CLOSE_DAYS, ranker=None, cap=CLOSE_CAP, *,
                       disabled=()):
    """Open, untracked jobs from the last `days` days that miss Your matches by one soft check
    and would score Good or Strong if that check passed. Newest or highest counterfactual first.
    Capped, after companies you turned off are left out. Nothing is downloaded."""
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
        if appeared is None or appeared - now >= AHEAD or now - appeared > window:
            continue
        candidates.append((r, posted, appeared))
    texts = store.texts_of([r["key"] for r, _, _ in candidates if r["has_text"]]) if hasattr(store, "texts_of") else None
    for r, posted, appeared in candidates:
        key = r["key"]
        locations = json.loads(r["locations"] or "[]")
        text = (texts.get(key) if texts is not None else store.text_of(key)) if r["has_text"] else None
        evidence = _close_evidence(rules, r["title"], locations, text)
        if not evidence:
            continue
        miss, region, stack, years = evidence
        job = {"key": key, "company": r["company"], "provider": r["provider"], "title": r["title"],
               "locations": locations, "url": r["url"], "region": region, "level": level_for(r["title"]),
               "stack": stack}
        sig = {"years": years,
               "rank": ranker.read_text(text or "", r["title"])}
        rank = ranker.score(job, sig) or {"score": 0, "reasons": []}
        if (rank.get("score") or 0) < 4.5:
            continue
        out.append({**job, "posted": posted.isoformat() if posted else None,
                    "appeared": appeared.isoformat(), "kind": miss[0], "why": miss[1],
                    "rank": rank, "described": text is not None})
    out.sort(key=lambda n: ((n.get("rank") or {}).get("score") or 0, n["appeared"]), reverse=True)
    return out[:cap]


def _decision(key, company, report, tracked, disabled, skipped):
    if key in tracked:
        return "tracked"
    if company in disabled or key in skipped:
        return "excluded"
    return report["outcome"]


def review_inventory_item(row, text, tracked, rules, now, disabled=(), skipped=()):
    """Recheck an individual candidate at the action boundary, regardless of cached list counts."""
    key, company = row["key"], row["company"]
    report = inspect_posting(row, lambda _: text, rules, now, rules.max_age, review=True)
    outcome = _decision(key, company, report, tracked, disabled, skipped)
    reasons = [{"code": code, "text": why_not(code, detail, rules, rules.max_age)}
               for code, detail in report["misses"]]
    if company in disabled or key in skipped:
        reasons.append({"code": "user_choice", "text": "Company disabled or candidate skipped by you"})
    if outcome == "eligible":
        stack = report["evidence"].get("stack")
        reasons.append({"code": "fit", "text": f"Title and location match ({report['evidence']['region']})"
                        + (". Skills: " + ", ".join(stack[:5]) if stack else "")})
    if outcome == "tracked":
        reasons.append({"code": "tracked", "text": "Already on your tracker"})
    if report["older"]:
        reasons.append({"code": "older", "text": "Outside your usual freshness window"})
    locations = json.loads(row["locations"] or "[]")
    job = {"key": key, "company": company, "title": row["title"], "provider": row["provider"],
           "url": row["url"], "locations": locations, "posted": row["posted"], "first_seen": row["first_seen"],
           "outcome": outcome, "reasons": reasons, "described": bool(text), "policy_version": POLICY_VERSION,
           "skipped": key in skipped and key not in tracked,
           "confidence": report["confidence"], "missing": report["missing"], "older": report["older"],
           "hard": outcome == "excluded", "action": "Review exclusion" if outcome == "excluded" else
           "Open tracker" if outcome == "tracked" else report["action"], "evidence": report["evidence"],
           "availability": row["availability"] if "availability" in row.keys() else "unverified"}
    ranker = rules.ranker
    rank = ranker.score({**job, "region": report["evidence"].get("region"), "level": level_for(row["title"])},
                        {"years": report["evidence"].get("years"), "rank": ranker.read_text(text or "", row["title"])})
    job["score"] = rank["score"] if rank else None
    return job


_decide_lock = threading.Lock()
DECIDE_BUDGET = 1.5  # seconds one page request may spend on postings not decided yet


def decide_postings(store, rules, now, budget=DECIDE_BUDGET, stop=None):
    """Save the review outcome of open postings that have none for these rules, newest first.
    Returns how many are left. A decision depends on the posting and your rules, never on its age
    or on what you did with it, so it stays valid until save_board or a settings change."""
    db, started = store.db, time.monotonic()
    waiting = "FROM postings WHERE open=1 AND decision_key IS NOT ?"
    if not _decide_lock.acquire(blocking=False):  # another request is already working through them
        return db.execute("SELECT COUNT(*) " + waiting, (rules.policy_key,)).fetchone()[0]
    try:
        keys = [r[0] for r in db.execute(f"SELECT key {waiting} ORDER BY first_seen DESC, key", (rules.policy_key,))]
        done = 0
        while done < len(keys) and time.monotonic() - started < budget and not (stop and stop()):
            batch = keys[done:done + 400]
            try:
                # Read and write in one transaction: a scan can't change a posting in between.
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    rows = db.execute("SELECT key, company, provider, title, url, locations, posted, first_seen, baseline,"
                                      " facts, text IS NOT NULL AS has_text FROM postings WHERE open=1 AND key IN ("
                                      + ",".join("?" * len(batch)) + ")", batch).fetchall()
                    texts = store.texts_of([r["key"] for r in rows if r["has_text"]])
                    db.executemany("UPDATE postings SET decision=?, decision_key=? WHERE key=?", [
                        (inspect_posting(r, texts.get, rules, now, rules.max_age, review=True)["outcome"],
                         rules.policy_key, r["key"]) for r in rows])
            except sqlite3.OperationalError:
                break  # a scan is writing: the rest are decided on a later request
            done += len(batch)
        return len(keys) - done
    finally:
        _decide_lock.release()


# One outcome per posting. Your own actions come before what the rules say.
_OUTCOME = ("CASE WHEN key IN (SELECT value FROM json_each(:tracked)) THEN 'tracked'"
            " WHEN company IN (SELECT value FROM json_each(:disabled)) THEN 'disabled'"
            " WHEN key IN (SELECT value FROM json_each(:skipped)) THEN 'skipped'"
            " WHEN decision_key IS NOT :policy THEN 'unchecked' ELSE decision END")
REVIEW_OUTCOMES = ("eligible", "review", "pending", "excluded", "tracked")


def review_counts(store, tracked, rules, disabled=(), skipped=()):
    args = {"tracked": json.dumps(list(tracked)), "disabled": json.dumps(list(disabled)),
            "skipped": json.dumps(list(skipped)), "policy": rules.policy_key}
    return Counter(dict(store.db.execute(
        f"SELECT {_OUTCOME} AS o, COUNT(*) FROM postings WHERE open=1 GROUP BY o", args).fetchall())), args


def review_inventory_page(store, tracked, rules, now, *, offset=0, limit=100, disabled=(), skipped=(), outcome=None,
                          budget=DECIDE_BUDGET):
    """Live pages ordered by first appearance and stable key. The reads of one request share a snapshot.
    unchecked: postings not compared with your current rules yet. They are counted apart, never guessed."""
    offset, limit = max(0, offset), max(1, min(200, limit))
    db = store.db
    if not db.in_transaction:
        decide_postings(store, rules, now, budget)
    own_snapshot = not db.in_transaction
    if own_snapshot:
        db.execute("BEGIN")
    try:
        found, args = review_counts(store, tracked, rules, disabled, skipped)
        counts = {k: found[k] for k in REVIEW_OUTCOMES}
        counts["excluded"] += found["disabled"] + found["skipped"]
        total_open = sum(found.values())
        total = counts[outcome] if outcome else total_open
        groups = ("excluded", "disabled", "skipped") if outcome == "excluded" else (outcome,)
        where = f" AND {_OUTCOME} IN ({','.join(repr(g) for g in groups)})" if outcome in REVIEW_OUTCOMES else ""
        page = [r[0] for r in db.execute(
            f"SELECT key FROM postings WHERE open=1{where} ORDER BY first_seen DESC, key LIMIT :limit OFFSET :offset",
            {**args, "limit": limit, "offset": offset})]
        rows = {r["key"]: r for r in db.execute(
            "SELECT *, text IS NOT NULL AS has_text FROM postings WHERE key IN ("
            + ",".join("?" * len(page)) + ")", page)} if page else {}
        texts = store.texts_of([r["key"] for r in rows.values() if r["has_text"]])
        disabled, skipped = frozenset(disabled), frozenset(skipped)
        jobs = [review_inventory_item(rows[k], texts.get(k), tracked, rules, now, disabled, skipped) for k in page]
        return {"jobs": jobs, "page_counts": dict(Counter(j["outcome"] for j in jobs)),
                "total_open": total_open, "scanned": len(jobs), "total": total, "counts": counts,
                "unchecked": found["unchecked"], "hidden_disabled": found["disabled"],
                "hidden_skipped": found["skipped"], "live": True,
                "policy_version": POLICY_VERSION, "offset": offset,
                "next_offset": offset + len(page) if offset + len(page) < total else None}
    finally:
        if own_snapshot:
            db.rollback()


def unacted(job):
    """A tracked job the person has not acted on: New or Old, with no notes, outreach, or tailored resume."""
    status = job.get("status") or "New"
    if status not in ("New", "Old"):
        return False
    # A manual Old and automatic aging share the same timestamp field. Preserve both
    # when the source of the transition cannot be established.
    if job.get("status_changed"):
        return False
    if any(job.get(field) for field in ("applied", "application_recorded", "notes", "outreach",
                                        "outreach_sent", "outreach_prepared", "outreach_followup", "fit", "tailored")):
        return False
    if job.get("match_origin") == "close_match" or job.get("nominated"):
        return False
    return True


def job_action_keys(db):
    """Activity stored outside jobs.data. Standalone posting stores may lack tracker tables."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    keys = set()
    if "opens" in tables:
        keys.update(k for (k,) in db.execute("SELECT DISTINCT key FROM opens"))
    if "drafts" in tables:
        for (raw,) in db.execute("SELECT job_keys FROM drafts WHERE job_keys IS NOT NULL"):
            keys.update(json.loads(raw or "[]"))
    return keys


def prune_unacted(store, jobs, rules, now, max_age):
    """Drop unacted New/Old tracked jobs that now fail the filters. Returns the removed jobs."""
    removed = {}
    protected = job_action_keys(store.db)
    rows = {r["key"]: r for r in store.open_postings()}
    for key, job in list(jobs.items()):
        if key in protected or not unacted(job) or not job.get("open"):
            continue
        row = rows.get(key)
        if row is None:
            continue
        if check_posting(row, store.text_of, rules, now, max_age, catchup=bool(job.get("catchup")))[0]:
            removed[key] = job
            del jobs[key]
    return removed


def take_off(db, candidates, jobs, started, *, as_read=True, add=False):
    """Delete the candidates of prune_unacted that nobody touched since `started`, together with the batch that Undo needs.
    The others go back into jobs, as they are now. Returns what was deleted.
    as_read: also keep a row that differs in any way from the candidate. add: to the batch that is there, for the refilter
    that a settings change starts: Undo brings back what both took off."""
    from .tracked import get_meta, set_meta
    removed = {}
    if not candidates:
        return removed
    with db:
        db.execute("BEGIN IMMEDIATE")
        protected = job_action_keys(db)
        for key, candidate in candidates.items():
            row = db.execute("SELECT data, edited FROM jobs WHERE key=?", (key,)).fetchone()
            if row is None:
                continue
            current = json.loads(row["data"])
            if ((row["edited"] or "") >= started or key in protected or not unacted(current)
                    or (as_read and current != candidate)):
                jobs[key] = current
                continue
            db.execute("DELETE FROM jobs WHERE key=?", (key,))
            removed[key] = current
        if removed:
            before = json.loads(get_meta(db, "refilter_prune", "") or "{}") if add else {}
            set_meta(db, "refilter_prune", json.dumps({**before, **removed}, default=str))
    return removed


SET_ASIDE = "citizenship_set_aside"  # meta: jobs taken off your list only because of your answers about yourself


def set_aside(db, store, jobs, removed, rules, now):
    """Jobs that your citizenship and work permit answers took off your list are kept whole, and come back by themselves when
    those answers or that choice change. Returns how many came back. The caller has removed `removed` from the table already."""
    from .tracked import get_meta, set_meta
    try:
        kept = json.loads(get_meta(db, SET_ASIDE, "") or "{}")
    except ValueError:
        kept = {}
    rows = {r["key"]: r for r in store.open_postings()}

    def code(key, job):
        return check_posting(rows[key], store.text_of, rules, now, rules.max_age, catchup=bool(job.get("catchup")))[0]
    before = dict(kept)
    kept.update({k: j for k, j in removed.items() if k in rows and code(k, j) in ("citizenship", "no_sponsorship")})
    kept = {k: j for k, j in kept.items() if k in rows}  # a job that closed has nothing to come back to
    back = {k: j for k, j in kept.items() if k not in jobs and code(k, j) not in ("citizenship", "no_sponsorship")}
    kept = {k: j for k, j in kept.items() if k not in back and k not in jobs}
    if kept != before:
        with db:
            db.executemany("INSERT OR IGNORE INTO jobs (key, data) VALUES (?, ?)", [(k, json.dumps(j, default=str)) for k, j in back.items()])
            set_meta(db, SET_ASIDE, json.dumps(kept, default=str))
        jobs.update(back)
    return len(back)


def preview_counts(store, jobs, rules, now, max_age, budget=2.0, show=5):
    """D7: what a settings draft would do to To review, computed only from postings already read.
    Leaving: undecided jobs the draft would remove (the re-filter rule, prune_unacted). Appearing: saved open postings
    not yet in your list that the draft would let in on the next run. Both use check_posting, so the preview says what
    a save and a run would really do. Stops after `budget` seconds and says so rather than guess."""
    import time
    started = time.monotonic()
    rows = list(store.open_postings())
    protected = job_action_keys(store.db)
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
            if key in protected or not unacted(job) or not job.get("open"):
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
