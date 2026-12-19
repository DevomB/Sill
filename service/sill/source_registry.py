"""The sources Sill ships with: the verified feeds and explainer indexes from phase 1.

The data beside this file is the phase-1 evidence copied verbatim. Only entries that the phase-1
checks verified are exposed: a feed must be in `proposed` of starter-sources.json, and an explainer
index must have answered 200 with at least one explainer link. Unreachable and paid/excerpt-only
candidates never ship.

A source's `type` is the contract's source_type: a company's own research blog is `primary`, a
news organisation is `news`, and a feed labelled "Research and opinion" is `opinion`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"

@dataclass(frozen=True)
class Source:
    id: str
    name: str
    type: str          # news | primary | research | opinion
    kind: str          # news | primary | research
    label: str
    areas: tuple[str, ...]
    url: str           # feed address, or explainer index address
    role: str          # feed | explainer
    default_level: int = 1
    default_math: str = "none"
    direct_access: str = "unknown"
    full_text_in_feed: bool = False
    note: str = ""

def _type(kind: str, label: str) -> str:
    if kind == "news":
        return "news"
    if kind == "primary":
        return "primary"
    if label == "Research and opinion":
        return "opinion"
    return "research"

def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))

@lru_cache(maxsize=1)
def _all() -> tuple[Source, ...]:
    found: list[Source] = []
    seen: set[str] = set()
    starter = _load("starter-sources.json")
    for entry in starter.get("proposed", []):
        sid = entry.get("id")
        feed = entry.get("feed")
        if not sid or sid in seen or not isinstance(feed, str) or not feed.startswith(("http://", "https://")):
            continue
        seen.add(sid)
        found.append(Source(
            id=sid, name=entry.get("name", sid), type=_type(entry.get("kind", "news"), entry.get("label", "")),
            kind=entry.get("kind", "news"), label=entry.get("label", "News"),
            areas=tuple(entry.get("areas", ())), url=feed, role="feed",
            default_level=int(entry.get("default_level", 1)),
            default_math=entry.get("default_math", "none"),
            direct_access=entry.get("direct_access", "unknown"),
            full_text_in_feed=bool(entry.get("full_text_in_feed")),
            note=entry.get("note", ""),
        ))
    explainers = _load("explainers.json")
    for entry in explainers.get("indexes", []):
        sid = entry.get("id")
        page = entry.get("url")
        if not sid or sid in seen or entry.get("index_status") != 200:
            continue
        if not isinstance(page, str) or not page.startswith(("http://", "https://")):
            continue
        if int(entry.get("explainer_links") or 0) < 1:
            continue
        seen.add(sid)
        kind = entry.get("kind", "research")
        found.append(Source(
            id=sid, name=entry.get("name", sid), type=_type(kind, ""),
            kind=kind, label="Primary source" if kind == "primary" else "Research",
            areas=tuple(entry.get("areas", ())), url=page, role="explainer",
            note="Explainer index: links to individual explainers.",
        ))
    return tuple(found)

def sources() -> tuple[Source, ...]:
    """Every verified source Sill ships with: feeds first, then explainer indexes."""
    return _all()

def feeds() -> tuple[Source, ...]:
    return tuple(s for s in _all() if s.role == "feed")

def explainers() -> tuple[Source, ...]:
    return tuple(s for s in _all() if s.role == "explainer")

def source(source_id: str) -> Source | None:
    for item in _all():
        if item.id == source_id:
            return item
    return None

def by_type(source_type: str) -> tuple[Source, ...]:
    return tuple(s for s in _all() if s.type == source_type)

def for_area(area: str) -> tuple[Source, ...]:
    return tuple(s for s in _all() if area in s.areas)
