"""The shelf document: status, the selection shown, the one waiting, first launch and Refresh.

The status is computed from the store and the pipeline's live flags. When several states
apply, the design's order gives the first: first launch, offline, summaries off, the daily
limit, an update that did not finish, preparing, a waiting selection, no new articles, and
up to date.
"""

from __future__ import annotations

from . import ledger, models, scheduler, selections, settings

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
    has_shown = selections.shown(store) is not None
    waiting = selections.pending(store) is not None
    updating = bool(getattr(updater, "running", False))
    offline = bool(getattr(updater, "offline", False))
    checked = store.note("checked_at")
    failed_at = store.note("failed_update_at")
    updated = selections.updated_at(store)
    model_list = models.read(store)
    summaries = models.summaries_for(model_list)
    preparing = models.preparing(store)

    if not has_shown:
        if waiting:
            state = "new_selection_ready"
        elif offline:
            state = "first_launch_offline"
        else:
            state = "first_launch"
    elif offline:
        state = "offline"
    elif summaries == "off":
        state = "summaries_off"
    elif used >= limit:
        state = "processing_limit"
    elif failed_at is not None and (checked is None or failed_at >= checked):
        state = "update_failed"
    elif updating:
        state = "up_to_date"
    elif preparing is not None:
        state = "preparing"
    elif waiting:
        state = "new_selection_ready"
    elif checked is not None and (updated is None or checked > updated):
        shown_selection = selections.find(store, selections.shown(store) or "")
        origin = None if shown_selection is None else shown_selection["origin"]
        state = "up_to_date" if origin == "different" else "no_new_articles"
    else:
        state = "up_to_date"

    return {
        "state": state,
        "updating": updating,
        "offline": offline,
        "paused": current["updates"]["paused"],
        "summaries": summaries,
        "updated_at": updated,
        "checked_at": checked,
        "next_update_at": scheduler.next_update_at(
            store, clock, current, updater, updated_at=updated),
        "failed_update_at": failed_at,
        "preparing": preparing,
        "calls": {
            "day": day,
            "used": used,
            "limit": limit,
            "by_role": ledger.by_role(store, day),
            "recent_per_update": _recent_per_update(store),
        },
        "models": model_list,
    }

def _recent_per_update(store) -> int | None:
    raw = store.note("recent_per_update")
    if raw is None:
        return None
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return None
