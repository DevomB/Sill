"""The library: Kept and All saved, and the search over them.

Kept is every kept article, a hidden one included. All saved is every saved article that is not hidden.
Both run news before primers, newest first. A cursor is a place in that order, so it stays good when
articles come and go between two pages.
"""

from __future__ import annotations

import re
import unicodedata

from . import articles, words
from .errors import ContractError

MAX_QUERY = 200
MAX_LIMIT = 100

_NO_DATE = "-"
_CURSOR = re.compile(r"([01])\|(-|\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)\|([a-z]{1,3}_[0-9a-z]{6,40})")

_VIEW = {
    "kept": "kept_at is not null",
    "all": "not exists (select 1 from hidden where hidden.article_id = article.id)",
}
_ORDER = "(kind = 'primer'), (published_at is null), published_at desc, id"
# Rows after the place (rank, date or none, id) in that order.
_AFTER = (
    "((kind = 'primer') > :rank or ((kind = 'primer') = :rank and ("
    " (:dated = 1 and (published_at is null or published_at < :date"
    "                  or (published_at = :date and id > :id)))"
    " or (:dated = 0 and published_at is null and id > :id))))"
)


def read_query(value) -> str | None:
    """The query as Sill reads it: None when it asks for nothing."""
    if value is None:
        return None
    if type(value) is not str or len(value) > MAX_QUERY:
        raise ContractError("invalid_params", "query is a string of at most 200 characters, or null.")
    # A control character or a line separator is read as a space, so the answer's query holds none.
    text = unicodedata.normalize("NFC", "".join(
        " " if unicodedata.category(char) in ("Cc", "Zl", "Zp") else char for char in value)).strip()
    if len(text) > MAX_QUERY:
        raise ContractError("invalid_params", "query is a string of at most 200 characters, or null.")
    return text if words.query(text) else None


def _place(cursor) -> dict | None:
    if cursor is None:
        return None
    found = _CURSOR.fullmatch(cursor) if type(cursor) is str else None
    if found is None:
        raise ContractError("invalid_params", "cursor is not one Sill gave.")
    rank, date, article_id = found.groups()
    return {"rank": int(rank), "dated": int(date != _NO_DATE), "date": date, "id": article_id}


def _cursor(row) -> str:
    return f"{int(row['kind'] == 'primer')}|{row['published_at'] or _NO_DATE}|{row['id']}"


def _match(row, wanted: list[str]) -> dict:
    """Where the query matched: the first field that holds it, in the order the contract gives."""
    texts = articles.searchable(row)
    for field in articles.FIELDS:
        for text in texts[field]:
            found = words.snippet(text, wanted)
            if found is not None:
                part, spans = found
                return {"field": field, "text": part, "spans": [list(span) for span in spans]}
    # The index said this article matches and no field does: the two disagree, which is a defect.
    raise RuntimeError("the search index and the word rules disagree")


def listing(store, view: str, query, limit: int, cursor) -> dict:
    """What `library.list` answers."""
    text = read_query(query)
    wanted = words.query(text) if text is not None else []
    where = [_VIEW[view]]
    values: dict = {}
    if wanted:
        where.append("article.n in (select rowid from search where search match :phrase)")
        values["phrase"] = words.phrase(wanted)
    count = store.db.execute(
        f"select count(*) from article where {' and '.join(where)}", values).fetchone()[0]
    place = _place(cursor)
    if place is not None:
        where.append(_AFTER)
        values.update(place)
    values["most"] = limit + 1
    found = store.db.execute(
        f"select * from article where {' and '.join(where)} order by {_ORDER} limit :most",
        values).fetchall()
    more = len(found) > limit
    found = found[:limit]
    rows = []
    for row in found:
        headline, which = articles.headline(row)
        rows.append({
            "article_id": row["id"],
            "kind": row["kind"],
            "topic": row["topic"],
            "subject": row["subject"],
            "source": {"name": row["source_name"], "type": row["source_type"]},
            "published_at": row["published_at"],
            "access": row["access"],
            "prepared": row["prepared"],
            "headline": headline,
            "headline_is": which,
            "kept": row["kept_at"] is not None,
            "match": _match(row, wanted) if wanted else None,
        })
    return {
        "view": view,
        "query": text,
        "count": count,
        "rows": rows,
        "next_cursor": _cursor(found[-1]) if more else None,
    }
