"""The common ISO path and the legacy fractional date fallback."""
import datetime as dt

import pytest

from jobwatcher import base


@pytest.mark.parametrize("value", [
    "", None, 0, 1700000000, 1700000000000, dt.datetime(2026, 12, 31),
    " 2026-11-01T01:15:00-04:00 ", "2026-11-01T01:15:00-05:00",
    "2026-12-31T23:59:59.123456Z", "2026-12-31", "invalid", "invalid.5",
])
def test_date_roundtrip(value):
    result = base.parse_date(value)
    if value in ("", None, "invalid", "invalid.5"):
        assert result is None
    elif isinstance(value, int):
        assert result.timestamp() == (1700000000 if value else 0)
    elif isinstance(value, str):
        expected = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        assert result.isoformat() == (expected if expected.tzinfo else expected.replace(tzinfo=dt.timezone.utc)).isoformat()
    else:
        assert result == value.replace(tzinfo=dt.timezone.utc)


def test_legacy_fraction_cleanup_is_only_used_after_failure(monkeypatch):
    calls = []
    original = base.re.sub

    class Regex:
        @staticmethod
        def sub(pattern, replacement, text):
            calls.append(text)
            return original(pattern, replacement, text)

    monkeypatch.setattr(base, "re", Regex)
    assert base.parse_date("2026-12-01T12:34:56.123456Z").microsecond == 123456
    assert not calls
    # The existing fallback also accepts nonstandard fractions before a separator.
    assert base.parse_date("2026-12-01.123T12:34:56Z") == dt.datetime(2026, 12, 1, 12, 34, 56, tzinfo=dt.timezone.utc)
    assert len(calls) == 1
