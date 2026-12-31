"""Who a posting says may apply (citizens, permanent residents, people allowed to work there), and how that compares with
what you wrote about yourself in Search setup.

Three separate steps, so a guess never hides a job:
  1. requirements(text) reads what the posting says, with the country it names (or none) and the words it came from;
  2. compare(flag, yours) says meets, mismatch or unknown, from your own settings only. Nothing is guessed from your name,
     place, resume or language, and a country you didn't list is unknown unless you said that list is complete;
  3. filters.py leaves a job out only when you asked for that and the answer is a clear mismatch.

Citizenship, permanent residence, permission to work, sponsorship and clearance are five different things, and none is worked out
from another. This is a reading aid, not legal advice. It reads English only. Your answers stay in my_settings.toml: they are not
put in AI prompts, alerts, problem reports, copied settings, exports or the usage log (tests/test_eligibility.py)."""
from __future__ import annotations

import re

from .countries import CANADA, COUNTRIES, PLACES, US, country_of

CITIZENSHIP = ("citizens_only", "citizen_or_resident", "us_person")  # rules about who you are, not about a permit
SHORT = {US: "US", CANADA: "Canadian", "united kingdom": "British", "australia": "Australian", "new zealand": "New Zealand",
         "ireland": "Irish", "india": "Indian", "germany": "German", "france": "French", "mexico": "Mexican"}
NAMES = {US: "the United States", "united kingdom": "the United Kingdom", "netherlands": "the Netherlands"}

_ADJECTIVES = {"us": US, "usa": US, "american": US, "united states": US, "canadian": CANADA, "canada": CANADA,
               "british": "united kingdom", "uk": "united kingdom", "australian": "australia", "irish": "ireland",
               "new zealand": "new zealand", "indian": "india", "german": "germany", "french": "france", "mexican": "mexico"}
_ADJ = r"(?:" + "|".join(sorted(_ADJECTIVES, key=len, reverse=True)) + r")"
_ADJ_LIST = rf"{_ADJ}(?:\s*(?:,|/|\bor\b|\band\b|\band/or\b)\s*(?:a\s+)?{_ADJ})*"
_PLACE = r"(?:the\s+)?([a-z][a-z]+(?:\s+(?!or\b|and\b|to\b|for\b|is\b|are\b|with\b|only\b|required\b|who\b|in\b|by\b|due\b)[a-z]+){0,2})"

CITIZEN = re.compile(rf"(?:\b({_ADJ_LIST})\s+)?\bcitizen(?:s|ship)?\b(?:\s*\([^)]{{0,20}}\))?(?:\s+(?:or\s+(?:lawful\s+|legal\s+)?permanent residents?\s+)?"
                     rf"(?:of|in)\s+{_PLACE})?", re.I)
RESIDENT = re.compile(rf"(?:\b({_ADJ_LIST})\s+)?\b(?:permanent resident(?:s|cy)?|green card(?: holders?)?|landed immigrants?)\b"
                      rf"(?:\s+(?:of|in)\s+{_PLACE})?", re.I)
PERSON = re.compile(r"\bUS persons?\b", re.I)
PERMIT = re.compile(r"\b(?:work (?:permit|visa|authori[sz]ation)|visa holders?|authori[sz]ed to work|(?:legally )?(?:entitled|eligible|allowed|able) "
                    r"to work|right to work|legal(?:ly)? (?:status|work))\b", re.I)
AUTHORIZED = re.compile(r"\b(?:must|need to|are required to) (?:already )?(?:be (?:legally )?(?:authori[sz]ed|entitled) to work|"
                        r"have (?:the )?(?:legal )?(?:right to work|work authori[sz]ation))"
                        rf"(?:\s+(?:full[- ]time\s+)?(?:in|for)\s+{_PLACE})?", re.I)
# A person's citizenship, not citizens as customers ("tools for citizens") or a "good corporate citizen".
SELF = re.compile(r"\bcitizenship\b|\b(?:be|are|is|hold|being)\s+(?:an?\s+)?(?:full\s+)?citizens?\b|\bcitizens only\b|\bonly citizens\b|"
                  r"\bcitizens? or (?:lawful |legal )?permanent", re.I)
# Other ways in, beside the ones above: then not meeting those is not a clear no.
OTHERS = re.compile(r"\b(?:refugees?|asyle\w+|asylum|protected (?:persons?|individuals?)|equivalent|otherwise|(?<!no )exceptions?|waivers?|"
                    r"dual (?:citizens?|nationals?))\b", re.I)
# Only sometimes: "may be required for some projects", "if assigned to". A person has to read those.
SOMETIMES = re.compile(r"\b(?:(?:may|might|could|can) (?:also )?(?:be (?:required|needed|asked|necessary)|need|require)|if|unless|when|where|in case|depending|"
                       r"(?:some|certain|specific|select(?:ed)?|particular) (?:\w+ )?(?:roles?|positions?|projects?|teams?|programs?|contracts?|clients?|customers?|jobs?|work))\b", re.I)
# Every country named, not any one of them. "US and Canadian citizens" can mean either, so it is also not a clear no.
EVERY = re.compile(r"\b(?:both|dual)\b", re.I)
WELCOME = re.compile(r"\b(?:may|can|also|welcome\w*|eligible|encouraged|considered|accept\w*|apply)\b", re.I)
# The clause has to ask for it. "We welcome Canadian citizens" does not.
ASKS = re.compile(r"\b(?:must|required?|requires|requirements?|requiring|mandatory|only|need(?:s|ed)? to|have to|shall|restricted to|limited to)\b", re.I)
EXPORT = re.compile(r"\b(?:ITAR|EAR|export[- ](?:control|compliance|regulation)\w*)\b")
# Equal-opportunity wording names citizenship without asking for it.
EQUAL = re.compile(r"\b(?:regardless of|without regard|discriminat\w+|equal opportunity|protected (?:status|class|veteran)|"
                   r"citizenship status|on the basis of|irrespective of)\b", re.I)
NOT_BEFORE = re.compile(r"\b(?:no|not|never|without|cannot|don't|doesn't|needn't|isn't|aren't|preferably|preferred|ideally)\b[^,;]{0,40}$", re.I)
NOT_AFTER = re.compile(r"^[^;,]{0,45}?\b(?:(?:is|are)?n[o']t (?:be )?(?:needed|required|necessary|mandatory|a (?:requirement|must))|preferred|"
                       r"optional|desir(?:ed|able)|a plus|an asset|nice to have|given (?:preference|priority))\b", re.I)
NEEDLES = ("citizen", "permanent resident", "green card", "landed immigrant", "us person", "u.s. person", "u.s person")


def _flat(text):
    """U.S. and U.S.A. as US, so their full stops don't end a sentence, and contractions with a plain apostrophe."""
    text = re.sub(r"\bU\.\s?S\.?(?:\s?A\.?)?(?=$|[^A-Za-z.])", "US", text).replace("\u2019", "'")
    return re.sub(r"\bthe US\b", "the United States", text)


def _clauses(text):
    """Pieces that make one statement each. "but" and "however" start a new one, because they often reverse the first."""
    for piece in re.split(r"(?<=[.!?])\s+|[\n\r;\u2022]+|\s+(?:but|however|although|whereas)\s+", _flat(text)):
        piece = " ".join(piece.split())
        for start in range(0, len(piece), 700):  # a page with no full stops is read in steps, so none takes long
            yield piece[start:start + 700]


def _countries(*found):
    out = []
    for text in found:
        if not text:
            continue
        for word in re.findall(_ADJ, text, re.I):
            out.append(_ADJECTIVES[word.lower()])
    return out


def _place(text):
    """The country at the start of "canada for this role"; longest name first, so "united states of america" is whole."""
    words = (text or "").split()
    for size in range(len(words), 0, -1):
        found = country_of(" ".join(words[:size]))
        if found:
            return [found]
    return []


def _places(clause, hit):
    """The countries after "citizen of", including "France or Germany" and "Canada or the US"."""
    found = _place(hit.group(2))
    rest = clause[hit.end():]
    while found:
        more = re.match(rf"\s*(?:,\s*(?:or\s+|and\s+)?|/|(?:or|and)\s+){_PLACE}", rest, re.I)
        extra = _place(more.group(1)) if more else []
        if not extra:
            break
        found, rest = found + extra, rest[more.end():]
    return found


def _asked(clause, hit):
    before, after = clause[max(0, hit.start() - 60):hit.start()], clause[hit.end():hit.end() + 80]
    return not NOT_BEFORE.search(before) and not NOT_AFTER.search(after)


def _quote(clause):
    return clause if len(clause) <= 220 else clause[:219].rstrip() + "\u2026"


def _named(countries):
    """US, Canadian, or both, for the start of a label. Nothing when a country has no short form or none was named."""
    short = [SHORT.get(c) for c in countries]
    return " or ".join(short) + " " if short and all(short) else ""


def _label(kind, countries):
    if kind == "us_person":
        return "US persons only (export rules)"
    if kind == "authorized":
        return f"Must be allowed to work in {place_names(countries)}" if countries else "Existing work authorization required"
    who = "citizens or permanent residents" if kind == "citizen_or_resident" else "citizens only"
    named = _named(countries)
    label = named + who if named or not countries else f"{who} of {place_names(countries)}"
    return label[0].upper() + label[1:]


def place_names(countries):
    return " or ".join(NAMES.get(c, c.title()) for c in countries)


def requirements(text, low=None):
    """[{id, label, countries, quote}] for each rule about citizenship, residency or permission to work. countries is empty
    when the posting names none: that is unknown, not everywhere."""
    text = text or ""
    low = text.lower() if low is None else low
    citizens = any(needle in low for needle in NEEDLES)
    if not citizens and "authori" not in low and "right to work" not in low and "entitled to work" not in low:
        return []
    out, seen, welcome = [], set(), False

    def add(kind, countries, clause):
        countries = list(dict.fromkeys(countries))
        if (kind, tuple(countries)) not in seen:
            seen.add((kind, tuple(countries)))
            out.append({"id": kind, "label": _label(kind, countries), "countries": countries, "quote": _quote(clause)})

    for clause in _clauses(text):
        if EQUAL.search(clause):
            continue
        person = PERSON.search(clause)
        if person:
            if _asked(clause, person) and (ASKS.search(clause) or EXPORT.search(clause)):
                add("us_person", [US], clause)
            continue  # "a US person (citizen, permanent resident, ...)" explains the same rule
        hits = [h for h in CITIZEN.finditer(clause) if h.group(1) or h.group(2) or SELF.search(clause)]
        residents = list(RESIDENT.finditer(clause))
        hits += residents
        asked = [h for h in hits if _asked(clause, h)]
        if asked and ASKS.search(clause):
            named = [(_countries(h.group(1)) + _places(clause, h), bool(h.group(2))) for h in asked]
            countries = [c for found, _ in named for c in found]
            if any(says and not found for found, says in named):
                countries = []  # "a citizen of a NATO country": more than Pathfinder can name, so unknown
            if PERMIT.search(clause) and re.search(r"\bor\b", clause):
                add("authorized", countries or _place(_after_in(clause)), clause)  # a permit is enough
            else:
                add("citizen_or_resident" if residents else "citizens_only", countries, clause)
                if len(countries) > 1 and (EVERY.search(clause) or re.search(rf"\b{_ADJ}\s+(?:and|&)\s+(?:a\s+)?{_ADJ}\b", clause, re.I)):
                    out[-1]["every"] = True
                if OTHERS.search(clause) or SOMETIMES.search(clause):
                    out[-1]["more"] = True
            continue
        if asked and WELCOME.search(clause):
            welcome = True
            continue
        allowed = AUTHORIZED.search(clause)
        if allowed and _asked(clause, allowed):
            add("authorized", _place(allowed.group(1)), clause)
    if welcome:  # "Canadian citizens may also apply", away from the rule itself
        for flag in out:
            if flag["id"] in CITIZENSHIP:
                flag["more"] = True
    return out


def _after_in(clause):
    found = re.search(rf"\b(?:work|working)\s+in\s+{_PLACE}", clause, re.I)
    return found.group(1) if found else ""


# ------------------------------------------------------------------ what you said about yourself
def profile(cfg):
    """Your lists as countries, or None when you wrote nothing."""
    mine = cfg.get("eligibility") or {}
    out = {k: {c for c in (country_of(x) for x in mine.get(k) or []) if c} for k in ("citizen_of", "resident_of", "authorized_in")}
    # Two separate answers: naming every citizenship says nothing about where else you may work.
    out["citizenship_complete"], out["authorized_complete"] = bool(mine.get("citizenship_complete")), bool(mine.get("authorized_complete"))
    return out if any(out.values()) else None


def _countries_of(locations):
    """The countries a job's places can be in, or an empty set when none is known. "CA" is California or Canada: both."""
    out = set()
    for place in locations or []:
        parts = [p for p in re.split(r"[,;/|()]|\s-\s", str(place)) if p.strip()]
        named = {c for c in map(country_of, parts) if c}
        out |= named or set().union(*(PLACES.get(" ".join(p.lower().split()), set()) for p in parts))
    return out


def can_work(locations, yours):
    """Whether you may already work where this job is: True, False, or None when that isn't known."""
    places = _countries_of(locations)
    if not yours or not places:
        return None
    if places & (yours["citizen_of"] | yours["resident_of"] | yours["authorized_in"]):
        return True
    return False if yours["citizenship_complete"] and yours["authorized_complete"] else None


def compare(flag, yours):
    """meets, mismatch or unknown. A posting that accepts several countries is met by any one of them."""
    countries, kind = flag.get("countries") or [], flag.get("id")
    if not yours or not countries or kind not in (*CITIZENSHIP, "authorized"):
        return "unknown"
    answers = set()
    for c in countries:
        if c in yours["citizen_of"]:
            answers.add("meets")
        elif c in yours["resident_of"]:
            answers.add("mismatch" if kind == "citizens_only" else "meets")
        elif c in yours["authorized_in"]:
            # US persons include refugees and people granted asylum, who may have listed only permission to work.
            sure = yours["citizenship_complete"] and kind != "us_person"
            answers.add("meets" if kind == "authorized" else "mismatch" if sure else "unknown")
        else:
            sure = yours["citizenship_complete"] and (kind != "authorized" or yours["authorized_complete"])
            answers.add("mismatch" if sure else "unknown")
    if flag.get("more"):
        answers.discard("mismatch")  # the posting names other ways in, or asks only sometimes
        answers = answers or {"unknown"}
    if flag.get("every") and len(answers) > 1:
        return "unknown"  # you have one of the two, and the posting may want both
    return "meets" if "meets" in answers else "mismatch" if answers == {"mismatch"} else "unknown"


def annotate(flags, yours):
    """The posting's rules with your answer beside each. Rules that contradict each other about one country (citizens only
    in one line, permanent residents welcome in another) are unknown: a person has to read it."""
    out = [{**f, "status": compare(f, yours)} for f in flags or []]
    rules = [f for f in out if f["id"] in CITIZENSHIP]
    for f in rules:
        rivals = {g["status"] for g in rules if set(g["countries"]) & set(f["countries"])}
        if f["status"] == "mismatch" and rivals != {"mismatch"}:
            f["status"] = "unknown"
    return out


def blocked_by(flags, yours):
    """The citizenship or residency rule you clearly don't meet, or None."""
    return next((f for f in annotate(flags, yours) if f["id"] in CITIZENSHIP and f["status"] == "mismatch"), None)


def known_countries(values, where):
    """Settings check: every entry has to be a country Pathfinder knows. ValueError says which one isn't."""
    out = []
    for value in values:
        found = country_of(value)
        if not found:
            raise ValueError(f"{where}: Pathfinder doesn't know the country \"{str(value)[:40]}\". Use its usual English name, like Canada.")
        name = {US: "United States", "united kingdom": "United Kingdom"}.get(found, found.title())
        if name not in out:
            out.append(name)
    return out


__all__ = ["CITIZENSHIP", "COUNTRIES", "can_work", "requirements", "profile", "compare", "annotate", "blocked_by", "known_countries",
           "place_names"]
