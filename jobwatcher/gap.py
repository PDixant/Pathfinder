"""Local resume gap list: what a posting asks for versus your skills.

Everything here runs on this computer with the same lexicon as ranking. No network.
Off until Settings → Which jobs turns on the beta switch (`resume.gap_list_beta`).
"""
from __future__ import annotations

from pathlib import Path
import re

from .base import BASE
from .signals import ASK_HEADING, WANTED_ONLY, WISH_HEADING, is_section_heading
from .skills import LISTED_ONLY, ResumeProblem, SKILLS, mentioned, patterns, read_resume

# Footers that add noise without naming the role's stack.
_EEO_START = re.compile(
    r"(?im)^.*\b(equal opportunity|equal employment|eeo|accommodation|diversity and inclusion|"
    r"we celebrate diversity|applicants will receive consideration)\b.*$"
)

# Ask-line tokens that look technical but are outside the closed lexicon.
_TECHISH = re.compile(
    r"(?<![A-Za-z0-9])("
    r"[A-Z][A-Za-z0-9+#]*(?:\.[A-Za-z0-9+#]+)+"  # Node.js-like
    r"|[A-Z]{2,6}"  # AWS, K8s-ish acronyms (K8s is lexicon)
    r"|[A-Z][a-z]+[A-Z][A-Za-z0-9+#]*"  # CamelCase
    r")(?![A-Za-z0-9+#])"
)

_STOP_UNKNOWN = {
    "AND", "THE", "FOR", "WITH", "YOU", "OUR", "ARE", "NOT", "ALL", "ANY", "BUT", "CAN",
    "HAS", "HAD", "WAS", "WERE", "WILL", "THIS", "THAT", "FROM", "YOUR", "HAVE", "MUST",
    "NEED", "ABLE", "PLUS", "ONLY", "ALSO", "INTO", "OVER", "THAN", "THEN", "WHAT", "WHEN",
    "WHO", "HOW", "WHY", "YES", "NO", "USA", "LLC", "INC", "LTD", "PDF", "URL", "API",  # API is REST-ish; keep out of unknown noise
}


def _alias_map():
    """Lower alias / key → canonical SKILLS key."""
    out = {k.lower(): k for k in SKILLS}
    for canon, aliases in SKILLS.items():
        for alias in aliases:
            out[alias.removeprefix("=").lower()] = canon
    return out


_ALIASES = None


def _canonical(name):
    global _ALIASES
    _ALIASES = _ALIASES or _alias_map()
    return _ALIASES.get((name or "").lower(), name)


def _strip_boilerplate(text):
    """Drop EEO / accommodation tails so they don't invent fake asks."""
    if not text:
        return ""
    m = _EEO_START.search(text)
    if not m or m.start() < 200:
        return text
    return text[: m.start()].rstrip()


_SECTION_LABEL = re.compile(
    r"^(qualifications|skills|experience|requirements|must[- ]haves?|haves?|to have)?$", re.I
)


def _heading_only(stripped):
    """True when the line is a section label, not a bullet that starts with preferred/nice-to-have."""
    letters = re.sub(r"[^A-Za-z]", "", stripped)
    if stripped.endswith(":") or (len(letters) > 3 and letters.isupper()):
        return True
    cue = WISH_HEADING if WISH_HEADING.search(stripped) else ASK_HEADING if ASK_HEADING.search(stripped) else None
    if not cue:
        return True
    rest = cue.sub("", stripped, count=1).strip(" \t-:|")
    if not rest:
        return True
    # "Preferred qualifications" → label. "Nice to have GraphQL" → content.
    return all(_SECTION_LABEL.match(w) for w in rest.split())


def _section_blobs(text):
    """Split a posting into ask / wish / other plain text using the same headings as years parsing.

    Wish-cue bullets such as "Nice to have GraphQL" are content (wish), not empty mode switches:
    `is_section_heading` treats bare wish phrases as headings even without a colon.
    """
    ask, wish, other = [], [], []
    mode = "other"
    for line in re.split(r"\n+", text or ""):
        stripped = line.strip().strip("\u200b")
        if is_section_heading(line):
            if WISH_HEADING.search(stripped):
                mode = "wish"
                if not _heading_only(stripped):
                    wish.append(line)
            elif ASK_HEADING.search(stripped):
                mode = "ask"
                if not _heading_only(stripped):
                    ask.append(line)
            else:
                mode = "other"
            continue
        if not stripped:
            continue
        if mode == "ask" and WANTED_ONLY.search(line):
            wish.append(line)
        elif mode == "ask":
            ask.append(line)
        elif mode == "wish":
            wish.append(line)
        else:
            other.append(line)
    return "\n".join(ask), "\n".join(wish), "\n".join(other)


def _corpus(cfg):
    """about_me.md plus any saved resume text (PDF/TeX). Empty when nothing readable is on disk."""
    chunks = []
    about = BASE / cfg["outreach"]["about_me"]
    if about.is_file():
        try:
            chunks.append(about.read_text(encoding="utf-8"))
        except OSError:
            pass
    seen = set()
    for rel in (
        cfg["outreach"].get("resume"),
        (cfg.get("ai") or {}).get("resume_tex"),
        "resume/resume.pdf",
        "resume/resume.tex",
    ):
        if not rel:
            continue
        path = Path(rel) if Path(rel).is_absolute() else BASE / rel
        key = str(path.resolve()) if path.exists() else str(path)
        if key in seen or not path.is_file():
            continue
        seen.add(key)
        try:
            _, text = read_resume(path.name, path.read_bytes())
        except (ResumeProblem, OSError):
            continue
        if text and text.strip():
            chunks.append(text)
    return "\n".join(chunks)


def _row(skill, status, where):
    return {"skill": skill, "status": status, "where": where}


def _owned(user_skills, corpus):
    """Canonical skills the person has, and which ones are only alias-listed (partial credit)."""
    exact = set()  # canonicals proven by corpus or by listing the canonical name
    via_alias = set()  # canonicals reached only through a listed alias spelling
    for skill in user_skills:
        can = _canonical(skill)
        if can == skill or skill.lower() == can.lower():
            exact.add(can)
        elif can in SKILLS:
            via_alias.add(can)
        # Custom skills outside the lexicon count as exact under their own name.
        if can not in SKILLS:
            exact.add(skill)
    if corpus.strip():
        exact |= set(mentioned(patterns(list(SKILLS)), corpus))
    # Alias-only loses to exact when both apply.
    via_alias -= exact
    return exact, via_alias


def _unknown_tokens(ask_blob, owned_names, corpus):
    """Ask-line tech-ish tokens outside the lexicon and not on the resume / about-me text."""
    if not ask_blob.strip():
        return []
    known = {_canonical(s).lower() for s in SKILLS} | {a.removeprefix("=").lower() for aliases in SKILLS.values() for a in aliases}
    known |= {s.lower() for s in owned_names}
    corpus_low = (corpus or "").lower()
    out, seen = [], set()
    for raw in _TECHISH.findall(ask_blob):
        token = raw.strip()
        key = token.lower()
        if key in seen or key in known or token.upper() in _STOP_UNKNOWN:
            continue
        if key in corpus_low:  # already on disk somewhere; not "unknown"
            continue
        # LISTED_ONLY everyday collisions never become unknowns from prose casing quirks.
        if token in LISTED_ONLY or _canonical(token) in LISTED_ONLY:
            continue
        seen.add(key)
        out.append(token)
    return out


def for_posting(cfg, title, description):
    """A checkable gap brief for one posting.

    Buckets: have | partial | missing | wish | unknown.
    state: ok | no_text | empty_resume | no_skills — UI empty states.
    """
    user_skills = [str(s).strip() for s in (cfg.get("resume") or {}).get("skills") or [] if str(s).strip()]
    corpus = _corpus(cfg)
    empty = {"state": "no_text", "have": [], "partial": [], "missing": [], "wish": [], "unknown": [],
             "ask_skills": [], "beta": True}
    if description is None or not str(description).strip():
        empty["state"] = "no_text"
        return empty
    if not user_skills and not corpus.strip():
        pdf = BASE / "resume" / "resume.pdf"
        tex = BASE / "resume" / "resume.tex"
        empty["state"] = "empty_resume" if (pdf.is_file() or tex.is_file()) else "no_skills"
        return empty

    text = _strip_boilerplate(f"{title or ''}\n{description}".strip())
    ask_blob, wish_blob, other_blob = _section_blobs(text)
    # Flat postings: treat the whole body as ask so we still surface something useful.
    if not ask_blob.strip() and not wish_blob.strip():
        ask_blob = text

    all_pat = patterns(list(SKILLS))
    ask_skills = mentioned(all_pat, ask_blob)
    wish_skills = [s for s in mentioned(all_pat, wish_blob) if s not in ask_skills]
    body_skills = mentioned(all_pat, other_blob)

    exact, via_alias = _owned(user_skills, corpus)
    owned = exact | via_alias

    have, partial, missing = [], [], []
    seen_have = set()
    for skill in ask_skills:
        can = _canonical(skill)
        if can in exact or skill in exact:
            have.append(_row(skill, "have", "ask"))
            seen_have.add(skill)
        elif can in via_alias:
            partial.append(_row(skill, "partial", "ask"))
            seen_have.add(skill)
        else:
            missing.append(_row(skill, "missing", "ask"))

    for skill in body_skills:
        can = _canonical(skill)
        if skill in seen_have or skill in ask_skills:
            continue
        if can in exact or skill in exact:
            have.append(_row(skill, "have", "body"))
            seen_have.add(skill)
        elif can in via_alias:
            partial.append(_row(skill, "partial", "body"))
            seen_have.add(skill)

    wish = []
    for skill in wish_skills:
        can = _canonical(skill)
        if can in exact or skill in exact:
            status = "have"
        elif can in via_alias:
            status = "partial"
        else:
            status = "wish"
        wish.append(_row(skill, status, "wish"))

    unknown = [_row(tok, "unknown", "ask") for tok in _unknown_tokens(ask_blob, owned | set(user_skills), corpus)]

    state = "ok"
    if not user_skills and not exact and not via_alias:
        state = "no_skills"
    return {
        "state": state,
        "have": have,
        "partial": partial,
        "missing": missing,
        "wish": wish,
        "unknown": unknown,
        "ask_skills": ask_skills,
        "beta": True,
    }


__all__ = ["for_posting"]
