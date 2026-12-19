"""Ingest: from a source's feed to fetched articles in the store.

One pass reads each verified feed (feeds are for programs, so no robots.txt), parses items, and
keeps items that are new, not hidden, and inside the retention window. An item is identified by
its canonical address; an article already stored under that id is not fetched again. An address
that appeared in another feed is deduplicated the same way.

Retrieved articles are stored with the source's own words only. Fields owned by the ranker and
the model (`topic`, `subject`, `read_minutes`, `prepared`, `ai`, `why`) take neutral placeholders
here until those workers fill them; a stored article is always schema-valid.

The user's records survive a refetch: `articles.put` keeps seen and kept, and hidden and read
records outlive the article, so an article stored again is still hidden or read.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import articles, coverage, explainers, feeds, extract, settings as settings_module
from .addresses import AddressError, article_id, canonical
from .http import FetchError, Fetcher
from .retrieval import MIN_FULL_WORDS, Outcome, Retriever
from .source_registry import Source, sources
from .textnorm import clean_inline, clip, plain_markup, words

# A feed item older than this is not fetched. Saved articles expire after 14 days anyway; the
# window only keeps an update from fetching history.
OFFLINE_FEEDS = 2
MAX_ITEM_AGE_DAYS = 14
FUTURE_DAYS = 7
# Items per feed read in one pass.
MAX_ITEMS_PER_FEED = 60
# A fetched article is stored with access full or partial; none is not stored as an article.
# (The brief selects only articles whose full source text was retrieved; partial and none are
# still recorded where the caller asks, never offered as a full article.)

PLACEHOLDER_TOPIC = "Unsorted"
PLACEHOLDER_WHY = {"code": "follows_topic", "text": "A source you follow."}

@dataclass
class Candidate:
    source: Source
    address: str
    id: str
    headline: str
    published_at: str | None
    summary: str = ""

class Offline(Exception):
    """The connection is gone: every request fails at the network, nothing can be fetched."""

@dataclass
class IngestReport:
    feeds_checked: int = 0
    feeds_failed: list = field(default_factory=list)
    items_seen: int = 0
    items_new: int = 0
    fetched: list = field(default_factory=list)  # ids stored with access full
    partial: list = field(default_factory=list)  # ids stored with access partial
    unavailable: list = field(default_factory=list) # (id, reason) not stored as article
    duplicates: list = field(default_factory=list) # ids skipped: story already stored from another source
    requests: list = field(default_factory=list)

def _parse_time(stamp: str) -> float | None:
    try:
        return time.mktime(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except (ValueError, OverflowError):
        return None

def _age_days(published: str | None, now: str) -> float | None:
    then = _parse_time(published) if published else None
    current = _parse_time(now)
    if then is None or current is None:
        return None
    return (current - then) / 86400.0

def read_feed(fetcher: Fetcher, source: Source, now: str) -> list[Candidate]:
    """Items of one feed, newest first, deduplicated within the feed by canonical address."""
    response = fetcher.get(source.url, limit=4_000_000, accept="application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.1", purpose="feed")
    if response.status != 200:
        raise FetchError("http", f"feed answered {response.status}", status=response.status)
    parsed = feeds.parse(response.body, base_url=response.url, max_items=MAX_ITEMS_PER_FEED)
    found: list[Candidate] = []
    seen: set[str] = set()
    for item in parsed:
        link = (item.link or "").strip()
        if not link:
            continue
        try:
            address = canonical(link)
            aid = article_id(address)
        except AddressError:
            continue
        if aid in seen:
            continue
        seen.add(aid)
        headline = clip(clean_inline(item.title), 300)
        if not headline:
            continue
        found.append(Candidate(source=source, address=address, id=aid, headline=headline,
                               published_at=item.published, summary=clean_inline(item.summary or "")[:600]))
    found.sort(key=lambda c: (c.published_at or "", c.id), reverse=True)
    return found


def _publisher_of(url: str) -> str:
    from urllib.parse import urlsplit
    host = urlsplit(url).hostname or ""
    return host.lower().removeprefix("www.")

def build_article(source: Source, candidate: Candidate, outcome: Outcome, now: str,
                  alternatives: list | None = None) -> dict:
    """The contract article document for a retrieved item, with source text and no AI text."""
    headline = candidate.headline or outcome.title or candidate.address
    blocks = outcomes_blocks(outcome)
    text_words = sum(words(extract.block_text(block)) for block in blocks)
    opening = _opening(blocks)
    return {
        "id": candidate.id,
        "kind": "primer" if source.role == "explainer" else "news",
        "topic": source.areas[0] if source.areas else PLACEHOLDER_TOPIC,
        "subject": PLACEHOLDER_TOPIC,
        "neighbour_of": None,
        "source": {"name": source.name[:80], "type": source.type},
        "url": candidate.address[:2000],
        "published_at": candidate.published_at,
        "fetched_at": now,
        "read_minutes": max(1, min(180, round(text_words / 220) or 1)),
        "headline_original": headline[:300],
        "opening_lines": opening,
        "access": outcome.access,
        "body": blocks,
        "alternatives": list(alternatives or [])[:coverage.MAX_ALTERNATIVES],
        "deeper": [],
        "prepared": "waiting",
        "ai": None,
        "why": ({"code": "primer", "text": "An explainer for a topic you follow."}
                if source.role == "explainer" else dict(PLACEHOLDER_WHY)),
        "state": {"new": False, "seen": False, "read": False, "kept": False, "kept_at": None, "hidden": False},
    }

def outcomes_blocks(outcome: Outcome) -> list[dict]:
    return [dict(block) for block in outcome.blocks]

def _opening(blocks: list[dict]) -> str | None:
    for block in blocks:
        if block["type"] == "paragraph":
            return clip(block["text"], 600)
    return None

def source_for(url: str) -> Source | None:
    """The registered source whose feed or explainer index has the same host as `url`."""
    from urllib.parse import urlsplit
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    if not host:
        return None
    for source in sources():
        feed_host = (urlsplit(source.url).hostname or "").lower().removeprefix("www.")
        if feed_host == host:
            return source
    return None

class Ingester:
    """Fetch sources and store retrieved articles as `fetched` state.

    Network work runs on the calling thread. Every store read or write goes through
    `store_call`: the service thread runs it in a transaction (the worker thread never opens
    the SQLite connection, and no network wait runs inside a transaction).
    """

    def __init__(self, store, fetcher: Fetcher | None = None, retriever: Retriever | None = None,
                 settings: dict | None = None, sources=None, store_call=None) -> None:
        self.store = store
        self.sources = sources
        self.fetcher = fetcher or Fetcher()
        self.retriever = retriever or Retriever(self.fetcher)
        self.settings = settings if settings is not None else settings_module.read(store)
        self._store_call = store_call

    @property
    def full_text_enabled(self) -> bool:
        advanced = self.settings.get("advanced", {})
        return bool(advanced.get("full_text_retrieval", True))

    def _store(self, func):
        if self._store_call is not None:
            return self._store_call(func)
        return func()

    def is_stored(self, aid: str) -> bool:
        """True when the article is stored in the article table."""
        return self.store.db.execute("select 1 from article where id = ?", (aid,)).fetchone() is not None

    def _stored(self, aid: str) -> bool:
        return self._store(lambda: articles.find(self.store, aid) is not None or self.is_stored(aid)
                           or articles.is_hidden(self.store, aid))

    def _put(self, doc: dict, now: str) -> None:
        self._store(lambda: articles.put(self.store, doc, now))

    def _duplicate_story(self, candidate: Candidate) -> bool:
        """True when a full article of another source with the same story is already stored."""
        def check() -> bool:
            rows = self.store.db.execute(
                "select id, source_name, headline_original from article where access = 'full'").fetchall()
            for row in rows:
                if row["id"] == candidate.id or row["source_name"] == candidate.source.name:
                    continue
                if coverage.same_story(row["headline_original"], candidate.headline):
                    return True
            return False
        return self._store(check)

    def _index_links(self, source: Source) -> list:
        """Fetch one explainer index page and parse its explainer links (bounded, robots)."""
        robots = getattr(self.retriever, "robots", None)
        if robots is None:
            from .robots import Robots
            robots = Robots(self.fetcher)
        if not robots.allowed(source.url):
            raise FetchError("robots", "explainer index disallowed by robots.txt")
        response = self.fetcher.get(source.url, purpose="explainer_index",
                                    accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.1")
        if response.status != 200:
            raise FetchError("http", f"explainer index answered {response.status}", status=response.status)
        markup = response.body.decode("utf-8", errors="replace")
        return explainers.parse_index(markup, response.url)

    def _alternatives(self, candidate: Candidate, candidates: list | None) -> list[dict]:
        """Readable coverage of this story from stored articles and harvested candidates."""
        try:
            return self._store(lambda: coverage.readable_alternatives(
                self.store, candidate.source, candidate.headline,
                exclude_id=candidate.id, candidates=candidates))
        except Exception:
            return []

    def run(self, now: str, source_ids: list[str] | None = None, *, limit: int | None = None) -> IngestReport:
        """One ingest pass. Only new items are fetched; stored articles are left alone."""
        report = IngestReport()
        listed = self.sources() if self.sources is not None else sources()
        chosen = [s for s in listed if s.role == "feed" and (source_ids is None or s.id in source_ids)]
        candidates: dict[str, Candidate] = {}
        offline = 0
        attempted = 0
        for source in chosen:
            report.feeds_checked += 1
            try:
                items = read_feed(self.fetcher, source, now)
            except (FetchError, feeds.FeedError) as error:
                report.feeds_failed.append({"source": source.id, "reason": getattr(error, "kind", "malformed")})
                attempted += 1
                if getattr(error, "kind", None) == "offline" and offline + 1 == attempted:
                    offline += 1
                    if offline >= OFFLINE_FEEDS:
                        raise Offline() from error
                continue
            attempted += 1
            for item in items:
                report.items_seen += 1
                age = _age_days(item.published_at, now)
                if age is not None and age > MAX_ITEM_AGE_DAYS:
                    continue
                if age is not None and age < -FUTURE_DAYS:
                    continue # dated in the future by more than FUTURE_DAYS: a broken clock or feed
                if item.id in candidates:
                    continue # the same address in another feed: the first source keeps it
                if any(c.source.id != item.source.id and coverage.same_story(c.headline, item.headline)
                       for c in candidates.values()):
                    continue # the same story carried by another feed: the first source keeps it
                candidates[item.id] = item
        all_candidates = list(candidates.values())
        # Explainer indexes: fetch each verified index page, then its linked explainer pages.
        explainer_candidates: list[Candidate] = []
        for source in (s for s in listed if s.role == "explainer" and (source_ids is None or s.id in source_ids)):
            try:
                links = self._index_links(source)
            except (FetchError, feeds.FeedError):
                report.feeds_failed.append({"source": source.id, "reason": "malformed"})
                continue
            report.feeds_checked += 1
            for link in links:
                try:
                    address = canonical(link.url)
                    aid = article_id(address)
                except AddressError:
                    continue
                headline = clip(clean_inline(link.title), 300)
                explainer_candidates.append(Candidate(
                    source=source, address=address, id=aid, headline=headline or address,
                    published_at=None, summary=""))
        for candidate in explainer_candidates:
            aid = candidate.id
            if self._stored(aid):
                continue
            if limit is not None and len(report.fetched) + len(report.partial) + len(report.unavailable) >= limit:
                break
            outcome = self.retriever.fetch_article(candidate.address, source_id=candidate.source.id,
                                                   full_text_retrieval=self.full_text_enabled)
            if outcome.access == "none":
                report.unavailable.append((aid, outcome.reason))
                continue
            doc = build_article(candidate.source, candidate, outcome, now)
            self._put(doc, now)
            if outcome.access == "full":
                report.fetched.append(aid)
            else:
                report.partial.append(aid)
        for aid, candidate in candidates.items():
            if self._stored(aid):
                continue
            report.items_new += 1
            if limit is not None and len(report.fetched) + len(report.partial) + len(report.unavailable) >= limit:
                break
            outcome = self.retriever.fetch_article(candidate.address, source_id=candidate.source.id,
                                                   full_text_retrieval=self.full_text_enabled)
            alternatives = self._alternatives(candidate, all_candidates) if (
                outcome.access != "full" or candidate.source.role == "explainer") else []
            if outcome.access == "none":
                report.unavailable.append((aid, outcome.reason))
                continue
            if outcome.access == "full" and self._duplicate_story(candidate):
                report.duplicates.append(aid)
                continue # another source's full article of the same story is already saved
            doc = build_article(candidate.source, candidate, outcome, now, alternatives)
            self._put(doc, now)
            if outcome.access == "full":
                report.fetched.append(aid)
            else:
                report.partial.append(aid)
        self._store(lambda: coverage.refresh_stored(self.store))
        report.requests = list(getattr(self.fetcher, "record", []))
        return report
