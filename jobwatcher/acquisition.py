"""Per-source adapter evidence. Only counters and opaque scope fingerprints are persisted."""
from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal


Outcome = Literal["complete", "scoped", "empty_verified", "partial", "rate_limited",
                  "retryable", "blocked", "not_found", "unsupported", "malformed",
                  "cancelled", "unresolved"]

_current = ContextVar("source_scan", default=None)


def current():
    return _current.get()


def scope_key(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:24]


@dataclass
class Evidence:
    progress: dict
    allow_public: bool
    pages: int = 0
    raw: int | None = None
    invalid: int = 0
    duplicates: int = 0
    expected: int | None = None
    scope: str = "full"
    failure: Outcome | None = None
    continuation: bool = False
    incomplete: bool = False
    touched: set = field(default_factory=set)

    def page(self, count, invalid=0, duplicates=0, expected=None):
        self.pages += 1
        self.raw = (self.raw or 0) + count
        self.invalid += invalid
        self.duplicates += duplicates
        if self.pages == 1:
            self.expected = expected

    def state(self, *parts):
        key = scope_key(*parts)
        self.touched.add(key)
        return self.progress.setdefault(key, {})

    def attach(self, out):
        res = out.get("res") or {}
        rows = res.get("jobs") or out.get("postings") or []
        if res.get("places_only"):
            self.scope = "countries"
        if out.get("deferred"):
            outcome = "cancelled" if "cancel" in str(out["deferred"]) else self.failure or "retryable"
        elif not res:
            outcome = self.failure or ("retryable" if out.get("error") else "unresolved")
        elif res.get("complete", True) and not (
                res.get("partial") or self.incomplete or self.invalid or self.duplicates or self.continuation):
            outcome = "scoped" if self.scope != "full" else ("complete" if rows else "empty_verified")
        elif rows:
            outcome = "partial"
        else:
            outcome = self.failure or ("unsupported" if out.get("provider") == "website" else "partial")
        out["metrics"] = dict(outcome=outcome, pages=self.pages or None, raw=self.raw,
                              invalid=self.invalid, duplicates=self.duplicates, expected=self.expected,
                              scope=self.scope, continuation=self.continuation, failure=self.failure)
        # Keep the most recently used cursors; no request bodies or posting IDs.
        out["progress"] = dict(list(self.progress.items())[-32:])


@contextmanager
def scan_context(progress=None, allow_public=False):
    clean = {k: dict(v) for k, v in (progress or {}).items() if isinstance(v, dict)}
    evidence = Evidence(clean, allow_public)
    token = _current.set(evidence)
    try:
        yield evidence
    finally:
        _current.reset(token)


def failed(reason: Outcome):
    if current():
        current().failure = reason


def http_failure(code):
    failed({401: "blocked", 403: "blocked", 404: "not_found", 410: "not_found",
            429: "rate_limited"}.get(code, "retryable" if code >= 500 else "malformed"))
