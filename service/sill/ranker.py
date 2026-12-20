"""Local ranking: rules and explicit feedback only, never a model call.

The ranker owns selection sizing, composition, why-lines and Go deeper links. It reads stored
article metadata and durable user notes; it never changes article bodies or calls a model.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from . import articles, selections

MIN_SIZE = 3
MAX_SIZE = 8
DEFAULT_SIZE = 5
REFRESH_AFTER_UPDATE = 3


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _source_key(value: str) -> str:
    return " ".join(value.casefold().split())


def _feedback(store) -> list:
    return list(store.db.execute("select * from feedback").fetchall())


def _preference(settings_doc: dict, row) -> int:
    topics = settings_doc["interests"]["topics"]
    weight = topics.get(row["topic"], "normal")
    if row["neighbour_of"] is not None:
        return {"less": -30, "more": 5}.get(weight, 0)
    return {"more": 15, "normal": 8, "less": -20}.get(weight, 0)


def _feedback_score(notes: list, row) -> int:
    score = 0
    for note in notes:
        if note["scope"] == "topic" and note["topic"] == row["topic"]:
            score += 15 if note["direction"] == "more" else -20
        elif note["scope"] == "subject" and note["subject"] == row["subject"]:
            score += 12 if note["direction"] == "more" else -18
        elif note["scope"] == "source" and _source_key(note["source_name"]) == _source_key(row["source_name"]):
            score += 10 if note["direction"] == "more" else -18
    return score


def selection_size(store, now: str, limit: int, *, refresh: bool = False) -> int:
    """Sill's chosen size: three after a refresh, five usually, capped by settings.articles."""
    limit = max(MIN_SIZE, min(MAX_SIZE, int(limit)))
    if refresh:
        return min(limit, REFRESH_AFTER_UPDATE)
    anchor = _time(store.note("looked_chosen"))
    current = _time(now)
    if anchor is None or current is None:
        size = DEFAULT_SIZE
    else:
        elapsed = max(0.0, (current - anchor).total_seconds() / 3600.0)
        # The shelf is shown at the cadence it is updated; the usual five applies after a day.
        size = (3 if elapsed < 4 else 4 if elapsed < 12 else 5 if elapsed < 24
                else 6 if elapsed < 48 else 7 if elapsed < 72 else 8)
    return max(MIN_SIZE, min(MAX_SIZE, limit, size))


# Stored topic codes that read differently in plain Why lines.
_TOPIC_LABELS = {"ai": "AI"}

def _topic_label(topic: str) -> str:
    return _TOPIC_LABELS.get(topic.casefold(), topic)

def why_for(row, settings_doc: dict, notes: list | None = None) -> tuple[str, str]:
    """The ranker's why code and plain template line for one article."""
    notes = notes or []
    name = row["topic"]
    label = _topic_label(name)
    if row["kind"] == "primer":
        return "primer", "A primer. It uses arithmetic only."
    if row["neighbour_of"] is not None:
        return "neighbour", f"Next to {_topic_label(row['neighbour_of'])}, which you follow."
    for note in notes:
        if note["direction"] != "more":
            continue
        if note["scope"] == "topic" and note["topic"] == name:
            return "asked_more_topic", f"You asked for more on {label}."
        if note["scope"] == "subject" and note["subject"] == row["subject"]:
            return "asked_more_subject", f"You asked for more on {row['subject']}."
        if note["scope"] == "source" and _source_key(note["source_name"]) == _source_key(row["source_name"]):
            return "asked_more_source", f"You asked for more from {row['source_name']}."
    if row["source_type"] == "primary":
        return "primary_source", f"A primary source, {row['source_name']}."
    if row["read_minutes"] >= 9:
        return "longer_read", "A longer read."
    area = "Quantitative finance" if any(
        word in name.casefold() for word in ("quantitative", "market", "finance")) else "Economics and finance"
    if settings_doc["level"]["stretch"] and settings_doc["level"]["areas"].get(area) in ("new", "comfortable"):
        return "stretch", "A step harder, at your level."
    return "follows_topic", f"You follow {label}."


def _eligible(store, row) -> bool:
    if row["access"] != "full" or row["kind"] not in ("news", "primer"):
        return False
    if row["seen_at"] is not None:
        return False
    return not articles.is_hidden(store, row["id"])


def deeper_for(store, row) -> list[dict]:
    """Pick at most one primer and one harder article, always real stored links."""
    primers = [a for a in store.db.execute(
        "select * from article where kind = 'primer' and access = 'full' and id != ? order by id",
        (row["id"],)) if not articles.is_hidden(store, a["id"])]
    harder = [a for a in store.db.execute(
        "select * from article where kind = 'news' and access = 'full' and id != ? and read_minutes > ?"
        " order by read_minutes, id", (row["id"], row["read_minutes"]))
        if not articles.is_hidden(store, a["id"])]
    out = []
    for label, rows in (("primer", primers), ("harder", harder)):
        chosen = next((candidate for candidate in rows
                       if candidate["topic"] == row["topic"] or candidate["subject"] == row["subject"]), None)
        if chosen is None and rows:
            chosen = rows[0]
        if chosen is not None:
            out.append({"label": label, "article_id": chosen["id"],
                        "headline": articles.headline(chosen)[0]})
    return out


def _rank_key(row, settings_doc: dict, notes: list) -> tuple:
    score = _preference(settings_doc, row) + _feedback_score(notes, row)
    if row["kind"] == "primer":
        score += 1
    published = _time(row["published_at"])
    stamp = published.timestamp() if published is not None else 0.0
    return (-score, row["kind"] == "primer", -stamp, row["id"])


def _row_document(store, position: int, row, code: str, text: str) -> dict:
    ai = articles.ai_text(row)
    return {
        "position": position, "article_id": row["id"], "kind": row["kind"],
        "topic": row["topic"], "subject": row["subject"], "neighbour_of": row["neighbour_of"],
        "source": {"name": row["source_name"], "type": row["source_type"]},
        "published_at": row["published_at"], "read_minutes": row["read_minutes"],
        "access": row["access"], "prepared": row["prepared"],
        "headline_original": row["headline_original"],
        "headline_rewritten": None if ai is None else ai["headline_rewritten"],
        "summary": None if ai is None else ai["summary"],
        "opening_lines": row["opening_lines"],
        "why": {"code": code, "text": text},
        "state": articles.state(store, row, new=False),
    }


def choose(store, now: str, candidates: list[str], current: dict,
           exclude: set[str] | None = None) -> dict | None:
    """Rank eligible candidates and return one selection document, without writing the selection."""
    notes = _feedback(store)
    rows = []
    seen = set(exclude or ())
    for article_id in candidates:
        if article_id in seen:
            continue
        seen.add(article_id)
        row = articles.find(store, article_id)
        if row is not None and _eligible(store, row):
            rows.append(row)
    if not rows:
        return None
    max_size = selection_size(store, now, current["updates"]["articles"])
    ranked = sorted(rows, key=lambda row: _rank_key(row, current, notes))
    primers = [row for row in ranked if row["kind"] == "primer"]
    regular = [row for row in ranked if row["kind"] != "primer"]
    neighbours = [row for row in regular if row["neighbour_of"] is not None]
    current_news = [row for row in regular if row["neighbour_of"] is None]
    neighbour_cap = {"some": 1, "more": 2, "off": 0}.get(current["interests"]["neighbouring"], 1)
    chosen = []
    if current["interests"]["primers"] != "off" and primers:
        chosen.append(primers[0])
    selected_neighbours = 0
    for row in neighbours:
        if len(chosen) >= max_size or selected_neighbours >= neighbour_cap:
            break
        if current["interests"]["topics"].get(row["topic"]) == "less":
            continue
        if any(note["direction"] == "less" and note["scope"] == "topic"
               and note["topic"] == row["neighbour_of"] for note in notes):
            continue
        chosen.append(row)
        selected_neighbours += 1
    for row in current_news:
        if len(chosen) >= max_size:
            break
        chosen.append(row)
    if not chosen:
        return None
    chosen = sorted(chosen, key=lambda row: (row["kind"] != "primer", _rank_key(row, current, notes)))
    result_rows = []
    for position, row in enumerate(chosen[:max_size]):
        code, text = why_for(row, current, notes)
        deeper = json.dumps(deeper_for(store, row), ensure_ascii=False, separators=(",", ":"))
        store.db.execute("update article set why_code = ?, why_text = ?, deeper = ? where n = ?",
                         (code, text, deeper, row["n"]))
        result_rows.append(_row_document(store, position, row, code, text))
    return {"id": selections.new_id(), "origin": "scheduled", "created_at": now,
            "committed_at": None, "rows": result_rows}
