"""Readable coverage of the same story, when direct and full-text retrieval fail.

Coverage is a candidate already harvested from the verified source feeds (never an invented
result): same story by a title overlap, from a different source, and readable without a retrieval
provider. Up to three alternatives are kept. An alternative's `article_id` is the id of the
article when it has been stored, else None.
"""

from __future__ import annotations

import re

from . import articles
from .addresses import canonical, AddressError
from .source_registry import Source
from .textnorm import clean_inline, words

MAX_ALTERNATIVES = 3
# Share of the shorter headline's meaningful words that must appear in the other one.
MIN_OVERLAP = 0.6
MIN_SHARED_WORDS = 2

_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "has", "have", "how",
    "in", "into", "is", "it", "its", "of", "on", "or", "s", "that", "the", "their", "this", "to",
    "was", "were", "what", "when", "where", "which", "who", "why", "will", "with", "after", "over",
    "new", "says", "said",
}
_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(title: str) -> set[str]:
    text = clean_inline(title).lower()
    return {tok for tok in _TOKEN.findall(text) if len(tok) > 2 and tok not in _STOP}


def similarity(a: str, b: str) -> float:
    """Overlap of the two headlines' meaningful words, relative to the shorter headline."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    shared = ta & tb
    if len(shared) < MIN_SHARED_WORDS:
        return 0.0
    return len(shared) / min(len(ta), len(tb))


def same_story(a: str, b: str) -> bool:
    return similarity(a, b) >= MIN_OVERLAP


def readable_alternatives(store, source: Source, headline: str, *, exclude_id: str | None = None,
                          candidates: list | None = None) -> list[dict]:
    """Alternatives from stored articles (access full) and from harvested candidates.

    A stored full article of another source with the same story comes first; then harvested
    candidates whose source needs no provider (the source's direct access is full). Each entry
    is the contract's alternative shape.
    """
    found: list[tuple[float, dict]] = []
    seen_urls: set[str] = set()
    rows = store.db.execute(
        "select id, url, source_name, headline_original, access from article where access = 'full'").fetchall()
    for row in rows:
        if row["id"] == exclude_id or row["source_name"] == source.name:
            continue
        score = similarity(headline, row["headline_original"])
        if score < MIN_OVERLAP:
            continue
        try:
            key = canonical(row["url"])
        except AddressError:
            continue
        if key in seen_urls:
            continue
        seen_urls.add(key)
        found.append((score, {"source": row["source_name"][:80], "headline": row["headline_original"][:300],
                              "url": row["url"][:2000], "access": row["access"], "article_id": row["id"]}))
    for candidate in candidates or []:
        if candidate.id == exclude_id or candidate.source.name == source.name:
            continue
        if candidate.address in seen_urls:
            continue
        score = similarity(headline, candidate.headline)
        if score < MIN_OVERLAP:
            continue
        if candidate.source.direct_access not in ("full",):
            continue  # readable without a provider only where the source answers directly
        seen_urls.add(candidate.address)
        row = articles.find(store, candidate.id)
        aid = row["id"] if row is not None and row["access"] == "full" else None
        found.append((score, {"source": candidate.source.name[:80], "headline": candidate.headline[:300],
                              "url": candidate.address[:2000], "access": "full", "article_id": aid}))
    found.sort(key=lambda pair: (pair[1]["article_id"] is None, -pair[0], pair[1]["source"], pair[1]["url"]))
    return [entry for _, entry in found[:MAX_ALTERNATIVES]]
