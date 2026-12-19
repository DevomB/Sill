"""models.check, the preparation queue, and the update scheduler, against the store only."""

from __future__ import annotations

import json
import unittest

from support import NOW, StoreCase, article, selection_of

from sill import inference, ledger, models, scheduler, settings

LATER = "2026-11-15T15:00:00Z"
NEXT = "2026-11-15T16:00:00Z"

class ModelsCheck(StoreCase):
    dev = True

    def probe(self, result):
        self.service.model_probe = lambda: result

    def test_check_persists_both_states_and_reports_them(self):
        self.probe({"primary": inference.OK, "fallback": inference.SIGNED_OUT})
        before = len(self.events)
        result = self.result("models.check", {})
        self.assertEqual(result["models"], [
            {"model": "ci/deepseek-v4.1-flash-1214", "role": "primary",
             "state": "ready", "checked_at": NOW},
            {"model": "ci/gemini-3.8-flash", "role": "fallback",
             "state": "signed_out", "checked_at": NOW},
        ])
        self.assertEqual(self.shelf()["status"]["models"], result["models"])
        self.assertEqual(self.shelf()["status"]["summaries"], "on")
        self.assertEqual(len(self.events), before + 1)
        self.assertIn("status", self.events[-1]["topics"])

    def test_a_second_check_at_the_same_time_changes_nothing(self):
        self.probe((inference.OK, "two models"))
        self.result("models.check", {})
        again = self.quiet("models.check", {})
        self.assertEqual([item["state"] for item in again["models"]], ["ready", "ready"])

    def test_a_check_at_a_new_time_records_the_new_time(self):
        self.put(article(1))
        self.place(selection_of("s_test0001", [article(1)], committed_at=NOW), "shown")
        self.probe((inference.MISSING, "no key"))
        self.result("models.check", {})
        self.clock.set(LATER)
        result = self.result("models.check", {})
        self.assertEqual({item["state"] for item in result["models"]}, {"missing"})
        self.assertEqual({item["checked_at"] for item in result["models"]}, {LATER})
        status = self.shelf()["status"]
        self.assertEqual(status["summaries"], "off")
        self.assertEqual(status["state"], "summaries_off")

    def test_a_ready_model_queues_unprepared_rows_of_the_shown_selection(self):
        prepared = article(1)
        unprepared = article(2, prepared="none", ai=None)
        self.put(prepared, unprepared)
        self.place(selection_of("s_test0001", [prepared, unprepared], committed_at=NOW), "shown")
        self.assertIsNone(self.shelf()["status"]["preparing"])
        self.probe({"primary": inference.OK, "fallback": inference.SIGNED_OUT})
        self.result("models.check", {})
        status = self.shelf()["status"]
        self.assertEqual(status["preparing"], {"ready": 1, "total": 2})
        self.assertEqual(status["state"], "preparing")
        self.assertEqual(self.shelf()["selection"]["rows"][1]["prepared"], "waiting")

    def test_no_queue_when_the_limit_is_reached(self):
        unprepared = article(1, prepared="none", ai=None)
        self.put(unprepared)
        self.place(selection_of("s_test0001", [unprepared], committed_at=NOW), "shown")
        limit = settings.read(self.store)["advanced"]["call_limit"]
        self.store.run(lambda: [
            self.store.db.execute(
                "insert into call_ledger (local_day, started_at, role, purpose, input_bytes)"
                " values (?, ?, 'primary', 'write', 1)", (self.clock.local_day(), NOW))
            for _ in range(limit)])
        self.probe({"primary": inference.OK, "fallback": inference.OK})
        self.result("models.check", {})
        self.assertIsNone(self.shelf()["status"]["preparing"])
        self.assertEqual(self.shelf()["selection"]["rows"][0]["prepared"], "none")

    def test_unavailable_models_return_queued_rows_to_none(self):
        unprepared = article(1, prepared="waiting", ai=None)
        self.put(unprepared)
        self.place(selection_of("s_test0001", [unprepared], committed_at=NOW), "shown")
        self.probe({"primary": inference.PLAN_LIMIT, "fallback": inference.SIGNED_OUT})
        self.result("models.check", {})
        status = self.shelf()["status"]
        self.assertEqual(status["summaries"], "off")
        self.assertIsNone(status["preparing"])
        self.assertEqual(status["state"], "summaries_off")
        self.assertEqual(self.shelf()["selection"]["rows"][0]["prepared"], "none")

class FakeUpdater:
    def __init__(self, store):
        self.store = store
        self.running = False
        self.offline = False
        self._start_thread = True
        self.requests = 0

    def request(self):
        self.requests += 1
        self.store.touch("status")
        return {}

class SchedulerTests(StoreCase):
    dev = True

    def setUp(self):
        super().setUp()
        self.updater = FakeUpdater(self.store)
        self.service.set_updater(self.updater)
        self.put(article(1))
        self.place(selection_of("s_test0001", [article(1)], committed_at=NOW), "shown")

    def test_next_update_is_one_interval_after_the_shown_update(self):
        status = self.shelf()["status"]
        self.assertEqual(status["updated_at"], NOW)
        self.assertEqual(status["next_update_at"], NEXT)

    def test_tick_waits_until_due_then_starts_one_update(self):
        self.assertEqual(self.service.scheduler_tick(), "waiting")
        self.assertEqual(self.updater.requests, 0)
        self.clock.set(NEXT)
        self.assertEqual(self.service.scheduler_tick(), "started")
        self.assertEqual(self.updater.requests, 1)

    def test_paused_offline_busy_and_limit_have_no_next_update(self):
        self.updater.running = True
        self.assertIsNone(self.shelf()["status"]["next_update_at"])
        self.assertEqual(self.service.scheduler_tick(), "busy")
        self.updater.running = False
        self.updater.offline = True
        self.assertIsNone(self.shelf()["status"]["next_update_at"])
        self.assertEqual(self.service.scheduler_tick(), "offline")
        self.updater.offline = False
        self.result("settings.set", {"changes": {"updates": {"paused": True}}})
        self.assertIsNone(self.shelf()["status"]["next_update_at"])
        self.assertEqual(self.service.scheduler_tick(), "paused")
        self.result("settings.set", {"changes": {"updates": {"paused": False}}})
        limit = settings.read(self.store)["advanced"]["call_limit"]
        self.store.run(lambda: [
            self.store.db.execute(
                "insert into call_ledger (local_day, started_at, role, purpose, input_bytes)"
                " values (?, ?, 'primary', 'write', 1)", (self.clock.local_day(), NOW))
            for _ in range(limit)])
        self.assertIsNone(self.shelf()["status"]["next_update_at"])
        self.assertEqual(self.service.scheduler_tick(), "limit_reached")

    def test_no_catch_up_skips_missed_intervals_to_the_next_future_slot(self):
        self.result("settings.set", {"changes": {"updates": {"catch_up": False}}})
        self.clock.set("2026-11-16T00:00:00Z")
        self.assertEqual(self.shelf()["status"]["next_update_at"], "2026-11-16T04:00:00Z")
        self.assertEqual(self.service.scheduler_tick(), "waiting")

    def test_catch_up_runs_one_missed_update(self):
        self.clock.set("2026-11-16T00:00:00Z")
        self.assertEqual(self.service.scheduler_tick(), "started")
        self.assertEqual(self.updater.requests, 1)
