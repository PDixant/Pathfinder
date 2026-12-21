"""Amplitude network transmission is disabled.

Pending a separate approved analytics design, Pathfinder does not construct an
Amplitude client, track events, or flush to Amplitude. Local allowlisted
telemetry in telemetry.py is unchanged.
"""
from __future__ import annotations


def get_client():
    """Always unavailable: Amplitude sending is off."""
    return None


def track_event(event_type, *, device_id=None, user_id=None):
    """No-op. Never sends events, identifiers, or credentials."""
    return False
