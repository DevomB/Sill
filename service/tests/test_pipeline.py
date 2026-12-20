"""The update pipeline on local fixtures: source candidates -> fetched articles -> ranker.

No live network, model or GNOME call is made: every request answers from a fixture table and
the model boundary is a `Ranker` stub.
"""

from __future__ import annotations

import json
import os
import threading
import time
import unittest

from support import NOW, StoreCase, article, problems

from sill import (addresses, articles, core, http, inference, ingest, models, pipeline,
                  retrieval, selections, settings, source_registry as registry, writer)
from test_sources import FakeTransport, PARA, page, response, rss
from test_writer import FakeClient, output

FEED = "https://example.com/feed.xml"
STORY = "https://example.com/story"
DATE = "Wed, 18 Nov 2026 10:00:00 GMT"
STORY_ID = addresses.article_id(STORY)

def fixture_tables(pages: dict | None = None, items: list | None = None) -> dict:
    table = {
        "https://example.com/robots.txt": response("https://example.com/robots.txt", "", headers={"content-type": "text/plain"}),
        FEED: response(FEED, rss(items or [("Rates cut", STORY, DATE)])),
    }
    for url, body in (pages or {STORY: page("Rates cut", [PARA] * 5)}).items():
        table[url] = response(url, body)
    return table

class StubRanker(pipeline.Ranker):
    needs_model_calls = True

    def __init__(self, spend: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.spend = spend

    def select(self, store, now, candidates, current):
        self.calls.append(list(candidates))
        for _ in range(self.spend):
            store.db.execute(
                "insert into call_ledger (local_day, started_at, role, purpose, input_bytes)"
                " values (?, ?, 'primary', 'write', 1)", (now[:10], now))
        return {"id": "s_test0001", "candidates": list(candidates)}

class PipelineCase(StoreCase):
    def make(self, table: dict, *, offline: bool = False, ranker=None, provider=None, start_thread: bool = True,
             sources=None, client=None, guard=None, ingest_budget=None, ingest_workers=None):
        # The fixture feed stands in for the verified source list: only this one feed is chosen.
        feed_source = registry.Source(id="fixture", name="Fixture News", type="news", kind="news",
                                      label="News", areas=("macro",), url=FEED, role="feed")
        transport = FakeTransport(table)
        fetcher = http.Fetcher(transport, clock=lambda: NOW)
        retriever = retrieval.Retriever(fetcher, provider=provider)
        ranker = ranker if ranker is not None else StubRanker()
        pipe = pipeline.Pipeline(self.store, self.clock, fetcher=fetcher, retriever=retriever,
                                 ranker=ranker, offline_probe=pipeline.OfflineProbe(offline),
                                 start_thread=start_thread, sources=lambda: (feed_source,),
                                 client=client, guard=guard, ingest_budget=ingest_budget,
                                 ingest_workers=ingest_workers)
        self.service.set_updater(pipe)
        self._feed = feed_source
        self._transport = transport
        self._pipe = pipe
        return pipe, ranker, transport

    def run_update(self):
        response_ = self.ask("update.request", {})
        self.assertTrue(response_["ok"], response_)
        pipe = self._pipe
        pipe.join(5)
        return response_

    def shelf(self) -> dict:
        result = self.ask("shelf.get", {})["result"]
        self.assertEqual(problems(result, "shelf.json"), [])
        return result

class UpdateRequestTests(PipelineCase):
    def test_update_request_runs_pass_and_reports_status(self):
        pipe, ranker, transport = self.make(fixture_tables())
        self.assertEqual(self.shelf()["status"]["checked_at"], None)
        result = self.run_update()
        self.assertEqual(result["result"], {})
        status = self.shelf()["status"]
        self.assertIn(status["state"], ("up_to_date", "new_selection_ready", "first_launch"))
        self.assertFalse(status["updating"])
        self.assertFalse(status["offline"])
        self.assertEqual(status["checked_at"], NOW)
        self.assertIsNone(status["failed_update_at"])
        # the feed was read and the article fetched: both requests recorded in the store
        log = json.loads(self.store.note("requests"))
        urls = [entry["url"] for entry in log]
        self.assertIn(FEED, urls)
        self.assertIn(STORY, urls)
        self.assertEqual(len(ranker.calls), 1)
        # the article was stored as fetched, waiting for the model
        rows = self.store.db.execute("select id, access, prepared, ai from article").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "full")
        self.assertEqual(rows[0][2], "waiting")
        self.assertIsNone(rows[0][3])

    def test_refuses_offline_busy_and_limit(self):
        pipe, ranker, transport = self.make(fixture_tables(), offline=True)
        refusal = self.ask("update.request", {})
        self.assertFalse(refusal["ok"])
        self.assertEqual(refusal["error"]["code"], "offline")
        self.assertEqual(self.shelf()["status"]["offline"], True)
        pipe.offline_probe.set_offline(False)
        pipe._state.running = True
        refusal = self.ask("update.request", {})
        self.assertEqual(refusal["error"]["code"], "busy")
        pipe._state.running = False
        # at the call limit a ranker that spends calls is refused; today's used == limit
        current = settings.read(self.store)
        limit = current["advanced"]["call_limit"]
        self.store.run(lambda: [(self.store.db.execute(
            "insert into call_ledger (local_day, started_at, role, purpose, input_bytes) values (?, ?, 'primary', 'rank', 1)",
            (self.clock.local_day(), NOW))) for _ in range(limit)])
        refusal = self.ask("update.request", {})
        self.assertEqual(refusal["error"]["code"], "limit_reached")
        pipe.ranker.needs_model_calls = False # a ranker that spends no calls is still refused at the limit
        refusal = self.ask("update.request", {})
        self.assertEqual(refusal["error"]["code"], "limit_reached")
        self.assertFalse(pipe.running)

    def test_background_thread_serves_steps_from_the_service_thread(self):
        pipe, ranker, transport = self.make(fixture_tables(), start_thread=True)
        self.assertTrue(self.ask("update.request", {})["ok"])
        events = []
        # the main loop stands in for D-Bus: pump the worker's steps and collect events
        import time
        deadline = time.monotonic() + 5
        while pipe.running and time.monotonic() < deadline:
            events.extend(self.service.pump())
            time.sleep(0.001)
        self.assertFalse(pipe.running, "update did not finish")
        events.extend(self.service.pump())
        pipe.join(5)
        # the stored article is there; the events raised by the steps are structured per the contract
        for _rev, event in events:
            self.assertEqual(problems(event, "envelope.json#/$defs/event"), [])
        rows = self.store.db.execute("select count(*) from article").fetchone()[0]
        self.assertEqual(rows, 1)
        self.assertEqual(len(pipe.last_outcome.fetched), 1)
        # once done, a second request starts a new pass and is accepted
        again = self.ask("update.request", {})
        self.assertTrue(again["ok"], again)
        pipe.join(5)

class PipelineBehaviourTests(PipelineCase):
    def test_unverified_feeds_do_not_ship_in_the_default_registry(self):
        # only the fixture's own feed is used here; the real registry holds verified sources only
        self.assertTrue(all(s.role in ("feed", "explainer") for s in registry.sources()))

    def test_no_new_articles_when_everything_is_already_stored(self):
        pipe, ranker, transport = self.make(fixture_tables())
        self.run_update()
        self.assertTrue(pipe.last_outcome.fetched)
        first_calls = list(ranker.calls)
        transport.calls.clear()
        self.run_update()
        self.assertEqual(pipe.last_outcome.fetched, [])
        self.assertEqual(ranker.calls, first_calls)  # nothing new -> ranker not asked
        self.assertNotIn(STORY, transport.calls)  # stored article not fetched again

    def test_block_page_is_never_stored(self):
        table = fixture_tables({STORY: "<html><title>Access denied</title></html>"})
        pipe, ranker, transport = self.make(table)
        self.run_update()
        self.assertEqual(self.store.db.execute("select count(*) from article").fetchone()[0], 0)
        self.assertEqual(len(pipe.last_outcome.unavailable), 1)
        self.assertEqual(pipe.last_outcome.unavailable[0][1], "block_page")
        self.assertEqual(ranker.calls, [])

    def test_provider_fallback_fills_direct_failure(self):
        table = fixture_tables({STORY: "<html><title>Access denied</title></html>"})
        from sill.http import HttpResponse
        class FakeProvider:
            def __init__(self):
                self.calls = []
            name = "wallhop"
            def address(self, url):
                return "https://wallhop.io/raw/" + url
            def fetch(self, address, fetcher):
                self.calls.append(address)
                body = page("Rates cut", [PARA] * 5).encode()
                return HttpResponse(status=200, url=self.address(address),
                                    headers={"content-type": "text/html"}, body=body)
        provider = FakeProvider()
        pipe, ranker, transport = self.make(table, provider=provider)
        self.run_update()
        self.assertEqual(provider.calls, [STORY])
        self.assertEqual(pipe.last_outcome.fetched, [STORY_ID])
        rows = self.store.db.execute("select id, url, fetched_at from article").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertNotIn("denied", rows[0][1])
        self.assertEqual(rows[0][2], NOW)

    def test_provider_switch_off_does_not_call_wallhop(self):
        table = fixture_tables({STORY: "<html><title>Access denied</title></html>"})
        calls = []
        class FakeProvider:
            name = "wallhop"
            def address(self, url):
                return "https://wallhop.io/raw/" + url
            def fetch(self, address, fetcher):
                calls.append(address)
                return None
        pipe, ranker, transport = self.make(table, provider=FakeProvider())
        current = settings.read(self.store)
        current["advanced"]["full_text_retrieval"] = False
        self.store.run(lambda: settings.write(self.store, current, NOW))
        self.run_update()
        self.assertEqual(calls, [])
        self.assertEqual(self.store.db.execute("select count(*) from article").fetchone()[0], 0)

    def test_offline_found_mid_pass_is_reported_and_not_failed_at(self):
        broken = registry.Source(id="broken", name="Broken", type="news", kind="news", label="News",
                                 areas=(), url="https://example.com/broken.xml", role="feed")
        pipe, ranker, transport = self.make({}, sources=lambda: (self._feed, broken))
        self.run_update()
        self.assertTrue(pipe.last_outcome.failed)
        self.assertEqual(pipe.last_outcome.reason, "offline")
        status = self.shelf()["status"]
        self.assertTrue(status["offline"])
        self.assertIsNone(status["failed_update_at"])  # offline is not a failed update
        self.assertEqual(status["checked_at"], NOW)
        self.assertNotEqual(status["state"], "update_failed")
        self.assertEqual(self.store.db.execute("select count(*) from article").fetchone()[0], 0)

    def test_sources_unavailable_is_a_failed_update(self):
        # the feed answers 500 (an HTTP error, not a network failure): sources are unavailable
        table = fixture_tables()
        table[FEED] = response(FEED, "upstream error", status=500)
        pipe, ranker, transport = self.make(table)
        self.run_update()
        self.assertTrue(pipe.last_outcome.failed)
        self.assertEqual(pipe.last_outcome.reason, "sources_unavailable")
        status = self.shelf()["status"]
        self.assertEqual(status["failed_update_at"], NOW)
        self.assertEqual(status["state"], "first_launch", "first launch comes before a failed update in the state order")

    def test_a_successful_update_records_its_calls_and_clears_a_failed_update(self):
        table = fixture_tables()
        table[FEED] = response(FEED, "upstream error", status=500)
        pipe, ranker, transport = self.make(table, ranker=StubRanker(spend=2))
        self.run_update()
        self.assertIsNotNone(self.shelf()["status"]["failed_update_at"])
        table[FEED] = response(FEED, rss([("Rates cut", STORY, DATE)]))
        self.clock.set("2026-11-15T16:00:00Z")
        self.run_update()
        status = self.shelf()["status"]
        self.assertIsNone(status["failed_update_at"])
        self.assertEqual(status["calls"]["used"], 2)
        self.assertEqual(status["calls"]["recent_per_update"], 2)

    def test_user_records_survive_an_update_pass(self):
        pipe, ranker, transport = self.make(fixture_tables())
        self.run_update()
        aid = pipe.last_outcome.fetched[0]
        self.assertIsNotNone(articles.find(self.store, aid))
        articles.set_state(self.store, aid, kept=True, hidden=False, now=NOW)
        articles.reading(self.store, aid, reached_end=True, now=NOW)
        articles.set_state(self.store, aid, kept=False, hidden=True, now=NOW)
        self.run_update()
        self.assertIsNotNone(articles.find(self.store, aid))
        self.assertTrue(articles.is_read(self.store, aid))
        self.assertTrue(articles.is_hidden(self.store, aid))

    def test_malformed_feed_is_skipped_and_other_feed_still_runs(self):
        table = fixture_tables()
        table["https://example.com/broken.xml"] = response("https://example.com/broken.xml", "<rss><channel><item>")
        broken = registry.Source(id="broken", name="Broken", type="news", kind="news", label="News",
                                 areas=(), url="https://example.com/broken.xml", role="feed")
        pipe, ranker, transport = self.make(table, sources=lambda: (broken, self._feed))
        self.run_update()
        self.assertEqual(pipe.last_outcome.fetched, [STORY_ID])
        self.assertFalse(pipe.last_outcome.failed)

    def test_ranker_receives_only_new_ids_and_receives_nothing_when_none(self):
        pipe, ranker, transport = self.make(fixture_tables())
        self.run_update()
        self.assertEqual(len(ranker.calls), 1)
        self.assertEqual(ranker.calls[0], pipe.last_outcome.fetched)
        self.assertEqual(pipe.last_outcome.selection, "s_test0001")
        # a pass with no ranker wired writes nothing and invents no selection
        pipe.ranker = pipeline.Ranker()
        table = fixture_tables(items=[("Second story", "https://example.com/second", DATE)],
                               pages={"https://example.com/second": page("Second", [PARA] * 5)})
        transport.table = table
        self.run_update()
        self.assertEqual(len(pipe.last_outcome.fetched), 1)
        self.assertIsNone(pipe.last_outcome.selection)

class ModelWritingPipelineTests(PipelineCase):
    def test_feed_time_budget_is_visible_and_still_prepares_shown_rows(self):
        old = article(1, prepared="waiting", ai=None)
        old_id = selections.new_id()
        def seed():
            n = articles.put(self.store, old, NOW, state=old["state"])
            selections.create(self.store, old_id, "scheduled", NOW, [
                {"position": 0, "article_n": n, "why_code": old["why"]["code"],
                 "why_text": old["why"]["text"], "new": 0}])
            selections.show(self.store, old_id, NOW)
        self.store.run(seed)
        gate = threading.Event()
        def slow(url, headers):
            gate.wait(2)
            return response(FEED, rss([("Rates cut", STORY, DATE)]))
        table = fixture_tables()
        table[FEED] = slow
        client = FakeClient(lambda model, call: output(notes=[], terms=[]))
        pipe, ranker, transport = self.make(
            table, ranker=pipeline.LocalRanker(), client=client, start_thread=True,
            ingest_budget=0.05)
        try:
            self.run_update()
        finally:
            gate.set()
        self.assertTrue(pipe.last_outcome.failed)
        self.assertEqual(pipe.last_outcome.reason, "time_budget")
        status = self.shelf()["status"]
        self.assertEqual(status["failed_update_at"], NOW)
        self.assertEqual(status["state"], "update_failed")
        old_row = articles.find(self.store, "a_test0001")
        self.assertEqual(old_row["prepared"], "ready")
        self.assertIsNotNone(old_row["ai"])
        shown = self.shelf()["selection"]
        self.assertEqual(shown["id"], old_id)
        self.assertEqual(shown["rows"][0]["prepared"], "ready")
        self.assertIsNotNone(shown["rows"][0]["summary"])

    def test_selection_is_offered_only_after_selected_rows_are_written(self):
        client = FakeClient(lambda model, n: output(notes=[], terms=[]))
        pipe, ranker, transport = self.make(
            fixture_tables(), ranker=pipeline.LocalRanker(), client=client, start_thread=True)
        self.run_update()
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0][0], "beam-contributor")
        aid = pipe.last_outcome.fetched[0]
        row = articles.find(self.store, aid)
        self.assertEqual(row["prepared"], "ready")
        ai = json.loads(row["ai"])
        self.assertEqual(ai["written_by"]["model"], "beam-contributor")
        self.assertEqual(ai["summary_basis"], "full")
        held = self.store.db.execute("select * from selection").fetchall()
        self.assertEqual(len(held), 1)
        self.assertEqual(self.store.note("pending"), held[0]["id"])
        self.assertIsNone(self.store.note("shown"))
        self.assertEqual(pipe.last_outcome.selection, held[0]["id"])
        log = json.loads(self.store.note("requests"))
        self.assertIn(FEED, [entry["url"] for entry in log])
        # a selection is never persisted with an unprepared row
        self.assertTrue(all(r["prepared"] == "ready" for r in self.store.db.execute(
            "select article.prepared from selection_item join article on article.n = selection_item.article_n")))

    def test_scheduled_update_prepares_shown_waiting_rows_before_offering_a_new_selection(self):
        old = article(1, prepared="waiting", ai=None)
        old_id = selections.new_id()
        def seed():
            n = articles.put(self.store, old, NOW, state=old["state"])
            selections.create(self.store, old_id, "scheduled", NOW, [
                {"position": 0, "article_n": n, "why_code": old["why"]["code"],
                 "why_text": old["why"]["text"], "new": 0}])
            selections.show(self.store, old_id, NOW)
        self.store.run(seed)
        client = FakeClient(lambda model, call: output(notes=[], terms=[]))
        pipe, ranker, transport = self.make(
            fixture_tables(), ranker=pipeline.LocalRanker(), client=client, start_thread=True)
        self.run_update()
        old_row = articles.find(self.store, "a_test0001")
        self.assertEqual(old_row["prepared"], "ready")
        self.assertIsNotNone(old_row["ai"])
        # The old shelf row finished first, before the new selection's rows were written.
        self.assertIn("Opening lines 1.", client.calls[0][2])
        self.assertEqual(self.store.note("shown"), old_id)
        self.assertIsNotNone(self.store.note("pending"))
        shown = self.shelf()["selection"]
        self.assertEqual(shown["id"], old_id)
        self.assertEqual(shown["rows"][0]["prepared"], "ready")
        self.assertIsNotNone(shown["rows"][0]["summary"])

    def test_models_check_prepares_queued_rows_without_waiting_for_an_update(self):
        unprepared = [article(1, prepared="none", ai=None), article(2, prepared="none", ai=None)]
        shown_id = selections.new_id()
        def seed():
            rows = []
            for position, doc in enumerate(unprepared):
                n = articles.put(self.store, doc, NOW, state=doc["state"])
                rows.append({"position": position, "article_n": n, "why_code": doc["why"]["code"],
                             "why_text": doc["why"]["text"], "new": 0})
            selections.create(self.store, shown_id, "scheduled", NOW, rows)
            selections.show(self.store, shown_id, NOW)
        self.store.run(seed)
        client = FakeClient(lambda model, call: output(notes=[], terms=[]))
        pipe, ranker, transport = self.make(
            fixture_tables(), ranker=pipeline.LocalRanker(), client=client, start_thread=True)
        self.service.model_probe = lambda: {"primary": inference.OK, "fallback": inference.OK}
        self.ask("models.check", {})
        deadline = time.monotonic() + 5.0
        while len(client.calls) < 2 and time.monotonic() < deadline:
            self.service.pump()
            time.sleep(0.002)
        self.assertEqual(len(client.calls), 2)
        deadline = time.monotonic() + 5.0
        while pipe._preparing and time.monotonic() < deadline:
            self.service.pump()
            time.sleep(0.002)
        self.assertFalse(pipe._preparing)
        rows = self.shelf()["selection"]["rows"]
        self.assertTrue(all(row["prepared"] == "ready" and row["summary"] for row in rows))
        self.assertIsNone(self.shelf()["status"]["preparing"])

    def test_refresh_prepares_its_new_shown_rows_without_waiting_for_an_update(self):
        old = article(1)
        shown_id = selections.new_id()
        unread = [article(2, prepared="none", ai=None), article(3, prepared="none", ai=None)]
        def seed():
            n = articles.put(self.store, old, NOW, state=old["state"])
            selections.create(self.store, shown_id, "scheduled", NOW, [
                {"position": 0, "article_n": n, "why_code": old["why"]["code"],
                 "why_text": old["why"]["text"], "new": 0}])
            selections.show(self.store, shown_id, NOW)
            for doc in unread:
                articles.put(self.store, doc, NOW, state=doc["state"])
        self.store.run(seed)
        client = FakeClient(lambda model, call: output(notes=[], terms=[]))
        pipe, ranker, transport = self.make(
            fixture_tables(), ranker=pipeline.LocalRanker(), client=client, start_thread=True)
        replied = self.ask("shelf.different", {})
        self.assertTrue(replied["ok"], replied)
        deadline = time.monotonic() + 5.0
        while len(client.calls) < 2 and time.monotonic() < deadline:
            self.service.pump()
            time.sleep(0.002)
        self.assertEqual(len(client.calls), 2)
        deadline = time.monotonic() + 5.0
        while pipe._preparing and time.monotonic() < deadline:
            self.service.pump()
            time.sleep(0.002)
        self.assertFalse(pipe._preparing)
        shown = self.shelf()["selection"]
        self.assertEqual(len(shown["rows"]), 2)
        self.assertTrue(all(row["prepared"] == "ready" and row["summary"] for row in shown["rows"]))
        self.assertIsNone(self.shelf()["status"]["preparing"])

    def test_failed_primary_does_not_offer_a_selection_and_next_update_retries(self):
        def fail(model, n):
            return inference.Result(inference.ERROR, model=model)
        client = FakeClient(fail)
        pipe, ranker, transport = self.make(
            fixture_tables(), ranker=pipeline.LocalRanker(), client=client, start_thread=True)
        self.run_update()
        self.assertEqual(len(client.calls), 1)
        self.assertIsNone(self.store.note("pending"))
        aid = pipe.last_outcome.fetched[0]
        row = articles.find(self.store, aid)
        self.assertEqual(row["prepared"], "none")
        self.assertIsNone(row["ai"])
        # the next update has no new feed article, yet retries the saved-unread row locally
        client.rule = lambda model, n: output(notes=[], terms=[])
        client.calls.clear()
        self.run_update()
        self.assertEqual(len(client.calls), 1)
        self.assertIsNotNone(self.store.note("pending"))
        row = articles.find(self.store, aid)
        self.assertEqual(row["prepared"], "ready")

    def test_one_off_failure_is_replaced_by_another_article_in_the_same_update(self):
        for n in range(1, 8):
            doc = article(n, prepared="none", ai=None)
            self.store.run(lambda d=doc: articles.put(
                self.store, d, NOW, state={"seen": False, "read": False,
                                           "kept": False, "kept_at": None, "hidden": False}))
        def rule(model, call):
            if call == 0:
                return inference.Result(inference.ERROR, model=model)
            return output(notes=[], terms=[])
        client = FakeClient(rule)
        pipe, ranker, transport = self.make(
            fixture_tables(), ranker=pipeline.LocalRanker(), client=client, start_thread=True)
        self.run_update()
        pending = self.store.note("pending")
        self.assertIsNotNone(pending)
        rows = self.store.db.execute(
            "select article.prepared, article.ai from selection_item"
            " join article on article.n = selection_item.article_n"
            " where selection_id = ?", (pending,)).fetchall()
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(row["prepared"] == "ready" and row["ai"] is not None for row in rows))
        self.assertGreaterEqual(len(client.calls), 6)
        self.assertIsNone(self.store.note("shown"))

    def test_offline_limit_failure_leaves_no_pending_selection(self):
        client = FakeClient(lambda model, n: output(notes=[], terms=[]))
        pipe, ranker, transport = self.make(
            fixture_tables(), ranker=pipeline.LocalRanker(), client=client, start_thread=True)
        current = settings.read(self.store)
        limit = current["advanced"]["call_limit"]
        self.store.run(lambda: [
            self.store.db.execute(
                "insert into call_ledger (local_day, started_at, role, purpose, input_bytes)"
                " values (?, ?, 'primary', 'write', 1)", (self.clock.local_day(), NOW))
            for _ in range(limit)])
        # At the limit update.request itself is refused; there is no selection.
        refusal = self.ask("update.request", {})
        self.assertEqual(refusal["error"]["code"], "limit_reached")
        self.assertEqual(client.calls, [])
        self.assertIsNone(self.store.note("pending"))

    def test_slow_write_keeps_shown_selection_until_pending_is_ready_then_swaps(self):
        old = article(1)
        old_id = selections.new_id()
        def seed():
            n = articles.put(self.store, old, NOW, state=old["state"])
            selections.create(self.store, old_id, "scheduled", NOW, [
                {"position": 0, "article_n": n, "why_code": old["why"]["code"],
                 "why_text": old["why"]["text"], "new": 0}])
            selections.show(self.store, old_id, NOW)
        self.store.run(seed)
        entered, release = threading.Event(), threading.Event()
        def slow(model, call):
            entered.set()
            self.assertTrue(release.wait(5.0))
            return output(notes=[], terms=[])
        client = FakeClient(slow)
        pipe, ranker, transport = self.make(
            fixture_tables(), ranker=pipeline.LocalRanker(), client=client, start_thread=True)
        self.assertTrue(self.ask("update.request", {})["ok"])
        deadline = time.monotonic() + 5.0
        while pipe.running and not entered.is_set() and time.monotonic() < deadline:
            self.service.pump()
            entered.wait(0.01)
        self.assertTrue(entered.is_set(), "the fake model was never called")
        during = self.shelf()
        self.assertEqual(during["selection"]["id"], old_id)
        self.assertEqual([row["article_id"] for row in during["selection"]["rows"]], ["a_test0001"])
        self.assertTrue(during["status"]["updating"])
        self.assertIsNone(self.store.note("pending"))
        release.set()
        deadline = time.monotonic() + 5.0
        while pipe.running and time.monotonic() < deadline:
            self.service.pump()
            time.sleep(0.002)
        pipe.join(5)
        pending_id = self.store.note("pending")
        self.assertIsNotNone(pending_id)
        self.assertEqual(self.shelf()["selection"]["id"], old_id)
        committed = self.ask("shelf.commit", {"selection_id": pending_id})
        self.assertTrue(committed["ok"], committed)
        after = self.shelf()
        self.assertEqual(after["selection"]["id"], pending_id)
        self.assertEqual(len(after["selection"]["rows"]), 1)
        row = after["selection"]["rows"][0]
        self.assertEqual(row["article_id"], pipe.last_outcome.fetched[0])
        self.assertEqual(row["prepared"], "ready")
        self.assertIsNotNone(row["headline_rewritten"])
        self.assertIsNotNone(row["summary"])
        self.assertEqual(self.store.note("shown"), pending_id)

    def test_unavailable_models_show_original_headline_and_never_ai_text(self):
        old = article(1, prepared="none", ai=None)
        old_id = selections.new_id()
        def seed():
            n = articles.put(self.store, old, NOW, state=old["state"])
            selections.create(self.store, old_id, "scheduled", NOW, [
                {"position": 0, "article_n": n, "why_code": old["why"]["code"],
                 "why_text": old["why"]["text"], "new": 0}])
            selections.show(self.store, old_id, NOW)
        self.store.run(seed)
        client = FakeClient(lambda model, call: inference.Result(inference.MISSING, model=model))
        result = writer.write_article(self.store, self.clock, client, "a_test0001")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(models.summaries(self.store), "off")
        shelf = self.shelf()
        self.assertEqual(shelf["status"]["summaries"], "off")
        row = shelf["selection"]["rows"][0]
        self.assertEqual(row["prepared"], "none")
        self.assertIsNone(row["headline_rewritten"])
        self.assertIsNone(row["summary"])
        self.assertEqual(row["headline_original"], "Original headline 1")
        self.assertEqual(row["opening_lines"], "Opening lines 1.")
        got = self.ask("article.get", {"id": "a_test0001"})["result"]
        self.assertIsNone(got["ai"])
        self.assertEqual(got["headline_original"], "Original headline 1")
        found = self.ask("library.list", {"view": "all", "query": "Rewritten", "limit": 10})["result"]
        self.assertEqual(found["count"], 0)

class ShutdownTests(PipelineCase):
    def test_pipeline_default_guard_samples_process_memory(self):
        from sill import memory
        pipe = pipeline.Pipeline(self.store, self.clock, start_thread=False)
        self.assertIsInstance(pipe.guard, memory.Guard)
        self.assertEqual(pipe.guard.soft_mb, memory.DEFAULT_SOFT_MB)
        self.assertIs(pipe.guard._read, memory.pss_mb)
        disabled = pipeline.Pipeline(self.store, self.clock, start_thread=False, guard=None)
        self.assertIsNone(disabled.guard)
        old = os.environ.get("SILL_MEMORY_SOFT_MB")
        os.environ["SILL_MEMORY_SOFT_MB"] = "123.5"
        try:
            configured = pipeline.Pipeline(self.store, self.clock, start_thread=False)
            self.assertEqual(configured.guard.soft_mb, 123.5)
        finally:
            if old is None:
                os.environ.pop("SILL_MEMORY_SOFT_MB", None)
            else:
                os.environ["SILL_MEMORY_SOFT_MB"] = old

    def test_stop_unblocks_worker_waiting_for_a_service_step(self):
        pipe, _ranker, _transport = self.make(fixture_tables(), start_thread=True)
        response = self.ask("update.request", {})
        self.assertTrue(response["ok"], response)
        deadline = time.monotonic() + 2
        while pipe._jobs.qsize() == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(pipe._jobs.qsize(), 1)
        worker = pipe._worker
        self.assertIsNotNone(worker)
        self.assertTrue(worker.is_alive())
        self.assertTrue(pipe.stop(timeout=2))
        self.assertFalse(worker.is_alive())
        self.assertFalse(pipe.running)
        self.assertIsNone(self.store.note("failed_update_at"))

    def test_memory_guard_sheds_before_ingestion_and_never_offers_a_selection(self):
        from sill import memory
        guard = memory.Guard(soft_mb=100.0, read=lambda: 150.0)
        pipe, ranker, transport = self.make(fixture_tables(), start_thread=False, guard=guard)
        result = self.ask("update.request", {})
        self.assertTrue(result["ok"], result)
        self.assertTrue(pipe.last_outcome.failed)
        self.assertEqual(pipe.last_outcome.reason, "memory_shed")
        self.assertIsNone(self.store.note("pending"))
        self.assertEqual(ranker.calls, [])
        self.assertIsNotNone(self.store.note("failed_update_at"))
        shelf = self.shelf()
        self.assertFalse(shelf["status"]["updating"])
        self.assertIsNotNone(self.store.note("checked_at"))

    def test_memory_guard_sheds_after_ingestion_before_model_call(self):
        from sill import memory
        # Guard trips only after ingestion: the mock read is checked at start, after
        # ingestion and before ranking; start returns 50 MB once, then 150 MB.
        guard = memory.Guard(soft_mb=100.0, read=lambda: 50.0)
        table = fixture_tables()
        values = iter([50.0, 150.0, 150.0, 150.0])
        guard._read = lambda: next(values, 150.0)
        pipe, ranker, transport = self.make(table, start_thread=False, guard=guard)
        result = self.ask("update.request", {})
        self.assertTrue(result["ok"], result)
        self.assertEqual(pipe.last_outcome.reason, "memory_shed")
        self.assertEqual(ranker.calls, [])
        self.assertIsNone(self.store.note("pending"))

class PumpLoopTests(unittest.TestCase):
    def test_threaded_pipeline_progresses_under_a_pumping_loop(self):
        # The daemon's GLib loop calls service.pump() on a timer. Here a timer plays that role:
        # the worker's store steps are served from the loop thread and the pass completes.
        import tempfile
        from pathlib import Path
        import gi
        gi.require_version("GLib", "2.0")
        from gi.repository import GLib
        from sill.clock import Clock
        from sill.store import Store
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp), NOW)
            try:
                clock = Clock(fixed=NOW)
                feed = registry.Source(id="fixture", name="Fixture", type="news", kind="news", label="News",
                                       areas=(), url=FEED, role="feed")
                fetcher = http.Fetcher(FakeTransport(fixture_tables()), clock=lambda: NOW)
                retriever = retrieval.Retriever(fetcher, provider=None)
                pipe = pipeline.Pipeline(store, clock, fetcher=fetcher, retriever=retriever,
                                         sources=lambda: (feed,), start_thread=True)
                service = core.Service(store, clock, "dev-a", dev=True, updater=pipe)
                service.set_updater(pipe)
                loop = GLib.MainLoop()
                state = {"seen": []}

                def tick():
                    state["seen"].extend(service.take_events())
                    if not pipe.running and state["seen"]:
                        state["seen"].extend(service.take_events())
                        loop.quit()
                        return False
                    return True

                GLib.timeout_add(5, tick)
                self.assertTrue(service.call(json.dumps({"v": 1, "id": 1, "method": "update.request", "params": {}}))[0])
                GLib.timeout_add(5000, loop.quit)
                loop.run()
                self.assertTrue(state["seen"])
                self.assertFalse(pipe.running)
                self.assertEqual(pipe.last_outcome.fetched, [STORY_ID])
            finally:
                store.close()

if __name__ == "__main__":
    unittest.main()
