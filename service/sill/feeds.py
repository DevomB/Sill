"""RSS 2.0, RSS 1.0 and Atom feeds: bounded, safe parsing and item extraction.

Feeds are untrusted input. XML parser entity resolution, network access to external DTDs and entity
expansion are refused: a document that declares a DTD or entity is rejected, not expanded. A
malformed document raises FeedError; it is never silently treated as an empty feed.

Only what the article pipeline needs is read: title, link, date, summary and inline content. A feed
item's summary is not an article body; it is used only to judge whether a page was retrieved fully.
"""

from __future__ import annotations

import email.utils
import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone

from .textnorm import clean_inline, plain_markup

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "rss1": "http://purl.org/rss/1.0/",
}

_DOCTYPE = re.compile(rb"<!\s*DO(?:CTYPE|CUMENT|CTYPE)|<!\s*ENTITY", re.I)
_MAX_ENTITIES = 10_000  # XML allows many more than Sill ever needs; bound expansion regardless

class FeedError(ValueError):
    """A feed that is not RSS or Atom, or is malformed or unsafe to parse."""

@dataclass(frozen=True)
class FeedItem:
    title: str
    link: str
    published: str | None    # UTC YYYY-MM-DDTHH:MM:SSZ
    summary: str             # plain text, normalized
    content_html: str | None # inline content markup, when the feed carries it
    item_id: str | None = None

def _refuse_dtd(raw: bytes) -> None:
    head = raw[:4000]
    if _DOCTYPE.search(head):
        raise FeedError("feed declares a DTD or entity; not expanded")

def parse_date(text: str | None) -> str | None:
    if not text:
        return None
    text = text.strip()
    value: datetime | None = None
    try:
        parsed = email.utils.parsedate_to_datetime(text)
        if parsed is not None:
            value = parsed
    except (TypeError, ValueError):
        value = None
    if value is None:
        try:
            value = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def _text(element) -> str | None:
    if element is None:
        return None
    return "".join(element.itertext())

def _clean(element) -> str:
    return clean_inline(_text(element))

def _first(element, *paths: str):
    for path in paths:
        found = element.find(path, NS)
        if found is not None:
            return found
    return None

def _check_safety(root) -> None:
    # ElementTree is non-validating and does not expand external entities, but a document with a DTD
    # was already refused. Guard against pathological depth just in case.
    count = 0
    stack = [(root, 0)]
    depth_limit = 256
    while stack:
        node, depth = stack.pop()
        depth = int(depth)
        count += 1
        if count > _MAX_ENTITIES or depth > depth_limit:
            raise FeedError("feed is too large or too deeply nested")
        for child in node:
            stack.append((child, depth + 1))

def _rss_item(item) -> FeedItem | None:
    title = _clean(_first(item, "title", "rss1:title"))
    link = clean_inline(_text(_first(item, "link", "rss1:link")))
    date_raw = _text(_first(item, "pubDate", "dc:date", "rss1:pubDate"))
    description = _text(_first(item, "description", "rss1:description")) or ""
    encoded = _text(_first(item, "content:encoded"))
    guid = _clean(_first(item, "guid", "rss1:guid")) or None
    if not link:
        return None
    return FeedItem(
        title=title,
        link=link,
        published=parse_date(date_raw),
        summary=plain_markup(description),
        content_html=encoded if encoded and encoded.strip() else None,
        item_id=guid,
    )

def _atom_entry(entry) -> FeedItem | None:
    link = None
    fallback = None
    for anchor in entry.findall("atom:link", NS):
        href = anchor.get("href")
        if not href:
            continue
        rel = anchor.get("rel")
        if rel in (None, "alternate"):
            if anchor.get("type") in (None, "text/html", "application/xhtml+xml") or link is None:
                link = href
        elif rel == "self" and fallback is None:
            fallback = href
    link = link or fallback
    if not link:
        return None
    title = _clean(_first(entry, "atom:title"))
    date_raw = _text(_first(entry, "atom:published", "atom:updated"))
    summary_html = _text(_first(entry, "atom:summary")) or ""
    content_el = _first(entry, "atom:content")
    content_html = _text(content_el) if content_el is not None and content_el.get("type", "").lower() in ("html", "xhtml") else None
    if not content_html and content_el is not None and content_el.get("type", "").lower() == "text":
        content_html = None
    item_id = _clean(_first(entry, "atom:id")) or None
    return FeedItem(
        title=title,
        link=clean_inline(link),
        published=parse_date(date_raw),
        summary=plain_markup(summary_html),
        content_html=content_html,
        item_id=item_id,
    )

def parse(raw: bytes, *, base_url: str | None = None, max_items: int = 200) -> list[FeedItem]:
    """Items of an RSS 2.0, RSS 1.0 or Atom document, newest first by whatever order the feed gives."""
    if not raw or not raw.strip():
        raise FeedError("empty feed")
    if len(raw) > 4_000_000:
        raise FeedError("feed is larger than the bound")
    _refuse_dtd(raw)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise FeedError(f"malformed XML: {exc}") from None
    _check_safety(root)
    tag = root.tag.rsplit("}", 1)[-1]
    items: list[FeedItem] = []
    if tag == "rss":
        channel = root.find("channel")
        if channel is None:
            raise FeedError("RSS feed has no channel")
        for item in channel.findall("item"):
            parsed = _rss_item(item)
            if parsed is not None:
                items.append(parsed)
            if len(items) >= max_items:
                break
    elif tag == "RDF":
        rss1_items = root.findall("rss1:item", NS)
        if not rss1_items:
            rss1_items = root.findall("item")
        for item in rss1_items:
            parsed = _rss_item(item)
            if parsed is not None:
                items.append(parsed)
            if len(items) >= max_items:
                break
    elif tag == "feed":
        for entry in root.findall("atom:entry", NS):
            parsed = _atom_entry(entry)
            if parsed is not None:
                items.append(parsed)
            if len(items) >= max_items:
                break
    else:
        raise FeedError(f"not an RSS or Atom feed (root <{tag}>)")
    return items
