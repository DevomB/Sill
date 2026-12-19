"""Selections: the one shown, the one waiting, the ones before, and what a look does.

A selection fixes its ids, positions and why-lines. The rest of a row is read from the article each
time, so a row always says what the article says now. A row goes when its article goes.

Four notes in the store's `meta` table say where things stand:
  shown         the id of the selection on the shelf
  pending       the id of the one waiting to be shown
  shown_count   how many selections have been shown; each takes the next number as its `ordinal`
  looked        the ordinal of the latest selection the user looked at, and
  looked_chosen when that selection was chosen, which outlives the selection itself
"""

from __future__ import annotations

import secrets

from . import articles
from .errors import ContractError

REFRESH_SIZE = 3    # phase 2: a Refresh brings the three newest. The size rule arrives with phase 3.

# Saved unread, of which a selection may be made: only an article whose full text was retrieved is offered.
_UNREAD = (
    "from article where seen_at is null and access = 'full'"
    " and not exists (select 1 from hidden where hidden.article_id = article.id)"
    " and not exists (select 1 from selection_item where article_n = article.n"
    "                 and selection_id in (:shown, :pending))"
)


def shown(store) -> str | None:
    return store.note("shown")

def updated_at(store) -> str | None:
    """When the last first/scheduled selection shown on the shelf was committed."""
    return store.db.execute(
        "select max(coalesce(committed_at, created_at)) from selection"
        " where origin in ('first', 'scheduled') and ordinal is not null").fetchone()[0]


def pending(store) -> str | None:
    return store.note("pending")


def find(store, selection_id: str):
    return store.db.execute("select * from selection where id = ?", (selection_id,)).fetchone()


def _items(store, selection_id: str):
    return store.db.execute(
        "select article.*, selection_item.position as position, selection_item.why_code as row_why_code,"
        " selection_item.why_text as row_why_text, selection_item.new as row_new from selection_item"
        " join article on article.n = selection_item.article_n"
        " where selection_id = ? order by position", (selection_id,)).fetchall()


def document(store, selection_id: str | None) -> dict | None:
    """The selection as the contract gives it, or None when it is not held or has no row left."""
    held = find(store, selection_id) if selection_id is not None else None
    if held is None:
        return None
    on_shelf = selection_id == shown(store)
    rows = []
    for item in _items(store, selection_id):
        ai = articles.ai_text(item)
        rows.append({
            "position": item["position"],
            "article_id": item["id"],
            "kind": item["kind"],
            "topic": item["topic"],
            "subject": item["subject"],
            "neighbour_of": item["neighbour_of"],
            "source": {"name": item["source_name"], "type": item["source_type"]},
            "published_at": item["published_at"],
            "read_minutes": item["read_minutes"],
            "access": item["access"],
            "prepared": item["prepared"],
            "headline_original": item["headline_original"],
            "headline_rewritten": None if ai is None else ai["headline_rewritten"],
            "summary": None if ai is None else ai["summary"],
            "opening_lines": item["opening_lines"],
            "why": {"code": item["row_why_code"], "text": item["row_why_text"]},
            # A new marker is the shown selection's alone.
            "state": articles.state(store, item, new=on_shelf and bool(item["row_new"])),
        })
    if not rows:
        return None
    return {
        "id": held["id"],
        "origin": held["origin"],
        "created_at": held["created_at"],
        "committed_at": held["committed_at"],
        "rows": rows,
    }


def new_id() -> str:
    return "s_" + secrets.token_hex(8)


def create(store, selection_id: str, origin: str, created_at: str, rows: list[dict]) -> None:
    """Write a waiting selection. Each row gives position, article_n, why_code, why_text and new."""
    store.db.execute(
        "insert into selection (id, origin, created_at, committed_at, ordinal) values (?, ?, ?, null, null)",
        (selection_id, origin, created_at))
    store.db.executemany(
        "insert into selection_item (selection_id, position, article_n, why_code, why_text, new)"
        " values (?, ?, ?, ?, ?, ?)",
        [(selection_id, row["position"], row["article_n"], row["why_code"], row["why_text"],
          int(row["new"])) for row in rows])


def keep_pending(store, selection_id: str) -> None:
    """Offer a written selection as the waiting one without swapping the shelf."""
    if find(store, selection_id) is None:
        return
    prior = pending(store)
    if prior is not None and prior != selection_id:
        drop(store, prior)
    store.keep("pending", selection_id)
    # A pending selection never carries new markers until the shelf commits it.
    store.db.execute("update selection_item set new = 0 where selection_id = ?", (selection_id,))

def show(store, selection_id: str, committed_at: str, on_shelf: bool = True) -> None:
    """Give a selection its place in the order of those shown and, unless it is a past one, the shelf."""
    ordinal = store.note("shown_count", 0) + 1
    store.keep("shown_count", ordinal)
    store.db.execute(
        "update selection set committed_at = ?, ordinal = ? where id = ?",
        (committed_at, ordinal, selection_id))
    if on_shelf:
        before = shown(store)
        if before is not None:      # a replaced selection has no markers left to clear
            store.db.execute("update selection_item set new = 0 where selection_id = ?", (before,))
        store.keep("shown", selection_id)
    else:
        store.db.execute("update selection_item set new = 0 where selection_id = ?", (selection_id,))


def drop(store, selection_id: str) -> None:
    """Forget a selection and whatever note names it."""
    store.db.execute("delete from selection where id = ?", (selection_id,))
    for key in ("shown", "pending"):
        if store.note(key) == selection_id:
            store.keep(key, None)


def look(store, held, clear: bool, now: str) -> bool:
    """The user looked at a selection that has been shown. Returns whether a document changed.

    Its articles count as seen from now. `clear` takes the new markers off. The note of the latest
    selection looked at moves forward only.
    """
    changed = store.db.execute(
        "update article set seen_at = ? where seen_at is null"
        " and n in (select article_n from selection_item where selection_id = ?)",
        (now, held["id"])).rowcount > 0
    if clear:
        changed |= store.db.execute(
            "update selection_item set new = 0 where new != 0 and selection_id = ?",
            (held["id"],)).rowcount > 0
    if held["ordinal"] > store.note("looked", 0):
        store.keep("looked", held["ordinal"])
        store.keep("looked_chosen", held["created_at"])
    return changed


def mark_seen(store, selection_id: str, now: str) -> bool:
    """`shelf.mark_seen`. Returns whether a document changed."""
    held = find(store, selection_id)
    if held is None:
        raise ContractError("not_found", "Sill holds no such selection.")
    if held["ordinal"] is None:     # still waiting: nobody has seen it
        return False
    return look(store, held, clear=True, now=now)


def commit(store, selection_id: str, asked: bool, now: str) -> None:
    """`shelf.commit`: the waiting selection takes the shelf."""
    if selection_id != pending(store) or find(store, selection_id) is None:
        raise ContractError("not_pending", "That selection is not waiting to be shown.")
    before = shown(store)
    # A row is new unless the selection it replaces already showed its article.
    store.db.execute(
        "update selection_item set new = article_n not in"
        " (select article_n from selection_item where selection_id = ?) where selection_id = ?",
        (before, selection_id))
    store.keep("pending", None)
    show(store, selection_id, now)
    if asked:
        look(store, find(store, selection_id), clear=False, now=now)


def count_unread(store) -> int:
    return store.db.execute(
        "select count(*) " + _UNREAD, {"shown": shown(store), "pending": pending(store)}).fetchone()[0]


def different(store, now: str) -> None:
    """`shelf.different`, the Refresh button: saved unread articles take the shelf."""
    before = shown(store)
    if before is None:
        raise ContractError("conflict", "No selection is shown yet.")
    from . import ranker, settings
    current = settings.read(store)
    size = ranker.selection_size(store, now, current["updates"]["articles"], refresh=True)
    unread = store.db.execute(
        "select * " + _UNREAD
        + " order by (kind = 'primer'), (published_at is null), published_at desc, id limit :most",
        {"shown": before, "pending": pending(store), "most": size}).fetchall()
    if not unread:
        raise ContractError("conflict", "No saved unread article remains.")
    look(store, find(store, before), clear=True, now=now)
    selection_id = new_id()
    create(store, selection_id, "different", now, [
        {"position": position, "article_n": row["n"], "why_code": row["why_code"],
         "why_text": row["why_text"], "new": True}
        for position, row in enumerate(unread)])
    show(store, selection_id, now)
    # The user asked for it, so it counts as looked at; its markers stay until the next look.
    look(store, find(store, selection_id), clear=False, now=now)
