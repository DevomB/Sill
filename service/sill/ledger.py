"""The call ledger: one row for each model attempt, counted before the attempt is launched.

The day is the local calendar date of the service's clock, so the count starts again at local midnight.
A failed attempt stays counted. Every function here runs inside the caller's transaction (`Store.run`),
which is what makes the count and the new row one step: two attempts cannot both take the last place.
"""

from __future__ import annotations

ROLES = ("primary", "fallback")
MAX_INPUT_BYTES = 2**31 - 1

def by_role(store, day: str) -> dict:
    """Attempts counted on `day`, for each role."""
    counts = dict.fromkeys(ROLES, 0)
    for role, n in store.db.execute(
            "select role, count(*) from call_ledger where local_day = ? group by role", (day,)):
        counts[role] = n
    return counts

def used(store, day: str) -> int:
    return store.db.execute(
        "select count(*) from call_ledger where local_day = ?", (day,)).fetchone()[0]

def reserve(store, clock, role: str, purpose: str, input_bytes: int, limit: int) -> int | None:
    """Count one attempt. Returns its id, or None when the day's limit is already used."""
    day = clock.local_day()
    if used(store, day) >= limit:
        return None
    return store.db.execute(
        "insert into call_ledger (local_day, started_at, role, purpose, input_bytes)"
        " values (?, ?, ?, ?, ?)", (day, clock.stamp(), role, purpose, input_bytes)).lastrowid


def finish(store, call_id: int, outcome: str, seconds: float) -> None:
    """Record how a counted attempt ended. The count does not change."""
    store.db.execute(
        "update call_ledger set outcome = ?, seconds = ? where id = ?", (outcome, seconds, call_id))


def daily(store) -> list[dict]:
    """The counts an export carries: one record for each local day that has an attempt."""
    days: dict[str, dict] = {}
    for day, role, calls, size in store.db.execute(
            "select local_day, role, count(*), sum(input_bytes) from call_ledger"
            " group by local_day, role order by local_day, role"):
        record = days.setdefault(
            day, {"day": day, "calls": 0, "by_role": dict.fromkeys(ROLES, 0), "input_bytes": 0})
        record["calls"] += calls
        record["by_role"][role] = calls
        record["input_bytes"] += size
    return list(days.values())
