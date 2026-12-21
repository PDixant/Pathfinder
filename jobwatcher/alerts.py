"""Phone alerts for new matches through ntfy (ntfy.sh, free, no account).

Install the ntfy app on your phone, subscribe to a topic name only you know, and save the same name
under Settings, Keys (NTFY_TOPIC). Anyone who knows the topic name can read it, so it is
kept with your keys, never in config.toml, and the app suggests a long random one. Alerts carry the
company, title and link of new matches, nothing else.

NtfyAlerts owns the HTTP request. keys owns the topic secret. config owns the alerts
section of personal settings, including the server URL. This module writes neither.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from typing import Mapping

import requests

from .base import log


@dataclass(frozen=True)
class AlertDelivery:
    """One ntfy request. The provider builds it; callers do not set the URL."""

    url: str
    body: bytes
    headers: dict[str, str]
    timeout: float = 10


class NtfyAlerts:
    """Typed ntfy provider. Module functions below delegate here for older callers."""

    def suggest_topic(self) -> str:
        return "jobwatcher-" + secrets.token_urlsafe(12).lower().replace("_", "").replace("-", "")

    def topic_of(self, cfg: Mapping) -> str:
        alerts = cfg.get("alerts") or {}
        return (os.environ.get("NTFY_TOPIC") or alerts.get("ntfy_topic") or "").strip()

    def server_of(self, cfg: Mapping) -> str:
        alerts = cfg.get("alerts") or {}
        from .destinations import service_base
        return service_base(alerts.get("ntfy_server"), what="The phone alert server", default="https://ntfy.sh")

    def delivery(self, cfg: Mapping, title: str, message: str, url: str | None = None) -> AlertDelivery | None:
        from .config import ConfigError
        from .destinations import ntfy_topic
        try:
            topic = ntfy_topic(self.topic_of(cfg))
            server = self.server_of(cfg)
        except ConfigError:
            log.info("Phone alert not sent (the topic or server is not valid).")
            return None
        if not topic:
            return None
        headers = {"Title": title.encode("ascii", "replace").decode(), "Tags": "briefcase"}
        from .weblinks import safe_web_url
        if safe_web_url(url):  # a posting's link comes from its job board
            headers["Click"] = url
        return AlertDelivery(url=f"{server}/{topic}", body=message.encode("utf-8"), headers=headers)

    def post(self, delivery: AlertDelivery) -> bool:
        try:
            response = requests.post(
                delivery.url, data=delivery.body, headers=delivery.headers, timeout=delivery.timeout,
                allow_redirects=False)
        except requests.RequestException as exc:
            log.info("Phone alert not sent (%s).", exc.__class__.__name__)
            return False
        return response.status_code < 300

    def send(self, cfg: Mapping, title: str, message: str, url: str | None = None) -> bool:
        delivery = self.delivery(cfg, title, message, url)
        if delivery is None:
            return False
        return self.post(delivery)


provider = NtfyAlerts()


def suggest_topic():
    return provider.suggest_topic()


def send(cfg, title, message, url=None):
    return provider.send(cfg, title, message, url)


def new_matches(cfg, matches):
    """matches: the run's new matches, as job dicts or 'Company: Title (Region)' lines."""
    if not matches:
        return False
    lines = [f"{m['company']}: {m['title']} ({m.get('region', '')})" if isinstance(m, dict) else str(m)
             for m in matches[:8]]
    more = f"\n...and {len(matches) - 8} more" if len(matches) > 8 else ""
    first_url = matches[0].get("url") if isinstance(matches[0], dict) else None
    return send(cfg, f"{len(matches)} new job match{'' if len(matches) == 1 else 'es'}",
                "\n".join(lines) + more, first_url)


def companies_added(cfg, added):
    """added: [(company, how)] from one run."""
    if not added:
        return False
    title, lines = companies_message(added)
    return send(cfg, title, lines)


def companies_message(added):
    """(title, text) for a run's added companies, grouped by how they were found."""
    names = [c for c, _ in added]
    title = f"{len(names)} compan{'y' if len(names) == 1 else 'ies'} added to Pathfinder"
    text = ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else "")
    return title, text


__all__ = [
    "AlertDelivery", "NtfyAlerts", "provider", "suggest_topic", "send", "new_matches",
    "companies_added", "companies_message",
]
