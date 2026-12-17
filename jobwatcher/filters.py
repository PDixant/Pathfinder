"""Your filters: titles, regions, stack keywords and posting age."""
from __future__ import annotations

from .base import *  # noqa: F401,F403
from .signals import years_required
from .skills import mentioned, patterns


# ----------------------------------------------------------------- filtering
def _plain_place(text):
    """A place with its punctuation as spaces: "Remote - US", "Remote (US)" and "Remote, US" are the same."""
    return " ".join(re.sub(r"[\s\-\u2013\u2014/,()|:;]+", " ", str(text)).split())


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


class Rules:
    def __init__(self, cfg):
        self.title_in = compile_terms(cfg["titles_include"])
        self.title_out = compile_terms(cfg["titles_exclude"])
        self.stack = compile_terms(cfg["stack_keywords"])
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
        self.max_age = dt.timedelta(hours=hours if hours is not None else 24)

    def title_word(self, title):
        """The first of your job titles found in this title: why it counted."""
        return next((t for t, p in self.title_in if p.search(title or "")), "")

    def title_ok(self, title):
        return any_match(self.title_in, title) and not any_match(self.title_out, title)

    def region_for(self, locations):
        kept = [l for l in locations if l and not any_match(self.loc_out, l)]
        places = [p for p in map(_plain_place, kept) if p]
        # Some boards list "Remote" and the country apart: read together they say "Remote United States".
        others = [p for p in places if p.lower() != "remote"]
        if len(others) < len(places):
            places += [f"Remote {p}" for p in others if "remote" not in p.lower()]
        for name, region in self.regions:
            if region.match(places):
                return name
        return None

    def stack_for(self, title, text):
        return all_matches(self.stack, f"{title}\n{text or ''}")

    def too_many_years(self, years):
        """True when a posting asks for more years than yours plus the allowance."""
        return bool(self.my_years and years and years > self.my_years + self.years_over)


def level_for(title):
    if re.search(r"(?<![A-Za-z])(Senior|Sr\.?|Lead)(?![A-Za-z])", title, re.I):
        return "Senior/Lead"
    if re.search(r"(?<![A-Za-z0-9])(II|2|Intermediate|Level 2)(?![A-Za-z0-9])", title):
        return "Mid"
    return "Unlabelled"



def check_posting(r, text_of, rules, now, max_age, window_start=None):
    """One saved posting against your rules, as (why not, what decided it, match). "why not" is
    None when it fits. The one place these rules are applied, so what Found on Google says
    about a job is what a run really did with it."""
    if not rules.title_ok(r["title"]):
        return "title", r["title"], None
    posted = parse_date(r["posted"])
    # Undated postings count from when they first appeared, unless they were already
    # up the first time their board was read.
    appeared = posted or (None if r["baseline"] else parse_date(r["first_seen"]))
    if appeared is None:
        return "undated", None, None
    if now - appeared > max_age or (window_start and appeared < window_start):
        return "old", appeared, None
    locations = json.loads(r["locations"] or "[]")
    region = rules.region_for(locations)
    if not region:
        return "region", locations, None
    text = text_of(r["key"]) if r["has_text"] else None
    if text is None and (rules.require_stack or rules.min_skills > 0):
        return "no_text", None, None  # description not downloaded yet; it is fetched on the next run
    stack = rules.stack_for(r["title"], text)
    if rules.require_stack and not stack:
        return "stack", None, None
    if rules.min_skills > 0:
        skills = mentioned(rules.resume, f"{r['title']}\n{text}")
        if len(skills) < rules.min_skills:
            return "resume", skills, None
    years = years_required(text)
    if rules.skip_too_many_years and rules.too_many_years(years):
        return "years", years, None  # asks for more experience than you have
    return None, None, {"key": r["key"], "company": r["company"], "provider": r["provider"], "title": r["title"],
                        "locations": locations, "region": region, "stack": stack, "url": r["url"],
                        "posted": posted}


def why_not(code, detail, rules, max_age):
    """check_posting's answer as a sentence."""
    if code == "title":
        skipped = next((t for t, p in rules.title_out if p.search(detail or "")), None)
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
        return "Its description hasn't been read yet"
    if code == "stack":
        return "Its description mentions none of the skills you need it to"
    if code == "resume":
        named = f"only {len(detail)} of your resume's skills ({', '.join(detail)})" if detail else "none of your resume's skills"
        return f"Its description mentions {named}, and you ask for {rules.min_skills}"
    if code == "years":
        return f"Asks for {detail:g} years and you set {rules.my_years:g}"
    return ""


def find_new_matches(store, state, rules, now, max_age, window_start, boards=None):
    """The local filter: checks every saved open posting (or just these boards') against your rules. No requests."""
    matches = []
    for r in store.open_postings(boards):
        if r["key"] in state["jobs"]:
            continue
        match = check_posting(r, store.text_of, rules, now, max_age, window_start)[2]
        if match:
            matches.append(match)
    return matches


__all__ = [n for n in list(globals()) if not n.startswith("__")]
