"""Call ledger for the spike: every attempt is counted before it is launched.

One row per attempt, keyed by the local calendar day, across both providers.
`reserve` is a single immediate transaction, so two writers cannot both take
the last call. A failed attempt keeps its row.
"""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime
from pathlib import Path

SCHEMA = """
create table if not exists call_ledger (
  id integer primary key,
  local_day text not null,
  started_at text not null,
  provider text not null,
  purpose text not null,
  input_bytes integer not null,
  outcome text,
  seconds real
);
create index if not exists call_ledger_day on call_ledger(local_day);
"""


class Ledger:
    def __init__(self, path: Path | str, limit: int = 16, clock=None) -> None:
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=10)
        self.db.execute("pragma journal_mode=wal")
        self.db.executescript(SCHEMA)
        self.limit = limit
        self.clock = clock or (lambda: datetime.now().astimezone())

    def today(self) -> str:
        return self.clock().date().isoformat()

    def used(self, day: str | None = None) -> dict[str, int]:
        rows = self.db.execute("select provider, count(*) from call_ledger where local_day = ? group by provider",
                               (day or self.today(),)).fetchall()
        out = dict(rows)
        out["total"] = sum(out.values())
        return out

    def reserve(self, provider: str, purpose: str, input_bytes: int) -> int | None:
        """Count one attempt and return its id, or None when today's limit is reached."""
        day = self.today()
        self.db.execute("begin immediate")
        try:
            n = self.db.execute("select count(*) from call_ledger where local_day = ?", (day,)).fetchone()[0]
            if n >= self.limit:
                self.db.execute("rollback")
                return None
            cur = self.db.execute(
                "insert into call_ledger (local_day, started_at, provider, purpose, input_bytes)"
                " values (?,?,?,?,?)", (day, self.clock().isoformat(timespec="seconds"), provider, purpose, input_bytes))
            self.db.execute("commit")
            return cur.lastrowid
        except BaseException:
            self.db.execute("rollback")
            raise

    def finish(self, call_id: int, outcome: str, seconds: float) -> None:
        self.db.execute("update call_ledger set outcome = ?, seconds = ? where id = ?", (outcome, seconds, call_id))

    def close(self) -> None:
        self.db.close()
