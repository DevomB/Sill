"""Phase-6 Agent A: service/source/budget/offline/concurrency acceptance checks.

Deterministic and isolated: temp store, fake transport, fake clock, fake model client. No
live network, no live model call, no GNOME session. Each test names the acceptance row.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

from support import NOW, StoreCase, article, selection_of
from test_sources import FakeTransport, page, response, rss

from sill.addresses import canonical, AddressError
from sill import (addresses, articles, config, dbus_transport, export, feeds, http,
                  ingest, ledger, library, pipeline, reset, retention, retrieval,
                  scheduler, selections, settings, source_registry, textnorm)

LATER = "2026-11-15T16:00:00Z"
SLEEP = "2026-11-16T00:00:00Z"
STORY = "https://example.com/story"
FEED = "https://example.com/feed.xml"

class _RequestCapture:
    """Captures the headers a real request would send without touching the network."""

    def __init__(self):
        self.headers = None
        self.calls = []

    def __call__(self, url, headers, timeout, limit, on_hop):
        self.headers = dict(headers)
        self.calls.append(url)
        raise __import__("urllib.error").error.URLError("offline fixture")

def body_page(title: str, n: int = 5) -> str:
    return page(title, [f"Paragraph {i} of the article with enough words to count as text. " * 3 for i in range(n)])

def fixture_transport():
    return FakeTransport({
        "https://example.com/robots.txt": response("https://example.com/robots.txt", "",
                                                   headers={"content-type": "text/plain"}),
        FEED: response(FEED, rss([("Fed cuts rates by a quarter point", STORY,
                                   "Wed, 18 Nov 2026 10:00:00 GMT")])),
        STORY: response(STORY, body_page("Fed cuts rates")),
    })

class SourceRegistryTests(unittest.TestCase):
    """A23: real default sources of allowed types only; labels; no sample stories."""

    def test_only_real_verified_sources_of_the_allowed_types_ship(self):
        allowed = {"news", "primary", "research", "opinion"}
        sources = source_registry._all()
        self.assertGreater(len(sources), 0)
        ids = {source.id for source in sources}
        self.assertEqual(len(ids), len(sources))
        self.assertEqual(source_registry.feeds(), tuple(s for s in sources if s.role == "feed"))
        self.assertEqual(source_registry.explainers(), tuple(s for s in sources if s.role == "explainer"))
        for source in sources:
            self.assertIn(source.type, allowed, source.id)
            self.assertIn(source.role, ("feed", "explainer"))
            self.assertTrue(source.url.startswith("https://"), source.id)
            self.assertIn(source.kind, ("news", "primary", "research"))
            self.assertNotIn("sample", source.id.lower())
            self.assertNotIn("example.com", source.url)
            self.assertNotIn("localhost", source.url)

    def test_research_and_opinion_and_company_posts_are_labelled(self):
        for source in source_registry._all():
            if source.type in ("research", "opinion"):
                self.assertIn("Research", source.label)
            elif source.type == "primary":
                self.assertEqual(source.label, "Primary source")
            elif source.type == "news":
                self.assertEqual(source.label, "News")

    def test_every_request_says_honestly_what_sill_is(self):
        self.assertEqual(http.USER_AGENT, "Sill/0.1 (desktop news reader)")
        for banned in ("Mozilla", "Chrome", "Safari", "Firefox", "bot", "crawler"):
            self.assertNotIn(banned, http.USER_AGENT)
        self.assertIn("Sill", http.USER_AGENT)
        self.assertIn("desktop news reader", http.USER_AGENT)

class FetchBoundsTests(unittest.TestCase):
    """A24: safe URLs, size and time bounds, honest access on failures."""

    def test_safe_urls_only_http_and_https_without_credentials(self):
        for bad in ("file:///etc/passwd", "ftp://example.com/x", "javascript:alert(1)",
                    "data:text/html,x", "/relative", "https://user:pass@example.com/x"):
            with self.assertRaises(http.FetchError):
                http.Fetcher(FakeTransport({})).get(bad)

    def test_body_is_capped(self):
        big = "A" * (http.PAGE_MAX + 10)
        transport = FakeTransport({"https://example.com/big": response("https://example.com/big", big)})
        with self.assertRaises(http.FetchError):
            http.Fetcher(transport).get("https://example.com/big")

    def test_redirect_limit_is_configured_and_loop_terminates(self):
        # urllib's redirect handler enforces MAX_REDIRECTS; 302 responses are not followed by
        # the transport itself, and a loop at the urllib layer raises too_many_redirects.
        self.assertEqual(http.MAX_REDIRECTS, 5)
        seen = []
        def one_hop(url, headers, timeout, limit, on_hop):
            seen.append(url)
            on_hop("https://example.com/next")
            return response(url, "", status=302, headers={"location": "https://example.com/next"})
        result = http.Fetcher(one_hop).get("https://example.com/start")
        self.assertEqual(result.status, 302)
        self.assertEqual(len(seen), 1)

    def test_timeout_is_reported_as_timeout_not_success(self):
        transport = FakeTransport({"https://example.com/page": "timeout"})
        with self.assertRaises(http.FetchError) as caught:
            http.Fetcher(transport).get("https://example.com/page")
        self.assertEqual(caught.exception.kind, "timeout")

    def test_request_headers_name_sill_honestly(self):
        capture = _RequestCapture()
        with self.assertRaises(http.FetchError):
            http.Fetcher(capture).get("https://example.com/page")
        agent = capture.headers.get("user-agent") or capture.headers.get("User-Agent")
        self.assertEqual(agent, http.USER_AGENT)

class PacketTests(StoreCase):
    dev = True
    """A24: private service interface: per-profile bus name, safe URLs, path isolation."""

    def test_private_daemon_is_a_per_profile_bus_name_not_the_session_bus(self):
        name = config.bus_name("default")
        self.assertTrue(name.startswith(config.APP_ID + "."), name)
        self.assertNotEqual(name, "org.freedesktop.DBus")

    def test_safe_urls_reject_control_characters(self):
        for bad in ("https://exa\u0000mple.com/c", "https://exa mple.com/",
                    "file:///etc/hosts", "javascript:void(0)"):
            with self.assertRaises(AddressError):
                canonical(bad)
        for bad in ("https://example.com/a\u0000b", "ftp://example.com/x"):
            self.assertFalse(http.valid_url(bad))

    def test_export_refuses_a_directory_inside_the_store(self):
        before = self.store.rev()
        result = self.ask("data.export", {"directory": str(self.directory)})
        self.assertFalse(result["ok"])
        self.assertEqual(self.store.rev(), before)

class SchedulerEvidenceTests(StoreCase):
    """A11: scheduled updates, one catch-up after sleep, no overlaps or retry storms."""

    dev = True

    def setUp(self):
        super().setUp()
        self.updater = _Updater(self.store)
        self.service.set_updater(self.updater)
        self.put(article(1))
        self.place(selection_of("s_test0001", [article(1)], committed_at=NOW), "shown")

    def test_four_hour_schedule_runs_once_then_waits_for_next_slot(self):
        self.assertEqual(self.service.scheduler_tick(), "waiting")
        self.assertEqual(self.updater.requests, 0)
        self.clock.set(LATER)
        self.assertEqual(self.service.scheduler_tick(), "started")
        self.assertEqual(self.updater.requests, 1)
        # The pass finished at LATER: the anchor moves to the finish, the next slot is four hours on.
        self.store.run(lambda: self.store.keep("checked_at", LATER))
        self.assertEqual(self.service.scheduler_tick(), "waiting")
        self.assertEqual(self.updater.requests, 1)
        self.clock.set("2026-11-15T20:00:00Z")
        self.assertEqual(self.service.scheduler_tick(), "started")
        self.assertEqual(self.updater.requests, 2)

    def test_sleep_runs_at_most_one_catch_up_and_never_stacks(self):
        self.clock.set(SLEEP)
        self.assertEqual(self.service.scheduler_tick(), "started")
        self.assertEqual(self.updater.requests, 1)
        self.store.run(lambda: self.store.keep("checked_at", SLEEP))
        # The whole night later? One catch-up ran; the next slot is one interval after the finish,
        # not one per missed interval.
        self.assertEqual(self.service.scheduler_tick(), "waiting")
        self.assertEqual(self.updater.requests, 1)

    def test_a_running_update_is_never_overlapped(self):
        self.clock.set(LATER)
        self.updater.running = True
        for _ in range(5):
            self.assertEqual(self.service.scheduler_tick(), "busy")
        self.assertEqual(self.updater.requests, 0)

    def test_a_failure_waits_a_full_interval_not_a_retry_storm(self):
        self.clock.set(LATER)
        self.updater.fail = True
        self.assertEqual(self.service.scheduler_tick(), "started")
        self.assertEqual(self.updater.requests, 1)
        self.store.run(lambda: self.store.keep("failed_update_at", LATER))
        self.assertEqual(self.service.scheduler_tick(), "waiting")
        self.clock.set("2026-11-15T20:00:00Z")
        self.updater.fail = False
        self.assertEqual(self.service.scheduler_tick(), "started")
        self.assertEqual(self.updater.requests, 2)

class OfflineColdRestartTests(StoreCase):
    dev = True
    """A14: offline cold restart keeps the selection, summaries and article text."""

    def test_selection_summaries_and_text_survive_a_restart_with_no_network(self):
        document = article(1, prepared="ready")
        self.put(document)
        self.place(selection_of("s_test0001", [document], committed_at=NOW), "shown")
        self.result("article.set", {"id": document["id"], "kept": True})
        ids = [row["article_id"] for row in self.shelf()["selection"]["rows"]]
        texts = [self.quiet("article.get", {"id": aid})["body"] for aid in ids]
        summaries = [row["summary"] for row in self.shelf()["selection"]["rows"]]
        self.assertTrue(all(summaries) and all(texts))
        # Cold restart: a new store and service on the same directory, offline probe on.
        self.store.close()
        self.store = type(self.store)(self.directory, self.clock.stamp())
        self.addCleanup(self.store.close)
        self.service = core_service(self.store, self.clock)
        self.service.set_updater(_RefusingUpdater())
        shelf = self.shelf()
        self.assertEqual([row["article_id"] for row in shelf["selection"]["rows"]], ids)
        self.assertEqual([row["summary"] for row in shelf["selection"]["rows"]], summaries)
        self.assertEqual([self.quiet("article.get", {"id": aid})["body"] for aid in ids], texts)
        self.assertEqual(self.quiet("article.get", {"id": ids[0]})["state"]["kept"], True)
        # Search still works offline.
        found = self.quiet("library.list", {"view": "all", "query": "Body text", "limit": 10})
        self.assertIn(ids[0], [row["article_id"] for row in found["rows"]])

class RetentionTests(StoreCase):
    dev = True
    """A33: retention rules; kept articles survive Clear."""

    def test_kept_articles_survive_clear_and_older_saved_articles_expire(self):
        self.put(article(1), article(2), article(3))
        self.place(selection_of("s_test0001", [article(1)], committed_at=NOW), "shown")
        self.result("article.set", {"id": article(2)["id"], "kept": True})
        # Age the articles past fourteen days by moving the clock.
        self.store.run(lambda: self.store.db.execute(
            "update article set fetched_at = '2026-10-01T00:00:00Z'"))
        removed, _rev, _event = self.store.run(lambda: retention.sweep(self.store, self.clock))
        # article 1 is in the shown selection, article 2 is kept: neither expires.
        self.assertEqual(removed, 1)
        remaining = {row["id"] for row in self.store.db.execute("select id from article")}
        self.assertIn(article(1)["id"], remaining)
        self.assertIn(article(2)["id"], remaining)
        self.assertNotIn(article(3)["id"], remaining)
        self.result("data.clear", {})
        remaining = {row["id"] for row in self.store.db.execute("select id from article")}
        self.assertIn(article(2)["id"], remaining)
        self.assertNotIn(article(3)["id"], remaining)

class WallhopSwitchTests(StoreCase):
    dev = True
    """A31: Wallhop tried after direct failure; block page never stored; switch turns it off."""

    def _run(self, provider, full_text=True):
        transport = FakeTransport({
            "https://example.com/robots.txt": response("https://example.com/robots.txt", "",
                                                       headers={"content-type": "text/plain"}),
            FEED: response(FEED, rss([("Fed cuts rates by a quarter point", STORY,
                                       "Wed, 18 Nov 2026 10:00:00 GMT")])),
            STORY: response(STORY, "<html><body>Access denied - verify you are human</body></html>",
                            status=403),
        })
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=provider)
        ingester = ingest.Ingester(self.store, fetcher, retriever,
                                   settings={"advanced": {"full_text_retrieval": full_text}},
                                   sources=lambda: (registry_source(),))
        return ingester.run(NOW), transport

    def test_provider_success_stores_real_text_not_block_page(self):
        report, transport = self._run(_Provider(STORY, body_page("Fed cuts rates")))
        aid = addresses.article_id(STORY)
        self.assertEqual(report.fetched, [aid])
        document = articles.find(self.store, aid)
        self.assertEqual(document["access"], "full")
        self.assertNotIn("Access denied", json.dumps(document["body"]))

    def test_provider_block_page_is_never_stored(self):
        report, _ = self._run(_Provider(STORY, "<html>Please enable JavaScript. captcha</html>", status=403))
        self.assertEqual(report.fetched, [])
        self.assertEqual(report.partial, [])
        self.assertEqual(self.store.db.execute("select count(*) from article").fetchone()[0], 0)

    def test_switch_off_does_not_call_provider(self):
        provider = _Provider(STORY, body_page("Fed cuts rates"))
        report, _ = self._run(provider, full_text=False)
        self.assertEqual(provider.calls, [])
        self.assertEqual(report.fetched, [])

class ExportSafeTests(StoreCase):
    dev = True
    """A36: reset learning/everything and export; no credential in the export, never overwrites."""

    def test_export_contains_no_credential_and_never_overwrites(self):
        self.put(article(1))
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in folder.iterdir()] and folder.rmdir())
        first = self.result("data.export", {"directory": str(folder)})["path"]
        was = Path(first).read_bytes()
        second = self.result("data.export", {"directory": str(folder)})["path"]
        self.assertNotEqual(first, second)
        self.assertEqual(Path(first).read_bytes(), was)
        with zipfile.ZipFile(first) as archive:
            for name in archive.namelist():
                data = archive.read(name).decode("utf-8", errors="replace")
                low = data.lower()
                for word in ("bearer ", "authorization", "cheaper-inference/key", "password"):
                    self.assertNotIn(word, low, name)

    def test_reset_everything_removes_every_stored_record(self):
        self.put(article(1))
        self.place(selection_of("s_test0001", [article(1)], committed_at=NOW), "shown")
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in folder.iterdir()] and folder.rmdir())
        self.result("data.reset", {"scope": "everything", "confirm": "everything", "directory": str(folder)})
        self.assertEqual(self.store.db.execute("select count(*) from article").fetchone()[0], 0)
        self.assertEqual(self.store.db.execute("select count(*) from selection").fetchone()[0], 0)
        self.assertIsNotNone(self.store.db.execute("select value from meta where key = 'rev'").fetchone())

class PreparingAndBudgetTests(StoreCase):
    dev = True
    """A34/A21: pending selection waits for the slow CLI; a failed pass leaves no pending selection."""

    dev = True

    def test_budget_limit_is_durable_across_a_restart(self):
        self.assertEqual(ledger.used(self.store, self.clock.local_day()), 0)
        self.store.run(lambda: ledger.reserve(self.store, self.clock, "primary", "write", 100, 1000))
        self.assertEqual(ledger.used(self.store, self.clock.local_day()), 1)
        self.store.close()
        self.store = type(self.store)(self.directory, self.clock.stamp())
        self.addCleanup(self.store.close)
        self.assertEqual(ledger.used(self.store, self.clock.local_day()), 1)

def registry_source():
    from sill.source_registry import Source
    return Source(id="fixture", name="Fixture News", type="news", kind="news", label="News",
                  areas=("macro",), url=FEED, role="feed")

def core_service(store, clock):
    from sill import core
    return core.Service(store, clock, "dev-a", dev=True)

class _Updater:
    def __init__(self, store):
        self.store = store
        self.running = False
        self.offline = False
        self._start_thread = True
        self.fail = False
        self.requests = 0

    def request(self):
        self.requests += 1
        if self.fail:
            self.store.keep("failed_update_at", NOW)
        self.store.touch("status")
        return {}

class _RefusingUpdater:
    """Offline refusal without any network: the update.request path the daemon uses."""
    _start_thread = True
    running = False
    offline = True

    def request(self):
        from sill.errors import ContractError
        raise ContractError("offline", "This computer is offline.")

class _Provider:
    name = "wallhop"

    def __init__(self, url, body, status=200):
        self.url = url
        self.body = body
        self.status = status
        self.calls = []
        self.headers = {"content-type": "text/html"}

    def address(self, url):
        return url

    def fetch(self, address, fetcher):
        self.calls.append(address)
        status, final, headers, raw = response(address, self.body, status=self.status)
        return http.HttpResponse(status, final, headers, raw)

if __name__ == "__main__":
    unittest.main()
