"""Local source registry. CSV remains authoritative for the primary source and enabled state."""
from __future__ import annotations

import hashlib
from urllib.parse import urlsplit, urlunsplit

from .boards import board_key
from .companies import entry_for, is_manual


def source_id(provider, slug):
    if provider == "website":
        try:
            url = urlsplit(slug)
            identity = urlunsplit((url.scheme.lower(), url.netloc.lower(), url.path or "/", url.query, ""))
        except ValueError:
            identity = slug
    else:
        identity = repr(board_key(provider, slug))
    return hashlib.sha256((provider + ":" + identity).encode()).hexdigest()


def register_source(state, row, provider, slug, *, active=True, origin="search"):
    """Insert once, never replace an established primary or activate a review-only suggestion."""
    if not slug or is_manual(row):
        return False
    key = source_id(provider, slug)
    primary, _, value = entry_for(row).partition(":")
    if key == source_id(primary, value):
        return False
    entries = state.setdefault("additional_sources", {}).setdefault(row["company"], {})
    if key in entries:
        if active and origin == "you":
            entries[key]["active"] = True
        return False
    entries[key] = dict(provider=provider, slug=slug, active=active, origin=origin)
    return True


def expand_sources(state, rows):
    """Never schedule a secondary under a removed, disabled or manual company."""
    expanded = []
    for row in rows:
        expanded.append(row)
        if is_manual(row):
            continue
        name = row["company"]
        provider, _, slug = entry_for(row).partition(":")
        primary = source_id(provider, slug)
        for key, item in state.get("additional_sources", {}).get(name, {}).items():
            if primary == key or not item["active"]:
                continue
            web = item["provider"] == "website"
            expanded.append(dict(row, _pipeline_source=key, board=item["provider"],
                                 slug="" if web else item["slug"], status="", verified="",
                                 careers_url=item["slug"] if web else "", allow_public="no"))
    return expanded


def health_slot(state, row):
    key = row.get("_pipeline_source")
    if key:
        return state.setdefault("source_health", {}).setdefault(row["company"], {}), key
    return state["companies"], row["company"]


def previous(state, row):
    records, key = health_slot(state, row)
    return records.get(key, {})


def record_health(state, row, record):
    records, key = health_slot(state, row)
    records[key] = record


def summarize(record):
    return {k: record.get(k) for k in ("provider", "coverage", "checked", "last_complete", "open", "metrics")}


def ledger_for(state, rows, stats, cancelled):
    """One terminal path per planned source. Record counts are events, not unique jobs."""
    skips = {k: stats[k] for k in ("manual", "snoozed", "skipped", "unreadable", "waiting", "shared", "cancelled", "backoff")}
    return dict(planned=len(rows), attempted=len(rows) - sum(skips.values()), skipped=sum(skips.values()),
                skipped_by_reason=skips, cancelled=cancelled, scope="selected sources",
                **{k: stats[k] for k in ("pages", "raw", "invalid", "duplicates", "normalized", "new",
                                         "updated", "closed", "reopened", "pending_details", "partial",
                                         "unknown_raw", "cross_source", "unclassified_raw")})
