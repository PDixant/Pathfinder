"""Shared Amplitude Analytics client for Pathfinder's Python server.

Construct once per process after load_env(). Missing AMPLITUDE_API_KEY disables sending.
"""
from __future__ import annotations

import os

from amplitude import Amplitude

_client = None
_initialized = False


def get_client():
    """Return the process-wide Amplitude client, or None when no API key is set."""
    global _client, _initialized
    if not _initialized:
        _initialized = True
        key = os.environ.get("AMPLITUDE_API_KEY")
        if not key:
            print("[amplitude] AMPLITUDE_API_KEY is not set — no events will be sent")
            _client = None
        else:
            _client = Amplitude(key)
            # server_zone defaults to "US"; set "EU" only for EU-residency projects.
            _client.configuration.server_zone = "US"
    return _client
