"""Automatic runs while the app is open (or in the tray, if you turned that on), at the times set under [schedule].

A run that was missed because the computer was asleep or off happens once when the app is
next running, if the missed time was within the last 12 hours. Nothing runs before your
first run, so a new setup finishes the welcome steps first.
"""
from __future__ import annotations

import datetime as dt
import threading
import time

from .base import log
from .config import ConfigError, load_config
from .runstate import scan_baseline
from .tracked import connect, get_meta, set_meta

CATCH_UP = dt.timedelta(hours=12)
RETRY_AFTER = 5 * 60  # a failed or stopped scheduled attempt must not restart on every tick
UTC = dt.timezone.utc


def slots(times, now, zone=None):
    """Local wall times around now. In a gap skip the slot; in a fold use its first occurrence.

    With no explicit zone, resolve each wall time via the OS's current local timezone rules.
    Comparing and deduplicating by UTC avoids datetime's same-zone fold comparison ambiguity.
    """
    local = now.astimezone(zone)
    out = {}
    for days in (-1, 0, 1):
        day = local.date() + dt.timedelta(days=days)
        for t in times:
            h, m = (int(x) for x in t.split(":"))
            wall = dt.datetime.combine(day, dt.time(h, m))
            for fold in (0, 1):
                instant = wall.replace(tzinfo=zone, fold=fold).astimezone(UTC)
                resolved = instant.astimezone(zone)
                if resolved.replace(tzinfo=None) == wall:
                    out[instant] = resolved
                    break
    return [out[instant] for instant in sorted(out)]


def due_slot(times, last_scan, now, zone=None):
    """The scheduled time a run is owed for, or None."""
    if not times or last_scan is None:
        return None
    now_utc = now.astimezone(UTC)
    past = [s for s in slots(times, now, zone) if s.astimezone(UTC) <= now_utc]
    if not past:
        return None
    latest = past[-1].astimezone(UTC)
    if now_utc - latest > CATCH_UP or last_scan.astimezone(UTC) >= latest:
        return None
    return past[-1]


def next_slot(times, now, zone=None):
    now_utc = now.astimezone(UTC)
    return next((s for s in slots(times, now, zone) if s.astimezone(UTC) > now_utc), None)


class Scheduler:
    def __init__(self, runs, can_start, *, zone=None, monotonic=time.monotonic):
        self.runs, self.can_start = runs, can_start
        self.zone, self.monotonic = zone, monotonic
        self.stop = threading.Event()
        self.thread = None
        self.last_launch = None

    def paused(self, cfg):
        db = connect(cfg)
        try:
            return get_meta(db, "schedule_paused") == "1"
        finally:
            db.close()

    def set_paused(self, cfg, paused):
        db = connect(cfg)
        try:
            with db:
                set_meta(db, "schedule_paused", "1" if paused else "0")
        finally:
            db.close()

    def status(self, cfg, now=None):
        now = now or dt.datetime.now(dt.timezone.utc)
        s = cfg["schedule"]
        nxt = next_slot(s["times"], now, self.zone) if s["enabled"] else None
        return {"enabled": bool(s["enabled"]), "times": s["times"], "paused": self.paused(cfg),
                "next": nxt.isoformat() if nxt else None, "running_in_app": bool(self.thread and self.thread.is_alive())}

    def tick(self, now=None):
        """Start a run if one is owed. Returns True when it started one."""
        if self.stop.is_set():
            return False
        try:
            cfg = load_config()
        except ConfigError:
            return False
        if not cfg["schedule"]["enabled"] or self.paused(cfg):
            return False
        now = now or dt.datetime.now(dt.timezone.utc)
        slot = due_slot(cfg["schedule"]["times"], scan_baseline(cfg), now, self.zone)
        if slot is None or not self.can_start():
            return False
        slot = slot.astimezone(UTC)
        tick_at = self.monotonic()
        if self.last_launch and self.last_launch[0] == slot and tick_at - self.last_launch[1] < RETRY_AFTER:
            return False
        try:
            self.runs.start("full", source="schedule", scheduled_slot=slot)
        except Exception as exc:
            if getattr(exc, "status_code", None) == 409:  # a manual run can win between the check and start
                return False
            raise
        self.last_launch = slot, tick_at
        log.info("Scheduled run starting (set under Settings, Automatic runs).")
        return True

    def start(self, every=30.0):
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()

        def loop():
            self.stop.wait(20)  # let the window open first
            while not self.stop.is_set():
                try:
                    self.tick()
                except Exception:
                    log.exception("Scheduled run check failed")
                self.stop.wait(every)
        self.thread = threading.Thread(target=loop, name="jobwatcher-schedule", daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join()


__all__ = ["Scheduler", "due_slot", "next_slot", "slots"]
