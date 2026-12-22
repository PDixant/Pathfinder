"""Canonical, local-only evidence. Never infer citizenship or the applicant's right to work."""
from __future__ import annotations

import re

from .base import parse_date
from .countries import country_of, PLACES
from .signals import pay_range, work_auth, workplace


def _mode(value):
    """One spelling for each provider's workplace type: OnSite, on_site and "On-site" are the same."""
    text = re.sub(r"[^a-z]", "", value.lower()) if isinstance(value, str) else ""
    return {"remote": "remote", "fullyremote": "remote", "telecommute": "remote", "hybrid": "hybrid",
            "onsite": "on-site", "inoffice": "on-site", "office": "on-site"}.get(text)


def _period(value):
    text = value.lower() if isinstance(value, str) else ""
    return next((p for p in ("hour", "day", "week", "month", "year") if p in text), None)


def _alternatives(values):
    if isinstance(values, str):
        values = [values]
    for value in values or ():
        if isinstance(value, str):
            yield from (part.strip() for part in re.split(r"[;|]", value) if part.strip())


def _location(place):
    structured = isinstance(place, dict)
    fields = ("city", "subdivision", "country")
    if structured:
        parts = [str(place.get(k) or "").strip() for k in fields]
        raw = ", ".join(p for p in parts if p)
        country = "Canada" if parts[2] == "CA" else parts[2]
    else:
        raw = place
        clean = re.sub(r"\b(remote|hybrid|on[- ]?site|office|only|fully)\b", "", raw, flags=re.I)
        parts = [p.strip(" -()") for p in clean.split(",") if p.strip(" -()")]
        country, city, subdivision = "", "", ""
        for part in parts:
            explicit = country_of(part)
            if explicit:
                country = explicit.title()
            elif re.fullmatch("[A-Z]{2}", part):
                subdivision = part
            elif not city:
                city = part
        if not country:
            possible = PLACES.get(subdivision.lower(), set())
            if len(possible) != 1:
                possible = PLACES.get(city.lower(), set())
            if len(possible) == 1:
                country = next(iter(possible)).title()
        parts = [city, subdivision]
    mode = _mode(place.get("workplace")) if structured else workplace("", [raw], "")
    return {"raw": raw, "city": parts[0], "subdivision": parts[1], "country": country,
            "workplace": mode or "unknown", "source": "provider" if structured else "listing",
            "confidence": "explicit" if structured else "parsed"}


def _date(value):
    try:
        stamp = parse_date(value)
        return stamp.isoformat() if stamp else None
    except (ValueError, OverflowError, OSError):
        return None


def posting_facts(posting):
    """Safe to persist as JSON. Keep normalized fields only, never raw payloads."""
    title = posting.get("title") or ""
    body = str(posting.get("text") or "")[:50000]
    locations = list(_alternatives(posting.get("locations")))
    native = posting.get("structured_locations") or []
    alternatives = [_location(p) for p in native if isinstance(p, dict)]
    alternatives.extend(_location(p) for p in locations)
    pay = posting.get("compensation")
    if isinstance(pay, dict) and any(pay.get(k) is not None for k in ("min", "max")):
        pay = {**{k: pay.get(k) for k in ("min", "max", "currency", "period")
                  if isinstance(pay.get(k), (int, float, str))}, "period": _period(pay.get("period")),
               "source": "provider", "confidence": "explicit"}
    else:
        pay = pay_range(body)
        if pay:
            pay.pop("text", None)
            if pay["confidence"] == "estimated":
                for name in pay["inferred"]:
                    pay[name] = None
    stated = _mode(posting.get("workplace"))
    mode = stated or workplace(title, locations, body)
    remote = list(_alternatives(posting.get("remote_regions")))
    auth = [flag["id"] for flag in work_auth(body)]
    return {"locations": alternatives, "remote_regions": remote,
            "workplace": mode or "unknown", "workplace_source": "provider" if stated else "parsed",
            "authorization": auth, "compensation": pay, "posted": _date(posting.get("posted")),
            "updated": _date(posting.get("updated"))}
