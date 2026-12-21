"""Strict HTTP(S) destinations for navigation and workbook links.

This is not the public-site SSRF policy. Loopback and private hosts can still
be valid web links when the user or a stored record already has that address.
"""
from urllib.parse import urlsplit


def is_web_url(value):
    """True only for an absolute http(s) URL with a host and no credentials."""
    if not isinstance(value, str) or not value:
        return False
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        return False
    if value.startswith("//"):
        return False
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        port = parsed.port
        return port is None or port > 0
    except ValueError:
        return False


def safe_web_url(value):
    """Return the original URL when it is a safe web destination, else None."""
    return value if is_web_url(value) else None
