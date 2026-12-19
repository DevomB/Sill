"""Model states, summaries, and the preparation queue for the shown selection.

A model state comes from `models.check`: it probes the configured endpoint/key without
making a model call. Unknown states are not unavailable, so a phase-2 store (which has
never checked) still shows summaries as `on`.
"""

from __future__ import annotations

import json

from . import config, inference, ledger, selections, settings

STATE_READY = "ready"
STATES = ("ready", "signed_out", "missing", "plan_limit", "unknown")
UNAVAILABLE = frozenset(("signed_out", "missing", "plan_limit"))
CHECK_MAP = {
    inference.OK: STATE_READY,
    inference.MISSING: "missing",
    inference.SIGNED_OUT: "signed_out",
    inference.PLAN_LIMIT: "plan_limit",
}

META_KEY = "models"

def _valid_state(value) -> bool:
    return type(value) is str and value in STATES

def read(store) -> list[dict]:
    """The contract's model list in config order, persisted states or unknown."""
    raw = store.note(META_KEY)
    saved = {}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                saved = parsed
        except (ValueError, TypeError):
            saved = {}
    out = []
    for model, role in config.MODELS:
        entry = saved.get(role)
        if isinstance(entry, dict) and _valid_state(entry.get("state")):
            state = entry["state"]
            checked = entry.get("checked_at")
            if not isinstance(checked, str):
                checked = None
        else:
            state, checked = "unknown", None
        out.append({"model": model, "role": role, "state": state, "checked_at": checked})
    return out

def summaries_for(models_list: list[dict]) -> str:
    """Summaries are off only when every model is known to be unavailable."""
    if models_list and all(item["state"] in UNAVAILABLE for item in models_list):
        return "off"
    return "on"

def summaries(store) -> str:
    return summaries_for(read(store))

def _outcome_of(value) -> str:
    if isinstance(value, (tuple, list)):
        value = value[0] if value else ""
    elif hasattr(value, "outcome"):
        value = value.outcome
    return value if isinstance(value, str) else "unknown"

def _probe_states(probe) -> dict[str, str]:
    try:
        result = probe() if callable(probe) else probe
    except Exception:
        return {}
    roles = [role for _model, role in config.MODELS]
    if isinstance(result, dict):
        # Either contract model entries or a role -> outcome mapping; a scalar is below.
        out = {}
        for role in roles:
            if role in result:
                value = result[role]
                if isinstance(value, dict) and "state" in value:
                    state = value.get("state")
                    out[role] = state if _valid_state(state) else "unknown"
                else:
                    out[role] = CHECK_MAP.get(_outcome_of(value), "unknown")
        if out:
            return out
    if isinstance(result, list):
        out = {}
        for item in result:
            if isinstance(item, dict) and item.get("role") in roles:
                state = item.get("state")
                out[item["role"]] = state if _valid_state(state) else "unknown"
        if out:
            return out
    state = CHECK_MAP.get(_outcome_of(result), "unknown")
    return {role: state for role in roles}

def _shown_rows(store):
    shown = selections.shown(store)
    if shown is None:
        return []
    return store.db.execute(
        "select article.n, article.id, article.prepared from selection_item"
        " join article on article.n = selection_item.article_n"
        " where selection_id = ? order by position", (shown,)).fetchall()

def preparing(store) -> dict | None:
    """{ready, total} while a row of the shown selection is waiting, else None."""
    rows = _shown_rows(store)
    if not any(row["prepared"] == "waiting" for row in rows):
        return None
    ready = sum(1 for row in rows if row["prepared"] == "ready")
    return {"ready": ready, "total": len(rows)}

def queue_shown(store) -> list[str]:
    """Queue unprepared rows of the shown selection as waiting. Returns changed article ids."""
    shown = selections.shown(store)
    if shown is None:
        return []
    rows = store.db.execute(
        "select article.n, article.id from selection_item"
        " join article on article.n = selection_item.article_n"
        " where selection_id = ? and article.prepared = 'none' and article.ai is null",
        (shown,)).fetchall()
    if not rows:
        return []
    marks = ",".join("?" for _ in rows)
    store.db.execute(
        f"update article set prepared = 'waiting' where n in ({marks})",
        [row["n"] for row in rows])
    return [row["id"] for row in rows]

def revert_waiting(store) -> list[str]:
    """A waiting row is not queued when no model can write; return it to none."""
    rows = store.db.execute(
        "select n, id from article where prepared = 'waiting' and ai is null").fetchall()
    if not rows:
        return []
    marks = ",".join("?" for _ in rows)
    store.db.execute(
        f"update article set prepared = 'none' where n in ({marks})",
        [row["n"] for row in rows])
    return [row["id"] for row in rows]

def record_state(store, role: str, state: str, checked_at: str) -> tuple[bool, list[str]]:
    """Persist one attempt-observed model state and keep summaries/waiting rows consistent.

    Returns (model list or summaries changed, article ids whose prepared state changed).
    """
    if not _valid_state(state):
        return False, []
    old_models = read(store)
    old_summaries = summaries_for(old_models)
    saved = {
        item["role"]: {"state": item["state"], "checked_at": item["checked_at"]}
        for item in old_models
    }
    if role not in saved:
        return False, []
    saved[role] = {"state": state, "checked_at": checked_at}
    store.keep(META_KEY, json.dumps(saved, ensure_ascii=False, separators=(",", ":")))
    new_models = read(store)
    new_summaries = summaries_for(new_models)
    changed_rows: list[str] = []
    if old_summaries != "off" and new_summaries == "off":
        changed_rows = revert_waiting(store)
    return old_models != new_models or old_summaries != new_summaries, changed_rows

def check(store, clock, probe) -> dict:
    """`models.check`: probe without a model call, persist states, queue prepared work."""
    old_models = read(store)
    old_summaries = summaries_for(old_models)
    states = _probe_states(probe)
    checked_at = clock.stamp()
    saved = {}
    for _model, role in config.MODELS:
        state = states.get(role)
        if state is None:
            entry = next((item for item in old_models if item["role"] == role), None)
            saved[role] = {"state": entry["state"], "checked_at": entry["checked_at"]}
        else:
            saved[role] = {"state": state, "checked_at": checked_at}
    store.keep(META_KEY, json.dumps(saved, ensure_ascii=False, separators=(",", ":")))
    new_models = read(store)
    new_summaries = summaries_for(new_models)
    changed_rows: list[str] = []
    if new_summaries == "off":
        changed_rows = revert_waiting(store)
    elif any(item["state"] == STATE_READY for item in new_models):
        limit = settings.read(store)["advanced"]["call_limit"]
        used = ledger.used(store, clock.local_day())
        if used < limit:
            changed_rows = queue_shown(store)
    if old_models != new_models or old_summaries != new_summaries or changed_rows:
        store.touch("status")
    if changed_rows:
        store.touch("shelf", "library")
        for article_id in changed_rows:
            store.touch("article:" + article_id)
    return {"models": new_models}
