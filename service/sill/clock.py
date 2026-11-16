"""The service's clock. A development service can fix it, so retention can be tested."""

from __future__ import annotations

import re
from datetime import datetime, timezone

_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def parse_time(text) -> datetime:
    """A contract time, `YYYY-MM-DDTHH:MM:SSZ`. Raises ValueError for anything else."""
    if not isinstance(text, str) or not _TIME.fullmatch(text):
        raise ValueError("not a time")
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def format_time(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    def __init__(self, fixed: str | None = None):
        self._fixed = parse_time(fixed) if fixed is not None else None

    def set(self, fixed: str | None) -> None:
        self._fixed = parse_time(fixed) if fixed is not None else None

    def now(self) -> datetime:
        if self._fixed is not None:
            return self._fixed
        return datetime.now(timezone.utc).replace(microsecond=0)

    def stamp(self) -> str:
        return format_time(self.now())

    def local_day(self) -> str:
        """The date where the user is. The call ledger counts by this day."""
        return self.now().astimezone().strftime("%Y-%m-%d")
