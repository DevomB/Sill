"""The shelf document: the status, the selection shown, the one waiting, and Refresh."""

from __future__ import annotations

from . import config, settings


def document(store, clock, current: dict) -> dict:
    """What `shelf.get` answers. `current` is the settings document."""
    return {
        "status": status(store, clock, current),
        "selection": None,
        "pending": None,
        # Shown until a first selection has been shown. Nothing can show one yet.
        "first_launch": {
            "interests": settings.first_launch_interests(current),
            "start_at_login": current["general"]["start_at_login"],
        },
        "different": {"shown": False, "enabled": False, "hint": "none", "saved_unread": 0},
    }


def status(store, clock, current: dict) -> dict:
    return {
        "state": "first_launch",
        "updating": False,
        "offline": False,
        "paused": current["updates"]["paused"],
        "summaries": "on",
        "updated_at": None,
        "checked_at": None,
        "next_update_at": None,
        "failed_update_at": None,
        "preparing": None,
        "calls": {
            "day": clock.local_day(),
            "used": 0,
            "limit": current["advanced"]["call_limit"],
            "by_provider": {"claude": 0, "codex": 0},
            "recent_per_update": None,
        },
        # What Sill asks each CLI for. Nothing has asked a CLI for its state yet.
        "models": [
            {"provider": provider, "model": model, "role": role, "state": "unknown", "checked_at": None}
            for provider, model, role in config.MODELS
        ],
    }
