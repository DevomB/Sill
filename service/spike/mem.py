"""Memory readings for Sill's own processes, in decimal MB.

Method agreed in the phase-1 handshake: PSS and RSS from
/proc/<pid>/smaps_rollup, and the peak from memory.peak of a transient
user scope that holds only the measured processes.
"""
from __future__ import annotations

import os
import re
import sys

_FIELD = re.compile(r"^(\w+):\s+(\d+) kB$")


def rollup(pid: int | str = "self") -> dict[str, float]:
    """Return Pss, Rss, Pss_Anon, Pss_File, Swap for one process, in decimal MB."""
    out: dict[str, float] = {}
    with open(f"/proc/{pid}/smaps_rollup", encoding="ascii") as fh:
        for line in fh:
            m = _FIELD.match(line.strip())
            if m and m.group(1) in {"Rss", "Pss", "Pss_Anon", "Pss_File", "Swap"}:
                out[m.group(1)] = int(m.group(2)) * 1024 / 1_000_000
    return out


def cgroup_peak() -> float | None:
    """Peak memory of this process's cgroup in decimal MB, when it runs in its own scope."""
    with open("/proc/self/cgroup", encoding="ascii") as fh:
        path = fh.read().strip().split("::", 1)[1]
    try:
        with open(f"/sys/fs/cgroup{path}/memory.peak", encoding="ascii") as fh:
            return int(fh.read()) / 1_000_000
    except OSError:
        return None


def fmt(r: dict[str, float]) -> str:
    return " ".join(f"{k}={v:.1f}" for k, v in r.items())


if __name__ == "__main__":
    for arg in sys.argv[1:] or [str(os.getpid())]:
        print(arg, fmt(rollup(arg)))
