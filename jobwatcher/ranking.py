"""How well each match fits you, so the best ones come first.

A score from plain rules (the title, the level, the years asked, the words in the description,
the place), plus what your own choices teach it: jobs like the ones you applied to move up, jobs
like the ones you skipped move down. No AI and no requests: it reads saved descriptions.
Every point comes with a reason, so the score can be checked and tuned."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from urllib.parse import urlparse

from .base import compile_terms, parse_date
from .eligibility import annotate, can_work, profile
from .signals import description_zones, norm_title, regex_ascii_lower, work_auth, workplace
from .skills import mentioned, patterns

# Statuses that mean you wanted the job, and the one that means you didn't.
WANTED = {"Applied", "Interviewing", "Offer", "Rejected"}
NOT_WANTED = {"Skipped"}
OPENED = 0  # unmarked opens stay neutral
LEARN_DAYS = 90

# A recruiting agency posting for an unnamed client, by its name or by its wording.
AGENCY_NAME = re.compile(r"\b(staffing|recruit(ing|ment|ers)?|talent (solutions|partners|group)|search partners|"
                         r"head ?hunt\w*|placements?|manpower|workforce solutions|jobgether|jobot|crossover|toptal)\b", re.I)
AGENCY_TEXT = re.compile(r"on behalf of (our|a|one of our) clients?|our client,? (is|a|an|seeks|has)|"
                         r"for (one of )?our clients?\b|we are (a|an) (staffing|recruiting|recruitment) (firm|agency|company)",
                         re.I)

# Title words too common to say anything about a job.
PLAIN_WORDS = {"software", "engineer", "engineering", "developer", "development", "senior", "sr", "lead", "the",
               "and", "for", "of", "with", "in", "at", "to", "i", "ii", "iii", "iv", "level", "remote", "hybrid",
               "new", "team", "a", "an", "or", "on", "us", "usa", "canada", "staff"}

POINTS = {"good_title": 1.75, "poor_title": -3.0, "senior": -3.0, "senior_some": -1.5, "mid": 0.5,
          "years_ok": 1.0, "years_close": -0.5, "years_over": -2.0, "words_each": 0.75, "words_most": 3.0,
          "resume_each": 1.0, "resume_most": 6.0, "region_best": 1.5, "agency": -2.0,
          "pay": 0.5, "stale": -0.5, "learned_most": 2.5, "work_auth": -2.5,
          "fit_apply": 1.5, "fit_skip": -5.0}
ZONE = {"title": 2.2, "ask": 1.5, "body": 1.0, "wish": 0.35}
IDF_MIN, IDF_MAX = 0.25, 1.50


def _clip_tail(text, low=None):
    low = regex_ascii_lower(text or "") if low is None else low
    if "equal " not in low and "eeo" not in low and "accommodation" not in low:
        return text or ""
    m = re.search(r"(?im)^.*\b(equal opportunity|equal employment|eeo|accommodation)\b.*$", text or "")
    if m and m.start() >= 200:
        return text[: m.start()]
    return text or ""


class Ranker:
    def __init__(self, cfg):
        rk = cfg.get("ranking") or {}
        self.on = rk.get("enabled", True)
        self.prefer = compile_terms(rk.get("prefer_words") or [])
        self.good_title = compile_terms(rk.get("good_title_words") or [])
        self.poor_title = compile_terms(rk.get("poor_title_words") or [])
        self.senior_lower = (rk.get("senior") or "lower") == "lower"
        self.learn = rk.get("learn_from_choices", True)
        self.my_years = float(cfg.get("years_experience") or 0)
        self.years_over = float(cfg.get("years_over_ok") or 0)
        names = [r["name"] for r in cfg.get("regions") or []]
        # The first region is your favourite: it gets the most, the last gets none.
        step = POINTS["region_best"] / max(1, len(names) - 1)
        self.region_points = {n: round(POINTS["region_best"] - i * step, 2) for i, n in enumerate(names)}
        # What the description is checked for: when this changes, saved readings are read again.
        self.resume = patterns((cfg.get("resume") or {}).get("skills") or [], unique=True)
        self.idf = dict(cfg.get("skill_idf") or {})
        # Preserve term boundaries, even when a custom skill contains a pipe.
        self.signature = json.dumps([[t for t, _ in self.prefer], ["zones-v2", "auth-v2"],
                                     [t for t, _ in self.resume]])
        self._prefer_skills = patterns(rk.get("prefer_words") or [], unique=True)
        self.eligibility = profile(cfg)
        self.cfg = cfg

    def _weight(self, skill):
        return max(IDF_MIN, min(IDF_MAX, float(self.idf.get(skill, 1.0))))

    # ------------------------------------------------------------------ the description
    def read_text(self, text, title=""):
        """What the score needs from a description, kept with the other signals."""
        # Reuse the Unicode-aware prefilter only for the exact text being scored.
        low = regex_ascii_lower(text or "")
        clipped = _clip_tail(text, low)
        if clipped != text:
            low = regex_ascii_lower(clipped)
        text = clipped
        title = title or ""
        words = mentioned(self._prefer_skills, text)
        found = {}
        if self.resume:
            zones = description_zones(text)
            for zone, blob in (("title", title), ("ask", zones["ask"]), ("body", zones["body"] or text),
                               ("wish", zones["wish"])):
                for skill in mentioned(self.resume, blob):
                    found[skill] = max(found.get(skill, 0), ZONE[zone])
        skills = [skill for skill, _ in self.resume if skill in found]
        prefer_title = mentioned(self._prefer_skills, title)
        words = list(dict.fromkeys(prefer_title + words))
        return {"words": words, "skills": skills, "skill_zones": found,
                "agency_text": ("client" in low or "we are " in low) and bool(AGENCY_TEXT.search(text)),
                "work_auth": work_auth(text, low), "workplace": workplace(title, [], text)}

    # ------------------------------------------------------------------ learning
    def tokens(self, job, words):
        """What a job is: its company, its title words and the skills it mentions. Place and level
        have their own rules, so your choices don't teach those."""
        out = {f"company:{(job.get('company') or '').lower()}"}
        out |= {f"title:{w}" for w in norm_title(job.get("title")).split() if w not in PLAIN_WORDS and len(w) > 1}
        out |= {f"word:{w.lower()}" for w in words}
        return out

    def learned(self, jobs, words_of, opened=(), now=None):
        """Weights from your choices: a feature shared by jobs you applied to gains, one shared
        by jobs you skipped loses. Opening a posting you haven't marked stays neutral.
        Choices older than 90 days fade. A feature needs two choices' worth before it counts."""
        if not self.learn:
            return {}
        now = now or dt.datetime.now(dt.timezone.utc)
        yes, no = Counter(), Counter()
        for j in jobs:
            status = j.get("status") or "New"
            if status in WANTED or status in NOT_WANTED:
                stamp = parse_date(j.get("status_changed") or j.get("applied") or j.get("found"))
                age = (now - stamp).days if stamp else 0
                weight = 0.5 ** (age / LEARN_DAYS) if age > 0 else 1.0
            else:
                weight = OPENED if OPENED and j.get("key") in opened else 0
            if weight:
                bucket = no if status in NOT_WANTED else yes
                for t in self.tokens(j, words_of(j)):
                    bucket[t] += weight
        weights = {}
        for t in set(yes) | set(no):
            a, s = yes[t], no[t]
            if a + s >= 2:
                weights[t] = 1.5 * (a - s) / (a + s + 2)
        return weights

    def senior_penalty(self):
        if not self.senior_lower:
            return 0
        if self.my_years >= 5:
            return 0
        if 1 <= self.my_years <= 4:
            return POINTS["senior_some"]
        return POINTS["senior"]

    # ------------------------------------------------------------------ the score
    def score(self, job, sig, history=None, weights=None):
        """{score, reasons: [[text, points], ...]} with the biggest reasons first."""
        if not self.on:
            return None
        title = job.get("title") or ""
        reasons = []
        add = lambda text, pts: reasons.append([text, round(pts, 1)]) if pts else None  # noqa: E731
        good = next((t for t, p in self.good_title if p.search(title)), "")
        poor = next((t for t, p in self.poor_title if p.search(title)), "")
        if good:
            add(f"{good} in the title", POINTS["good_title"])
        if poor:
            add(f"{poor} in the title", POINTS["poor_title"])
        level = job.get("level") or ""
        penalty = self.senior_penalty()
        if level == "Senior/Lead" and penalty:
            add("Senior or Lead role", penalty)
        elif level == "Mid":
            add("Mid-level role", POINTS["mid"])
        years = sig.get("years")
        if self.my_years:
            if not years:
                reasons.append(["Years unspecified", 0])
            elif years <= self.my_years:
                add(f"asks {years}+ years", POINTS["years_ok"])
            elif years <= self.my_years + self.years_over:
                add(f"asks {years}+ years", POINTS["years_close"])
            else:
                add(f"asks {years}+ years", POINTS["years_over"])
        rank = sig.get("rank") or {}
        words = rank.get("words") or []
        skills = rank.get("skills") or []
        zones = rank.get("skill_zones") or {}
        if skills:
            raw = 0.0
            for skill in skills:
                raw += POINTS["resume_each"] * zones.get(skill, 1.0) * self._weight(skill)
            add(f"{len(skills)} of your {'skill' if len(skills) == 1 else 'skills'}: "
                + ", ".join(skills[:4]) + (" and more" if len(skills) > 4 else ""),
                min(POINTS["resume_most"], raw))
            counted = {s.lower() for s in skills}
            extra = [w for w in words if w.lower() not in counted]
        else:
            extra = words
        if extra:
            shown = ", ".join(extra[:3]) + (f" and {len(extra) - 3} more" if len(extra) > 3 else "")
            add(f"mentions {shown}", min(POINTS["words_most"], POINTS["words_each"] * len(extra)))
        region = job.get("region") or ""
        if self.region_points.get(region):
            add(f"in {region}", self.region_points[region])
        if AGENCY_NAME.search(job.get("company") or "") or rank.get("agency_text"):
            add("posted by a recruiting agency", POINTS["agency"])
        flags = sig.get("work_auth") or rank.get("work_auth") or []
        place = sig.get("workplace") or rank.get("workplace") or ""
        # Asking for a permit or citizenship lowers a job only when it clearly isn't yours. Not knowing isn't a no.
        # The same for "no sponsorship": it matters only where you can't already work.
        limits = [f for f in annotate(flags, self.eligibility) if f.get("id") == "clearance" or f["status"] == "mismatch"
                  or (f.get("id") == "no_sponsorship" and can_work(job.get("locations"), self.eligibility) is False)]
        if limits or place == "on-site":
            add("work permit, clearance or on-site limit", POINTS["work_auth"])
        if sig.get("pay"):
            add("pay range listed", POINTS["pay"])
        if history and (history.get("reposted") or history.get("long_open")):
            add("reposted or open a long time", POINTS["stale"])
        if weights:
            hits = sorted(((weights[t], t) for t in self.tokens(job, words) if t in weights), key=lambda x: -abs(x[0]))
            company = sum(w * 0.35 for w, t in hits if t.startswith("company:"))
            rest = sum(w for w, t in hits if not t.startswith("company:"))
            total = max(-POINTS["learned_most"], min(POINTS["learned_most"], rest + company))
            if abs(total) >= 0.2:
                # Resolve equal strengths for display only. Keep the score's
                # floating-point accumulation in its original order.
                shown = sorted(hits, key=lambda pair: (-abs(pair[0]), pair[1]))[:2]
                top = [t.split(":", 1)[1] for w, t in shown if (w > 0) == (total > 0)]
                like = "applied to" if total > 0 else "skipped"
                add(f"like jobs you {like}" + (f" ({', '.join(top)})" if top else ""), total)
        fit = (job.get("fit") or {}) if isinstance(job.get("fit"), dict) else {}
        verdict = fit.get("verdict")
        if verdict == "APPLY":
            add("Fit says Apply", POINTS["fit_apply"])
        elif verdict == "SKIP":
            add("Fit says Skip", POINTS["fit_skip"])
        reasons.sort(key=lambda r: -abs(r[1]))
        return {"score": round(sum(r[1] for r in reasons), 1), "reasons": reasons,
                "top": next((t for t, p in reasons if p), reasons[0][0] if reasons else "")}


_REQUISITION_BOARDS = {"adp", "amazon", "ashby", "bamboohr", "breezy", "eightfold", "gem", "greenhouse",
                         "lever", "oracle", "rippling", "smartrecruiters", "workable", "workday"}
_WORKDAY_REPOST = re.compile(r"(_[\w-]*\d)-\d{1,2}$")


def requisition_identity(key):
    """Stable board requisition, or None when the key is not an ATS requisition id.
    Workday's -1/-2 repost suffix is the same requisition."""
    provider, _, rest = str(key or "").partition(":")
    if provider not in _REQUISITION_BOARDS or not rest:
        return None
    if provider == "workday":
        name = _WORKDAY_REPOST.sub(r"\1", rest.rsplit("/", 1)[-1].lower())
        return ("workday", name) if name else None
    slug, separator, req = rest.partition(":")
    if separator:
        req = req.strip()
        return (provider, req.lower()) if req else None
    return (provider, slug.strip().lower()) if provider == "amazon" and slug.strip() else None


def _norm_company(name):
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def _norm_url(url):
    try:
        parsed = urlparse(url or "")
        if parsed.scheme in ("https", "http") and parsed.netloc:
            # Ignore only campaign attribution. Selectors such as ?id= and fragments identify jobs.
            query = "&".join(field for field in parsed.query.split("&")
                             if field.partition("=")[0].casefold() not in
                             {"utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"})
            return parsed.netloc.lower(), parsed.path.rstrip("/") or "/", parsed.params, query, parsed.fragment
    except ValueError:
        pass
    return None


def simhash(text, bits=64):
    """A 64-bit SimHash of the description, for near-duplicate copies across boards."""
    text = re.sub(r"\s+", " ", (text or "").lower())
    tokens = re.findall(r"[a-z0-9+#.]{2,}", text)
    if not tokens:
        return 0
    vec = [0] * bits
    for token in tokens:
        h = int(hashlib.md5(token.encode()).hexdigest(), 16)
        for i in range(bits):
            vec[i] += 1 if (h >> i) & 1 else -1
    out = 0
    for i, value in enumerate(vec):
        if value > 0:
            out |= 1 << i
    return out


def _hamming(a, b):
    return (a ^ b).bit_count()


def _location_keys(places):
    # A shared work mode alone cannot join listings restricted to different countries.
    return {p.strip().casefold() for p in places or [] if p and p.strip()} - {"remote"}


def _locations_compatible(a, b):
    left, right = _location_keys(a), _location_keys(b)
    return not left or not right or bool(left & right)


def _scoped(job):
    key = job["key"]
    identity = requisition_identity(key)
    if not identity:
        return None
    return identity, key.split(":", 2)[1]


def _same_copy(a, b, texts):
    """Neither boilerplate nor job title establishes identity."""
    if _norm_company(a.get("company")) != _norm_company(b.get("company")):
        return False
    left, right = _scoped(a), _scoped(b)
    if left and right and left[0][0] == right[0][0]:
        return left == right
    url = _norm_url(a.get("url"))
    return bool(url and url == _norm_url(b.get("url"))
                and norm_title(a.get("title")) == norm_title(b.get("title"))
                and _locations_compatible(a.get("locations"), b.get("locations")))


def same_job_groups(jobs, ranks, texts=None):
    """Group verified reposts first, then unambiguous exact links. No all-pairs pass."""
    groups = defaultdict(list)
    for j in jobs:
        if j.get("open"):
            identity = _scoped(j) or ("opaque", j["key"])
            groups[(_norm_company(j.get("company")), identity)].append(j)

    by_link = defaultdict(list)
    clusters = []
    for group in groups.values():
        job = group[0]
        url = _norm_url(job.get("url"))
        # Keep verified same-board reposts together. Do not bridge different IDs
        # via an opaque third link or an employer's generic application page.
        if len(group) > 1 or not url or (url[1] == "/" and not any(url[2:])):
            clusters.append(group)
            continue
        by_link[(_norm_company(job.get("company")), norm_title(job.get("title")), url)].append(job)
    for bucket in by_link.values():
        if len(bucket) < 2:
            continue
        providers = [identity[0][0] for j in bucket if (identity := _scoped(j))]
        if len(providers) != len(set(providers)):
            continue
        known = [places for j in bucket if (places := _location_keys(j.get("locations")))]
        if known and not set.intersection(*known):
            continue
        clusters.append(bucket)
    out = {}
    for group in clusters:
        if len(group) < 2:
            continue
        def priority(j):
            return (bool(j.get("applied") or j.get("application_recorded") or j.get("status") in WANTED),
                    bool(j.get("notes") or j.get("outreach") or j.get("status") == "Interested"),
                    j.get("status") != "Skipped",
                    (ranks.get(j["key"]) or {}).get("score") or 0, j.get("found") or "", j["key"])
        first = max(group, key=priority)["key"]
        for j in group:
            out[j["key"]] = (first, len(group) - 1)
    return out


def skill_idf_table(texts, skills, now=None):
    """Local IDF multipliers from recent descriptions. Common skills shrink toward 0.25."""
    compiled = patterns(skills)
    n = 0
    counts = Counter()
    for text in texts:
        if not text:
            continue
        n += 1
        for skill in mentioned(compiled, text):
            counts[skill] += 1
    n = max(1, n)
    table = {}
    for skill, _ in compiled:
        df = counts.get(skill, 0)
        idf = math.log((n + 1) / (df + 1)) + 1
        table[skill] = round(max(IDF_MIN, min(IDF_MAX, idf / 2)), 3)
    return {"built": (now or dt.datetime.now(dt.timezone.utc)).isoformat(), "docs": n, "weights": table}


__all__ = [n for n in list(globals()) if not n.startswith("__")]
