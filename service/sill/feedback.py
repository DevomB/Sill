"""More and Less: the notes the user leaves on an article, and their Undo.

A note records what the article's topic, subject and source were when it was made, because it outlives
the article. It moves nothing in the selection shown; choosing reads the notes from the next update on.
One thing happens at once: More on a neighbouring topic adds that topic to Interests at Normal.
"""

from __future__ import annotations

import secrets

from . import articles, settings
from .errors import ContractError

DIRECTIONS = ("more", "less")
SCOPES = ("topic", "subject", "source", "difficulty")
DETAILS = ("too_basic", "too_advanced")
_NAMED = {"topic": "topic", "subject": "subject", "source": "source_name"}


def add(store, article_id: str, direction: str, scope: str, detail: str | None, now: str) -> tuple[dict, bool]:
    """Record a note. Returns what `feedback.add` answers and whether Interests gained a topic."""
    row = articles.need(store, article_id)
    added = None
    if direction == "more" and scope == "topic" and row["neighbour_of"] is not None:
        added = settings.add_topic(store, row["topic"], now)
    feedback_id = "f_" + secrets.token_hex(8)
    store.db.execute(
        "insert into feedback (id, article_id, direction, scope, detail, topic, subject, source_name,"
        " added_topic, created_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (feedback_id, article_id, direction, scope, detail, row["topic"], row["subject"],
         row["source_name"], added, now))
    return {
        "feedback_id": feedback_id,
        "direction": direction,
        "scope": scope,
        "detail": detail,
        "name": row[_NAMED[scope]] if scope in _NAMED else None,
    }, added is not None


def undo(store, feedback_id: str, now: str) -> bool:
    """Take a note back. Returns whether Interests lost the topic the note had added."""
    held = store.db.execute("select added_topic from feedback where id = ?", (feedback_id,)).fetchone()
    if held is None:
        raise ContractError("not_found", "Sill holds no such note.")
    store.db.execute("delete from feedback where id = ?", (feedback_id,))
    added = held["added_topic"]
    if added is None:
        return False
    # Another More on the same topic still asks for it. The topic stays and leaves with the last of them,
    # whatever the order they are taken back in.
    for other in store.db.execute(
            "select id, topic from feedback where direction = 'more' and scope = 'topic'"
            " and added_topic is null order by created_at, id").fetchall():
        if settings.topic_name(other["topic"]) == added:
            store.db.execute("update feedback set added_topic = ? where id = ?", (added, other["id"]))
            return False
    # The topic goes again unless the user has since given it a weight, or removed it.
    return settings.drop_topic_at_normal(store, added, now)
