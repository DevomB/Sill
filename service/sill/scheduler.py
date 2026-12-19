"""The update schedule: every interval while awake, one catch-up after sleep.

The next attempt is anchored at the last update that finished or failed (or, before any
update, the shown selection's update time) plus the settings interval. Paused, offline,
updating, and today's call limit have no next attempt. A tick starts at most one update
and never overlaps one already running; after it finishes the anchor moves to the finish
time, so missed intervals never stack and a failure waits a full interval before retrying.
"""

from __future__ import annotations

from datetime import timedelta

from . import ledger, selections, settings
from .clock import format_time, parse_time
from .errors import ContractError

def _anchor(store, updated_at: str | None) -> str | None:
    stamps = [value for value in (
        store.note("checked_at"), store.note("failed_update_at"), updated_at) if value]
    return max(stamps) if stamps else None

def next_update_at(store, clock, current: dict, updater=None,
                   *, updated_at: str | None = None) -> str | None:
    """When the next scheduled update is due, or None when none is scheduled."""
    if current["updates"]["paused"]:
        return None
    if bool(getattr(updater, "offline", False)):
        return None
    if bool(getattr(updater, "running", False)):
        return None
    day = clock.local_day()
    if ledger.used(store, day) >= current["advanced"]["call_limit"]:
        return None
    if updated_at is None:
        updated_at = selections.updated_at(store)
    anchor_text = _anchor(store, updated_at)
    if anchor_text is None:
        return None
    try:
        anchor = parse_time(anchor_text)
    except ValueError:
        return None
    interval = timedelta(hours=int(current["updates"]["interval_hours"]))
    due = anchor + interval
    now = clock.now()
    if not current["updates"]["catch_up"] and now >= due + interval:
        # Do not catch up several missed intervals: skip to the next future slot.
        steps = int((now - anchor) // interval) + 1
        due = anchor + interval * steps
    return format_time(due)

def tick(store, clock, updater=None) -> str:
    """Run one scheduler tick. Returns what it did: started, waiting, paused, offline,
    limit_reached, busy, or idle."""
    if updater is None:
        return "idle"
    if bool(getattr(updater, "running", False)):
        return "busy"
    current = settings.read(store)
    if current["updates"]["paused"]:
        return "paused"
    if bool(getattr(updater, "offline", False)):
        return "offline"
    day = clock.local_day()
    if ledger.used(store, day) >= current["advanced"]["call_limit"]:
        return "limit_reached"
    due_text = next_update_at(store, clock, current, updater)
    if due_text is not None and parse_time(due_text) > clock.now():
        return "waiting"
    try:
        updater.request()
    except ContractError as refusal:
        return refusal.code
    return "started"
