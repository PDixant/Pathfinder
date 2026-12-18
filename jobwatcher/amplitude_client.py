"""Shared Amplitude Analytics client for Pathfinder's Python server.

Construct once per process after load_env(). Missing AMPLITUDE_API_KEY or the
optional amplitude-analytics package disables sending so CI and minimal installs
still load.
"""
from __future__ import annotations

import os

try:
    from amplitude import Amplitude, BaseEvent
except ImportError:  # optional: not in core CI deps / minimal installs
    Amplitude = None  # type: ignore[misc, assignment]
    BaseEvent = None  # type: ignore[misc, assignment]

_client = None
_initialized = False


def get_client():
    """Return the process-wide Amplitude client, or None when unavailable."""
    global _client, _initialized
    if not _initialized:
        _initialized = True
        if Amplitude is None:
            _client = None
            return _client
        key = os.environ.get("AMPLITUDE_API_KEY")
        if not key:
            print("[amplitude] AMPLITUDE_API_KEY is not set — no events will be sent")
            _client = None
        else:
            _client = Amplitude(key)
            # server_zone defaults to "US"; set "EU" only for EU-residency projects.
            _client.configuration.server_zone = "US"
    return _client


def track_event(event_type, *, device_id=None, user_id=None):
    """Track one event when the SDK and key are present. No-op otherwise."""
    client = get_client()
    if client is None or BaseEvent is None:
        return False
    if not device_id and not user_id:
        return False
    kwargs = {"event_type": event_type}
    if device_id:
        kwargs["device_id"] = str(device_id)
    if user_id:
        kwargs["user_id"] = str(user_id)
    client.track(BaseEvent(**kwargs))
    return True
