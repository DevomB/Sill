"""Reset: the two commands that take back what Sill has learned, or everything it holds."""

from __future__ import annotations

from . import settings


def learning(store, now: str) -> None:
    """Remove feedback and the read-to-the-end records, and return interests and levels to defaults.

    Saved and kept articles, hidden records and every other setting stay.
    """
    was_read = [row[0] for row in store.db.execute(
        "select article.id from reading join article on article.id = reading.article_id"
        " order by article.n")]
    store.db.execute("delete from feedback")
    store.db.execute("delete from reading")
    before = settings.read(store)
    fresh = settings.defaults()
    after = {**before, "interests": fresh["interests"], "level": fresh["level"]}
    if after != before:
        settings.write(store, after, now)
        store.touch("settings")
        if after["interests"]["topics"] != before["interests"]["topics"]:
            store.touch("shelf")     # the first-launch block shows them
    if was_read:
        store.touch("shelf", "library", *("article:" + article_id for article_id in was_read))


def everything(store, now: str) -> None:
    """Remove every stored record. The caller has written the export.

    The revision counter is the one thing that stays, so that a client never sees it go back.
    """
    held = [row[0] for row in store.db.execute("select id from article order by n")]
    db = store.db
    db.execute("delete from selection")
    db.execute("delete from article")
    db.execute("insert into search (search) values ('delete-all')")
    for table in ("hidden", "reading", "feedback", "settings", "call_ledger"):
        db.execute(f"delete from {table}")
    db.execute("delete from meta where key != 'rev'")
    db.execute("insert into meta (key, value) values ('created_at', ?)", (now,))
    store.touch("shelf", "status", "settings", "library", *("article:" + article_id for article_id in held))
    store.tidy_later(shrink=True)
