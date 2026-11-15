"""What happens to the service at a memory limit, tested on a scope that holds only this test.

Usage: python3 memlimit.py <scratch-dir>

The limit is set on a transient user scope created for one child process.
Nothing else is in that scope, so no limit touches the GNOME session.
Two behaviours are shown:
  guard   the service notices its own PSS passing a soft threshold, sheds the
          work and carries on (the intended path)
  hard    the kernel stops the process at the scope's MemoryMax (the backstop),
          after which the database and the call ledger are intact
"""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "cli"))
import core  # noqa: E402
import mem  # noqa: E402
from ledger import Ledger  # noqa: E402

SOFT_MB, HARD = 48.0, "64M"
STEP = 4 * 1024 * 1024


def child(mode: str, root: Path) -> None:
    c = core.Core(root / "limit.sqlite3", articles=50, body_paragraphs=5)
    led = Ledger(root / "ledger.sqlite3")
    call = led.reserve("claude", "article", 1000)          # counted before the work starts
    c.call({"v": 1, "method": "article.set_state", "params": {"id": "fx00001", "kept": True}})
    held = []
    while True:
        if mode == "guard" and mem.rollup()["Pss"] > SOFT_MB:
            held.clear()                                   # shed the work, keep serving
            led.finish(call, "shed_at_soft_limit", 0.0)
            print(f"guard: stopped the job at PSS {SOFT_MB:g} MB, now {mem.rollup()['Pss']:.1f} MB", flush=True)
            ok = c.call({"v": 1, "method": "shelf.get", "params": {}})["ok"]
            print(f"guard: still answering calls: {ok}", flush=True)
            return
        block = bytearray(STEP)
        for i in range(0, STEP, 4096):                     # touch every page so it is really resident
            block[i] = 1
        held.append(block)


def oom_kills(scope_cgroup: str | None = None) -> int:
    path = "/sys/fs/cgroup" + open("/proc/self/cgroup").read().strip().split("::", 1)[1] + "/memory.events"
    for line in open(path):
        if line.startswith("oom_kill "):
            return int(line.split()[1])
    return 0


def parent(root: Path) -> None:
    before = oom_kills()
    for mode in ("guard", "hard"):
        for f in root.glob("*.sqlite3*"):
            f.unlink()
        r = subprocess.run(
            ["systemd-run", "--user", "--scope", "--quiet", "--collect",
             "-p", f"MemoryMax={HARD}", "-p", "MemorySwapMax=0",
             sys.executable, str(Path(__file__).resolve()), "--child", mode, str(root)],
            capture_output=True, text=True, env=dict(os.environ, SILL_PROFILE="dev-a", PYTHONDONTWRITEBYTECODE="1"))
        print(f"== {mode}: exit code {r.returncode}" + (" (killed by signal 9)" if r.returncode in (-9, 137) else ""))
        print(r.stdout.strip() or "(no output)")
        db = sqlite3.connect(root / "limit.sqlite3")
        kept = db.execute("select kept_at is not null from article where id='fx00001'").fetchone()[0]
        print("database integrity:", db.execute("pragma integrity_check").fetchone()[0],
              "| committed write survived:", bool(kept))
        db.close()
        led = sqlite3.connect(root / "ledger.sqlite3")
        print("ledger rows (provider, outcome):", led.execute("select provider, outcome from call_ledger").fetchall())
        led.close()
    print("OOM kills charged to this test's own parent cgroup during the run:", oom_kills() - before)


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        child(sys.argv[2], Path(sys.argv[3]))
    else:
        root = Path(sys.argv[1])
        root.mkdir(parents=True, exist_ok=True)
        parent(root)
