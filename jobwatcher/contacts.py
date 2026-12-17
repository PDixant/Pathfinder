"""Finding who to write to without spending anything: addresses companies put in their own
postings, a company's website worked out from what's already saved, and the likely address of a
person whose name you give.

Nothing here visits a website or collects addresses in bulk. It reads postings Pathfinder already
saved, about jobs you matched, and works out one address at a time when you ask.
"""
from __future__ import annotations

import unicodedata

from .base import *  # noqa: F401,F403

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_DOT = r"(?:\s*[\[({]\s*dot\s*[\])}]\s*|\s+dot\s+|\.)"
# jane [at] acme [dot] com, jane (at) acme.com, jane at acme dot com
DISGUISED = re.compile(rf"([A-Za-z0-9._%+-]+)\s*[\[({{]\s*at\s*[\])}}]\s*([A-Za-z0-9-]+(?:{_DOT}[A-Za-z0-9-]+)*{_DOT}[A-Za-z]{{2,}})\b"
                       r"|\b([A-Za-z0-9._%+-]+)\s+at\s+([A-Za-z0-9-]+(?:\s+dot\s+[A-Za-z0-9-]+)*\s+dot\s+[A-Za-z]{2,})\b", re.I)
MAYBE_DISGUISED = re.compile(r"[\[({]\s*at\s*[\])}]|\sdot\s+[a-z]{2,}\b", re.I)
# Inboxes for something other than hiring, and notices that aren't an invitation to write
NOT_HIRING = re.compile(r"accom|accessib|adaptation|privacy|legal|security|fraud|scam|phish|compliance|eeo|disab|no-?reply|"
                        r"benefit|leave|support|help|data|gdpr|dpo|abuse|verify|press|media|sales|billing", re.I)
NOTICE = re.compile(r"accommodat|disabilit|accessib|scam|fraud|impersonat|phish|never ask|suspicious|unsolicited|agenc(?:y|ies)|"
                    r"privacy|data protection", re.I)
TEAM = re.compile(r"recruit|talent|career|jobs?\b|hiring|\bhr|people|join|apply|resume|\bcv|staffing|\bta\b|team|work|hello|contact|info", re.I)
FREE_MAIL = ("gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "proton.me", "protonmail.com")
TWO_PART = ("co", "com", "org", "net", "gov", "ac", "edu")

FORMATS = ("{first}.{last}", "{f}{last}", "{first}", "{first}{last}", "{first}_{last}", "{f}.{last}")  # commonest first


# ----------------------------------------------------------------- addresses in a posting
def posting_emails(text):
    """Addresses a posting gives for writing about the job. Leaves out accommodation, privacy and
    similar inboxes, and any address that only appears in a notice about those or about scams."""
    text = text or ""
    found = [(m.start(), m.end(), m.group()) for m in EMAIL.finditer(text)] if "@" in text else []
    for m in DISGUISED.finditer(text) if MAYBE_DISGUISED.search(text) else ():  # the full search is slow, and rarely needed
        user, host = (m[1], m[2]) if m[1] else (m[3], m[4])
        host = re.sub(r"\s*[\[({]?\s*\bdot\b\s*[\])}]?\s*", ".", host, flags=re.I)
        found.append((m.start(), m.end(), f"{user}@{host}"))
    out = []
    for start, end, address in sorted(found):
        address = address.lower().strip(".")
        user, host = address.split("@")
        if (not EMAIL.fullmatch(address) or NOT_HIRING.search(user) or host in FREE_MAIL or address in out
                or NOTICE.search(text[max(0, start - 200):end + 100])):
            continue
        out.append(address)
    return out


def from_posting(address):
    """A contact for an address found in a posting. A name is only read from first.last@."""
    user = address.split("@")[0]
    parts = re.fullmatch(r"([a-z]{2,})[._]([a-z]{2,})", user)
    team = bool(TEAM.search(user)) or not re.fullmatch(r"[a-z]+(?:[._-][a-z]+)?", user)
    name = f"{parts[1].title()} {parts[2].title()}" if parts and not team else address
    return {"name": name, "position": "Shared inbox" if team else "", "email": address, "kind": "team inbox" if team else "in the posting",
            "executive": False, "confidence": 0, "verification": "published by the company", "linkedin": "", "source": "posting"}


# ----------------------------------------------------------------- a company's website
def registrable(host):
    """acme.co.uk from jobs.acme.co.uk; acme.com from www.acme.com."""
    parts = (host or "").lower().strip(".").split(".")
    if len(parts) < 2:
        return ""
    keep = 3 if len(parts) >= 3 and parts[-2] in TWO_PART and len(parts[-1]) == 2 else 2
    return ".".join(parts[-keep:])


def belongs(domain, company):
    """Whether a web domain looks like this company's own, going by its name."""
    root, name = norm_name(registrable(domain).split(".")[0]), norm_name(company)
    return bool(root) and (root == name or (min(len(root), len(name)) >= 4 and (root in name or name in root)))


def careers_only(domain, company):
    """acmecareers.com: a site for applicants, not where the company's email lives."""
    root = norm_name(registrable(domain).split(".")[0])
    return bool(re.search(r"careers?|jobs", root)) and not re.search(r"career|job", norm_name(company))


def domain_in(text, company):
    """The company's own domain from any address or @domain in its postings, even in a scam notice
    ("we only write from @acme.com"), which is a good place to learn it."""
    for host in re.findall(r"@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)", text or ""):
        if belongs(host, company):
            return registrable(host)
    return None


def clean_domain(value):
    """What you typed as a website, as a bare domain. None when it isn't one."""
    host = re.sub(r"^[a-z]+://", "", (value or "").strip().lower()).split("/")[0].split("@")[-1].split(":")[0].removeprefix("www.")
    return host if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}", host) else None


# ----------------------------------------------------------------- an address from a name
def name_parts(name):
    """(first, last) in plain letters: "Zoë O'Brien-Smith" -> ("zoe", "obriensmith")."""
    plain = (name or "").translate(str.maketrans({"ß": "ss", "ø": "o", "Ø": "o", "ł": "l", "Ł": "l", "æ": "ae", "đ": "d"}))
    plain = unicodedata.normalize("NFKD", plain).encode("ascii", "ignore").decode().lower()
    words = [w for w in (re.sub(r"[^a-z]", "", x) for x in plain.split()) if w]
    return (words[0], words[-1]) if len(words) > 1 else (words[0], "") if words else ("", "")


def fill(pattern, first, last):
    return pattern.replace("{first}", first).replace("{last}", last).replace("{f}", first[:1]).replace("{l}", last[:1])


def format_of(people):
    """The format most of these people's addresses follow, or None."""
    votes = {}
    for p in people:
        first, last = name_parts(p.get("name"))
        user = p["email"].split("@")[0].lower()
        if first and last:
            hit = next((f for f in FORMATS if fill(f, first, last) == user), None)
            if hit:
                votes[hit] = votes.get(hit, 0) + 1
    return max(votes, key=votes.get) if votes else None


def guesses(name, domain, pattern=None):
    """Likely addresses for a person, best first. known: it follows this company's own format."""
    first, last = name_parts(name)
    if not first or not domain:
        return []
    out = []
    for f in dict.fromkeys(([pattern] if pattern else []) + list(FORMATS)):
        if "{last}" in f and not last or "{l}" in f and not last:
            continue
        address = f"{fill(f, first, last)}@{domain}"
        if "{" not in address and address not in [g["email"] for g in out]:
            out.append({"email": address, "known": f == pattern})
    return out


__all__ = [n for n in list(globals()) if not n.startswith("__")]
