"""The shelf document: status, the selection shown, the one waiting, first launch and Refresh.

Phase 2 holds no updater, so the status says only what the store can: nothing has been shown yet,
today's model calls are used, a selection is waiting, or one is shown. Phase 3 adds the states an
update can be in. When several apply the first in that order is given, which is the design's order.
"""

from __future__ import annotations

from . import config, ledger, selections, settings


def document(store, clock, current: dict, updater=None) -> dict:
    """What `shelf.get` answers."""
    shown = selections.document(store, selections.shown(store))
    waiting = selections.find(store, selections.pending(store) or "")
    unread = selections.count_unread(store)
    return {
        "status": status(store, clock, current, updater),
        "selection": shown,
        "pending": None if waiting is None else {
            "selection_id": waiting["id"], "ready_at": waiting["created_at"]},
        # The first-launch block goes when the first selection takes the shelf, and never returns.
        "first_launch": None if selections.shown(store) is not None else {
            "interests": settings.first_launch_interests(current),
            "start_at_login": current["general"]["start_at_login"],
        },
        # Refresh. With nothing saved and unread it would prepare new articles, which is phase 3's.
        "different": {
            "shown": shown is not None,
            "enabled": shown is not None and unread > 0,
            "hint": "saved_unread" if unread > 0 else "none",
            "saved_unread": unread,
        },
    }


def status(store, clock, current: dict, updater=None) -> dict:
    day = clock.local_day()
    used = ledger.used(store, day)
    limit = current["advanced"]["call_limit"]
    waiting = selections.pending(store) is not None
    updating = bool(getattr(updater, "running", False))
    offline = bool(getattr(updater, "offline", False))
    checked = store.note("checked_at")
    failed_at = store.note("failed_update_at")
    if selections.shown(store) is None:
        # The first selection waits only until the client shows it, which it does at once.
        if waiting:
            state = "new_selection_ready"
        elif offline:
            state = "first_launch_offline"
        else:
            state = "first_launch"
    elif used >= limit:
        state = "processing_limit"
    elif waiting:
        state = "new_selection_ready"
    else:
        state = "up_to_date"
    updated = store.db.execute(
        "select max(created_at) from selection where origin in ('first', 'scheduled')").fetchone()[0]
    if updating:
        state = "updating"
    elif failed_at is not None and checked is not None and failed_at >= checked:
        state = "update_failed"
    return {
        "state": state,
        "updating": updating,
        "offline": offline,
        "paused": current["updates"]["paused"],
        "summaries": "on",
        "updated_at": updated,
        "checked_at": checked,
        "next_update_at": None,
        "failed_update_at": failed_at,
        "preparing": None,
        "calls": {
            "day": day,
            "used": used,
            "limit": limit,
            "by_role": ledger.by_role(store, day),
            "recent_per_update": None, # measured over updates, which phase 3 brings
        },
        "models": [
            {"model": model, "role": role, "state": "unknown", "checked_at": None}
            for model, role in config.MODELS
        ],
    }
