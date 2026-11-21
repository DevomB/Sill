"""Saved articles: how one is stored, what its document says, and Keep, Hide and reading.

An article's state is five facts. `seen`, `kept` and `kept_at` are on the article. `hidden` and `read` are
records of their own, because both outlive the article. `new` belongs to a row of the shown selection.
"""

from __future__ import annotations

import json

from . import words
from .errors import ContractError

# What the library's search looks in, in the order a match is reported.
FIELDS = ("headline", "topic", "subject", "source", "headline_original", "summary", "text")

_COLUMNS = (
    "id", "kind", "topic", "subject", "neighbour_of", "source_name", "source_type", "url",
    "published_at", "fetched_at", "read_minutes", "headline_original", "opening_lines", "access",
    "prepared", "body", "alternatives", "deeper", "ai", "why_code", "why_text",
)


def _pack(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def find(store, article_id: str):
    """The stored article, or None."""
    return store.db.execute("select * from article where id = ?", (article_id,)).fetchone()


def need(store, article_id: str):
    row = find(store, article_id)
    if row is None:
        raise ContractError("not_found", "Sill holds no such article.")
    return row


def is_hidden(store, article_id: str) -> bool:
    return store.db.execute("select 1 from hidden where article_id = ?", (article_id,)).fetchone() is not None


def is_read(store, article_id: str) -> bool:
    return store.db.execute("select 1 from reading where article_id = ?", (article_id,)).fetchone() is not None


def is_new(store, n: int) -> bool:
    """Whether the article's row in the shown selection carries the new marker."""
    shown = store.note("shown")
    if shown is None:
        return False
    row = store.db.execute(
        "select new from selection_item where selection_id = ? and article_n = ?", (shown, n)).fetchone()
    return row is not None and bool(row[0])


def state(store, row, new: bool | None = None) -> dict:
    """The article's state. `new` is given by whoever knows the row; otherwise it is the shown selection's."""
    return {
        "new": is_new(store, row["n"]) if new is None else new,
        "seen": row["seen_at"] is not None,
        "read": is_read(store, row["id"]),
        "kept": row["kept_at"] is not None,
        "kept_at": row["kept_at"],
        "hidden": is_hidden(store, row["id"]),
    }


def ai_text(row) -> dict | None:
    """The AI text, which counts only once the article is prepared."""
    if row["prepared"] != "ready" or row["ai"] is None:
        return None
    return json.loads(row["ai"])


def headline(row) -> tuple[str, str]:
    """The headline a list shows for the article, and which one it is."""
    ai = ai_text(row)
    if ai is None:
        return row["headline_original"], "original"
    return ai["headline_rewritten"], "rewritten"


def _pieces(body: list):
    """Each run of the retrieved text that is searched on its own."""
    for block in body:
        kind = block["type"]
        if kind in ("paragraph", "quote", "heading", "correction"):
            yield block["text"]
        elif kind == "list":
            for item in block["items"]:
                yield item["text"]
        elif kind == "table":
            if block.get("caption"):
                yield block["caption"]
            for cells in block["rows"]:
                yield from cells
        elif kind == "code":
            yield from block["lines"]
        elif kind == "math":
            if block["notation"] == "text":
                yield block["source"]
        elif kind == "figure":
            for key in ("caption", "alt"):
                if block.get(key):
                    yield block[key]


def searchable(row) -> dict[str, list[str]]:
    """The texts the search looks in, by field. AI text is searched only once the article is prepared,
    and the original headline only when the list shows the rewritten one in its place."""
    ai = ai_text(row)
    return {
        "headline": [headline(row)[0]],
        "topic": [row["topic"]],
        "subject": [row["subject"]],
        "source": [row["source_name"]],
        "headline_original": [] if ai is None else [row["headline_original"]],
        "summary": [] if ai is None else [ai["summary"]],
        "text": list(_pieces(json.loads(row["body"]))),
    }


def _forget(store, n: int) -> None:
    store.db.execute("delete from search where rowid = ?", (n,))


def _index(store, row) -> None:
    _forget(store, row["n"])
    texts = searchable(row)
    names = ", ".join(FIELDS)
    marks = ", ".join("?" for _ in FIELDS)
    store.db.execute(
        f"insert into search (rowid, {names}) values (?, {marks})",
        [row["n"]] + [words.keys(texts[field]) for field in FIELDS])


def document(store, row) -> dict:
    """The article as `article.get` answers it."""
    return {
        "id": row["id"],
        "kind": row["kind"],
        "topic": row["topic"],
        "subject": row["subject"],
        "neighbour_of": row["neighbour_of"],
        "source": {"name": row["source_name"], "type": row["source_type"]},
        "url": row["url"],
        "published_at": row["published_at"],
        "fetched_at": row["fetched_at"],
        "read_minutes": row["read_minutes"],
        "headline_original": row["headline_original"],
        "opening_lines": row["opening_lines"],
        "access": row["access"],
        "body": json.loads(row["body"]),
        "alternatives": json.loads(row["alternatives"]),
        "deeper": json.loads(row["deeper"]),
        "prepared": row["prepared"],
        "ai": ai_text(row),
        "why": {"code": row["why_code"], "text": row["why_text"]},
        "state": state(store, row),
    }


def put(store, doc: dict, now: str, state: dict | None = None) -> int:
    """Store an article from its document, replacing what was stored under the same id. Returns its `n`.

    What the user did with the article is not the document's to say. Seen and kept stay as stored and
    the hidden and read records are left alone, so an article that is saved again is still hidden.
    `state` is for filling a store by hand: it sets all of them, except `new`, which is a selection's.
    The caller has checked the document.
    """
    values = {
        "id": doc["id"], "kind": doc["kind"], "topic": doc["topic"], "subject": doc["subject"],
        "neighbour_of": doc["neighbour_of"],
        "source_name": doc["source"]["name"], "source_type": doc["source"]["type"],
        "url": doc["url"], "published_at": doc["published_at"], "fetched_at": doc["fetched_at"],
        "read_minutes": doc["read_minutes"], "headline_original": doc["headline_original"],
        "opening_lines": doc["opening_lines"], "access": doc["access"], "prepared": doc["prepared"],
        "body": _pack(doc["body"]), "alternatives": _pack(doc["alternatives"]),
        "deeper": _pack(doc["deeper"]),
        "ai": None if doc["ai"] is None else _pack(doc["ai"]),
        "why_code": doc["why"]["code"], "why_text": doc["why"]["text"],
    }
    was = find(store, doc["id"])
    if was is None:
        names = ", ".join(_COLUMNS)
        marks = ", ".join("?" for _ in _COLUMNS)
        n = store.db.execute(
            f"insert into article ({names}, stored_at) values ({marks}, ?)",
            [values[name] for name in _COLUMNS] + [now]).lastrowid
        read = store.db.execute("select read_at from reading where article_id = ?", (doc["id"],)).fetchone()
        if read is not None:    # read to the end before it went: what was read has been seen
            store.db.execute("update article set seen_at = ? where n = ?", (read["read_at"], n))
    else:
        n = was["n"]
        sets = ", ".join(f"{name} = ?" for name in _COLUMNS)
        store.db.execute(
            f"update article set {sets} where n = ?", [values[name] for name in _COLUMNS] + [n])
    if state is not None:
        kept_at = (state["kept_at"] or now) if state["kept"] else None
        seen = state["seen"] or state["read"]
        seen_at = (was["seen_at"] if was is not None and was["seen_at"] else now) if seen else None
        store.db.execute("update article set seen_at = ?, kept_at = ? where n = ?", (seen_at, kept_at, n))
        _record(store, "hidden", doc["id"], state["hidden"],
                "insert into hidden (article_id, hidden_at) values (?, ?)", (doc["id"], now))
        _record(store, "reading", doc["id"], state["read"],
                "insert into reading (article_id, topic, subject, read_at) values (?, ?, ?, ?)",
                (doc["id"], doc["topic"], doc["subject"], now))
    _index(store, find(store, doc["id"]))
    return n


def _record(store, table: str, article_id: str, wanted: bool, insert: str, values: tuple) -> bool:
    """Make the record in `table` exist or not. Returns whether that changed anything."""
    held = store.db.execute(f"select 1 from {table} where article_id = ?", (article_id,)).fetchone() is not None
    if wanted and not held:
        store.db.execute(insert, values)
    elif held and not wanted:
        store.db.execute(f"delete from {table} where article_id = ?", (article_id,))
    return wanted != held


def set_state(store, article_id: str, kept: bool | None, hidden: bool | None, now: str) -> tuple[dict, bool]:
    """Keep and Hide. Returns the state afterwards and whether anything changed."""
    row = need(store, article_id)
    changed = False
    if kept is not None and kept != (row["kept_at"] is not None):
        store.db.execute("update article set kept_at = ? where n = ?", (now if kept else None, row["n"]))
        changed = True
    if hidden is not None:
        changed |= _record(
            store, "hidden", article_id, hidden,
            "insert into hidden (article_id, hidden_at) values (?, ?)", (article_id, now))
    return state(store, need(store, article_id)), changed


def reading(store, article_id: str, reached_end: bool, now: str) -> tuple[bool, bool]:
    """The reader opened the article, or reached its end. Returns (seen changed, read changed)."""
    row = need(store, article_id)
    seen = read = False
    if row["seen_at"] is None:      # reaching the end is opening it too
        store.db.execute("update article set seen_at = ? where n = ?", (now, row["n"]))
        seen = True
    if reached_end:
        read = _record(
            store, "reading", article_id, True,
            "insert into reading (article_id, topic, subject, read_at) values (?, ?, ?, ?)",
            (article_id, row["topic"], row["subject"], now))
    return seen, read


def remove(store, n: int) -> None:
    """Forget a saved article. Its rows in selections go with it; hidden and reading records stay."""
    _forget(store, n)
    store.db.execute("delete from article where n = ?", (n,))
