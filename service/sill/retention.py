"""Retention: what expires, what Clear removes, and what both leave alone.

A saved article expires fourteen days after it was fetched. Clear removes saved articles whatever their
age. Neither touches a kept article, a row of the selection shown or of the one waiting, a feedback
note, a hidden record or a read-to-the-end record: the records are kept under the article's id, so they
outlive it. An explainer does not expire, so that a Go deeper link keeps resolving; Clear removes an
explainer unless an article that stays links to it.
"""

from __future__ import annotations

import json
from datetime import timedelta

from . import articles, selections
from .clock import format_time

DAYS = 14

# Neither kept nor a row of the selection shown or of the one waiting.
_LOOSE = (
    "from article where kept_at is null"
    " and not exists (select 1 from selection_item where article_n = article.n"
    "                 and selection_id in (:shown, :pending))"
)


def _places(store) -> dict:
    # An absent note must not make `in (...)` null, which would spare nothing or everything.
    return {"shown": selections.shown(store) or "", "pending": selections.pending(store) or ""}


def _remove(store, rows) -> int:
    """Forget these articles and say what changed. Returns how many went."""
    if not rows:
        return 0
    unread = selections.count_unread(store)
    for row in rows:
        articles.remove(store, row["n"])
    # The index only marks a removed article's words as gone. Rewriting it drops them.
    store.db.execute("insert into search (search) values ('optimize')")
    # A selection goes when its last row has gone, except the newest update, which the status reads.
    store.db.execute(
        "delete from selection where id not in (:shown, :pending)"
        " and not exists (select 1 from selection_item where selection_id = selection.id)"
        " and id is not (select id from selection where origin in ('first', 'scheduled')"
        "                order by created_at desc, id desc limit 1)", _places(store))
    store.touch("library")
    if selections.count_unread(store) != unread:
        store.touch("shelf")
    store.touch(*("article:" + row["id"] for row in rows))
    store.tidy_later()
    return len(rows)


def sweep(store, clock) -> int:
    """Remove the articles that have expired. Returns how many went."""
    cutoff = format_time(clock.now() - timedelta(days=DAYS))
    rows = store.db.execute(
        "select n, id " + _LOOSE + " and kind != 'primer' and fetched_at <= :cutoff order by n",
        {**_places(store), "cutoff": cutoff}).fetchall()
    return _remove(store, rows)


def clear(store) -> tuple[int, int]:
    """Clear: remove every saved article that nothing holds. Returns (removed, still held)."""
    loose = store.db.execute("select n, id, kind " + _LOOSE + " order by n", _places(store)).fetchall()
    going = {row["id"] for row in loose}
    primers = {row["id"] for row in loose if row["kind"] == "primer"}
    # An explainer stays while an article that stays links to it, and so on along the links.
    staying = store.db.execute("select id, deeper from article").fetchall()
    links = {row["id"]: [link["article_id"] for link in json.loads(row["deeper"])] for row in staying}
    reached = [article_id for article_id in links if article_id not in going]
    while reached:
        for target in links[reached.pop()]:
            if target in going and target in primers:
                going.discard(target)
                reached.append(target)
    removed = _remove(store, [row for row in loose if row["id"] in going])
    return removed, store.db.execute("select count(*) from article").fetchone()[0]
