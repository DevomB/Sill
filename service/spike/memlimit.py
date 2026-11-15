"""What happens to the service at a memory limit.

Usage: python3 memlimit.py <scratch-dir> [--kernel-oom]

The default run sets no memory limit anywhere and shows nothing on the desktop:
  guard        the service notices its own PSS passing a soft threshold, sheds
               the work and carries on. This is the behaviour to rely on.
  kill-idle    the test sends SIGKILL to a child that is past the threshold,
               between transactions.
  kill-in-txn  the test sends SIGKILL while the child holds an open write
               transaction with uncommitted rows.
The two kill cases stand in for a hard limit. A kernel OOM kill is a SIGKILL
the process cannot see coming, so they show the same thing (the database and
the call ledger are intact afterwards) and can be aimed at a worse moment.

--kernel-oom   Also run the real kernel path: a transient user scope with
               MemoryMax=64M that holds only one child, filled until the kernel
               kills it. DO NOT RUN THIS WITHOUT TELLING THE USER FIRST. On
               GNOME, gsd-housekeeping watches the user's systemd units and
               posts "Device memory is nearly full. An application was using a
               lot of memory and was forced to stop." for any unit that ends
               with result oom-kill, and systemd logs the kill against the
               whole login session (user@UID.service). The run of 2026-11-15
               recorded in service/spike/README.md did exactly that.
"""
from __future__ import annotations

import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "cli"))
import core  # noqa: E402
import mem  # noqa: E402
from ledger import Ledger  # noqa: E402

SOFT_MB, HARD = 48.0, "64M"
STEP = 4 * 1024 * 1024


def grow(held: list) -> None:
    block = bytearray(STEP)
    for i in range(0, STEP, 4096):                         # touch every page so it is really resident
        block[i] = 1
    held.append(block)


def child(mode: str, root: Path) -> None:
    c = core.Core(root / "limit.sqlite3", articles=50, body_paragraphs=5)
    led = Ledger(root / "ledger.sqlite3")
    call = led.reserve("claude", "article", 1000)          # counted before the work starts
    c.call({"v": 1, "method": "article.set_state", "params": {"id": "fx00001", "kept": True}})
    held: list = []
    if mode == "oom":                                      # only reached with --kernel-oom
        while True:
            grow(held)
    while mem.rollup()["Pss"] <= SOFT_MB:
        grow(held)
    if mode == "guard":
        held.clear()                                       # shed the work, keep serving
        led.finish(call, "shed_at_soft_limit", 0.0)
        print(f"stopped the job at PSS {SOFT_MB:g} MB, now {mem.rollup()['Pss']:.1f} MB; "
              f"still answering calls: {c.call({'v': 1, 'method': 'shelf.get', 'params': {}})['ok']}", flush=True)
        return
    if mode == "kill-in-txn":
        c.db.execute("begin immediate")
        c.db.execute("update article set kept_at = '2026-01-01T00:00:00Z' where id <> 'fx00001'")
    print(f"READY at PSS {mem.rollup()['Pss']:.1f} MB", flush=True)
    time.sleep(60)                                         # the parent kills us here


def report(root: Path) -> None:
    db = sqlite3.connect(root / "limit.sqlite3")
    kept = db.execute("select count(*) from article where kept_at is not null and id = 'fx00001'").fetchone()[0]
    stray = db.execute("select count(*) from article where kept_at is not null and id <> 'fx00001'").fetchone()[0]
    print("  database integrity:", db.execute("pragma integrity_check").fetchone()[0],
          "| committed write survived:", bool(kept), "| uncommitted rows visible:", stray)
    db.close()
    led = sqlite3.connect(root / "ledger.sqlite3")
    print("  ledger rows (provider, outcome):", led.execute("select provider, outcome from call_ledger").fetchall())
    led.close()


def parent(root: Path, kernel_oom: bool) -> None:
    env = dict(os.environ, SILL_PROFILE="dev-a", PYTHONDONTWRITEBYTECODE="1")
    me = [sys.executable, str(Path(__file__).resolve()), "--child"]
    for mode in ("guard", "kill-idle", "kill-in-txn"):
        for f in root.glob("*.sqlite3*"):
            f.unlink()
        proc = subprocess.Popen(me + [mode, str(root)], stdout=subprocess.PIPE, text=True, env=env)
        line = proc.stdout.readline().strip()
        if mode != "guard":
            os.kill(proc.pid, signal.SIGKILL)              # abrupt, like a hard limit, but raises no OOM event
        code = proc.wait(timeout=30)
        proc.stdout.close()
        print(f"== {mode}: {line}; exit code {code}" + (" (SIGKILL from the test)" if code == -9 else ""))
        report(root)
    if kernel_oom:
        for f in root.glob("*.sqlite3*"):
            f.unlink()
        r = subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "--collect",
                            "-p", f"MemoryMax={HARD}", "-p", "MemorySwapMax=0"] + me + ["oom", str(root)],
                           capture_output=True, text=True, env=env)
        print(f"== kernel-oom: exit code {r.returncode}" + (" (killed by the kernel)" if r.returncode in (-9, 137) else ""))
        report(root)


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        child(sys.argv[2], Path(sys.argv[3]))
    else:
        scratch = Path(sys.argv[1])
        scratch.mkdir(parents=True, exist_ok=True)
        parent(scratch, "--kernel-oom" in sys.argv[2:])
