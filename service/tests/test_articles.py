"""Saved articles: what `article.get` answers, Keep and Hide, the reading signals, and filling a store by hand."""

from __future__ import annotations

import unittest

from support import NOW, StoreCase, article, fixture_article, fixture_partial, selection_of

from sill import articles, settings

LATER = "2026-11-15T15:00:00Z"
ONE = "a_test0001"
TOPICS = ("shelf", "library", f"article:{ONE}")


class Seeded(StoreCase):
    dev = True

    def remove(self, article_id: str) -> None:
        """What expiry does to an article, without waiting fourteen days."""
        self.store.run(lambda: articles.remove(self.store, articles.find(self.store, article_id)["n"]))

    def save_again(self, document: dict) -> None:
        """What a later update does when it meets the same article: it says nothing about the user's state."""
        self.store.run(lambda: articles.put(self.store, document, self.clock.stamp()))


class PutArticle(Seeded):
    def test_the_contracts_articles_come_back_as_they_were_put(self):
        for document in (fixture_article(), fixture_partial(), article(1)):
            with self.subTest(id=document["id"]):
                self.put(document)
                self.assertEqual(self.quiet("article.get", {"id": document["id"]}), dict(
                    document, state=dict(document["state"], new=False)))

    def test_it_announces_what_it_changed(self):
        self.changed("dev.put_article", {"document": article(1)}, *TOPICS)

    def test_the_state_is_taken_as_given(self):
        given = {"new": False, "seen": True, "read": True, "kept": True, "kept_at": "2026-11-14T09:00:00Z",
                 "hidden": True}
        self.put(article(1, state=given))
        self.assertEqual(self.state(ONE), given)
        self.put(article(1))
        self.assertEqual(self.state(ONE), article(1)["state"], "a second put sets the state too")

    def test_new_is_a_selections_to_say(self):
        self.put(article(1, state={"new": True}))
        self.assertFalse(self.state(ONE)["new"])

    def test_kept_without_a_time_is_kept_now_and_read_is_seen(self):
        self.put(article(1, state={"kept": True, "read": True}))
        state = self.state(ONE)
        self.assertEqual((state["kept"], state["kept_at"]), (True, NOW))
        self.assertEqual((state["read"], state["seen"]), (True, True))

    def test_putting_again_replaces_the_article(self):
        self.put(article(1))
        self.put(article(1, headline_original="Another headline", prepared="none", ai=None))
        got = self.quiet("article.get", {"id": ONE})
        self.assertEqual((got["headline_original"], got["prepared"], got["ai"]), ("Another headline", "none", None))
        listed = self.quiet("library.list", {"view": "all", "limit": 10})
        self.assertEqual([row["headline"] for row in listed["rows"]], ["Another headline"])

    def test_what_it_refuses(self):
        broken = article(1)
        del broken["url"]
        cases = (
            {}, {"document": None}, {"document": 3}, {"document": [article(1)]},
            {"document": article(1), "also": 1}, {"document": dict(article(1), extra=1)},
            {"document": broken}, {"document": dict(article(1), id="A_BAD")},
            {"document": dict(article(1), prepared="almost")},
            {"document": dict(article(1), headline_original="line one\nline two")},
        )
        for params in cases:
            with self.subTest(params=str(params)[:60]):
                self.assertEqual(self.refusal("dev.put_article", params)["code"], "invalid_params")
        self.assertEqual(self.refusal("article.get", {"id": ONE})["code"], "not_found")

    def test_a_document_that_does_not_fit_is_said_to_be_so_and_where(self):
        error = self.refusal("dev.put_article", {"document": dict(article(1), prepared="almost", extra=1)})
        self.assertEqual(error["message"], "document does not fit the contract.")
        found = error["detail"]["invalid"]
        self.assertTrue(1 <= len(found) <= 5)
        self.assertTrue(all(type(line) is str and len(line) <= 200 for line in found))
        self.assertTrue(any("prepared" in line for line in found), found)


class Get(Seeded):
    def test_a_hidden_article_still_answers(self):
        self.put(article(1, state={"hidden": True}))
        got = self.quiet("article.get", {"id": ONE})
        self.assertTrue(got["state"]["hidden"])
        self.assertEqual(got["headline_original"], "Original headline 1")

    def test_an_article_sill_does_not_hold(self):
        self.put(article(1))
        error = self.refusal("article.get", {"id": "a_test0002"})
        self.assertEqual((error["code"], error["message"]), ("not_found", "Sill holds no such article."))

    def test_what_it_refuses(self):
        self.put(article(1))
        for params in (None, {}, {"id": None}, {"id": 1}, {"id": "A_TEST0001"}, {"id": "a_test0001 "},
                       {"id": "s_"}, {"id": ONE, "also": 1}, {"id": [ONE]}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("article.get", params)["code"], "invalid_params")

    def test_reading_an_article_changes_nothing(self):
        self.put(article(1))
        before = self.state(ONE)
        for _ in range(3):
            self.quiet("article.get", {"id": ONE})
        self.assertEqual(self.state(ONE), before)


class Keep(Seeded):
    def setUp(self):
        super().setUp()
        self.put(article(1))
        self.events.clear()

    def test_keeping(self):
        answer = self.changed("article.set", {"id": ONE, "kept": True}, *TOPICS)
        self.assertEqual(answer["id"], ONE)
        self.assertEqual((answer["state"]["kept"], answer["state"]["kept_at"]), (True, NOW))
        self.assertEqual(self.state(ONE), answer["state"])

    def test_keeping_what_is_kept_changes_nothing_and_keeps_its_time(self):
        self.changed("article.set", {"id": ONE, "kept": True}, *TOPICS)
        self.clock.set(LATER)
        answer = self.quiet("article.set", {"id": ONE, "kept": True})
        self.assertEqual(answer["state"]["kept_at"], NOW)

    def test_removing_from_kept_and_its_undo(self):
        self.changed("article.set", {"id": ONE, "kept": True}, *TOPICS)
        gone = self.changed("article.set", {"id": ONE, "kept": False}, *TOPICS)
        self.assertEqual((gone["state"]["kept"], gone["state"]["kept_at"]), (False, None))
        self.quiet("article.set", {"id": ONE, "kept": False})
        self.clock.set(LATER)
        back = self.changed("article.set", {"id": ONE, "kept": True}, *TOPICS)
        self.assertEqual(back["state"]["kept_at"], LATER, "kept_at is when it was last kept")

    def test_hiding_and_its_undo(self):
        hidden = self.changed("article.set", {"id": ONE, "hidden": True}, *TOPICS)
        self.assertTrue(hidden["state"]["hidden"])
        self.quiet("article.set", {"id": ONE, "hidden": True})
        shown = self.changed("article.set", {"id": ONE, "hidden": False}, *TOPICS)
        self.assertFalse(shown["state"]["hidden"])
        self.assertEqual(self.state(ONE), article(1)["state"])

    def test_both_in_one_call_is_one_change(self):
        both = self.changed("article.set", {"id": ONE, "kept": True, "hidden": True}, *TOPICS)
        self.assertEqual((both["state"]["kept"], both["state"]["hidden"]), (True, True))
        half = self.changed("article.set", {"id": ONE, "kept": True, "hidden": False}, *TOPICS)
        self.assertEqual((half["state"]["kept"], half["state"]["hidden"]), (True, False))
        self.quiet("article.set", {"id": ONE, "kept": True, "hidden": False})

    def test_hide_is_no_signal_about_a_topic(self):
        before = self.quiet("settings.get", {})
        self.changed("article.set", {"id": ONE, "hidden": True}, *TOPICS)
        self.assertEqual(self.quiet("settings.get", {}), before)
        self.assertEqual(self.store.db.execute("select count(*) from feedback").fetchone()[0], 0)

    def test_keep_and_hide_leave_the_reading_state_alone(self):
        self.changed("article.set", {"id": ONE, "kept": True, "hidden": True}, *TOPICS)
        state = self.state(ONE)
        self.assertEqual((state["seen"], state["read"]), (False, False))

    def test_what_it_refuses(self):
        for params in (None, {}, {"id": ONE}, {"kept": True}, {"id": ONE, "kept": "yes"}, {"id": ONE, "kept": 1},
                       {"id": ONE, "kept": None}, {"id": ONE, "hidden": 0}, {"id": ONE, "hidden": None},
                       {"id": ONE, "kept": True, "hidden": "no"}, {"id": ONE, "kept": True, "read": True},
                       {"id": 1, "kept": True}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("article.set", params)["code"], "invalid_params")
        self.assertEqual(self.refusal("article.set", {"id": "a_test0002", "kept": True})["code"], "not_found")
        self.assertEqual(self.state(ONE), article(1)["state"])

    def test_a_refused_half_stores_neither(self):
        self.refusal("article.set", {"id": ONE, "kept": True, "hidden": "no"})
        self.assertFalse(self.state(ONE)["kept"])


class InASelection(Seeded):
    def setUp(self):
        super().setUp()
        self.put(article(1), article(2))
        self.place(selection_of("s_test000001", [article(1), article(2)], new=True))
        self.events.clear()

    def test_new_in_an_answer_is_that_of_the_row_on_the_shelf(self):
        self.assertTrue(self.state(ONE)["new"])
        self.assertTrue(self.changed("article.set", {"id": ONE, "kept": True}, *TOPICS)["state"]["new"])
        self.changed("shelf.mark_seen", {"selection_id": "s_test000001"}, "shelf")
        self.assertFalse(self.state(ONE)["new"])
        self.assertFalse(self.changed("article.set", {"id": ONE, "kept": False}, *TOPICS)["state"]["new"])

    def test_a_row_shows_the_articles_state_as_it_is_now(self):
        self.changed("article.set", {"id": ONE, "kept": True}, *TOPICS)
        row = self.rows()[ONE]
        self.assertEqual((row["state"]["kept"], row["state"]["kept_at"]), (True, NOW))
        self.assertFalse(self.rows()["a_test0002"]["state"]["kept"])

    def test_a_hidden_row_stays_in_its_selection(self):
        self.changed("article.set", {"id": ONE, "hidden": True}, *TOPICS)
        rows = self.shelf()["selection"]["rows"]
        self.assertEqual([row["article_id"] for row in rows], [ONE, "a_test0002"])
        self.assertTrue(rows[0]["state"]["hidden"])
        past = self.quiet("selection.get", {"id": "s_test000001"})
        self.assertTrue(past["rows"][0]["state"]["hidden"])


class Reading(Seeded):
    def setUp(self):
        super().setUp()
        self.put(article(1))
        self.events.clear()

    def test_opening_marks_it_seen(self):
        self.assertEqual(self.changed("article.reading", {"id": ONE, "opened": True}, "shelf"), {})
        state = self.state(ONE)
        self.assertEqual((state["seen"], state["read"]), (True, False))
        self.quiet("article.reading", {"id": ONE, "opened": True})

    def test_reaching_the_end_marks_it_read_and_seen(self):
        self.changed("article.reading", {"id": ONE, "reached_end": True}, "shelf", f"article:{ONE}")
        state = self.state(ONE)
        self.assertEqual((state["seen"], state["read"]), (True, True))
        self.quiet("article.reading", {"id": ONE, "reached_end": True})
        self.quiet("article.reading", {"id": ONE, "opened": True})
        self.quiet("article.reading", {"id": ONE, "opened": True, "reached_end": True})

    def test_opening_then_reaching_the_end(self):
        self.changed("article.reading", {"id": ONE, "opened": True}, "shelf")
        self.changed("article.reading", {"id": ONE, "reached_end": True}, "shelf", f"article:{ONE}")

    def test_both_signals_in_one_call(self):
        self.changed("article.reading", {"id": ONE, "opened": True, "reached_end": True}, "shelf", f"article:{ONE}")
        state = self.state(ONE)
        self.assertEqual((state["seen"], state["read"]), (True, True))

    def test_reading_is_no_note_and_changes_no_setting(self):
        before = self.quiet("settings.get", {})
        self.changed("article.reading", {"id": ONE, "reached_end": True}, "shelf", f"article:{ONE}")
        self.assertEqual(self.quiet("settings.get", {}), before)
        self.assertEqual(self.store.db.execute("select count(*) from feedback").fetchone()[0], 0)

    def test_the_read_record_says_what_was_read_and_when(self):
        self.clock.set(LATER)
        self.changed("article.reading", {"id": ONE, "reached_end": True}, "shelf", f"article:{ONE}")
        record = self.store.db.execute("select article_id, topic, subject, read_at from reading").fetchall()
        self.assertEqual([tuple(row) for row in record], [(ONE, "Test topic", "Test subject", LATER)])

    def test_what_it_refuses(self):
        for params in (None, {}, {"id": ONE}, {"opened": True}, {"id": ONE, "opened": False},
                       {"id": ONE, "reached_end": False}, {"id": ONE, "opened": True, "reached_end": False},
                       {"id": ONE, "opened": 1}, {"id": ONE, "opened": None}, {"id": ONE, "opened": "true"},
                       {"id": ONE, "opened": True, "seen": True}, {"id": 1, "opened": True}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("article.reading", params)["code"], "invalid_params")
        self.assertEqual(self.refusal("article.reading", {"id": "a_test0002", "opened": True})["code"], "not_found")
        state = self.state(ONE)
        self.assertEqual((state["seen"], state["read"]), (False, False))


class WhatOutlivesTheArticle(Seeded):
    def setUp(self):
        super().setUp()
        self.put(article(1))
        self.events.clear()

    def test_a_removed_article_is_not_found(self):
        self.remove(ONE)
        self.assertEqual(self.refusal("article.get", {"id": ONE})["code"], "not_found")
        self.assertEqual(self.refusal("article.set", {"id": ONE, "kept": True})["code"], "not_found")
        self.assertEqual(self.refusal("article.reading", {"id": ONE, "opened": True})["code"], "not_found")

    def test_a_hidden_article_that_is_saved_again_is_still_hidden(self):
        self.changed("article.set", {"id": ONE, "hidden": True}, *TOPICS)
        self.remove(ONE)
        self.assertEqual(self.store.db.execute("select count(*) from hidden").fetchone()[0], 1)
        self.save_again(article(1))
        self.assertTrue(self.state(ONE)["hidden"])
        listed = self.quiet("library.list", {"view": "all", "limit": 10})
        self.assertEqual(listed["rows"], [])

    def test_an_article_read_to_the_end_is_still_read_and_seen_when_saved_again(self):
        self.changed("article.reading", {"id": ONE, "reached_end": True}, "shelf", f"article:{ONE}")
        self.remove(ONE)
        self.save_again(article(1))
        state = self.state(ONE)
        self.assertEqual((state["read"], state["seen"]), (True, True))

    def test_saving_again_leaves_what_the_user_did_alone(self):
        self.changed("article.set", {"id": ONE, "kept": True, "hidden": True}, *TOPICS)
        self.changed("article.reading", {"id": ONE, "reached_end": True}, "shelf", f"article:{ONE}")
        before = self.state(ONE)
        self.clock.set(LATER)
        self.save_again(article(1, headline_original="The publisher changed the headline"))
        self.assertEqual(self.state(ONE), before)
        self.assertEqual(self.quiet("article.get", {"id": ONE})["headline_original"],
                         "The publisher changed the headline")

    def test_kept_and_seen_go_with_the_article(self):
        self.changed("article.set", {"id": ONE, "kept": True}, *TOPICS)
        self.changed("article.reading", {"id": ONE, "opened": True}, "shelf")
        self.remove(ONE)
        self.save_again(article(1))
        state = self.state(ONE)
        self.assertEqual((state["kept"], state["kept_at"], state["seen"]), (False, None, False))

    def test_everything_is_still_there_after_a_restart(self):
        self.changed("article.set", {"id": ONE, "kept": True, "hidden": True}, *TOPICS)
        self.changed("article.reading", {"id": ONE, "reached_end": True}, "shelf", f"article:{ONE}")
        before = self.quiet("article.get", {"id": ONE})
        rev = self.store.rev()
        self.open()
        self.assertEqual(self.quiet("article.get", {"id": ONE}), before)
        self.assertEqual(self.store.rev(), rev)


class NoSeedWithoutDev(StoreCase):
    def test_the_seed_methods_are_not_there(self):
        for method, params in (("dev.put_article", {"document": article(1)}),
                               ("dev.put_selection", {"document": selection_of("s_test000001", [article(1)]),
                                                      "as": "shown"})):
            with self.subTest(method=method):
                self.assertEqual(self.refusal(method, params)["code"], "unknown_method")
        self.assertEqual(self.refusal("article.get", {"id": ONE})["code"], "not_found")
        self.assertIsNone(self.quiet("shelf.get", {})["selection"])

    def test_a_new_store_gives_the_defaults(self):
        self.assertEqual(self.quiet("settings.get", {}), settings.defaults())


if __name__ == "__main__":
    unittest.main()
