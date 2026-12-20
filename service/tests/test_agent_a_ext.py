"""Phase-6 Agent A extended evidence: A08/A09/A10/A15/A16/A18/A30/A38.

Deterministic, isolated (temp store, fake transport, fake clock). No live calls.
"""

from __future__ import annotations

import json
import re
import time
import unittest
from pathlib import Path

from support import NOW, StoreCase, article, selection_of
from test_sources import FakeTransport, page, response, rss
from test_agent_a import FEED, STORY, body_page

from sill import addresses, articles, config, dbus_transport, http, ingest, ranker, retrieval


def registry_source():
    from sill.source_registry import Source
    return Source(id="fixture", name="Fixture News", type="news", kind="news", label="News",
                  areas=("macro",), url=FEED, role="feed")


class RefreshAndHiddenTests(StoreCase):
    """A08 hidden never returns; A09 seen persisted across restart; A10 Refresh zero model call."""

    dev = True

    def test_refresh_makes_no_model_call_and_shows_saved_unread(self):
        self.put(*[article(n) for n in (1, 2, 3, 4)])
        self.place(selection_of("s_test0001", [article(1)], committed_at=NOW), "shown")
        calls_before = self.store.db.execute("select count(*) from call_ledger").fetchone()[0]
        result = self.result("shelf.different", {})
        self.assertEqual(self.store.db.execute("select count(*) from call_ledger").fetchone()[0], calls_before)
        self.assertNotEqual(result["selection"]["id"], "s_test0001")
        shown_ids = [row["article_id"] for row in result["selection"]["rows"]]
        self.assertEqual(len(shown_ids), 3)
        self.assertNotIn("a_test0001", shown_ids)

    def test_hidden_article_never_returns_to_a_new_selection(self):
        self.put(article(1), article(2), article(3))
        self.place(selection_of("s_test0001", [article(1), article(2)], committed_at=NOW), "shown")
        self.result("article.set", {"id": "a_test0002", "hidden": True})
        refreshed = self.result("shelf.different", {})
        ids = [row["article_id"] for row in refreshed["selection"]["rows"]]
        self.assertNotIn("a_test0002", ids)
        listing = self.quiet("library.list", {"view": "all", "limit": 10})
        self.assertNotIn("a_test0002", [row["article_id"] for row in listing["rows"]])
        self.assertEqual(self.state("a_test0002")["hidden"], True)

    def test_seen_and_read_state_persists_and_restart_keeps_them(self):
        self.put(article(1))
        self.place(selection_of("s_test0001", [article(1)], new=True, committed_at=NOW), "shown")
        self.result("shelf.mark_seen", {"selection_id": "s_test0001"})
        self.result("article.reading", {"id": "a_test0001", "reached_end": True})
        self.store.close()
        self.store = type(self.store)(self.directory, self.clock.stamp())
        self.addCleanup(self.store.close)
        from sill import core
        self.service = core.Service(self.store, self.clock, "dev-a", dev=True)
        state = self.state("a_test0001")
        self.assertTrue(state["seen"])
        self.assertTrue(state["read"])
        self.assertFalse(state["new"])


class ExtractionSafetyTests(StoreCase):
    """A15 honest access; A16 no generated text, no executable HTML, untrusted source text."""

    dev = True

    def test_script_is_never_extracted_as_article_text(self):
        transport = FakeTransport({
            "https://example.com/robots.txt": response("https://example.com/robots.txt", "",
                                                       headers={"content-type": "text/plain"}),
            FEED: response(FEED, rss([("Fed cuts rates by a quarter point", STORY,
                                       "Wed, 18 Nov 2026 10:00:00 GMT")])),
            STORY: response(STORY, page("Fed cuts rates", [
                "Paragraph of real text with enough words to count. " * 4,
                "<script>alert(1)</script>",
                "Another real paragraph with enough words to count as text. " * 4])),
        })
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        ingester = ingest.Ingester(self.store, fetcher, retriever,
                                   settings={"advanced": {"full_text_retrieval": False}},
                                   sources=lambda: (registry_source(),))
        ingester.run(NOW)
        aid = addresses.article_id(STORY)
        document = articles.find(self.store, aid)
        dumped = json.dumps(document["body"])
        self.assertNotIn("script", dumped.lower())
        self.assertNotIn("alert", dumped.lower())
        # The stored body is a list of contract blocks; none carries raw HTML or a script.
        for block in document["body"]:
            if isinstance(block, dict):
                self.assertIn(block.get("type"), ("paragraph", "heading", "list", "quote", "math", "code", "table"))
                self.assertNotIn("<script", json.dumps(block).lower())

    def test_access_states_are_honest_for_full_partial_and_none(self):
        table = {
            "https://example.com/robots.txt": response("https://example.com/robots.txt", "",
                                                       headers={"content-type": "text/plain"}),
            "https://example.com/full": response("https://example.com/full", body_page("Full")),
            "https://example.com/short": response("https://example.com/short", page(
                "Short", ["This paragraph has plenty of words to pass the minimum threshold for extraction."] * 12,
                ld_free=False)),
            "https://example.com/blocked": response("https://example.com/blocked",
                                                    "<html>Access denied</html>", status=403),
            "https://example.com/timeout": "timeout",
        }
        fetcher = http.Fetcher(FakeTransport(table), clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=None)
        full = retriever.fetch_article("https://example.com/full", source_id="fixture", full_text_retrieval=False)
        short = retriever.fetch_article("https://example.com/short", source_id="fixture", full_text_retrieval=False)
        blocked = retriever.fetch_article("https://example.com/blocked", source_id="fixture", full_text_retrieval=False)
        timed = retriever.fetch_article("https://example.com/timeout", source_id="fixture", full_text_retrieval=False)
        self.assertEqual(full.access, "full")
        self.assertEqual(short.access, "partial")
        self.assertEqual((blocked.access, blocked.reason), ("none", "block_page"))
        self.assertEqual(timed.access, "none")


class DeeperLinkTests(StoreCase):
    """A18 Go deeper links point at real stored available articles, at most two."""

    dev = True

    def test_deeper_links_resolve_to_stored_full_articles(self):
        primer = article(10, kind="primer", topic="Test topic", access="full")
        harder = article(11, read_minutes=9, topic="Test topic", access="full")
        base = article(1, read_minutes=3, topic="Test topic", access="full")
        self.put(primer, harder, base)
        links = ranker.deeper_for(self.store, articles.find(self.store, "a_test0001"))
        self.assertLessEqual(len(links), 2)
        for link in links:
            row = articles.find(self.store, link["article_id"])
            self.assertIsNotNone(row)
            self.assertEqual(row["access"], "full")
            self.assertEqual(link["headline"], articles.headline(row)[0])


class BoundaryTests(unittest.TestCase):
    """A38 the two boundaries: generation behind the inference adapter, desktop behind dbus_transport."""

    def test_generation_is_behind_the_replaceable_inference_adapter(self):
        root = Path(__file__).resolve().parents[1] / "sill"
        banned = re.compile(r"chat/completions|api\.openai")
        for path in root.glob("*.py"):
            if path.name == "inference.py":
                continue
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(banned.search(text), f"{path.name} reaches the model endpoint directly")

    def test_desktop_specific_code_is_in_dbus_transport_only(self):
        root = Path(__file__).resolve().parents[1] / "sill"
        for path in root.glob("*.py"):
            if path.name == "dbus_transport.py":
                continue
            text = path.read_text(encoding="utf-8")
            # Only imports count; prose in a docstring may name GLib as the one module that uses it.
            self.assertNotIn("import gi", text, path.name)
            self.assertNotIn("from gi", text, path.name)


if __name__ == "__main__":
    unittest.main()


class MemoryGuardTests(unittest.TestCase):
    """A30: the service reads its own PSS and sheds update work at a soft threshold."""

    def test_pss_is_read_from_proc_and_unavailable_reads_zero(self):
        from sill import memory
        self.assertGreaterEqual(memory.pss_mb(), 0.0)
        self.assertEqual(memory.pss_mb(pid=2 ** 30), 0.0)

    def test_guard_sheds_only_above_its_soft_threshold(self):
        from sill import memory
        self.assertFalse(memory.Guard(soft_mb=None, read=lambda: 9999.0).over())
        self.assertFalse(memory.Guard(soft_mb=0, read=lambda: 9999.0).over())
        self.assertTrue(memory.Guard(soft_mb=50.0, read=lambda: 50.1).over())
        self.assertFalse(memory.Guard(soft_mb=50.0, read=lambda: 49.9).over())

    def test_over_limit_uses_env_override_and_disables_at_zero(self):
        import os
        from sill import memory
        old = os.environ.get("SILL_MEMORY_SOFT_MB")
        try:
            os.environ["SILL_MEMORY_SOFT_MB"] = "12"
            self.assertEqual(memory.limit_mb(), 12.0)
            self.assertTrue(memory.over_limit(read=lambda: 12.1))
            self.assertFalse(memory.over_limit(read=lambda: 11.9))
            os.environ["SILL_MEMORY_SOFT_MB"] = "0"
            self.assertEqual(memory.limit_mb(), 0.0)
            self.assertFalse(memory.over_limit(read=lambda: 99999.0))
            os.environ.pop("SILL_MEMORY_SOFT_MB")
            self.assertEqual(memory.limit_mb(), memory.DEFAULT_SOFT_MB)
            self.assertFalse(memory.over_limit(0, read=lambda: 99999.0))
        finally:
            if old is None:
                os.environ.pop("SILL_MEMORY_SOFT_MB", None)
            else:
                os.environ["SILL_MEMORY_SOFT_MB"] = old


class ShutdownLifecycleTests(StoreCase):
    """A30 lifecycle: a running update worker unwinds on shutdown; the store closes cleanly."""

    def test_daemon_cleanup_stops_a_running_worker_before_store_close(self):
        from types import SimpleNamespace
        from sill import pipeline
        from sill.store import Store
        source = registry_source()
        table = {
            "https://example.com/robots.txt": response("https://example.com/robots.txt", "",
                                                        headers={"content-type": "text/plain"}),
            FEED: response(FEED, rss([("Rates cut", STORY, "Wed, 18 Nov 2026 10:00:00 GMT")])),
            STORY: response(STORY, body_page("Rates cut")),
        }
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        pipe = pipeline.Pipeline(
            self.store, self.clock, fetcher=fetcher,
            retriever=retrieval.Retriever(fetcher, provider=None),
            ranker=pipeline.LocalRanker(), start_thread=True,
            sources=lambda: (source,),
            guard=None,
        )
        self.service.set_updater(pipe)
        answer = self.ask("update.request", {})
        self.assertTrue(answer["ok"], answer)
        worker = pipe._worker
        self.assertIsNotNone(worker)
        # Shutdown happens while the pass is running: the worker must be gone before close.
        self.assertTrue(dbus_transport.stop_updater(self.service))
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertFalse(pipe.running)
        self.store.close()
        reopened = Store(self.directory, self.clock.stamp())
        try:
            self.assertIsNone(reopened.note("failed_update_at"))
        finally:
            reopened.close()

    def test_stop_updater_handles_missing_or_failing_stop(self):
        from types import SimpleNamespace

        class Failing:
            def stop(self):
                raise RuntimeError("stop broke")

        class Stops:
            def __init__(self):
                self.calls = 0

            def stop(self):
                self.calls += 1
                return True

        self.assertTrue(dbus_transport.stop_updater(None))
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(dbus_transport.stop_updater(SimpleNamespace(updater=Failing())))
        stub = Stops()
        self.service.set_updater(stub)
        self.assertTrue(dbus_transport.stop_updater(self.service))
        self.assertEqual(stub.calls, 1)


class DaemonGuardWiringTests(unittest.TestCase):
    """A30: the live daemon updater samples its own memory (real Guard default in _daemon_updater)."""

    def test_daemon_updater_pipeline_has_a_real_memory_guard(self):
        import os
        from sill import memory
        from sill.clock import Clock
        from sill.store import Store
        import tempfile
        old = os.environ.get("SILL_MEMORY_SOFT_MB")
        try:
            os.environ.pop("SILL_MEMORY_SOFT_MB", None)
            with tempfile.TemporaryDirectory() as directory:
                store = Store(Path(directory), Clock(NOW).stamp())
                try:
                    pipe = dbus_transport._daemon_updater(store, Clock(NOW))
                    guard = getattr(pipe, "guard", None)
                    self.assertIsInstance(guard, memory.Guard)
                    self.assertEqual(guard.soft_mb, memory.DEFAULT_SOFT_MB)
                    self.assertGreater(guard.soft_mb, 0)
                    self.assertIs(guard._read, memory.pss_mb)
                    self.assertFalse(pipe.running)
                    # The live daemon guard follows the soft-threshold override.
                    os.environ["SILL_MEMORY_SOFT_MB"] = "37.5"
                    self.assertEqual(memory.limit_mb(), 37.5)
                    overridden = dbus_transport._daemon_updater(store, Clock(NOW))
                    self.assertEqual(overridden.guard.soft_mb, 37.5)
                    os.environ["SILL_MEMORY_SOFT_MB"] = "0"
                    disabled = dbus_transport._daemon_updater(store, Clock(NOW))
                    self.assertIsNone(disabled.guard.soft_mb)
                finally:
                    store.close()
        finally:
            if old is None:
                os.environ.pop("SILL_MEMORY_SOFT_MB", None)
            else:
                os.environ["SILL_MEMORY_SOFT_MB"] = old
