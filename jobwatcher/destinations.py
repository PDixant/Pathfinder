"""Trusted destinations for local services, alerts, and Pathfinder-managed files.

Public-site SSRF rules do not apply here: Ollama and a self-hosted ntfy server
may legitimately live on this computer. Remote destinations still need HTTPS
and must not carry credentials in the URL.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from .base import BASE
from .config import ConfigError

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_TOPIC = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _parsed_http_url(value, *, what):
    text = str(value or "").strip()
    if not text or _CONTROL.search(text) or "\\" in text or text.startswith("//"):
        raise ConfigError(f"{what} is not a valid address.")
    try:
        parsed = urlsplit(text)
        port = parsed.port
    except ValueError:
        raise ConfigError(f"{what} is not a valid address.") from None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ConfigError(f"{what} must be an http or https address.")
    if parsed.username is not None or parsed.password is not None:
        raise ConfigError(f"{what} cannot include a user name or password.")
    if port is not None and port <= 0:
        raise ConfigError(f"{what} has an invalid port.")
    return text.rstrip("/"), parsed


def service_base(value, *, what, default):
    """Loopback may use HTTP. Any other host must use HTTPS."""
    raw = str(value or "").strip() or default
    text, parsed = _parsed_http_url(raw, what=what)
    host = (parsed.hostname or "").strip("[]").lower()
    if host in LOOPBACK_HOSTS:
        return text
    if parsed.scheme != "https":
        raise ConfigError(f"{what} on another computer must use https.")
    return text


def ntfy_topic(value):
    """A single path segment: letters, digits, dot, underscore or hyphen."""
    topic = str(value or "").strip()
    if not topic:
        return ""
    if not _TOPIC.fullmatch(topic):
        raise ConfigError("The phone alert topic can only use letters, digits, dots, underscores or hyphens.")
    return topic


def settings_path(value, *, what, confine=False):
    """Reject control characters and, for folders Pathfinder writes, keep them inside the data folder."""
    text = str(value or "").strip()
    if not text or _CONTROL.search(text):
        raise ConfigError(f"{what} is not a valid file path.")
    path = Path(text)
    if confine or not path.is_absolute():
        resolved = (path if path.is_absolute() else BASE / path).resolve()
        try:
            resolved.relative_to(BASE.resolve())
        except ValueError:
            raise ConfigError(f"{what} must stay inside the Pathfinder folder.") from None
    return text
