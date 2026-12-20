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
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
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
# One pass is bounded: feeds and index pages are read in parallel, and no stage waits past
# the pass budget. Work still incomplete when the budget ends is reported, never hidden.
INGEST_BUDGET = 75.0
INGEST_WORKERS = 6
INGEST_FEED_TIMEOUT = 10.0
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
    timed_out: bool = False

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

def read_feed(fetcher: Fetcher, source: Source, now: str, timeout: float | None = None) -> list[Candidate]:
    """Items of one feed, newest first, deduplicated within the feed by canonical address."""
    response = fetcher.get(source.url, limit=4_000_000, accept="application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.1", purpose="feed", timeout=timeout)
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
                 settings: dict | None = None, sources=None, store_call=None,
                 budget: float | None = None, workers: int | None = None) -> None:
        self.store = store
        self.sources = sources
        self.fetcher = fetcher or Fetcher()
        self.retriever = retriever or Retriever(self.fetcher)
        self.settings = settings if settings is not None else settings_module.read(store)
        self._store_call = store_call
        self.budget = INGEST_BUDGET if budget is None else max(0.0, float(budget))
        self.workers = INGEST_WORKERS if workers is None else max(1, int(workers))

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

    def _parallel(self, functions: list, deadline: float) -> list:
        """Run callables concurrently, returning (ok, value) or None when the deadline ends.

        A callable is never run on the store thread. Work still running at the deadline is
        abandoned (its result is None); the caller reports the timeout instead of hiding it.
        """
        if not functions:
            return []
        if time.monotonic() >= deadline:
            return [None] * len(functions)

        def invoke(func):
            try:
                return (True, func())
            except BaseException as error: # re-raised on the caller thread
                return (False, error)

        pool = ThreadPoolExecutor(max_workers=min(self.workers, len(functions)),
                                  thread_name_prefix="sill-ingest")
        futures = [pool.submit(invoke, func) for func in functions]
        pending = set(futures)
        try:
            while pending:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                _, pending = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        results = []
        for future in futures:
            if not future.done() or future.cancelled():
                results.append(None)
                continue
            try:
                results.append(future.result(timeout=0))
            except BaseException as error:
                results.append((False, error))
        return results

    def _stored_ids(self, ids: list[str]) -> set[str]:
        """Stored-or-hidden article ids, queried in one service-thread transaction."""
        if not ids:
            return set()

        def read() -> set[str]:
            found: set[str] = set()
            unique = list(dict.fromkeys(ids))
            for start in range(0, len(unique), 400):
                chunk = unique[start:start + 400]
                marks = ",".join("?" for _ in chunk)
                for row in self.store.db.execute(
                        "select id from article where id in (" + marks + ")", chunk):
                    found.add(row[0])
                for row in self.store.db.execute(
                        "select article_id from hidden where article_id in (" + marks + ")", chunk):
                    found.add(row[0])
            return found

        return self._store(read)

    def _process_candidates(self, candidates: list[Candidate], report: IngestReport, now: str,
                            deadline: float, limit: int | None, *, explainer: bool,
                            alternatives_pool: list | None = None) -> None:
        """Fetch new candidates in parallel batches and store what came back usable."""
        stored = self._stored_ids([candidate.id for candidate in candidates])
        index = 0
        while index < len(candidates):
            if time.monotonic() >= deadline:
                report.timed_out = True
                break
            count = len(report.fetched) + len(report.partial) + len(report.unavailable)
            if limit is not None and count >= limit:
                break
            width = self.workers
            if limit is not None:
                width = min(width, max(1, limit - count))
            pending: list[Candidate] = []
            while index < len(candidates) and len(pending) < width:
                candidate = candidates[index]
                index += 1
                if candidate.id in stored:
                    continue
                if not explainer:
                    report.items_new += 1
                if limit is not None and count + len(pending) >= limit:
                    break
                pending.append(candidate)
            if not pending:
                if index >= len(candidates):
                    break
                continue
            results = self._parallel([
                (lambda c=candidate: self.retriever.fetch_article(
                    c.address, source_id=c.source.id,
                    full_text_retrieval=self.full_text_enabled))
                for candidate in pending], deadline)
            if all(result is None for result in results):
                report.timed_out = True
                break
            for candidate, result in zip(pending, results):
                if result is None:
                    report.timed_out = True
                    continue
                ok, value = result
                if not ok:
                    raise value
                aid = candidate.id
                if aid in stored:
                    continue # another candidate in this batch already stored it
                outcome = value
                if outcome.access == "none":
                    report.unavailable.append((aid, outcome.reason))
                    continue
                if not explainer and outcome.access == "full" and self._duplicate_story(candidate):
                    report.duplicates.append(aid)
                    continue # another source's full article of the same story is already saved
                alternatives = []
                if not explainer and (outcome.access != "full"
                                      or candidate.source.role == "explainer"):
                    alternatives = self._alternatives(candidate, alternatives_pool)
                doc = build_article(candidate.source, candidate, outcome, now, alternatives)
                self._put(doc, now)
                stored.add(aid)
                if outcome.access == "full":
                    report.fetched.append(aid)
                else:
                    report.partial.append(aid)

    def run(self, now: str, source_ids: list[str] | None = None, *, limit: int | None = None) -> IngestReport:
        """One ingest pass. Only new items are fetched; stored articles are left alone."""
        report = IngestReport()
        deadline = time.monotonic() + self.budget
        listed = self.sources() if self.sources is not None else sources()
        chosen = [s for s in listed if s.role == "feed" and (source_ids is None or s.id in source_ids)]
        candidates: dict[str, Candidate] = {}
        feed_results = self._parallel([
            (lambda s=source: read_feed(self.fetcher, s, now, timeout=INGEST_FEED_TIMEOUT))
            for source in chosen], deadline)
        unexpected = None
        for source, result in zip(chosen, feed_results):
            if result is None:
                report.timed_out = True
                report.feeds_failed.append({"source": source.id, "reason": "time_budget"})
                continue
            report.feeds_checked += 1
            ok, value = result
            if not ok:
                if isinstance(value, (FetchError, feeds.FeedError)):
                    kind = getattr(value, "kind", None) or "malformed"
                    report.feeds_failed.append({"source": source.id, "reason": kind})
                else:
                    unexpected = unexpected or value
                continue
            for item in value:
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
        if unexpected is not None:
            raise unexpected
        leading = feed_results[:OFFLINE_FEEDS]
        if len(chosen) >= OFFLINE_FEEDS and len(leading) == OFFLINE_FEEDS and all(
                result is not None and not result[0] and isinstance(result[1], FetchError)
                and result[1].kind == "offline" for result in leading):
            raise Offline() from leading[0][1]
        all_candidates = list(candidates.values())

        # Explainer indexes: fetch each verified index page, then its linked explainer pages.
        index_sources = [s for s in listed if s.role == "explainer"
                         and (source_ids is None or s.id in source_ids)]
        index_results = self._parallel([
            (lambda s=source: self._index_links(s)) for source in index_sources], deadline)
        explainer_candidates: list[Candidate] = []
        explainer_seen: set[str] = set()
        for source, result in zip(index_sources, index_results):
            if result is None:
                report.timed_out = True
                report.feeds_failed.append({"source": source.id, "reason": "time_budget"})
                continue
            ok, value = result
            if not ok:
                error = value
                reason = (getattr(error, "kind", None)
                          if isinstance(error, (FetchError, feeds.FeedError)) else "malformed")
                report.feeds_failed.append({"source": source.id, "reason": reason or "malformed"})
                continue
            report.feeds_checked += 1
            for link in value:
                try:
                    address = canonical(link.url)
                    aid = article_id(address)
                except AddressError:
                    continue
                if aid in explainer_seen:
                    continue
                explainer_seen.add(aid)
                headline = clip(clean_inline(link.title), 300)
                explainer_candidates.append(Candidate(
                    source=source, address=address, id=aid, headline=headline or address,
                    published_at=None, summary=""))

        self._process_candidates(explainer_candidates, report, now, deadline, limit,
                                 explainer=True)
        self._process_candidates(all_candidates, report, now, deadline, limit,
                                 explainer=False, alternatives_pool=all_candidates)
        self._store(lambda: coverage.refresh_stored(self.store))
        report.requests = (self.fetcher.requests()
                           if hasattr(self.fetcher, "requests") else list(getattr(self.fetcher, "record", [])))
        return report
