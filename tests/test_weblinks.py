"""Navigation and workbook links accept only absolute HTTP(S) destinations."""
import pytest

from jobwatcher.desktop import launch_url
from jobwatcher.weblinks import is_web_url, safe_web_url


SAFE = [
    "https://example.com/jobs/1",
    "http://example.com:8080/path?q=1",
    "https://example.com:443/jobs",
    "http://127.0.0.1:8765/",
]

UNSAFE = [
    "",
    "javascript:alert(1)",
    "data:text/html,hi",
    "file:///etc/passwd",
    "mailto:jobs@example.com",
    "//example.com/jobs",
    "https://user:pass@example.com/jobs",
    "https://example.com\\@evil.example/jobs",
    "https://example.com/jobs\nhttps://evil.example",
    " https://example.com/jobs",
    "https://example.com:bad/jobs",
    "https://example.com:65536/jobs",
    "https://example.com:0/jobs",
    "/relative/path",
    "example.com/jobs",
]


@pytest.mark.parametrize("value", SAFE)
def test_safe_web_urls_are_kept(value):
    assert is_web_url(value)
    assert safe_web_url(value) == value


@pytest.mark.parametrize("value", UNSAFE)
def test_unsafe_navigation_targets_are_rejected(value):
    assert not is_web_url(value)
    assert safe_web_url(value) is None


def test_launch_url_includes_events_token_when_known():
    assert launch_url(8765, "app-token", "events-token") == (
        "http://127.0.0.1:8765/#token=app-token&events=events-token"
    )
    assert launch_url(8765, "app-token") == "http://127.0.0.1:8765/#token=app-token"
