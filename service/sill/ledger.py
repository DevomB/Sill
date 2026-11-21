"""The call ledger: one row for each model attempt, counted before the attempt is launched.

The day is the local calendar date of the service's clock, so the count starts again at local midnight.
A failed attempt stays counted. Every function here runs inside the caller's transaction (`Store.run`),
which is what makes the count and the new row one step: two attempts cannot both take the last place.
"""

from __future__ import annotations

PROVIDERS = ("claude", "codex")
MAX_INPUT_BYTES = 2**31 - 1


def by_provider(store, day: str) -> dict:
    """Attempts counted on `day`, for each provider."""
    counts = dict.fromkeys(PROVIDERS, 0)
    for provider, n in store.db.execute(
            "select provider, count(*) from call_ledger where local_day = ? group by provider", (day,)):
        counts[provider] = n
    return counts


def used(store, day: str) -> int:
    return store.db.execute(
        "select count(*) from call_ledger where local_day = ?", (day,)).fetchone()[0]


def reserve(store, clock, provider: str, purpose: str, input_bytes: int, limit: int) -> int | None:
    """Count one attempt. Returns its id, or None when the day's limit is already used."""
    day = clock.local_day()
    if used(store, day) >= limit:
        return None
    return store.db.execute(
        "insert into call_ledger (local_day, started_at, provider, purpose, input_bytes)"
        " values (?, ?, ?, ?, ?)", (day, clock.stamp(), provider, purpose, input_bytes)).lastrowid


def finish(store, call_id: int, outcome: str, seconds: float) -> None:
    """Record how a counted attempt ended. The count does not change."""
    store.db.execute(
        "update call_ledger set outcome = ?, seconds = ? where id = ?", (outcome, seconds, call_id))


def daily(store) -> list[dict]:
    """The counts an export carries: one record for each local day that has an attempt."""
    days: dict[str, dict] = {}
    for day, provider, calls, size in store.db.execute(
            "select local_day, provider, count(*), sum(input_bytes) from call_ledger"
            " group by local_day, provider order by local_day, provider"):
        record = days.setdefault(
            day, {"day": day, "calls": 0, "by_provider": dict.fromkeys(PROVIDERS, 0), "input_bytes": 0})
        record["calls"] += calls
        record["by_provider"][provider] = calls
        record["input_bytes"] += size
    return list(days.values())
