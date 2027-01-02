"""What a posting says besides its title: pay range, work authorization rules, remote or on-site,
relocation, and whether it was reposted or has been open a long time. Read locally from the
saved description; no requests."""
from __future__ import annotations

import datetime as dt
import functools
import re

from .base import parse_date
from .contacts import posting_emails
from .eligibility import requirements

_CUR = r"(?:CA\$|C\$|US\$|\$|USD\s?|CAD\s?|EUR\s?|GBP\s?|€|£)"
_NUM = r"\d{1,3}(?:[,  ]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?\s?[kK]\b|\d{2,3}(?:\.\d{1,2})?"
RANGE = re.compile(
    rf"(?P<c1>{_CUR})?\s?(?P<a>{_NUM})\s*(?:-|\u2013|\u2014|to|and)\s*(?P<c2>{_CUR})?\s?(?P<b>{_NUM})"
    r"\s*(?P<c3>USD|CAD|EUR|GBP)?(?:\s*(?:per|/|an?|each)\s*(?P<per>hour|hr|year|yr|annum|annually))?", re.I)
PAY_WORDS = re.compile(r"salary|pay|compensation|wage|base|range|ote|earn", re.I)

# Citizenship, residency and permission to work are read in eligibility.py, with the country each one names.
AUTH_RULES = [
    ("sponsorship", "Visa sponsorship offered", ("sponsor",), re.compile(
        r"\b(?:visa sponsorship (?:is )?(?:available|provided|offered)|we (?:offer|provide) visa sponsorship)", re.I)),
    ("clearance", "Security clearance", ("clearance", "top secret", "ts/sci", "public trust"), re.compile(
        r"security clearance|secret clearance|top secret|\bts/sci\b|active clearance|clearance (is )?required|"
        r"\bpublic trust\b", re.I)),
    ("no_sponsorship", "No visa sponsorship", ("sponsor",), re.compile(
        r"\bno (?:visa )?sponsorship\b|\b(not|unable to|cannot|can't|won't|will not|do not|does not)\s+(be able to\s+)?(provide\s+|offer\s+)?"
        r"(visa\s+|immigration\s+|work permit\s+)?sponsor|without (the need for |requiring )?(current or future )?"
        r"(visa |employer )?sponsorship|sponsorship (is )?not (available|offered|provided)", re.I)),
]
CAN_GET = re.compile(r"\b(?:able|ability|eligib\w+|willing\w*|qualif\w+)\s+(?:to|for)\b[^.;\n]{0,60}\bclearance", re.I)
HAS_ONE = re.compile(r"\b(?:active|current|existing|hold(?:s|ing)?|possess\w*|have|with)\s+(?:an?\s+|valid\s+|active\s+|current\s+|existing\s+){0,3}"
                     r"(?:(?:us|u\.s\.|secret|top secret|ts/sci|dod|nato|government|security)\s+){0,3}(?:security\s+)?clearance", re.I)
REMOTE = re.compile(r"\bremote\b|work from (home|anywhere)|distributed team|remote-first", re.I)
HYBRID = re.compile(r"\bhybrid\b|\d days? (a|per) week in (the )?office|in (the )?office \d days", re.I)
ONSITE = re.compile(r"\bon-?site\b|\bin-office\b|in office (five|5) days|fully in (the )?office", re.I)
RELOCATION_YES = re.compile(r"relocation (assistance|support|package|bonus|benefits?|is available|is provided|offered)|"
                            r"(offer|provide)s? relocation|relocation (may be|will be) (available|provided)", re.I)
RELOCATION_NO = re.compile(r"no relocation|relocation (is )?not (offered|available|provided)|"
                           r"(not|unable to) (offer|provide) relocation", re.I)
LONG_OPEN_DAYS = 45
CANADA = re.compile(r"canada|\bcan\b|\b(bc|on|ab|qc|ns|mb|sk)\b|british columbia|ontario|alberta|quebec|"
                    r"vancouver|toronto|\bgta\b|ottawa|montr[eé]al|calgary|edmonton|waterloo|kitchener|victoria|"
                    r"burnaby|halifax|winnipeg|mississauga|brampton", re.I)


def _number(text):
    t = text.lower().replace(",", "").replace(" ", "").replace(" ", "")
    if t.endswith("k"):
        return float(t[:-1]) * 1000
    return float(t)


def pay_range(text, place=""):
    """The pay range a posting states, or None. Many places require it now (BC, Ontario,
    California, Washington, New York and more)."""
    if not text:
        return None
    for m in RANGE.finditer(text):
        found = [(m.group(g) or "").strip().upper() for g in ("c1", "c2", "c3")]
        currency = next((c for c in found if c and c != "$"), "") or next((c for c in found if c), "")
        before = text[max(0, m.start() - 160):m.start()]
        if not currency and not PAY_WORDS.search(before):
            continue
        try:
            low, high = _number(m.group("a")), _number(m.group("b"))
        except ValueError:
            continue
        if "k" in m.group("b").lower() and "k" not in m.group("a").lower() and low < 1000:
            low *= 1000  # "$120 - 150K"
        if low > high or high > 5 * low:
            continue
        per = (m.group("per") or "").lower()
        hourly = per in ("hour", "hr") or (not per and high < 500)
        if hourly and not 10 <= low <= 500 or not hourly and not 15000 <= low <= 1500000:
            continue
        if currency in ("CA$", "C$", "CAD"):
            cur = "CAD"
        elif currency in ("US$", "USD"):
            cur = "USD"
        elif currency in ("EUR", "€"):
            cur = "EUR"
        elif currency in ("GBP", "£"):
            cur = "GBP"
        else:
            cur = "CAD" if CANADA.search(place or "") else "USD"  # a bare "$" follows where the job is
        inferred = []
        if not currency or currency == "$":
            inferred.append("currency")
        if not per:
            inferred.append("period")
        return {"source": "description", "inferred": inferred, "confidence": "estimated" if inferred else "explicit",
                "min": round(low), "max": round(high), "currency": cur, "period": "hour" if hourly else "year",
                "text": m.group(0).strip()}
    return None


def regex_ascii_lower(text):
    """Conservative literal prefilter for ASCII needles in Python's Unicode re.I patterns."""
    # Besides ASCII, re.I matches dotted/dotless I, long S and Kelvin sign to ASCII
    # literals. Kelvin sign already lowercases to k; these replacements cover the rest.
    return text.lower().replace("i\u0307", "i").replace("\u0131", "i").replace("\u017f", "s")


def work_auth(text, low=None):
    if not text:
        return []
    low = regex_ascii_lower(text) if low is None else low
    out = requirements(text, low)
    for key, label, needles, rx in AUTH_RULES:
        if not any(needle in low for needle in needles):
            continue
        for hit in rx.finditer(text):
            before = text[max(0, hit.start()-60):hit.start()]
            after = text[hit.end():hit.end()+65]
            if key == "sponsorship" and re.search(r"\b(?:no|not|without)\s+$", before, re.I):
                continue  # "No visa sponsorship available" is the opposite
            if key == "clearance":
                if re.search(r"\b(?:no|without|not|optional|preferred|do not require|don't require)"
                             r"\s+(?:(?:any|an?|active|existing|current|us|u\.s\.)\s+)*$", before, re.I):
                    continue
                if re.match(r"[\s,:()-]*(?:(?:is|are|will be)\s+)?(?:not\s+(?:needed|required|necessary)|"
                            r"optional|preferred|a plus|nice to have)\b", after, re.I):
                    continue
            if key == "clearance" and CAN_GET.search(text) and not HAS_ONE.search(text):
                label = "Able to get a security clearance"  # not the same as already having one
            out.append({"id": key, "label": label})
            break
    return out


def workplace(title, locations, text):
    where = " ".join([title or "", *(locations or [])])
    if HYBRID.search(where):
        return "hybrid"
    if REMOTE.search(where):
        return "remote"
    if ONSITE.search(where):
        return "on-site"
    body = text or ""
    if HYBRID.search(body):
        return "hybrid"
    if ONSITE.search(body):
        return "on-site"
    if re.search(r"(fully|100%) remote|remote-first|work from anywhere", body, re.I):
        return "remote"
    return ""


def relocation(text, low=None):
    if not text or "relocation" not in (regex_ascii_lower(text) if low is None else low):
        return None
    if RELOCATION_NO.search(text):
        return False
    if RELOCATION_YES.search(text):
        return True
    return None


NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}
_N = r"\d{1,2}|" + "|".join(NUMBER_WORDS)
YEARS = re.compile(rf"(?<![\d.$,])({_N})\s*(?:\+|plus)?\s*(?:(?:-|to|\u2013|\u2014)\s*(?:{_N})\s*\+?\s*)?"
                   rf"(?:or more\s+)?(?:years?|yrs?)\b", re.I)
WANTED_ONLY = re.compile(r"\b(prefer|preferred|nice to have|nice-to-have|bonus|ideally|asset|a plus|desirable|"
                         r"would be great|not required)\b", re.I)


# Section headings: the bullets under "Preferred qualifications" or "Nice to have" are wishes,
# and the ones under "Minimum qualifications" or "What you'll bring" are asks.
WISH_HEADING = re.compile(r"^\W*(preferred|bonus|nice[- ]to[- ]haves?|nice to have|good to have|desired|"
                          r"additional (qualifications|skills|experience)|ideal(ly)?|extra credit|it'?s a plus|plus(es)?|pluses|you might also have|"
                          r"even better|what would make you stand out|stand out)\b", re.I)
ASK_HEADING = re.compile(r"^\W*(minimum|basic|required|requirements|qualifications|must[- ]haves?|what you('ll)? "
                         r"(need|bring)|what we'?re looking for|who you are|about you|you have|you'?ll have|"
                         r"what you have|skills|experience)\b", re.I)


def _is_heading(line):
    """A short line that starts a section: it ends in a colon, is in capitals, or reads like one."""
    line = line.strip().strip("\u200b").strip()
    if not (0 < len(line) <= 70 and len(line.split()) <= 9) or re.search(r"[.!?]$", line):
        return False
    letters = re.sub(r"[^A-Za-z]", "", line)
    # A wish-list heading may go without a colon ("Preferred qualifications"); any other heading
    # needs one, or capitals, so a bullet such as "Experience with React" isn't taken for one.
    return line.endswith(":") or (len(letters) > 3 and letters.isupper()) or bool(WISH_HEADING.search(line))


def description_zones(text):
    """Ask, wish, and body slices of a description, plus the first 35%."""
    text = text or ""
    ask, wish, body, mode = [], [], [], "body"
    for line in re.split(r"\n+", text):
        if _is_heading(line):
            if WISH_HEADING.search(line.strip()):
                mode = "wish"
            elif ASK_HEADING.search(line.strip()):
                mode = "ask"
            else:
                mode = "body"
            continue
        (ask if mode == "ask" else wish if mode == "wish" else body).append(line)
    # Short descriptions keep the whole text; longer ones use the first 35%, at least 400 characters.
    cut = len(text) if len(text) <= 400 else max(400, int(len(text) * 0.35))
    head = text[:cut]
    return {"ask": "\n".join(ask), "wish": "\n".join(wish), "body": "\n".join(body), "head": head, "all": text}


def is_section_heading(line):
    """A line with a year requirement is content even when styled as a heading."""
    return _is_heading(line) and not YEARS.search(line)


def years_required(text):
    """The most years of experience the posting asks for (the low end of a range such as 3 to 5),
    or None. Only sentences about experience count, and not ones that call it preferred or a
    bonus: "7+ years of experience" counts, "we've been around for 20 years" and "10+ years
    preferred" don't. Bullets under a heading such as "Preferred qualifications" don't count either."""
    if not text:
        return None
    low = text.lower()
    if "yr" not in low and "year" not in low:
        return None
    most, wishes = None, False
    for line in re.split(r"\n+", text):
        if is_section_heading(line):
            # A wish-list heading starts skipping; any other heading ends it.
            wishes = bool(WISH_HEADING.search(line.strip().strip("\u200b")))
            continue
        if wishes:
            continue
        found = _years_in(line)
        if found is not None:
            most = found if most is None else max(most, found)
    return most


def _years_in(text):
    most = None
    # The rules below only use words and numbers. A sentence terminator
    # and the end of a string are both word boundaries after a word.
    for sentence in dict.fromkeys(re.split(r"[.!?;]\s+|\u2022", text)):
        low = sentence.lower()
        if "yr" not in low and "year" not in low:
            continue
        if not re.search(r"experience|\bexp\b|background in|track record", sentence, re.I):
            continue
        # "6 years required, 8 preferred" still has a mandatory minimum.
        if WANTED_ONLY.search(sentence):
            required = re.match(r"(.+?\b(?:required|mandatory))\s*,", sentence, re.I)
            if not required or WANTED_ONLY.search(required[1]):
                continue
            sentence = required[1]
        for m in YEARS.finditer(sentence):
            n = m.group(1).lower()
            years = NUMBER_WORDS.get(n, None) if not n.isdigit() else int(n)
            # Large numbers need explicit experience context, not the age of the employer.
            if years and (years <= 15 or re.match(r"\s+(?:of\s+)?experience\b", sentence[m.end():], re.I)):
                most = years if most is None else max(most, years)
    return most


def read(job, text):
    """All the signals for one tracked job."""
    place = " ".join([job.get("region") or "", *(job.get("locations") or [])])
    low = regex_ascii_lower(text) if text else ""
    return {"pay": pay_range(text, place), "work_auth": work_auth(text, low),
            "workplace": workplace(job.get("title"), job.get("locations"), text), "relocation": relocation(text, low),
            "years": years_required(text), "emails": posting_emails(text)}


def stated(value, facts):
    """Put what the job board states as data (pay, workplace) ahead of what was read from the text."""
    pay = facts.get("compensation") or {}
    low, high = pay.get("min"), pay.get("max")
    numbers = [x for x in (low, high) if isinstance(x, (int, float)) and x > 0]
    if pay.get("source") == "provider" and numbers and pay.get("currency") and pay.get("period") in ("hour", "year"):
        low, high = min(numbers), max(numbers)
        value["pay"] = {"source": "provider", "inferred": [], "confidence": "explicit", "min": round(low),
                        "max": round(high), "currency": str(pay["currency"]).upper()[:3], "period": pay["period"],
                        "text": "listed by the job board"}
    if facts.get("workplace_source") == "provider" and facts.get("workplace") in ("remote", "hybrid", "on-site"):
        value["workplace"] = facts["workplace"]
    return value


@functools.lru_cache(maxsize=200_000)
def norm_title(title):
    t = re.sub(r"\(.*?\)|\[.*?\]|\b(req|job)\s*#?\s*\w*\d\w*", " ", (title or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def posting_history(db, jobs, now=None):
    """Reposted (the same title at the same company appeared before) and long-open postings,
    from the saved postings."""
    now = now or dt.datetime.now(dt.timezone.utc)
    groups = {j["key"]: (j["company"], norm_title(j["title"])) for j in jobs}
    relevant = set(groups.values())
    companies = sorted({company for company, _ in relevant})
    oldest_by_group, first_by_key = {}, {}
    # The store has no company index. Avoid rescanning the table every 200
    # employers while staying below SQLite's historical 999-variable limit.
    batch = 900
    for i in range(0, len(companies), batch):
        chunk = companies[i:i + batch]
        for r in db.execute(f"SELECT key, company, title, first_seen FROM postings WHERE company IN "
                            f"({','.join('?' * len(chunk))})", chunk):
            group = r["company"], norm_title(r["title"])
            if group not in relevant or (first := parse_date(r["first_seen"])) is None:
                continue
            oldest = oldest_by_group.get(group)
            if oldest is None or first < oldest:
                oldest_by_group[group] = first
            if groups.get(r["key"]) == group:
                first_by_key[r["key"]] = first
    out = {}
    repost_window = dt.timedelta(days=7)
    for j in jobs:
        first = first_by_key.get(j["key"])
        oldest = oldest_by_group.get(groups[j["key"]])
        open_days = (now - oldest).days if oldest and j.get("open") else None
        out[j["key"]] = {"reposted": bool(first and oldest and oldest < first - repost_window),
                         "open_days": open_days, "long_open": open_days is not None and open_days >= LONG_OPEN_DAYS}
    return out


__all__ = ["pay_range", "work_auth", "workplace", "relocation", "read", "posting_history", "norm_title",
           "description_zones"]
