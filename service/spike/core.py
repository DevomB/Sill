"""Transport-independent core for the phase-1 service spike.

Every transport hands a decoded request envelope to `Core.call` and sends
the returned envelope back unchanged, so the three transports under test
serve identical JSON documents. The store is SQLite in WAL mode with an
FTS5 index, filled with synthetic fixture rows (no design sample stories).
"""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import threading
import time
from pathlib import Path
from typing import Any, Callable

CONTRACT_VERSION = 1
# Placeholder application id. The real reverse-DNS id is the user's decision.
APP_ID = "invalid.sill.Sill"
SCHEMA_VERSION = 1

_FILLER = (
    "Fixture sentence about a rate decision that is long enough to stand in for prose. "
    "A second fixture sentence follows it and mentions a yield, an index and a forecast. "
    "The third closes the paragraph without adding any claim of its own."
)


def profile() -> str:
    """Instance name every path and bus name derives from ('' is the installed app)."""
    return os.environ.get("SILL_PROFILE", "dev-a")


def _suffix() -> str:
    p = profile()
    return f"-{p}" if p else ""


def runtime_dir() -> Path:
    """0700 per-profile directory under XDG_RUNTIME_DIR for sockets and discovery files."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        raise RuntimeError("XDG_RUNTIME_DIR is not set; refusing to guess a runtime directory")
    d = Path(base) / f"sill{_suffix()}"
    d.mkdir(mode=0o700, exist_ok=True)
    st = d.stat()
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise RuntimeError(f"{d} must be owned by this user with mode 0700")
    return d


def data_dir() -> Path:
    override = os.environ.get("SILL_DATA_DIR")
    if override:
        d = Path(override)
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        d = Path(base) / f"sill{_suffix()}"
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d


def bus_name() -> str:
    p = profile()
    tail = "".join(part.capitalize() for part in p.split("-")) if p else ""
    return f"{APP_ID}.Service" + (f".{tail}" if tail else "")


SCHEMA = """
create table article (
  id text primary key,
  kind text not null check (kind in ('news','primer')),
  topic text not null, subject text not null, source_name text not null,
  published_at text not null, fetched_at text not null,
  headline_original text not null, headline_rewritten text,
  summary text, body_json text not null,
  prepared text not null check (prepared in ('ready','waiting','none')),
  access text not null check (access in ('full','partial','none')),
  kept_at text, hidden_at text, seen_at text, read_at text
);
create virtual table article_fts using fts5(
  headline_rewritten, headline_original, topic, subject, source_name, summary, body,
  content='', tokenize='unicode61 remove_diacritics 2'
);
create table selection (id text primary key, created_at text not null, committed_at text);
create table selection_item (
  selection_id text not null references selection(id),
  position integer not null, article_id text not null references article(id),
  why text not null, primary key (selection_id, position)
);
create table meta (key text primary key, value text not null);
"""


class Core:
    """Owns the database and answers contract calls. Safe to call from any thread."""

    def __init__(self, db_path: Path | str, articles: int = 400, body_paragraphs: int = 30) -> None:
        self._lock = threading.Lock()
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self.db = sqlite3.connect(str(db_path), check_same_thread=False, isolation_level=None)
        self.db.execute("pragma journal_mode=wal")
        self.db.execute("pragma synchronous=normal")
        self.db.execute("pragma foreign_keys=on")
        # Keep SQLite's own page cache small and predictable (KiB when negative).
        self.db.execute("pragma cache_size=-2000")
        if self.db.execute("pragma user_version").fetchone()[0] == 0:
            self._create(articles, body_paragraphs)
        self.rev = int(self.db.execute("select value from meta where key='rev'").fetchone()[0])

    # -- fixture -----------------------------------------------------------
    def _create(self, articles: int, body_paragraphs: int) -> None:
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.db.executescript(SCHEMA)
        self.db.execute("begin")
        for n in range(articles):
            aid = f"fx{n:05d}"
            body = [{"type": "paragraph", "text": f"Paragraph {p} of fixture {n}. {_FILLER}"}
                    for p in range(body_paragraphs)]
            self.db.execute(
                "insert into article values (?,?,?,?,?,?,?,?,?,?,?,?,?,null,null,null,null)",
                (aid, "primer" if n % 5 == 4 else "news", "Fixture topic", f"Fixture subject {n % 7}",
                 f"Fixture source {n % 9}", now, now, f"Fixture original headline {n}",
                 f"Fixture rewritten headline {n}", f"Fixture summary {n}. {_FILLER}",
                 json.dumps(body), "ready", "full"))
            self.db.execute(
                "insert into article_fts(rowid, headline_rewritten, headline_original, topic, subject,"
                " source_name, summary, body) values (?,?,?,?,?,?,?,?)",
                (n + 1, f"Fixture rewritten headline {n}", f"Fixture original headline {n}", "Fixture topic",
                 f"Fixture subject {n % 7}", f"Fixture source {n % 9}", f"Fixture summary {n}. {_FILLER}",
                 "\n".join(b["text"] for b in body)))
        self.db.execute("insert into selection values ('sel00001', ?, ?)", (now, now))
        for pos in range(5):
            self.db.execute("insert into selection_item values ('sel00001', ?, ?, ?)",
                            (pos, f"fx{pos:05d}", "Fixture why-this line."))
        self.db.execute("insert into meta values ('rev', '1')")
        self.db.execute(f"pragma user_version={SCHEMA_VERSION}")
        self.db.execute("commit")

    # -- events ------------------------------------------------------------
    def subscribe(self, fn: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        self._listeners.append(fn)
        return lambda: self._listeners.remove(fn) if fn in self._listeners else None

    def _bump(self, topics: list[str]) -> None:
        self.rev += 1
        self.db.execute("update meta set value=? where key='rev'", (str(self.rev),))
        event = {"v": CONTRACT_VERSION, "event": "changed", "rev": self.rev, "topics": topics}
        for fn in list(self._listeners):
            fn(event)

    # -- calls -------------------------------------------------------------
    def call(self, request: Any) -> dict[str, Any]:
        """Validate one request envelope and return the response envelope."""
        rid = request.get("id") if isinstance(request, dict) else None
        try:
            if not isinstance(request, dict) or request.get("v") != CONTRACT_VERSION:
                raise ContractError("unsupported_version", "This service speaks contract version 1.")
            method = request.get("method")
            params = request.get("params", {})
            handler = getattr(self, "m_" + str(method).replace(".", "_"), None)
            if not isinstance(method, str) or handler is None:
                raise ContractError("unknown_method", f"No method named {method!r}.")
            if not isinstance(params, dict):
                raise ContractError("invalid_params", "params must be an object.")
            with self._lock:
                result = handler(params)
            return {"v": CONTRACT_VERSION, "id": rid, "ok": True, "rev": self.rev, "result": result}
        except ContractError as exc:
            return {"v": CONTRACT_VERSION, "id": rid, "ok": False,
                    "error": {"code": exc.code, "message": exc.message}}

    def m_service_hello(self, params: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(params.get("client"), str) or not isinstance(params.get("contract"), int):
            raise ContractError("invalid_params", "client and contract are required.")
        if params["contract"] != CONTRACT_VERSION:
            raise ContractError("unsupported_version", "This service speaks contract version 1.")
        return {"contract": CONTRACT_VERSION, "service": "0.0.0-spike", "profile": profile()}

    def m_shelf_get(self, params: dict[str, Any]) -> dict[str, Any]:
        sel = self.db.execute(
            "select id, created_at from selection where committed_at is not null"
            " order by committed_at desc limit 1").fetchone()
        rows = self.db.execute(
            "select a.id, a.kind, a.topic, a.subject, a.source_name, a.published_at, a.headline_original,"
            " a.headline_rewritten, a.summary, a.prepared, a.access, a.kept_at, a.seen_at, i.why"
            " from selection_item i join article a on a.id = i.article_id"
            " where i.selection_id = ? order by i.position", (sel[0],)).fetchall()
        keys = ("id", "kind", "topic", "subject", "source_name", "published_at", "headline_original",
                "headline_rewritten", "summary", "prepared", "access", "kept_at", "seen_at", "why")
        return {"selection": {"id": sel[0], "created_at": sel[1], "rows": [dict(zip(keys, r)) for r in rows]},
                "status": {"state": "up_to_date", "calls_today": 0, "call_limit": 16}}

    def m_article_get(self, params: dict[str, Any]) -> dict[str, Any]:
        row = self.db.execute(
            "select id, headline_original, headline_rewritten, summary, body_json, access, prepared"
            " from article where id = ?", (params.get("id"),)).fetchone()
        if row is None:
            raise ContractError("not_found", "No such article.")
        return {"id": row[0], "headline_original": row[1], "headline_rewritten": row[2], "summary": row[3],
                "body": json.loads(row[4]), "access": row[5], "prepared": row[6]}

    def m_article_set_state(self, params: dict[str, Any]) -> dict[str, Any]:
        kept = params.get("kept")
        if not isinstance(kept, bool):
            raise ContractError("invalid_params", "kept must be true or false.")
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        cur = self.db.execute("update article set kept_at = ? where id = ?",
                              (now if kept else None, params.get("id")))
        if cur.rowcount != 1:
            raise ContractError("not_found", "No such article.")
        self._bump([f"article:{params['id']}", "shelf", "library"])
        return {"id": params["id"], "kept": kept}

    def m_library_search(self, params: dict[str, Any]) -> dict[str, Any]:
        q = params.get("query")
        if not isinstance(q, str) or not q.strip():
            raise ContractError("invalid_params", "query must be a non-empty string.")
        phrase = '"' + q.replace('"', '""') + '"'
        rows = self.db.execute(
            "select a.id, a.headline_rewritten from article_fts f join article a on a.rowid = f.rowid"
            " where article_fts match ? order by a.published_at desc limit 50", (phrase,)).fetchall()
        return {"query": q, "rows": [{"id": r[0], "headline_rewritten": r[1]} for r in rows]}

    def close(self) -> None:
        self.db.close()


class ContractError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
