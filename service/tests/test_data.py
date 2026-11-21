"""What a store holds over time: the call ledger, expiry, Clear, the export and the two resets."""

from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
import time
import unittest
import zipfile
from datetime import timedelta
from pathlib import Path

from support import NOW, StoreCase, article, problems, selection_of

from sill import CONTRACT, VERSION, ledger, settings
from sill.clock import format_time, parse_time

S1, S2, P = "s_test000001", "s_test000002", "s_test000009"
MARK = "quillwort7731"      # one word, found nowhere else in a store


def a(n: int) -> str:
    return f"a_test{n:04d}"


def at(days: int = 0, seconds: int = 0) -> str:
    """A time counted from the harness's NOW."""
    return format_time(parse_time(NOW) + timedelta(days=days, seconds=seconds))


def marked(n: int, **changes) -> dict:
    """An article whose retrieved text and AI text both hold MARK."""
    document = article(n, body=[{"type": "paragraph", "text": f"A {MARK} grows here."}], **changes)
    document["ai"]["summary"] = f"About the {MARK}."
    return document


class Seeded(StoreCase):
    dev = True

    def setUp(self):
        super().setUp()
        self.zone("UTC")

    def zone(self, name: str) -> None:
        """Run the rest of the test in this time zone. The ledger's day is a local one."""
        was = os.environ.get("TZ")

        def restore():
            if was is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = was
            time.tzset()

        os.environ["TZ"] = name
        time.tzset()
        self.addCleanup(restore)

    def hold(self, selection_id: str, numbers, place: str = "shown", **more) -> None:
        """Store these articles and a selection of them."""
        documents = [article(n) for n in numbers]
        self.put(*documents)
        self.place(selection_of(selection_id, documents, **more), place)

    def clock_at(self, stamp: str) -> None:
        self.quiet("dev.set_clock", {"now": stamp})

    def held(self, n: int) -> bool:
        return self.ask("article.get", {"id": a(n)})["ok"]

    def all_held(self, numbers) -> list:
        return [n for n in numbers if self.held(n)]

    def listed(self, view: str = "all") -> list:
        rows = self.quiet("library.list", {"view": view, "limit": 100})["rows"]
        return sorted(row["article_id"] for row in rows)

    def calls(self) -> dict:
        return self.shelf()["status"]["calls"]

    def state_of_shelf(self) -> str:
        return self.shelf()["status"]["state"]

    def count(self, table: str) -> int:
        return self.store.db.execute(f"select count(*) from {table}").fetchone()[0]

    def files(self) -> bytes:
        """Every byte the data directory holds."""
        return b"".join(path.read_bytes() for path in sorted(self.directory.iterdir()) if path.is_file())

    def killed_before_tidying(self, work):
        """Do `work` in a service that is killed once the change is stored and before its files are
        tidied, and go on in the service that starts next on what it left. Returns what `work` gave."""
        self.store.tidy = lambda: None                  # the kill falls here
        result = work()
        left = tempfile.TemporaryDirectory()
        self.addCleanup(left.cleanup)
        for path in self.directory.iterdir():           # the store with its log, since nothing was closed
            shutil.copy2(path, left.name)
        self.directory = Path(left.name)
        self.assertIn(MARK.encode(), self.files(), "the kill left nothing to tidy, so this shows nothing")
        self.open()
        return result

    def assert_mark_gone(self) -> None:
        held = self.files()
        self.assertNotIn(MARK.encode(), held, "the text is still in the files")
        self.assertNotIn(MARK.encode().hex().encode(), held, "the search index still holds the word")

    def outside(self) -> Path:
        """A directory that is not Sill's, for an export."""
        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        return Path(made.name)


class Ledger(Seeded):
    def test_a_new_store_has_counted_nothing(self):
        self.assertEqual(self.calls(), {
            "day": "2026-11-15", "used": 0, "limit": 40,
            "by_provider": {"claude": 0, "codex": 0}, "recent_per_update": None})

    def test_each_attempt_is_counted_for_its_provider(self):
        self.assertEqual(self.changed("dev.count_call", {"provider": "claude"}, "status"), {"used": 1})
        self.assertEqual(
            self.changed("dev.count_call", {"provider": "codex", "input_bytes": 1200}, "status"), {"used": 2})
        self.assertEqual(
            self.changed("dev.count_call", {"provider": "claude", "input_bytes": 0}, "status"), {"used": 3})
        calls = self.calls()
        self.assertEqual((calls["used"], calls["by_provider"]), (3, {"claude": 2, "codex": 1}))
        stored = self.store.db.execute(
            "select local_day, started_at, provider, input_bytes, outcome from call_ledger order by id").fetchall()
        self.assertEqual([tuple(row) for row in stored], [
            ("2026-11-15", NOW, "claude", 0, None), ("2026-11-15", NOW, "codex", 1200, None),
            ("2026-11-15", NOW, "claude", 0, None)])

    def test_an_attempt_that_failed_stays_counted(self):
        self.result("dev.count_call", {"provider": "claude"})
        number = self.store.db.execute("select id from call_ledger").fetchone()[0]
        self.store.run(lambda: ledger.finish(self.store, number, "failed", 1.5))
        self.assertEqual(self.calls()["used"], 1)
        self.assertEqual(self.store.db.execute("select outcome from call_ledger").fetchone()[0], "failed")

    def test_at_the_limit_an_attempt_is_refused_and_not_stored(self):
        self.result("settings.set", {"changes": {"advanced": {"call_limit": 2}}})
        self.result("dev.count_call", {"provider": "claude"})
        self.result("dev.count_call", {"provider": "codex"})
        for provider in ("claude", "codex"):        # one limit across both
            error = self.refusal("dev.count_call", {"provider": provider})
            self.assertEqual((error["code"], error["message"]), ("limit_reached", "Today's model calls are used."))
        self.assertEqual(self.count("call_ledger"), 2)
        self.assertEqual(self.calls()["used"], 2)

    def test_at_the_limit_the_shelf_says_so_and_saved_articles_still_open(self):
        self.hold(S1, [1])
        self.result("settings.set", {"changes": {"advanced": {"call_limit": 2}}})
        self.result("dev.count_call", {"provider": "claude"})
        self.assertEqual(self.state_of_shelf(), "up_to_date")
        self.result("dev.count_call", {"provider": "claude"})
        self.assertEqual(self.state_of_shelf(), "processing_limit")
        self.assertEqual(self.quiet("article.get", {"id": a(1)})["id"], a(1))
        self.assertEqual(self.quiet("selection.get", {"id": S1})["id"], S1)
        self.changed("settings.set", {"changes": {"advanced": {"call_limit": 3}}}, "settings", "status")
        self.assertEqual(self.state_of_shelf(), "up_to_date")

    def test_lowering_the_limit_to_what_is_used_reaches_it_at_once(self):
        self.hold(S1, [1])
        for _ in range(3):
            self.result("dev.count_call", {"provider": "claude"})
        self.changed("settings.set", {"changes": {"advanced": {"call_limit": 3}}}, "settings", "status")
        self.assertEqual(self.state_of_shelf(), "processing_limit")
        self.result("settings.set", {"changes": {"advanced": {"call_limit": 2}}})
        self.assertEqual(self.state_of_shelf(), "processing_limit")
        calls = self.calls()
        self.assertEqual((calls["used"], calls["limit"]), (3, 2))
        self.assertEqual(self.refusal("dev.count_call", {"provider": "codex"})["code"], "limit_reached")

    def test_the_limit_comes_before_a_selection_that_waits(self):
        self.hold(S1, [1])
        self.hold(P, [2], "pending")
        self.result("settings.set", {"changes": {"advanced": {"call_limit": 2}}})
        self.assertEqual(self.state_of_shelf(), "new_selection_ready")
        for _ in range(2):
            self.result("dev.count_call", {"provider": "codex"})
        shelf = self.shelf()
        self.assertEqual(shelf["status"]["state"], "processing_limit")
        self.assertEqual(shelf["pending"]["selection_id"], P, "it can still be shown")

    def test_before_the_first_selection_the_state_is_the_first_launch(self):
        self.result("settings.set", {"changes": {"advanced": {"call_limit": 2}}})
        for _ in range(2):
            self.result("dev.count_call", {"provider": "claude"})
        self.assertEqual(self.state_of_shelf(), "first_launch")

    def test_the_count_starts_again_at_local_midnight_east_of_utc(self):
        self.zone("Pacific/Auckland")       # thirteen hours ahead on this date
        self.clock_at("2026-11-15T10:59:59Z")
        self.result("dev.count_call", {"provider": "claude"})
        calls = self.calls()
        self.assertEqual((calls["day"], calls["used"]), ("2026-11-15", 1))
        self.clock_at("2026-11-15T11:00:00Z")
        calls = self.calls()
        self.assertEqual((calls["day"], calls["used"]), ("2026-11-16", 0))
        self.assertEqual(self.result("dev.count_call", {"provider": "codex"}), {"used": 1})
        self.clock_at("2026-11-15T10:59:59Z")
        self.assertEqual(self.calls()["by_provider"], {"claude": 1, "codex": 0}, "each day keeps its own count")

    def test_the_count_starts_again_at_local_midnight_west_of_utc(self):
        self.zone("America/Los_Angeles")    # eight hours behind on this date
        self.clock_at("2026-11-15T07:59:59Z")
        self.result("dev.count_call", {"provider": "claude"})
        calls = self.calls()
        self.assertEqual((calls["day"], calls["used"]), ("2026-11-14", 1))
        self.clock_at("2026-11-15T08:00:00Z")
        calls = self.calls()
        self.assertEqual((calls["day"], calls["used"]), ("2026-11-15", 0))

    def test_reaching_the_limit_ends_with_the_day(self):
        self.hold(S1, [1])
        self.result("settings.set", {"changes": {"advanced": {"call_limit": 2}}})
        for _ in range(2):
            self.result("dev.count_call", {"provider": "claude"})
        self.assertEqual(self.state_of_shelf(), "processing_limit")
        self.clock_at("2026-11-16T00:00:00Z")
        self.assertEqual(self.state_of_shelf(), "up_to_date")
        self.assertEqual(self.result("dev.count_call", {"provider": "claude"}), {"used": 1})

    def test_the_count_is_still_there_after_a_restart(self):
        self.result("dev.count_call", {"provider": "claude", "input_bytes": 10})
        self.result("dev.count_call", {"provider": "codex"})
        self.open()
        calls = self.calls()
        self.assertEqual((calls["used"], calls["by_provider"]), (2, {"claude": 1, "codex": 1}))
        self.assertEqual(self.result("dev.count_call", {"provider": "claude"}), {"used": 3})

    def test_what_is_refused(self):
        cases = (
            {}, {"provider": "gemini"}, {"provider": None}, {"provider": ["claude"]},
            {"provider": "claude", "input_bytes": -1}, {"provider": "claude", "input_bytes": 1.0},
            {"provider": "claude", "input_bytes": True}, {"provider": "claude", "input_bytes": "5"},
            {"provider": "claude", "input_bytes": None}, {"provider": "claude", "input_bytes": 2 ** 31},
            {"provider": "claude", "purpose": "summary"},
        )
        for params in cases:
            with self.subTest(params=params):
                self.assertEqual(self.refusal("dev.count_call", params)["code"], "invalid_params")
        self.assertEqual(self.count("call_ledger"), 0)


class WithoutDev(StoreCase):
    def test_the_development_methods_are_not_there(self):
        for method in ("dev.count_call", "dev.sweep", "dev.set_clock", "dev.put_article", "dev.put_selection"):
            with self.subTest(method=method):
                self.assertEqual(self.refusal(method, {})["code"], "unknown_method")

    def test_the_data_methods_are(self):
        self.assertEqual(self.quiet("data.clear", {}), {"removed": 0, "remaining": 0})
        self.assertEqual(self.quiet("data.reset", {"scope": "learning", "confirm": "learning"}), {"export": None})


class Expiry(Seeded):
    def sweep(self) -> int:
        return self.result("dev.sweep", {})["expired"]

    def test_an_article_goes_fourteen_days_after_it_was_fetched(self):
        self.put(article(1))
        self.clock_at(at(days=14, seconds=-1))
        self.assertEqual(self.quiet("dev.sweep", {}), {"expired": 0})
        self.assertTrue(self.held(1))
        self.clock_at(at(days=14))
        self.assertEqual(self.changed("dev.sweep", {}, "library", "shelf", "article:" + a(1)), {"expired": 1})
        self.assertEqual(self.refusal("article.get", {"id": a(1)})["code"], "not_found")
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.quiet("dev.sweep", {}), {"expired": 0})

    def test_the_age_is_counted_from_the_fetch_not_from_when_it_was_stored(self):
        self.put(article(1, fetched_at=at(days=-14)), article(2, fetched_at=at(days=-14, seconds=1)))
        self.assertEqual(self.sweep(), 1)
        self.assertEqual(self.all_held((1, 2)), [2])

    def test_moving_the_clock_removes_nothing_by_itself(self):
        self.put(article(1))
        self.clock_at(at(days=30))
        self.assertTrue(self.held(1))
        self.assertEqual(self.listed(), [a(1)])

    def test_what_does_not_expire(self):
        self.put(article(1, state={"kept": True}), article(2, kind="primer"), article(5))
        self.hold(S1, [3])
        self.hold(P, [4], "pending")
        self.clock_at(at(days=400))
        self.assertEqual(self.sweep(), 1)
        self.assertEqual(self.all_held(range(1, 6)), [1, 2, 3, 4])
        self.assertEqual(self.listed("kept"), [a(1)])
        self.assertEqual(self.quiet("selection.get", {"id": P})["rows"][0]["article_id"], a(4))

    def test_a_seen_article_expires_like_any_other(self):
        self.put(article(1, state={"seen": True}))
        self.clock_at(at(days=14))
        # A seen article is not saved unread, so the shelf shows nothing different.
        self.assertEqual(self.changed("dev.sweep", {}, "library", "article:" + a(1)), {"expired": 1})

    def test_an_article_no_longer_kept_goes_at_the_next_check(self):
        self.put(article(1, state={"kept": True}))
        self.clock_at(at(days=30))
        self.assertEqual(self.sweep(), 0)
        self.result("article.set", {"id": a(1), "kept": False})
        self.assertTrue(self.held(1))
        self.assertEqual(self.sweep(), 1)

    def test_a_selection_that_was_replaced_no_longer_holds_its_articles(self):
        self.hold(S1, [1, 2])
        self.clock_at(at(days=20))
        self.hold(S2, [3], created_at=at(days=20))
        self.assertEqual(self.sweep(), 2)
        self.assertEqual(self.all_held((1, 2, 3)), [3])
        self.assertEqual(self.refusal("selection.get", {"id": S1})["code"], "not_found")
        self.assertEqual(self.count("selection"), 1, "a selection with no row left is not kept")
        shelf = self.shelf()
        self.assertEqual([row["article_id"] for row in shelf["selection"]["rows"]], [a(3)])
        self.assertEqual(shelf["status"]["updated_at"], at(days=20))

    def test_the_last_update_is_remembered_when_its_articles_have_gone(self):
        self.hold(S1, [1, 2])
        self.result("shelf.mark_seen", {"selection_id": S1})
        self.put(article(3, fetched_at=at(days=10)))
        self.clock_at(at(days=10))
        self.result("shelf.different", {})          # a selection of saved unread articles; no update ran
        self.clock_at(at(days=14))
        self.assertEqual(self.sweep(), 2)
        self.assertEqual(self.refusal("selection.get", {"id": S1})["code"], "not_found")
        shelf = self.shelf()
        self.assertEqual([row["article_id"] for row in shelf["selection"]["rows"]], [a(3)])
        self.assertEqual(shelf["status"]["updated_at"], NOW, "when Sill last updated has not changed")

    def test_the_records_outlive_the_article(self):
        self.hold(S1, [1, 2, 3])
        self.result("article.set", {"id": a(1), "hidden": True})
        self.result("article.reading", {"id": a(2), "reached_end": True})
        note = self.result("feedback.add", {"article_id": a(3), "direction": "less", "scope": "source"})
        self.hold(S2, [4])
        self.clock_at(at(days=14))
        self.assertEqual(self.sweep(), 4 - 1)
        self.assertEqual(self.all_held(range(1, 5)), [4])
        self.assertEqual((self.count("hidden"), self.count("reading"), self.count("feedback")), (1, 1, 1))
        self.assertEqual(
            tuple(self.store.db.execute("select article_id, topic, subject from reading").fetchone()),
            (a(2), "Test topic", "Test subject"))
        # The same three are fetched again.
        for n in (1, 2, 3):
            self.result("dev.put_article", {"document": article(n, fetched_at=at(days=14)), "as": "fetched"})
        self.assertTrue(self.state(a(1))["hidden"], "a hidden article stays hidden")
        self.assertEqual(self.listed(), [a(2), a(3), a(4)])
        state = self.state(a(2))
        self.assertEqual((state["read"], state["seen"]), (True, True))
        different = self.shelf()["different"]
        self.assertEqual(different["saved_unread"], 1, "neither the hidden one nor the one read")
        self.result("shelf.different", {})
        self.assertEqual([row["article_id"] for row in self.shelf()["selection"]["rows"]], [a(3)])
        self.assertEqual(self.result("feedback.undo", {"feedback_id": note["feedback_id"]}), {})
        self.assertEqual(self.count("feedback"), 0)

    def test_an_event_names_at_most_sixteen_topics(self):
        self.put(*(article(n) for n in range(1, 21)))
        self.clock_at(at(days=14))
        self.assertEqual(self.result("dev.sweep", {}), {"expired": 20})
        self.assertEqual(
            self.events[-1]["topics"], ["library", "shelf"] + ["article:" + a(n) for n in range(1, 15)])
        self.assertEqual(self.all_held(range(1, 21)), [])

    def test_the_service_gives_its_caller_the_event_to_raise(self):
        self.put(article(1))
        self.assertIsNone(self.service.sweep())
        self.clock_at(at(days=14))
        before = self.store.rev()
        event = self.service.sweep()
        self.assertEqual(problems(event, "envelope.json#/$defs/event"), [])
        self.assertEqual(event["topics"], ["library", "shelf", "article:" + a(1)])
        self.assertEqual((event["rev"], self.store.rev()), (before + 1, before + 1))
        self.assertIsNone(self.service.sweep())

    def test_the_text_of_an_expired_article_leaves_the_files(self):
        self.put(marked(1), article(2, fetched_at=at(days=1)))
        self.assertIn(MARK.encode(), self.files())
        self.clock_at(at(days=14))
        self.assertEqual(self.sweep(), 1)
        self.assert_mark_gone()
        self.assertEqual(self.listed(), [a(2)])
        found = self.quiet("library.list", {"view": "all", "query": "article 2", "limit": 5})
        self.assertEqual([row["article_id"] for row in found["rows"]], [a(2)], "the search still works")

    def test_the_text_leaves_the_files_of_a_service_killed_as_it_expired(self):
        self.put(marked(1), article(2, fetched_at=at(days=1)))
        self.clock_at(at(days=14))
        self.assertEqual(self.killed_before_tidying(self.sweep), 1)
        self.assert_mark_gone()
        self.assertEqual(self.listed(), [a(2)])

    def test_an_expired_article_is_gone_after_a_restart_too(self):
        self.put(article(1), article(2, state={"kept": True}))
        self.clock_at(at(days=14))
        self.sweep()
        self.open()
        self.assertEqual(self.listed(), [a(2)])
        self.assertEqual(self.quiet("library.list", {"view": "all", "query": "article 1", "limit": 5})["rows"], [])


class Clear(Seeded):
    def test_it_removes_saved_articles_whatever_their_age(self):
        self.put(article(1), article(2, state={"seen": True}))
        result = self.changed("data.clear", {}, "library", "shelf", "article:" + a(1), "article:" + a(2))
        self.assertEqual(result, {"removed": 2, "remaining": 0})
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.quiet("data.clear", {}), {"removed": 0, "remaining": 0})

    def test_what_it_leaves(self):
        self.put(article(1, state={"kept": True}), article(5), article(6, state={"hidden": True}))
        self.hold(S1, [2])
        self.hold(P, [3], "pending")
        self.hold("s_test000003", [4], "past")
        self.assertEqual(self.result("data.clear", {}), {"removed": 3, "remaining": 3})
        self.assertEqual(self.all_held(range(1, 7)), [1, 2, 3])
        shelf = self.shelf()
        self.assertEqual([row["article_id"] for row in shelf["selection"]["rows"]], [a(2)])
        self.assertEqual(shelf["pending"]["selection_id"], P)
        self.assertEqual(self.refusal("selection.get", {"id": "s_test000003"})["code"], "not_found")
        self.assertEqual(self.listed("kept"), [a(1)])

    def test_nothing_to_remove_raises_nothing(self):
        self.put(article(1, state={"kept": True}))
        self.hold(S1, [2])
        self.assertEqual(self.quiet("data.clear", {}), {"removed": 0, "remaining": 2})

    def test_an_explainer_stays_while_an_article_that_stays_links_to_it(self):
        def linked(n, target):
            return article(n, deeper=[{"label": "primer", "article_id": a(target), "headline": "An explainer"}])
        self.put(
            article(11, kind="primer"), article(12, kind="primer"), article(13, kind="primer"),
            article(14, kind="primer"),
            linked(1, 11),                              # kept, links to 11
            linked(2, 12),                              # goes, so 12 goes
            article(3),
        )
        self.put(dict(article(11, kind="primer"), deeper=[
            {"label": "primer", "article_id": a(13), "headline": "A second explainer"}]))   # 11 links on to 13
        self.result("article.set", {"id": a(1), "kept": True})
        result = self.result("data.clear", {})
        self.assertEqual(self.all_held((1, 2, 3, 11, 12, 13, 14)), [1, 11, 13])
        self.assertEqual(result, {"removed": 4, "remaining": 3})
        document = self.quiet("article.get", {"id": a(1)})
        self.assertEqual(self.quiet("article.get", {"id": document["deeper"][0]["article_id"]})["kind"], "primer")

    def test_records_settings_and_the_ledger_stay(self):
        self.hold(S1, [1, 2, 3])
        self.result("article.set", {"id": a(1), "hidden": True})
        self.result("article.reading", {"id": a(2), "reached_end": True})
        note = self.result("feedback.add", {"article_id": a(3), "direction": "more", "scope": "subject"})
        self.result("settings.set", {"changes": {"general": {"shelf_edge": "left"}}})
        self.result("dev.count_call", {"provider": "claude"})
        self.hold(S2, [4])
        before = self.quiet("settings.get", {})
        self.assertEqual(self.result("data.clear", {}), {"removed": 3, "remaining": 1})
        self.assertEqual((self.count("hidden"), self.count("reading"), self.count("feedback")), (1, 1, 1))
        self.assertEqual(self.quiet("settings.get", {}), before)
        self.assertEqual(self.calls()["used"], 1)
        self.result("dev.put_article", {"document": article(1), "as": "fetched"})
        self.assertTrue(self.state(a(1))["hidden"], "a hidden article stays hidden after Clear")
        self.assertEqual(self.result("feedback.undo", {"feedback_id": note["feedback_id"]}), {})

    def test_the_cleared_text_leaves_the_files(self):
        self.put(marked(1), article(2, state={"kept": True}))
        self.result("data.clear", {})
        self.assert_mark_gone()
        self.assertEqual(self.listed(), [a(2)])

    def test_the_cleared_text_leaves_the_files_of_a_service_killed_as_it_cleared(self):
        self.put(marked(1), article(2, state={"kept": True}))
        self.killed_before_tidying(lambda: self.result("data.clear", {}))
        self.assert_mark_gone()
        self.assertEqual(self.listed(), [a(2)])

    def test_it_takes_no_parameter(self):
        self.put(article(1))
        for params in ({"all": True}, {"confirm": "clear"}):
            self.assertEqual(self.refusal("data.clear", params)["code"], "invalid_params")
        self.assertTrue(self.held(1))


class Filled(Seeded):
    """A store that holds one of everything an export carries."""

    def fill(self) -> dict:
        self.hold(S1, [1, 2, 3, 4])
        self.result("shelf.mark_seen", {"selection_id": S1})
        self.clock_at(at(seconds=60))
        self.result("article.set", {"id": a(1), "kept": True})
        self.result("article.set", {"id": a(2), "hidden": True})
        self.result("article.reading", {"id": a(3), "reached_end": True})
        note = self.result("feedback.add", {"article_id": a(4), "direction": "less", "scope": "topic"})
        self.result("settings.set", {"changes": {
            "general": {"shelf_edge": "left"}, "advanced": {"call_limit": 12},
            "interests": {"topics": {"Shipping": "more"}, "primers": "sometimes"},
            "level": {"areas": {"AI and technology": "comfortable"}, "notes": "detailed"}}})
        self.result("dev.count_call", {"provider": "claude", "input_bytes": 900})
        self.result("dev.count_call", {"provider": "codex", "input_bytes": 100})
        self.clock_at(at(days=1))
        self.result("dev.count_call", {"provider": "claude", "input_bytes": 50})
        return note

    def read(self, path: str) -> dict:
        """The parts of an export, each as what it holds."""
        parts = {}
        with zipfile.ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            for name in archive.namelist():
                text = archive.read(name).decode("utf-8")
                if name.endswith(".jsonl"):
                    parts[name] = [json.loads(line) for line in text.splitlines()]
                else:
                    parts[name] = json.loads(text)
        return parts


class Export(Filled):
    def test_one_new_private_file_holds_what_the_brief_lists(self):
        note = self.fill()
        folder = self.outside()
        path = self.quiet("data.export", {"directory": str(folder)})["path"]
        self.assertEqual(path, str(folder.resolve() / "sill-export-20261116T120000Z.zip"))
        self.assertEqual([entry.name for entry in folder.iterdir()], ["sill-export-20261116T120000Z.zip"])
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        parts = self.read(path)
        self.assertEqual(sorted(parts), [
            "calls.jsonl", "feedback.jsonl", "hidden.jsonl", f"kept/{a(1)}.json", "manifest.json",
            "reading.jsonl", "settings.json"])
        self.assertEqual(parts["manifest.json"], {
            "format": 1, "service": VERSION, "contract": CONTRACT, "storage": 3,
            "exported_at": at(days=1), "store_created_at": NOW,
            "records": {"feedback": 1, "hidden": 1, "reading": 4, "call_days": 2, "kept": 1},
            "kept": [{"article_id": a(1), "kept_at": at(seconds=60)}]})
        self.assertEqual(parts["settings.json"], self.quiet("settings.get", {}))
        self.assertEqual(parts["settings.json"]["general"]["shelf_edge"], "left")
        self.assertEqual(parts["feedback.jsonl"], [{
            "id": note["feedback_id"], "article_id": a(4), "direction": "less", "scope": "topic",
            "detail": None, "topic": "Test topic", "subject": "Test subject", "source_name": "Test Source",
            "added_topic": None, "created_at": at(seconds=60)}])
        self.assertEqual(parts["hidden.jsonl"], [{"article_id": a(2), "hidden_at": at(seconds=60)}])
        self.assertEqual(parts["reading.jsonl"], [
            {"article_id": a(n), "topic": "Test topic", "subject": "Test subject", "seen_at": NOW,
             "read_at": at(seconds=60) if n == 3 else None} for n in (1, 2, 3, 4)])
        self.assertEqual(parts["calls.jsonl"], [
            {"day": "2026-11-15", "calls": 2, "by_provider": {"claude": 1, "codex": 1}, "input_bytes": 1000},
            {"day": "2026-11-16", "calls": 1, "by_provider": {"claude": 1, "codex": 0}, "input_bytes": 50}])
        kept = parts[f"kept/{a(1)}.json"]
        self.assertEqual(problems(kept, "article.json"), [])
        self.assertEqual(kept, self.quiet("article.get", {"id": a(1)}))
        self.assertEqual(kept["ai"]["written_by"], {"provider": "claude", "model": "sonnet"})
        self.assertEqual(kept["ai"]["summary"], "Summary of article 1.")
        self.assertEqual(kept["body"], [{"type": "paragraph", "text": "Body text of article 1."}])

    def test_an_export_names_nothing_but_what_the_contract_names(self):
        """It holds no credential: every key in it is one this list knows, and none is a secret's."""
        self.fill()
        parts = self.read(self.result("data.export", {"directory": str(self.outside())})["path"])

        def keys(value, found):
            if isinstance(value, dict):
                for key, inner in value.items():
                    found.add(key)
                    keys(inner, found)
            elif isinstance(value, list):
                for inner in value:
                    keys(inner, found)
            return found

        found = keys({name: part for name, part in parts.items() if name != "settings.json"}, set())
        topics = set(parts["settings.json"]["interests"]["topics"])
        areas = set(parts["settings.json"]["level"]["areas"])
        settings_keys = keys(parts["settings.json"], set()) - topics - areas
        self.assertEqual(settings_keys, keys(settings.defaults(), set()) - topics - areas)
        for word in ("token", "secret", "password", "cookie", "credential", "authorization", "session", "key"):
            for key in found | settings_keys:
                self.assertNotIn(word, key.lower().replace("key_terms", ""))
        with zipfile.ZipFile(self.result("data.export", {"directory": str(self.outside())})["path"]) as archive:
            for entry in archive.infolist():
                self.assertEqual(entry.external_attr >> 16, 0o600, entry.filename)

    def test_an_empty_store_exports_too(self):
        parts = self.read(self.quiet("data.export", {"directory": str(self.outside())})["path"])
        self.assertEqual(sorted(parts), [
            "calls.jsonl", "feedback.jsonl", "hidden.jsonl", "manifest.json", "reading.jsonl", "settings.json"])
        self.assertEqual(parts["settings.json"], settings.defaults())
        self.assertEqual(parts["manifest.json"]["records"],
                         {"feedback": 0, "hidden": 0, "reading": 0, "call_days": 0, "kept": 0})

    def test_a_record_that_outlived_its_article_is_exported(self):
        self.hold(S1, [1, 2])
        self.result("article.reading", {"id": a(1), "reached_end": True})
        self.result("article.set", {"id": a(2), "hidden": True})
        self.hold(S2, [3])
        self.result("data.clear", {})
        parts = self.read(self.result("data.export", {"directory": str(self.outside())})["path"])
        self.assertEqual(parts["reading.jsonl"], [{
            "article_id": a(1), "topic": "Test topic", "subject": "Test subject", "seen_at": None, "read_at": NOW}])
        self.assertEqual(parts["hidden.jsonl"], [{"article_id": a(2), "hidden_at": NOW}])

    def test_it_never_writes_over_a_file(self):
        self.fill()
        folder = self.outside()
        first = self.result("data.export", {"directory": str(folder)})["path"]
        was = Path(first).read_bytes()
        second = self.result("data.export", {"directory": str(folder)})["path"]
        third = self.result("data.export", {"directory": str(folder)})["path"]
        self.assertEqual(
            [Path(path).name for path in (first, second, third)],
            ["sill-export-20261116T120000Z.zip", "sill-export-20261116T120000Z-2.zip",
             "sill-export-20261116T120000Z-3.zip"])
        self.assertEqual(Path(first).read_bytes(), was)
        self.assertEqual(self.read(third)["manifest.json"], self.read(first)["manifest.json"])

    def test_a_file_or_a_link_that_has_the_name_is_left_alone(self):
        folder = self.outside()
        taken = folder / "sill-export-20261115T120000Z.zip"
        taken.write_text("mine")
        target = folder / "elsewhere"
        target.write_text("also mine")
        (folder / "sill-export-20261115T120000Z-2.zip").symlink_to(target)
        (folder / "sill-export-20261115T120000Z-3.zip").symlink_to(folder / "nothing-here")
        path = self.result("data.export", {"directory": str(folder)})["path"]
        self.assertEqual(Path(path).name, "sill-export-20261115T120000Z-4.zip")
        self.assertEqual((taken.read_text(), target.read_text()), ("mine", "also mine"))
        self.assertFalse((folder / "nothing-here").exists(), "a link is never written through")

    def test_the_directory_must_be_one_that_is_not_sills(self):
        folder = self.outside()
        (folder / "a-file").write_text("x")
        (folder / "into-data").symlink_to(self.directory)
        (self.directory / "inside").mkdir()
        (folder / "real").mkdir()
        (folder / "to-real").symlink_to(folder / "real")
        refused = (
            None, "", 7, ["/tmp"], "relative/path", ".", "~", str(folder / "missing"), str(folder / "a-file"),
            str(self.directory), str(self.directory) + "/", str(self.directory / "inside"),
            str(folder / "into-data"), str(folder / "into-data" / "inside"),
            str(folder / "real" / ".." / "into-data"), str(self.directory / "inside" / ".."),
            str(folder) + "\n", str(folder) + "\x7f", "/" + "x" * 4096,
        )
        for directory in refused:
            with self.subTest(directory=directory):
                error = self.refusal("data.export", {"directory": directory})
                self.assertEqual(error["code"], "invalid_params")
                self.assertNotIn(str(folder), error["message"], "a refusal repeats nothing it was sent")
        self.assertEqual(self.refusal("data.export", {})["code"], "invalid_params")
        self.assertEqual(
            self.refusal("data.export", {"directory": str(folder), "name": "x.zip"})["code"], "invalid_params")
        self.assertEqual(sorted(entry.name for entry in self.directory.iterdir() if entry.suffix == ".zip"), [])
        # A link to a directory that is not Sill's is a directory like any other.
        path = self.result("data.export", {"directory": str(folder / "to-real")})["path"]
        self.assertEqual(Path(path).parent, (folder / "real").resolve())

    def odd_places(self, folder: Path) -> list[str]:
        """Directories whose resolved path an answer cannot carry, each also behind a plain link."""
        places = []
        for label, name in (("bytes", b"odd-\xff"), ("newline", b"new\nline"), ("next-line", "next\u0085line".encode()),
                            ("separator", "sep\u2028arator".encode()), ("delete", b"del\x7fete")):
            real = os.fsencode(str(folder)) + b"/" + name
            os.mkdir(real)
            link = folder / ("to-" + label)
            os.symlink(real, os.fsencode(str(link)))
            places.append(str(link))
            if label != "bytes":
                places.append(os.fsdecode(real))
        return places

    def zips(self, folder: Path) -> list:
        return [name for _top, _dirs, names in os.walk(os.fsencode(str(folder))) for name in names]

    def test_a_directory_whose_resolved_path_an_answer_cannot_carry_is_refused(self):
        self.fill()
        folder = self.outside()
        for place in self.odd_places(folder):
            with self.subTest(place=place.encode("unicode_escape")):
                error = self.refusal("data.export", {"directory": place})
                self.assertEqual((error["code"], error["message"]), (
                    "invalid_params", "directory is a path of at most 4096 bytes with no control character."))
        self.assertEqual(self.zips(folder), [], "a refused export writes nothing")

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_a_directory_that_cannot_be_written_to_is_refused(self):
        folder = self.outside()
        folder.chmod(0o500)
        self.addCleanup(folder.chmod, 0o700)
        error = self.refusal("data.export", {"directory": str(folder)})
        self.assertEqual((error["code"], error["message"]), ("invalid_params", "directory cannot be written to."))
        self.assertEqual(list(folder.iterdir()), [])


class ResetLearning(Filled):
    LEARNING = {"scope": "learning", "confirm": "learning"}

    def test_it_removes_what_sill_learned_and_nothing_else(self):
        note = self.fill()
        before = self.quiet("settings.get", {})
        result = self.changed(
            "data.reset", self.LEARNING, "settings", "shelf", "library", "article:" + a(3))
        self.assertEqual(result, {"export": None})
        self.assertEqual((self.count("feedback"), self.count("reading")), (0, 0))
        self.assertEqual(self.refusal("feedback.undo", {"feedback_id": note["feedback_id"]})["code"], "not_found")
        state = self.state(a(3))
        self.assertEqual((state["read"], state["seen"]), (False, True), "it was seen; that is not learning")
        after = self.quiet("settings.get", {})
        fresh = settings.defaults()
        self.assertEqual((after["interests"], after["level"]), (fresh["interests"], fresh["level"]))
        for section in ("updates", "general", "advanced", "reader"):
            self.assertEqual(after[section], before[section], section)
        self.assertEqual((after["general"]["shelf_edge"], after["advanced"]["call_limit"]), ("left", 12))
        # Articles, the kept one, the hidden record and the ledger stay.
        self.assertEqual(self.all_held(range(1, 5)), [1, 2, 3, 4])
        self.assertEqual(self.listed("kept"), [a(1)])
        self.assertTrue(self.state(a(2))["hidden"])
        self.assertEqual(self.count("call_ledger"), 3)
        # The hidden row stays in the selection shown, where its Undo line is drawn.
        rows = self.shelf()["selection"]["rows"]
        self.assertEqual([row["article_id"] for row in rows], [a(n) for n in (1, 2, 3, 4)])
        self.assertEqual([row["state"]["hidden"] for row in rows], [False, True, False, False])

    def test_a_second_reset_changes_nothing(self):
        self.fill()
        self.result("data.reset", self.LEARNING)
        self.assertEqual(self.quiet("data.reset", self.LEARNING), {"export": None})

    def test_only_what_changed_is_announced(self):
        self.hold(S1, [1])
        self.result("feedback.add", {"article_id": a(1), "direction": "more", "scope": "source"})
        # A note alone shows nowhere, so removing it raises nothing.
        self.assertEqual(self.quiet("data.reset", self.LEARNING), {"export": None})
        self.assertEqual(self.count("feedback"), 0)
        self.result("settings.set", {"changes": {"level": {"notes": "detailed"}}})
        self.changed("data.reset", self.LEARNING, "settings")
        self.result("article.reading", {"id": a(1), "reached_end": True})
        self.changed("data.reset", self.LEARNING, "shelf", "library", "article:" + a(1))

    def test_a_read_record_of_an_article_that_has_gone_is_removed_too(self):
        self.hold(S1, [1])
        self.result("article.reading", {"id": a(1), "reached_end": True})
        self.hold(S2, [2])
        self.result("data.clear", {})
        self.assertEqual(self.count("reading"), 1)
        self.assertEqual(self.quiet("data.reset", self.LEARNING), {"export": None})
        self.assertEqual(self.count("reading"), 0)
        self.result("dev.put_article", {"document": article(1), "as": "fetched"})
        state = self.state(a(1))
        self.assertEqual((state["read"], state["seen"]), (False, False))

    def test_it_is_still_so_after_a_restart(self):
        self.fill()
        self.result("data.reset", self.LEARNING)
        self.open()
        self.assertEqual((self.count("feedback"), self.count("reading")), (0, 0))
        self.assertEqual(self.quiet("settings.get", {})["interests"], settings.defaults()["interests"])

    def test_what_is_refused(self):
        self.fill()
        folder = self.outside()
        cases = (
            {}, {"scope": "learning"}, {"confirm": "learning"}, {"scope": "learning", "confirm": "everything"},
            {"scope": "learning", "confirm": True}, {"scope": "learning", "confirm": "Learning"},
            {"scope": "all", "confirm": "all"}, {"scope": None, "confirm": None},
            {"scope": "learning", "confirm": "learning", "directory": str(folder)},
            {"scope": "learning", "confirm": "learning", "directory": None},
            {"scope": "learning", "confirm": "learning", "force": True},
        )
        for params in cases:
            with self.subTest(params=params):
                self.assertEqual(self.refusal("data.reset", params)["code"], "invalid_params")
        self.assertEqual((self.count("feedback"), self.count("reading")), (1, 1))
        self.assertEqual(list(folder.iterdir()), [])


class ResetEverything(Filled):
    def everything(self, folder) -> dict:
        return {"scope": "everything", "confirm": "everything", "directory": str(folder)}

    def test_a_directory_refused_through_a_link_removes_nothing(self):
        self.fill()
        folder = self.outside()
        before = self.store.rev()
        seen = len(self.events)
        for place in Export.odd_places(self, folder):
            with self.subTest(place=place.encode("unicode_escape")):
                self.assertEqual(self.refusal("data.reset", self.everything(place))["code"], "invalid_params")
        self.assertEqual(Export.zips(self, folder), [])
        self.assertEqual((self.store.rev(), len(self.events)), (before, seen))
        self.assertEqual((self.count("article"), self.count("feedback"), self.count("reading")), (4, 1, 1))
        # And the reset still works with a directory it can name.
        (folder / "plain").mkdir()
        path = self.result("data.reset", self.everything(folder / "plain"))["export"]
        self.assertEqual(Path(path).parent, (folder / "plain").resolve())
        self.assertEqual(self.count("article"), 0)

    def test_it_writes_the_export_and_then_removes_everything(self):
        note = self.fill()
        folder = self.outside()
        before = self.store.rev()
        settings_before = self.quiet("settings.get", {})
        seen = len(self.events)
        result = self.result("data.reset", self.everything(folder))
        self.assertEqual(len(self.events), seen + 1)
        self.assertEqual(sorted(self.events[-1]["topics"]), sorted(
            ["shelf", "status", "settings", "library"] + ["article:" + a(n) for n in (1, 2, 3, 4)]))
        self.assertEqual(self.store.rev(), before + 1, "the revision goes on from where it was")
        path = result["export"]
        self.assertEqual(Path(path).parent, folder.resolve())
        # The export holds what was there.
        parts = self.read(path)
        self.assertEqual(parts["settings.json"], settings_before)
        self.assertEqual(parts["feedback.jsonl"][0]["id"], note["feedback_id"])
        self.assertEqual(parts["manifest.json"]["records"],
                         {"feedback": 1, "hidden": 1, "reading": 4, "call_days": 2, "kept": 1})
        self.assertEqual(parts[f"kept/{a(1)}.json"]["id"], a(1))
        # The store holds nothing.
        for table in ("article", "selection", "selection_item", "hidden", "reading", "feedback",
                      "settings", "call_ledger"):
            self.assertEqual(self.count(table), 0, table)
        self.assertEqual(
            sorted(row[0] for row in self.store.db.execute("select key from meta")), ["created_at", "rev"])
        shelf = self.shelf()
        self.assertEqual(shelf["status"]["state"], "first_launch")
        self.assertIsNone(shelf["selection"])
        self.assertIsNone(shelf["pending"])
        self.assertEqual(shelf["first_launch"]["interests"],
                         settings.first_launch_interests(settings.defaults()))
        self.assertEqual(shelf["status"]["calls"]["used"], 0)
        self.assertIsNone(shelf["status"]["updated_at"])
        self.assertEqual(self.quiet("settings.get", {}), settings.defaults())
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.quiet("library.list", {"view": "all", "query": "article", "limit": 5})["rows"], [])
        for n in (1, 2, 3, 4):
            self.assertEqual(self.refusal("article.get", {"id": a(n)})["code"], "not_found")
        self.assertEqual(self.refusal("selection.get", {"id": S1})["code"], "not_found")
        self.assertEqual(self.refusal("feedback.undo", {"feedback_id": note["feedback_id"]})["code"], "not_found")

    def test_nothing_of_before_comes_back(self):
        self.fill()
        self.result("data.reset", self.everything(self.outside()))
        self.result("dev.put_article", {"document": article(2), "as": "fetched"})
        state = self.state(a(2))
        self.assertEqual((state["hidden"], state["seen"], state["read"], state["kept"]), (False,) * 4)
        self.hold(S2, [5])
        self.assertEqual(self.state_of_shelf(), "up_to_date")
        self.assertIsNone(self.shelf()["first_launch"])

    def test_the_store_is_empty_and_usable_after_a_restart(self):
        self.fill()
        self.result("data.reset", self.everything(self.outside()))
        rev = self.store.rev()
        self.open()
        self.assertEqual(self.store.rev(), rev)
        self.assertEqual(self.state_of_shelf(), "first_launch")
        self.assertEqual(self.quiet("settings.get", {}), settings.defaults())
        self.hold(S1, [1])
        self.assertEqual(self.listed(), [a(1)])

    def test_what_was_stored_leaves_the_files(self):
        self.put(marked(1, state={"kept": True}))
        self.result("settings.set", {"changes": {"interests": {"topics": {"Quillwort farming": "more"}}}})
        self.result("data.reset", self.everything(self.outside()))
        self.assert_mark_gone()
        self.assertNotIn(b"Quillwort farming", self.files())
        for entry in self.directory.iterdir():
            self.assertTrue(entry.name == "lock" or entry.name.startswith("sill.db"), entry.name)

    def test_what_was_stored_leaves_the_files_of_a_service_killed_as_it_reset(self):
        self.put(marked(1, state={"kept": True}))
        self.result("settings.set", {"changes": {"interests": {"topics": {"Quillwort farming": "more"}}}})
        folder = self.outside()
        self.killed_before_tidying(lambda: self.result("data.reset", self.everything(folder)))
        self.assert_mark_gone()
        self.assertNotIn(b"Quillwort farming", self.files())
        self.assertEqual(self.listed(), [])
        self.assertEqual(self.quiet("settings.get", {}), settings.defaults())

    def test_a_directory_that_is_refused_removes_nothing(self):
        note = self.fill()
        folder = self.outside()
        inside = self.directory / "inside"
        inside.mkdir()
        for directory in (None, "", "relative", str(folder / "missing"), str(self.directory), str(inside)):
            with self.subTest(directory=directory):
                params = {"scope": "everything", "confirm": "everything", "directory": directory}
                self.assertEqual(self.refusal("data.reset", params)["code"], "invalid_params")
        without = {"scope": "everything", "confirm": "everything"}
        self.assertEqual(self.refusal("data.reset", without)["code"], "invalid_params")
        wrong = {"scope": "everything", "confirm": "learning", "directory": str(folder)}
        self.assertEqual(self.refusal("data.reset", wrong)["code"], "invalid_params")
        self.assertEqual(list(folder.iterdir()), [], "no export without a reset")
        self.assertEqual(self.all_held(range(1, 5)), [1, 2, 3, 4])
        self.assertEqual((self.count("feedback"), self.count("hidden"), self.count("reading")), (1, 1, 1))
        self.assertEqual(self.result("feedback.undo", {"feedback_id": note["feedback_id"]}), {})

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_an_export_that_cannot_be_written_removes_nothing(self):
        self.fill()
        folder = self.outside()
        folder.chmod(0o500)
        self.addCleanup(folder.chmod, 0o700)
        self.assertEqual(self.refusal("data.reset", self.everything(folder))["code"], "invalid_params")
        self.assertEqual(self.all_held(range(1, 5)), [1, 2, 3, 4])
        self.assertEqual(self.count("feedback"), 1)

    def test_a_reset_that_fails_leaves_no_export_behind(self):
        self.fill()
        folder = self.outside()
        from sill import reset

        def fails(store, now):
            store.db.execute("delete from article")
            raise RuntimeError("the reset failed")

        was = reset.everything
        reset.everything = fails
        self.addCleanup(setattr, reset, "everything", was)
        before = self.store.rev()
        response = self.ask("data.reset", self.everything(folder))
        self.assertEqual(response["error"]["code"], "internal")
        self.assertEqual(self.store.rev(), before)
        self.assertEqual(list(folder.iterdir()), [], "an export of a reset that did not happen")
        self.assertEqual(self.all_held(range(1, 5)), [1, 2, 3, 4])

    def test_an_empty_store_can_be_reset(self):
        folder = self.outside()
        result = self.changed("data.reset", self.everything(folder), "shelf", "status", "settings", "library")
        self.assertTrue(os.path.exists(result["export"]))
        self.assertEqual(self.state_of_shelf(), "first_launch")


if __name__ == "__main__":
    unittest.main()
