"""The service's own memory reading, for the soft threshold that sheds update work.

Phase 1's method: PSS from `/proc/<pid>/smaps_rollup`, in decimal MB, sampled before each
stage of an update. The brief says the service watches its own memory and drops work
instead of carrying a hard kernel limit: past the soft threshold it discards what the
pass holds, starts nothing new, and ends the update as not finished; reading, the
library and settings keep answering.

The threshold is data, not a kernel setting, and is disabled when set to 0 so tests and
machines that do not expose smaps_rollup run unchanged. `SILL_MEMORY_SOFT_MB` in the
environment overrides the default for measurements.
"""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_SOFT_MB = 200.0 # provisional peak tier is 500 MB for all of Sill; service alone 200 soft

def pss_mb(pid: int | str = "self") -> float:
    """This process's PSS in decimal MB from /proc/<pid>/smaps_rollup; 0.0 when unavailable."""
    try:
        source = Path(f"/proc/{pid}/smaps_rollup")
        with source.open(encoding="ascii") as handle:
            for line in handle:
                if line.startswith("Pss:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return int(parts[1]) * 1024 / 1_000_000
    except OSError:
        return 0.0
    return 0.0

def limit_mb() -> float:
    """The soft threshold in decimal MB: `SILL_MEMORY_SOFT_MB` when set, else the default."""
    raw = os.environ.get("SILL_MEMORY_SOFT_MB", "").strip()
    if raw:
        try:
            value = float(raw)
        except ValueError:
            return DEFAULT_SOFT_MB
        return max(0.0, value)
    return DEFAULT_SOFT_MB

def over_limit(limit: float | None = None, read=None) -> bool:
    """True when this process is past the soft threshold and update work should be shed."""
    soft = limit_mb() if limit is None else limit
    if not soft or soft <= 0:
        return False
    return (read or pss_mb)() > soft

class Guard:
    """The soft memory threshold an update checks before each stage."""

    def __init__(self, soft_mb: float | None = DEFAULT_SOFT_MB, read=None) -> None:
        self.soft_mb = soft_mb
        self._read = read or pss_mb

    def over(self) -> bool:
        """True when this process is past the soft threshold and work should be shed."""
        if not self.soft_mb or self.soft_mb <= 0:
            return False
        return self._read() > self.soft_mb
