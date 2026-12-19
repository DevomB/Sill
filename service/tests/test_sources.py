"""Source pipeline tests on local fixtures: feeds, robots, retrieval, provider and ingest.

No live network, model or GNOME call is made. Every request goes through a `FakeTransport` that
answers from a table of addresses; a request to an address not in the table is a simulated outage.
"""

from __future__ import annotations

import gzip
import io
import json
import time
import unittest
import urllib.error

from support import NOW, StoreCase, problems

from sill import addresses, articles, coverage, extract, feeds, http, ingest, retrieval, settings, source_registry as registry
from sill.http import FetchError

PARA = (
    "The Federal Reserve cut its policy rate by a quarter point on Wednesday, citing slower inflation "
    "and a cooling labour market, and signalled that further moves would depend on incoming data "
    "over the coming months. Officials said the decision was supported by most participants."
)

def page(title: str, paragraphs: list[str], *, extra: str = "", ld_free: bool | None = None) -> str:
    blocks = "".join(f"<p>{p}</p>" for p in paragraphs)
    ld = ""
    if ld_free is not None:
        import json
        ld = f'<script type="application/ld+json">{json.dumps({"@type": "NewsArticle", "isAccessibleForFree": ld_free})}</script>'
    return f"<html><head><title>{title}</title>{ld}</head><body><nav>Home World Business</nav><article><h1>{title}</h1>{blocks}{extra}</article><footer>Copyright</footer></body></html>"

def response(url: str, body, status: int = 200, headers: dict | None = None) -> tuple:
    if isinstance(body, str):
        body = body.encode("utf-8")
    return (status, url, {"content-type": "text/html; charset=utf-8", **(headers or {})}, body)

class FakeTransport:
    """Answers from a table; a missing address is a connection failure, `timeout` a timeout."""

    def __init__(self, table: dict) -> None:
        self.table = table
        self.calls: list[str] = []

    def __call__(self, url, headers, timeout, limit, on_hop):
        self.calls.append(url)
        answer = self.table.get(url)
        if answer is None:
            raise urllib.error.URLError("offline fixture")
        if answer == "timeout":
            raise TimeoutError("timed out")
        if callable(answer):
            answer = answer(url, headers)
        if isinstance(answer, FetchError):
            raise answer
        return answer

def rss(items: list[tuple[str, str, str]]) -> str:
    body = "".join(
        f"<item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate><description>{title}</description></item>"
        for title, link, date in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>Feed</title>{body}</channel></rss>'

class AddressTests(unittest.TestCase):
    def test_canonical_strips_tracking_and_normalizes(self):
        a = addresses.canonical("HTTPS://www.Example.com:443/a//b/../c/?utm_source=x&b=2&a=1&fbclid=z#frag")
        self.assertEqual(a, "https://example.com/a/c?a=1&b=2")
        self.assertEqual(addresses.canonical("http://example.com/"), "http://example.com/")
        self.assertEqual(addresses.canonical("http://example.com:80"), "http://example.com/")
        self.assertEqual(addresses.canonical("https://example.com/Path/"), "https://example.com/Path")

    def test_id_derived_from_canonical_address(self):
        one = addresses.article_id("https://example.com/news/story?utm_campaign=abc")
        two = addresses.article_id("https://www.example.com/news/story/")
        self.assertEqual(one, two)
        self.assertRegex(one, r"^a_[0-9a-z]{6,40}$")

    def test_refuses_non_http_and_credentials_are_dropped(self):
        with self.assertRaises(addresses.AddressError):
            addresses.canonical("file:///etc/passwd")
        with self.assertRaises(addresses.AddressError):
            addresses.canonical("javascript:alert(1)")
        self.assertEqual(addresses.canonical("https://user:secret@example.com/x"), "https://example.com/x")

class RegistryTests(unittest.TestCase):
    def test_only_verified_sources_ship(self):
        all_sources = registry.sources()
        self.assertEqual(len([s for s in all_sources if s.role == "feed"]), len(registry._load("starter-sources.json").get("proposed", [])))
        indexes = [e for e in registry._load("explainers.json").get("indexes", []) if e.get("index_status") == 200 and e.get("explainer_links", 0) >= 1]
        self.assertEqual(len([s for s in all_sources if s.role == "explainer"]), len(indexes))
        for source in all_sources:
            self.assertIn(source.type, ("news", "primary", "research", "opinion"))
            self.assertTrue(source.url.startswith("https://"))
        ids = [s.id for s in all_sources]
        self.assertEqual(len(ids), len(set(ids)))
        starter = registry._load("starter-sources.json")
        left_out = {entry.get("feed") for entry in starter.get("reachable_but_left_out", [])}
        self.assertFalse(left_out & {s.url for s in all_sources})
        for source in all_sources:
            self.assertTrue(source.name)

class FeedTests(unittest.TestCase):
    def test_rss_and_atom_parse(self):
        items = feeds.parse(rss([("First story", "https://example.com/a", "Wed, 18 Nov 2026 10:00:00 GMT")]).encode())
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "First story")
        self.assertEqual(items[0].published, "2026-11-18T10:00:00Z")
        atom = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>A</title>
        <entry><title>Atom story</title><link rel="alternate" href="https://example.com/b"/><published>2026-11-18T10:00:00Z</published><summary>Lead</summary></entry></feed>"""
        items = feeds.parse(atom.encode())
        self.assertEqual(items[0].link, "https://example.com/b")
        self.assertEqual(items[0].published, "2026-11-18T10:00:00Z")

    def test_malformed_and_dtd_are_refused(self):
        for raw in (b"", b"not xml at all", b"<rss><channel>", b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x "y">]><rss/>',
                    b"<html><body/></html>"):
            with self.assertRaises(feeds.FeedError):
                feeds.parse(raw)

    def test_rss1_rdf_parses(self):
        rdf = """<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/">
        <channel><title>C</title></channel><item><title>RDF item</title><link>https://example.com/rdf</link><dc:date xmlns:dc="http://purl.org/dc/elements/1.1/">2026-11-18T10:00:00Z</dc:date></item></rdf:RDF>"""
        items = feeds.parse(rdf.encode())
        self.assertEqual(items[0].link, "https://example.com/rdf")

class ExtractTests(unittest.TestCase):
    def test_blocks_marks_nfc_and_control_characters(self):
        html = page("Rates cut", [
            'The Fed cut rates by a <em>quarter</em> <strong>point</strong>, <a href="/more">saying</a> caf\u00e9 na\u00efve\x07 badly.',
            "Second paragraph about the outlook for inflation and jobs in the year ahead.",
        ], extra="<blockquote><p>We are patient.</p></blockquote>")
        result = extract.extract(html, url="https://example.com/news/x")
        blocks = result["blocks"]
        types = [b["type"] for b in blocks]
        self.assertEqual(types, ["heading", "paragraph", "paragraph", "quote"])
        para = blocks[1]
        self.assertIn("caf\u00e9 na\u00efve badly.", para["text"])
        self.assertNotIn("\x07", para["text"])
        self.assertEqual([p for b in blocks for p in problems(b, "article.json#/$defs/block")], [])
        kinds = {(m["type"], tuple(m["span"])) for m in para["marks"]}
        self.assertIn(("em", (para["text"].index("quarter"), para["text"].index("quarter") + 7)), kinds)
        link = [m for m in para["marks"] if m["type"] == "link"][0]
        self.assertEqual(link["href"], "https://example.com/more")

    def test_marks_stay_on_cluster_boundaries_after_nfc(self):
        text = "e\u0301col\u0300e"  # decomposed: e + combining acute
        html = f"<article><p><em>{text}</em> plain text here to keep the block useful.</p></article>"
        result = extract.extract(html)
        para = result["blocks"][0]
        self.assertEqual(para["text"], "\u00e9col\u0300e plain text here to keep the block useful.")
        for mark in para.get("marks", []):
            self.assertEqual(problems([mark], "article.json#/$defs/marks"), [])

    def test_block_page_detection_and_rejection(self):
        challenge = "<html><head><title>Just a moment...</title></head><body><div id='cf-challenge'>Checking if the site connection is secure</div>"
        self.assertTrue(extract.is_block_page(200, challenge))
        self.assertTrue(extract.is_block_page(403, "<html><body>Forbidden</body></html>"))
        self.assertFalse(extract.is_block_page(200, page("Rates cut", [PARA])))

class RetrievalTests(StoreCase):
    def make(self, table: dict, provider=None, **kwargs):
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=provider, **kwargs)
        return transport, fetcher, retriever

    def test_direct_full_with_robots(self):
        url = "https://example.com/story"
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
                 url: response(url, page("Rates cut", [PARA, PARA, PARA, PARA]))}
        transport, fetcher, retriever = self.make(table)
        outcome = retriever.fetch_article(url, full_text_retrieval=True)
        self.assertEqual(outcome.access, "full")
        self.assertEqual(outcome.route, "direct")
        ua = [entry for entry in fetcher.record if entry["purpose"] == "article"]
        self.assertEqual(len(ua), 1)

    def test_request_says_honestly_what_sill_is(self):
        seen = {}

        def answer(url, headers):
            seen.update(headers)
            return response(url, page("T", [PARA]))

        transport, fetcher, retriever = self.make({"https://example.com/story": answer})
        fetcher.get("https://example.com/story")
        self.assertIn("Sill", seen["User-Agent"])
        self.assertNotIn("Mozilla", seen["User-Agent"])
        self.assertNotIn("Chrome", seen["User-Agent"])

    def test_robots_disallow_skips_direct(self):
        url = "https://example.com/private"
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "User-agent: *\nDisallow: /private", headers={"content-type": "text/plain"}),
                 url: response(url, page("T", [PARA] * 4))}
        transport, fetcher, retriever = self.make(table)
        outcome = retriever.fetch_article(url, full_text_retrieval=False)
        self.assertEqual(outcome.access, "none")
        self.assertNotIn(url, transport.calls)

    def test_timeout_and_offline_are_unavailable(self):
        url = "https://example.com/story"
        for answer, kind in (("timeout", "timeout"), (None, "offline")):
            table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"})}
            if answer is not None:
                table[url] = answer
            transport, fetcher, retriever = self.make(table)
            outcome = retriever.fetch_article(url, full_text_retrieval=False)
            self.assertEqual(outcome.access, "none")
            self.assertEqual(outcome.attempts[0]["reason"], kind)

    def test_feed_is_not_blocked_by_robots(self):
        feed_url = "https://feeds.example.com/rss.xml"
        table = {"https://feeds.example.com/robots.txt": response("https://feeds.example.com/robots.txt", "User-agent: *\nDisallow: /", headers={"content-type": "text/plain"}),
                 feed_url: response(feed_url, rss([("Story", "https://example.com/a", "Wed, 18 Nov 2026 10:00:00 GMT")]))}
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        source = registry.Source(id="x", name="X", type="news", kind="news", label="News", areas=("macro",), url=feed_url, role="feed")
        items = ingest.read_feed(fetcher, source, NOW)
        self.assertEqual(len(items), 1)
        self.assertEqual(transport.calls, [feed_url])

    def test_declared_not_free_page_is_partial(self):
        url = "https://example.com/paywalled"
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
                 url: response(url, page("Paywalled", [PARA, PARA], ld_free=False))}
        transport, fetcher, retriever = self.make(table)
        outcome = retriever.fetch_article(url, full_text_retrieval=False)
        self.assertEqual(outcome.access, "partial")
        self.assertEqual(outcome.reason, "declared_not_free")

    def test_oversized_and_block_page_direct(self):
        url = "https://example.com/huge"
        big = "x" * (http.PAGE_MAX + 10)
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
                 url: response(url, big)}
        transport, fetcher, retriever = self.make(table)
        outcome = retriever.fetch_article(url, full_text_retrieval=False)
        self.assertEqual(outcome.access, "none")
        self.assertEqual(outcome.attempts[0]["reason"], "too_large")

        block_url = "https://example.com/blocked"
        table2 = {"https://example.com/robots.txt": table["https://example.com/robots.txt"],
                  block_url: response(block_url, "<html><title>Attention Required! | Cloudflare</title><body>Access denied</body></html>", status=200)}
        transport, fetcher, retriever = self.make(table2)
        outcome = retriever.fetch_article(block_url, full_text_retrieval=False)
        self.assertEqual(outcome.access, "none")
        self.assertEqual(outcome.attempts[0]["reason"], "block_page")

class ProviderTests(StoreCase):
    class FakeProvider:
        name = "fake"

        def __init__(self, answer):
            self.answer = answer
            self.calls: list[str] = []

        def fetch(self, address, fetcher):
            self.calls.append(address)
            if isinstance(self.answer, Exception):
                raise self.answer
            answer = self.answer(address) if callable(self.answer) else self.answer
            if isinstance(answer, http.HttpResponse):
                return answer
            status, url, headers, body = answer
            return http.HttpResponse(status=status, url=url, headers={k.lower(): v for k, v in headers.items()}, body=body)

    def setup_tables(self, direct_body, direct_status=200, provider_body=None):
        url = "https://example.com/story"
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
                 url: response(url, direct_body, status=direct_status)}
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        provider = self.FakeProvider(None if provider_body is None else provider_body)
        retriever = retrieval.Retriever(fetcher, provider=provider)
        return url, transport, fetcher, retriever, provider

    def test_wallhop_tried_automatically_after_direct_fails(self):
        url, transport, fetcher, retriever, provider = self.setup_tables("<html><title>Access denied</title></html>", 403,
                                                                         response("https://wallhop.io/raw/x", page("Story", [PARA] * 5)))
        outcome = retriever.fetch_article(url, full_text_retrieval=True)
        self.assertEqual(outcome.access, "full")
        self.assertEqual(outcome.route, "fake")
        self.assertEqual(provider.calls, [url])

    def test_switch_off_does_not_call_provider(self):
        url, transport, fetcher, retriever, provider = self.setup_tables("<html><title>Access denied</title></html>", 403,
                                                                         response("https://wallhop.io/raw/x", page("Story", [PARA] * 5)))
        outcome = retriever.fetch_article(url, full_text_retrieval=False)
        self.assertEqual(outcome.access, "none")
        self.assertEqual(provider.calls, [])

    def test_provider_block_page_is_rejected(self):
        url, transport, fetcher, retriever, provider = self.setup_tables("<html>403</html>", 403,
                                                                         response("https://wallhop.io/raw/x", "<html><title>Just a moment...</title>cf-challenge</html>", 200))
        outcome = retriever.fetch_article(url, full_text_retrieval=True)
        self.assertEqual(outcome.access, "none")
        self.assertEqual(outcome.blocks, [])
        self.assertEqual(outcome.attempts[-1]["outcome"], "rejected")

    def test_provider_outage_is_unavailable(self):
        url, transport, fetcher, retriever, provider = self.setup_tables("<html>403</html>", 403, FetchError("offline", "down"))
        outcome = retriever.fetch_article(url, full_text_retrieval=True)
        self.assertEqual(outcome.access, "none")
        self.assertEqual(outcome.attempts[-1]["reason"], "offline")

    def test_wallhop_address_is_raw_path(self):
        self.assertEqual(retrieval.WallhopProvider().address("https://example.com/a?b=1"), "https://wallhop.io/raw/https://example.com/a?b=1")

    def test_partial_direct_triggers_provider(self):
        url, transport, fetcher, retriever, provider = self.setup_tables(page("Pay", [PARA, PARA], ld_free=False), 200,
                                                                         response("https://wallhop.io/raw/x", page("Pay", [PARA] * 5)))
        outcome = retriever.fetch_article(url, full_text_retrieval=True)
        self.assertEqual(outcome.access, "full")
        self.assertEqual(provider.calls, [url])

class IngestTests(StoreCase):
    def build(self, feed_items, pages, *, provider_pages=None):
        table = {}
        for url, body in pages.items():
            table[url] = response(url, body)
        feed_url = "https://example.com/feed.xml"
        table[feed_url] = response(feed_url, rss(feed_items))
        table["https://example.com/robots.txt"] = response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"})
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        provider = ProviderTests.FakeProvider(None)
        if provider_pages is not None:
            provider.answer = lambda address: response("https://wallhop.io/raw/x", provider_pages)
        retriever = retrieval.Retriever(fetcher, provider=provider)
        source = registry.Source(id="fixture", name="Fixture News", type="news", kind="news", label="News", areas=("macro",), url=feed_url, role="feed")
        ingester = ingest.Ingester(self.store, fetcher, retriever, settings=settings.read(self.store))
        return source, fetcher, ingester

    def run_one(self, table_pages, items, *, provider_pages=None):
        feed_url = "https://example.com/feed.xml"
        table = {feed_url: response(feed_url, rss(items)),
                 "https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"})}
        for url, body in table_pages.items():
            table[url] = response(url, body)
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        provider = ProviderTests.FakeProvider(None if provider_pages is None else (lambda address: response("https://wallhop.io/raw/x", provider_pages)))
        retriever = retrieval.Retriever(fetcher, provider=provider)
        ingester = ingest.Ingester(self.store, fetcher, retriever, settings={"advanced": {"full_text_retrieval": True}})
        candidates = ingest.read_feed(fetcher, self.source(), NOW)
        return transport, fetcher, retriever, provider, candidates

    def source(self):
        return registry.Source(id="fixture", name="Fixture News", type="news", kind="news", label="News", areas=("macro",), url="https://example.com/feed.xml", role="feed")

    def ingest_candidates(self, candidates, retriever, *, full_text=True):
        doc = None
        for candidate in candidates:
            if articles.find(self.store, candidate.id) is not None or articles.is_hidden(self.store, candidate.id):
                continue
            outcome = retriever.fetch_article(candidate.address, source_id=candidate.source.id, full_text_retrieval=full_text)
            if outcome.access == "none":
                continue
            doc = ingest.build_article(candidate.source, candidate, outcome, NOW)
            self.assertEqual(problems(doc, "article.json"), [], problems(doc, "article.json"))
            articles.put(self.store, doc, NOW)
            return doc
        return doc

    def test_fetched_article_is_schema_valid_and_persisted(self):
        url = "https://example.com/story"
        date = "Wed, 18 Nov 2026 10:00:00 GMT"
        pages = {url: page("Rates cut", [PARA] * 5)}
        transport, fetcher, retriever, provider, candidates = self.run_one(pages, [("Rates cut", url, date)])
        self.assertEqual(len(candidates), 1)
        doc = self.ingest_candidates(candidates, retriever)
        self.assertIsNotNone(doc)
        self.assertEqual(doc["access"], "full")
        self.assertEqual(articles.document(self.store, articles.need(self.store, doc["id"]))["source"], {"name": "Fixture News", "type": "news"})
        # dedup: same article with tracking parameters is the same address
        again = ingest.read_feed(fetcher, self.source(), NOW)
        self.assertEqual(again[0].id, candidates[0].id)

    def test_kept_hidden_and_read_records_survive_refetch(self):
        url = "https://example.com/story"
        date = "Wed, 18 Nov 2026 10:00:00 GMT"
        pages = {url: page("Rates cut", [PARA] * 5)}
        transport, fetcher, retriever, provider, candidates = self.run_one(pages, [("Rates cut", url, date)])
        doc = self.ingest_candidates(candidates, retriever)
        aid = doc["id"]
        articles.set_state(self.store, aid, kept=True, hidden=False, now=NOW)
        articles.reading(self.store, aid, reached_end=True, now=NOW)
        # a later ingest pass does not touch the stored article
        candidates2 = ingest.read_feed(fetcher, self.source(), NOW)
        self.assertIsNone(self.ingest_candidates(candidates2, retriever))
        # a re-fetch never replaces the stored document or touches the user's records
        row = articles.find(self.store, aid)
        self.assertIsNotNone(row["kept_at"])
        self.assertTrue(articles.is_read(self.store, aid))
        # hiding survives removal and re-put
        articles.set_state(self.store, aid, kept=False, hidden=True, now=NOW)
        articles.remove(self.store, row["n"])
        articles.put(self.store, doc, NOW)
        self.assertTrue(articles.is_hidden(self.store, aid))

    def test_wallhop_after_direct_failure_and_no_block_page_stored(self):
        url = "https://example.com/wall"
        date = "Wed, 18 Nov 2026 10:00:00 GMT"
        pages = {url: "<html><title>Access denied</title></html>"}
        transport, fetcher, retriever, provider, candidates = self.run_one(pages, [("Story", url, date)], provider_pages=page("Story", [PARA, PARA, PARA, PARA, PARA]))
        doc = self.ingest_candidates(candidates, retriever)
        self.assertEqual(doc["access"], "full")
        self.assertEqual(provider.calls, [url])

        pages = {url: "<html><title>Access denied</title></html>"}
        transport, fetcher, retriever, provider, candidates = self.run_one(pages, [("Story", url, date)], provider_pages="<html><title>Just a moment...</title>cf-challenge</html>")
        doc = self.ingest_candidates(candidates, retriever)
        self.assertIsNone(doc)

    def test_malformed_feed_is_reported_not_fatal(self):
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", ""),
                 "https://example.com/feed.xml": response("https://example.com/feed.xml", "<rss><channel><item>")}
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        with self.assertRaises(feeds.FeedError):
            ingest.read_feed(fetcher, self.source(), NOW)

class AlternativesTests(StoreCase):
    def test_partial_article_carries_readable_coverage_alternative(self):
        feed = "https://example.com/feed.xml"
        story = "https://example.com/story"
        other = "https://other.example/same-story"
        source = registry.Source(id="fixture", name="Fixture News", type="news", kind="news", label="News",
                                 areas=("macro",), url=feed, role="feed", direct_access="full")
        other_source = registry.Source(id="other", name="Other Wire", type="news", kind="news", label="News",
                                       areas=("macro",), url="https://other.example/feed.xml", role="feed", direct_access="full")
        table = {
            "https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
            "https://other.example/robots.txt": response("https://other.example/robots.txt", "", headers={"content-type": "text/plain"}),
            "https://other.example/feed.xml": response("https://other.example/feed.xml", rss([
                ("Rates cut at the bank again", other, "Wed, 18 Nov 2026 10:00:00 GMT"),
            ])),
            feed: response(feed, rss([
                ("Rates cut at the bank", story, "Wed, 18 Nov 2026 10:00:00 GMT"),
            ])),
            story: response(story, page("Rates cut at the bank", ["A " * 200] * 5)),
            other: response(other, page("Rates cut at the bank again", ["A " * 200] * 5)),
        }
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        # Only the other source is read first: its same-story article is stored as a full article.
        ingester = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (other_source,),
                                   settings={"advanced": {"full_text_retrieval": False}})
        other_report = ingester.run(NOW)
        self.assertEqual(other_report.fetched, [addresses.article_id(other)])
        # A partial page for the first story (declared not free) must still carry coverage.
        table[story] = response(story, page("Rates cut at the bank", ["A " * 200] * 5, ld_free=False))
        ingester = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source,),
                                   settings={"advanced": {"full_text_retrieval": False}})
        report = ingester.run(NOW)
        story_id = addresses.article_id(story)
        self.assertEqual(report.partial, [story_id])
        alts = json.loads(self.store.db.execute(
            "select alternatives from article where id = ?", (story_id,)).fetchone()[0])
        self.assertTrue(any(alt["url"] == other and alt["article_id"] == addresses.article_id(other) for alt in alts), alts)

class ExplainerTests(StoreCase):
    def test_index_links_become_primer_articles_with_null_date(self):
        index_url = "https://example.org/explainers"
        link = "https://example.org/explainers/what-is-inflation"
        index_html = f'<html><body><nav><a href="/">Home</a></nav><a href="/explainers/what-is-inflation">What is inflation?</a><a href="https://other.example/explainers/x">elsewhere</a></body></html>'
        table = {
            "https://example.org/robots.txt": response("https://example.org/robots.txt", "", headers={"content-type": "text/plain"}),
            index_url: response(index_url, index_html),
            link: response(link, page("What is inflation?", ["A " * 200] * 5)),
        }
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        source = registry.Source(id="ex-explainers", name="Example Explainers", type="primary", kind="primary",
                                 label="Primary source", areas=("macro",), url=index_url, role="explainer")
        ingester = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source,),
                                   settings={"advanced": {"full_text_retrieval": False}})
        report = ingester.run(NOW)
        aid = addresses.article_id(link)
        self.assertEqual(report.fetched, [aid])
        row = self.store.db.execute(
            "select kind, published_at, why_code, source_type from article where id = ?", (aid,)).fetchone()
        self.assertEqual(row["kind"], "primer")
        self.assertIsNone(row["published_at"])
        self.assertEqual(row["why_code"], "primer")
        self.assertEqual(row["source_type"], "primary")

    def test_index_page_is_not_fetched_when_robots_disallows_it(self):
        index_url = "https://example.org/explainers"
        table = {
            "https://example.org/robots.txt": response("https://example.org/robots.txt", "User-agent: *\nDisallow: /explainers",
                                                       headers={"content-type": "text/plain"}),
            index_url: response(index_url, "<html><a href='/explainers/x'>X</a></html>"),
        }
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        source = registry.Source(id="ex-disallowed", name="Example", type="primary", kind="primary",
                                 label="Primary source", areas=("macro",), url=index_url, role="explainer")
        report = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source,),
                                 settings={"advanced": {"full_text_retrieval": False}}).run(NOW)
        self.assertEqual(report.fetched, [])
        self.assertNotIn("https://example.org/explainers", transport.calls)

    def test_index_links_off_host_are_ignored(self):
        from sill import explainers
        markup = '<a href="https://other.example/explainers/x">X</a><a href="/explainers/good">Good</a><a href="/other">No</a>'
        links = explainers.parse_index(markup, "https://example.org/explainers")
        self.assertEqual([item.url for item in links], ["https://example.org/explainers/good"])

class FeedDedupTests(StoreCase):
    def test_same_story_in_two_feeds_is_fetched_once(self):
        feed_a = "https://a.example/feed.xml"
        feed_b = "https://b.example/feed.xml"
        story_a = "https://a.example/rates-cut-story"
        story_b = "https://b.example/rates-cut-story"
        source_a = registry.Source(id="a", name="Wire A", type="news", kind="news", label="News", areas=("macro",), url=feed_a, role="feed")
        source_b = registry.Source(id="b", name="Wire B", type="news", kind="news", label="News", areas=("macro",), url=feed_b, role="feed")
        table = {
            "https://a.example/robots.txt": response("https://a.example/robots.txt", "", headers={"content-type": "text/plain"}),
            "https://b.example/robots.txt": response("https://b.example/robots.txt", "", headers={"content-type": "text/plain"}),
            feed_a: response(feed_a, rss([("Fed cuts rates by a quarter point", story_a, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            feed_b: response(feed_b, rss([("Fed cuts rates by a quarter point", story_b, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            story_a: response(story_a, page("Fed cuts rates", ["A " * 200] * 5)),
            story_b: response(story_b, page("Fed cuts rates", ["A " * 200] * 5)),
        }
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        ingester = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source_a, source_b),
                                   settings={"advanced": {"full_text_retrieval": False}})
        report = ingester.run(NOW)
        self.assertEqual(len(report.fetched), 1)
        self.assertIn(story_a, transport.calls)
        self.assertNotIn(story_b, transport.calls)

    def test_refresh_does_not_refetch_a_stored_item_under_its_address(self):
        feed_a = "https://a.example/feed.xml"
        story_a = "https://a.example/rates-cut-story"
        source_a = registry.Source(id="a", name="Wire A", type="news", kind="news", label="News", areas=("macro",), url=feed_a, role="feed")
        table = {
            "https://a.example/robots.txt": response("https://a.example/robots.txt", "", headers={"content-type": "text/plain"}),
            feed_a: response(feed_a, rss([("Fed cuts rates by a quarter point", story_a, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            story_a: response(story_a, page("Fed cuts rates", ["A " * 200] * 5)),
        }
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        settings_doc = {"advanced": {"full_text_retrieval": False}}
        first = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source_a,), settings=settings_doc).run(NOW)
        self.assertEqual(first.fetched, [addresses.article_id(story_a)])
        transport.calls.clear()
        second = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source_a,), settings=settings_doc).run(NOW)
        self.assertEqual(second.fetched, [])
        self.assertNotIn(story_a, transport.calls)

class RefreshIngestTests(StoreCase):
    def test_ingest_pass_preserves_saved_articles_and_does_not_refetch(self):
        feed = "https://example.com/feed.xml"
        story = "https://example.com/story"
        source = registry.Source(id="fixture", name="Fixture News", type="news", kind="news", label="News",
                                 areas=("macro",), url=feed, role="feed")
        table = {
            "https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
            feed: response(feed, rss([("Rates cut", story, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            story: response(story, page("Rates cut", ["A " * 200] * 5)),
        }
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        settings_doc = {"advanced": {"full_text_retrieval": False}}
        first = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source,), settings=settings_doc).run(NOW)
        aid = addresses.article_id(story)
        self.assertEqual(first.fetched, [aid])
        # The user keeps the article; a later update pass leaves it and its text as stored.
        articles.set_state(self.store, aid, kept=True, hidden=None, now=NOW)
        before = articles.find(self.store, aid)["body"]
        transport.calls.clear()
        second = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source,), settings=settings_doc).run(NOW)
        self.assertEqual(second.fetched, [])
        self.assertNotIn(story, transport.calls)
        self.assertEqual(articles.find(self.store, aid)["body"], before)
        self.assertIsNotNone(articles.find(self.store, aid)["kept_at"])

    def test_explainer_index_offline_is_reported_not_fetched(self):
        index_url = "https://example.org/explainers"
        source = registry.Source(id="ex-offline", name="Example", type="primary", kind="primary",
                                 label="Primary source", areas=("macro",), url=index_url, role="explainer")
        transport = FakeTransport({}) # no table entry: connection failure to robots/index
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        report = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source,),
                                 settings={"advanced": {"full_text_retrieval": False}}).run(NOW)
        self.assertEqual(report.fetched, [])
        self.assertNotIn(index_url, transport.calls)

class CoverageTests(StoreCase):
    def test_same_story_from_stored_article_and_candidates(self):
        source = registry.Source(id="a", name="Source A", type="news", kind="news", label="News", areas=("macro",), url="https://a.example/feed", role="feed")
        doc = {
            "id": "a_other00001", "kind": "news", "topic": "Macro", "subject": "Rates", "neighbour_of": None,
            "source": {"name": "Source B", "type": "news"}, "url": "https://b.example/story", "published_at": NOW,
            "fetched_at": NOW, "read_minutes": 3, "headline_original": "Fed cuts rates by a quarter point as inflation slows",
            "opening_lines": "Lead.", "access": "full", "body": [{"type": "paragraph", "text": PARA}],
            "alternatives": [], "deeper": [], "prepared": "waiting", "ai": None,
            "why": {"code": "follows_topic", "text": "x"}, "state": {"new": False, "seen": False, "read": False, "kept": False, "kept_at": None, "hidden": False},
        }
        articles.put(self.store, doc, NOW)
        alts = coverage.readable_alternatives(self.store, source, "Fed cuts rates by a quarter point as inflation slows down")
        self.assertEqual(len(alts), 1)
        self.assertEqual(alts[0]["article_id"], "a_other00001")
        self.assertEqual(alts[0]["access"], "full")
        alt_source = registry.Source(id="a", name="Source A", type="news", kind="news", label="News", areas=("macro",), url="https://a.example/feed", role="feed", direct_access="full")
        alt_doc = ingest.Candidate(source=alt_source, address="https://a.example/story", id="a_new0000001", headline="Fed cuts rates by a quarter point as inflation slows", published_at=NOW)
        failing = ingest.Candidate(source=registry.Source(id="c", name="Source C", type="news", kind="news", label="News", areas=("macro",), url="https://c.example/feed", role="feed"),
                                   address="https://c.example/story", id="a_fail000001", headline=alt_doc.headline, published_at=NOW)
        alts = coverage.readable_alternatives(self.store, failing.source,
                                              failing.headline, exclude_id=failing.id, candidates=[alt_doc])
        self.assertTrue(any(a["url"] == "https://a.example/story" for a in alts))


class SourceDefectTests(StoreCase):
    def _fetcher(self, table):
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        return transport, fetcher, retrieval.Retriever(fetcher, provider=None)

    def test_cross_feed_duplicate_full_story_across_passes_is_not_stored_again(self):
        feed_a, feed_b = "https://a.example/feed.xml", "https://b.example/feed.xml"
        story_a, story_b = "https://a.example/rates-cut-story", "https://b.example/rates-cut-story"
        source_a = registry.Source(id="a", name="Wire A", type="news", kind="news", label="News", areas=("macro",), url=feed_a, role="feed")
        source_b = registry.Source(id="b", name="Wire B", type="news", kind="news", label="News", areas=("macro",), url=feed_b, role="feed")
        settings_doc = {"advanced": {"full_text_retrieval": False}}
        table = {
            "https://a.example/robots.txt": response("https://a.example/robots.txt", "", headers={"content-type": "text/plain"}),
            "https://b.example/robots.txt": response("https://b.example/robots.txt", "", headers={"content-type": "text/plain"}),
            feed_a: response(feed_a, rss([("Fed cuts rates by a quarter point", story_a, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            feed_b: response(feed_b, rss([("Fed cuts rates by a quarter point", story_b, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            story_a: response(story_a, page("Fed cuts rates", [PARA] * 6)),
            story_b: response(story_b, page("Fed cuts rates", [PARA] * 6)),
        }
        transport, fetcher, retriever = self._fetcher(table)
        first = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source_a,), settings=settings_doc).run(NOW)
        self.assertEqual(first.fetched, [addresses.article_id(story_a)])
        # Feed A has rolled its item off; feed B still carries the same story under another address.
        second = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source_b,), settings=settings_doc).run(NOW)
        self.assertEqual(second.fetched, [])
        self.assertEqual(second.duplicates, [addresses.article_id(story_b)])
        rows = self.store.db.execute("select id, access from article").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], addresses.article_id(story_a))

    def test_stale_coverage_is_refreshed_when_readable_coverage_is_stored_later(self):
        feed = "https://example.com/feed.xml"
        story = "https://example.com/story"
        other = "https://other.example/same-story"
        source = registry.Source(id="fixture", name="Fixture News", type="news", kind="news", label="News",
                                 areas=("macro",), url=feed, role="feed")
        other_source = registry.Source(id="other", name="Other Wire", type="news", kind="news", label="News",
                                       areas=("macro",), url="https://other.example/feed.xml", role="feed")
        settings_doc = {"advanced": {"full_text_retrieval": False}}
        table = {
            "https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
            "https://other.example/robots.txt": response("https://other.example/robots.txt", "", headers={"content-type": "text/plain"}),
            "https://other.example/feed.xml": response("https://other.example/feed.xml", rss([
                ("Rates cut at the bank again", other, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            feed: response(feed, rss([("Rates cut at the bank", story, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            story: response(story, page("Rates cut at the bank", [PARA] * 6, ld_free=False)),
            other: response(other, page("Rates cut at the bank again", [PARA] * 6)),
        }
        transport, fetcher, retriever = self._fetcher(table)
        story_id, other_id = addresses.article_id(story), addresses.article_id(other)
        # Pass 1: the partial article is stored with no readable coverage yet.
        first = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (source,), settings=settings_doc).run(NOW)
        self.assertEqual(first.partial, [story_id])
        alts = json.loads(self.store.db.execute("select alternatives from article where id = ?", (story_id,)).fetchone()[0])
        self.assertEqual(alts, [])
        # Pass 2: another source's full same-story article is stored, and the partial article's
        # stored alternatives are refreshed to point at it.
        second = ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (other_source,), settings=settings_doc).run(NOW)
        self.assertEqual(second.fetched, [other_id])
        alts = json.loads(self.store.db.execute("select alternatives from article where id = ?", (story_id,)).fetchone()[0])
        self.assertEqual([(alt["url"], alt["article_id"]) for alt in alts], [(other, other_id)])
        # When that coverage article is removed, the next pass clears the stale article_id.
        articles.remove(self.store, articles.find(self.store, other_id)["n"])
        ingest.Ingester(self.store, fetcher, retriever, sources=lambda: (), settings=settings_doc).run(NOW)
        alts = json.loads(self.store.db.execute("select alternatives from article where id = ?", (story_id,)).fetchone()[0])
        self.assertEqual([(alt["url"], alt["article_id"]) for alt in alts], [(other, None)])

    def test_provider_partial_after_direct_block_is_kept(self):
        url = "https://example.com/story"
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
                 url: response(url, "<html><title>Access denied</title></html>", status=200)}
        transport, fetcher, _ = self._fetcher(table)
        provider = ProviderTests.FakeProvider(response("https://wallhop.io/raw/x", page("Short", [PARA] * 2)))
        retriever = retrieval.Retriever(fetcher, provider=provider)
        outcome = retriever.fetch_article(url, full_text_retrieval=True, try_provider=True)
        self.assertEqual(outcome.access, "partial")
        self.assertEqual(outcome.route, "fake")
        self.assertNotEqual(outcome.reason, "block_page")
        self.assertEqual(outcome.attempts[0]["reason"], "block_page")
        self.assertEqual(outcome.attempts[-1]["outcome"], "partial")

    def test_block_status_with_non_html_body_is_block_page_not_unsupported(self):
        url = "https://example.com/story.pdf"
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
                 url: response(url, b"%PDF-1.4 denied", status=403, headers={"content-type": "application/pdf"})}
        transport, fetcher, retriever = self._fetcher(table)
        outcome = retriever.fetch_article(url, full_text_retrieval=False)
        self.assertEqual(outcome.access, "none")
        self.assertEqual(outcome.reason, "block_page")
        self.assertEqual(outcome.attempts[0]["reason"], "block_page")

    def test_full_outcomes_record_their_attempts(self):
        url = "https://example.com/story"
        table = {"https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
                 url: response(url, page("Story", [PARA] * 6))}
        transport, fetcher, retriever = self._fetcher(table)
        outcome = retriever.fetch_article(url, full_text_retrieval=False)
        self.assertEqual(outcome.access, "full")
        self.assertEqual([item["outcome"] for item in outcome.attempts], ["ok"])

if __name__ == "__main__":
    unittest.main()
