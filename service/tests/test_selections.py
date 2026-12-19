"""Selections on the shelf: the first launch, one that waits, Show it, a look, Refresh, and older selections."""

from __future__ import annotations

import json
import unittest

from support import NOW, StoreCase, article, check, row_of, selection_of

from sill import articles, core

EARLIER = "2026-11-15T08:00:00Z"
LATER = "2026-11-15T15:00:00Z"
S1, S2, P = "s_test000001", "s_test000002", "s_test000009"
ON_SHELF = ("shelf", "status")


def a(n: int) -> str:
    return f"a_test{n:04d}"


class Seeded(StoreCase):
    dev = True

    def hold(self, selection_id: str, numbers, place: str = "shown", new: bool = False, **more) -> dict:
        """Store these articles and a selection of them."""
        documents = [article(n) for n in numbers]
        self.put(*documents)
        selection = selection_of(selection_id, documents, new=new, **more)
        self.place(selection, place)
        return selection

    def ids(self) -> list:
        return [row["article_id"] for row in self.shelf()["selection"]["rows"]]

    def looked(self):
        return self.store.note("looked", 0), self.store.note("looked_chosen")

    def remove(self, n: int) -> None:
        self.store.run(lambda: articles.remove(self.store, articles.find(self.store, a(n))["n"]))


class FirstLaunch(StoreCase):
    def test_a_new_store_shows_the_first_launch(self):
        shelf = self.quiet("shelf.get", {})
        self.assertIsNone(shelf["selection"])
        self.assertIsNone(shelf["pending"])
        self.assertEqual(shelf["first_launch"]["interests"],
                         ["Economics", "Finance", "AI", "Technology", "Quantitative finance"])
        self.assertEqual(shelf["different"], {"shown": False, "enabled": False, "hint": "none", "saved_unread": 0})
        self.assertEqual(shelf["status"]["state"], "first_launch")

    def test_there_is_nothing_to_act_on(self):
        self.assertEqual(self.refusal("shelf.commit", {"selection_id": S1})["code"], "not_pending")
        self.assertEqual(self.refusal("shelf.mark_seen", {"selection_id": S1})["code"], "not_found")
        self.assertEqual(self.refusal("selection.get", {"id": S1})["code"], "not_found")
        error = self.refusal("shelf.different", {})
        self.assertEqual((error["code"], error["message"]), ("conflict", "No selection is shown yet."))


class PutSelection(Seeded):
    def test_one_put_as_shown_is_on_the_shelf(self):
        self.put(article(1), article(2))
        selection = selection_of(S1, [article(1), article(2)], new=True, created_at=EARLIER)
        self.changed("dev.put_selection", {"document": selection, "as": "shown"}, "shelf", "status", "library")
        shelf = self.shelf()
        self.assertEqual(shelf["selection"], dict(selection, committed_at=NOW))
        self.assertIsNone(shelf["first_launch"])
        self.assertIsNone(shelf["pending"])
        self.assertTrue(shelf["different"]["shown"])
        self.assertEqual(shelf["status"]["state"], "up_to_date")
        self.assertEqual(self.quiet("selection.get", {"id": S1})["id"], S1)

    def test_the_time_it_was_shown_is_kept_when_given(self):
        self.hold(S1, [1], created_at=EARLIER, committed_at="2026-11-15T09:00:00Z")
        self.assertEqual(self.shelf()["selection"]["committed_at"], "2026-11-15T09:00:00Z")

    def test_one_put_as_pending_waits(self):
        selection = self.hold(P, [1, 2], "pending", new=True, created_at=EARLIER)
        shelf = self.shelf()
        self.assertIsNone(shelf["selection"])
        self.assertEqual(shelf["pending"], {"selection_id": P, "ready_at": EARLIER})
        self.assertIsNotNone(shelf["first_launch"], "nothing has been shown yet")
        self.assertEqual(shelf["status"]["state"], "new_selection_ready")
        waiting = self.quiet("selection.get", {"id": P})
        self.assertEqual(waiting, dict(selection, rows=[row_of(article(n), i) for i, n in enumerate((1, 2))]),
                         "a row is new only on the shelf")

    def test_a_second_waiting_selection_takes_the_place_of_the_first(self):
        self.hold(P, [1], "pending")
        self.hold(S2, [2], "pending")
        self.assertEqual(self.shelf()["pending"]["selection_id"], S2)
        self.assertEqual(self.refusal("selection.get", {"id": P})["code"], "not_found")
        self.assertEqual(self.quiet("article.get", {"id": a(1)})["id"], a(1), "its article stays saved")

    def test_one_put_as_past_was_shown_before(self):
        self.hold(S1, [1, 2], "past", new=True)
        self.assertIsNone(self.shelf()["selection"])
        past = self.quiet("selection.get", {"id": S1})
        self.assertEqual(past["committed_at"], NOW)
        self.assertEqual([row["state"]["new"] for row in past["rows"]], [False, False])
        self.assertEqual(self.refusal("shelf.commit", {"selection_id": S1})["code"], "not_pending")

    def test_a_row_whose_article_is_not_stored_makes_one(self):
        row = dict(row_of(article(1), 0, new=True))
        row["state"] = dict(row["state"], kept=True, kept_at=EARLIER, seen=True)
        selection = dict(selection_of(S1, [article(1)], created_at=EARLIER), rows=[row])
        self.changed("dev.put_selection", {"document": selection, "as": "shown"},
                     "shelf", "status", "library", f"article:{a(1)}")
        made = self.quiet("article.get", {"id": a(1)})
        self.assertEqual(made["body"], [])
        self.assertEqual(made["url"], "https://example.invalid/" + a(1))
        self.assertEqual(made["fetched_at"], EARLIER)
        self.assertEqual((made["ai"]["headline_rewritten"], made["ai"]["summary"]),
                         ("Rewritten headline 1", "Summary of article 1."))
        self.assertEqual(made["state"], row["state"])
        self.assertEqual(self.shelf()["selection"]["rows"], [row])

    def test_a_row_that_is_not_ready_makes_an_article_with_no_ai_text(self):
        for prepared in ("waiting", "none"):
            with self.subTest(prepared=prepared):
                bare = article(1, prepared=prepared, ai=None)
                self.place(selection_of(S1, [bare]))
                made = self.quiet("article.get", {"id": a(1)})
                self.assertEqual((made["prepared"], made["ai"]), (prepared, None))
                self.store.run(lambda: articles.remove(self.store, articles.find(self.store, a(1))["n"]))

    def test_a_stored_article_says_what_its_row_holds(self):
        self.put(article(1, headline_original="The stored headline", state={"kept": True, "kept_at": EARLIER}))
        self.place(selection_of(S1, [article(1)], new=True))
        row = self.shelf()["selection"]["rows"][0]
        self.assertEqual(row["headline_original"], "The stored headline")
        self.assertEqual((row["state"]["kept"], row["state"]["kept_at"], row["state"]["new"]), (True, EARLIER, True))

    def test_the_why_line_is_the_selections(self):
        self.put(article(1))
        row = dict(row_of(article(1), 0), why={"code": "neighbour", "text": "Close to what you follow."})
        self.place(dict(selection_of(S1, [article(1)]), rows=[row]))
        self.assertEqual(self.shelf()["selection"]["rows"][0]["why"], row["why"])
        self.assertEqual(self.quiet("article.get", {"id": a(1)})["why"], article(1)["why"])

    def test_one_held_under_the_same_id_is_replaced(self):
        self.hold(S1, [1, 2])
        self.hold(S1, [3])
        self.assertEqual(self.ids(), [a(3)])
        self.assertEqual(len(self.quiet("selection.get", {"id": S1})["rows"]), 1)

    def test_positions_need_not_start_at_nought_or_be_next_to_each_other(self):
        self.put(article(1), article(2))
        rows = [row_of(article(1), 2), row_of(article(2), 5)]
        self.place(dict(selection_of(S1, [article(1)]), rows=rows))
        self.assertEqual([row["position"] for row in self.shelf()["selection"]["rows"]], [2, 5])

    def test_what_it_refuses(self):
        self.put(article(1), article(2))
        good = selection_of(S1, [article(1), article(2)])
        swapped = dict(good, rows=[row_of(article(1), 1), row_of(article(2), 0)])
        level = dict(good, rows=[row_of(article(1), 0), row_of(article(2), 0)])
        twice = dict(good, rows=[row_of(article(1), 0), row_of(article(1), 1)])
        unready = dict(good, rows=[dict(row_of(article(3), 0), summary=None)])
        overready = dict(good, rows=[dict(row_of(article(3, prepared="none", ai=None), 0), summary="A summary.")])
        cases = (
            {}, {"document": good}, {"as": "shown"}, {"document": good, "as": "now"}, {"document": good, "as": None},
            {"document": good, "as": "shown", "also": 1}, {"document": None, "as": "shown"},
            {"document": dict(good, rows=[]), "as": "shown"}, {"document": dict(good, extra=1), "as": "shown"},
            {"document": dict(good, id="S_BAD"), "as": "shown"},
            {"document": dict(good, rows=[row_of(article(n), n) for n in range(9)]), "as": "shown"},
            {"document": dict(good, origin="line\nbreak"), "as": "shown"},
            {"document": swapped, "as": "shown"}, {"document": level, "as": "shown"},
            {"document": twice, "as": "shown"},
            {"document": dict(good, committed_at=NOW), "as": "pending"},
            {"document": unready, "as": "shown"}, {"document": overready, "as": "past"},
        )
        for params in cases:
            with self.subTest(params=str(params)[:70]):
                self.assertEqual(self.refusal("dev.put_selection", params)["code"], "invalid_params")
        shelf = self.shelf()
        self.assertEqual((shelf["selection"], shelf["pending"]), (None, None))
        self.assertEqual(self.refusal("article.get", {"id": a(3)})["code"], "not_found", "a refused put made an article")

    def test_a_control_character_in_a_row_is_refused(self):
        self.put(article(1))
        row = dict(row_of(article(1), 0), opening_lines="one\ttwo")
        error = self.refusal("dev.put_selection", {"document": dict(selection_of(S1, [article(1)]), rows=[row]),
                                                   "as": "shown"})
        self.assertEqual(error["code"], "invalid_params")


class Commit(Seeded):
    def setUp(self):
        super().setUp()
        self.hold(S1, [1, 2], created_at=EARLIER)
        self.hold(P, [2, 3], "pending")
        self.clock.set(LATER)

    def test_show_it_puts_the_waiting_selection_on_the_shelf(self):
        shelf = self.changed("shelf.commit", {"selection_id": P}, *ON_SHELF)
        self.assertEqual(shelf, self.shelf())
        self.assertEqual((shelf["selection"]["id"], shelf["selection"]["committed_at"]), (P, LATER))
        self.assertIsNone(shelf["pending"])
        self.assertEqual(shelf["status"]["state"], "up_to_date")

    def test_a_row_is_new_unless_its_article_was_in_the_selection_replaced(self):
        rows = self.changed("shelf.commit", {"selection_id": P}, *ON_SHELF)["selection"]["rows"]
        self.assertEqual([(row["article_id"], row["state"]["new"]) for row in rows], [(a(2), False), (a(3), True)])

    def test_a_commit_that_was_not_asked_for_is_no_look(self):
        for params in ({"selection_id": P}, {"selection_id": P, "asked": False}):
            with self.subTest(params=params):
                rows = self.changed("shelf.commit", params, *ON_SHELF)["selection"]["rows"]
                self.assertEqual([row["state"]["seen"] for row in rows], [False, False])
                self.assertEqual(self.looked(), (0, None))
                self.hold(P, [2, 3], "pending")

    def test_show_it_is_a_look_that_leaves_the_markers(self):
        rows = self.changed("shelf.commit", {"selection_id": P, "asked": True}, *ON_SHELF)["selection"]["rows"]
        self.assertEqual([(row["state"]["new"], row["state"]["seen"]) for row in rows], [(False, True), (True, True)])
        self.assertEqual(self.looked(), (2, NOW), "the note names the selection and when it was chosen")
        self.changed("shelf.mark_seen", {"selection_id": P}, "shelf")
        self.assertEqual([row["state"]["new"] for row in self.shelf()["selection"]["rows"]], [False, False])
        self.quiet("shelf.mark_seen", {"selection_id": P})

    def test_the_selection_replaced_is_still_held(self):
        self.changed("shelf.commit", {"selection_id": P}, *ON_SHELF)
        past = self.quiet("selection.get", {"id": S1})
        self.assertEqual([row["article_id"] for row in past["rows"]], [a(1), a(2)])
        self.assertEqual(past["committed_at"], NOW)

    def test_only_the_waiting_selection_can_be_shown(self):
        self.hold(S2, [4], "past")
        for selection_id in (S1, S2, "s_nothere0001"):
            with self.subTest(selection_id=selection_id):
                error = self.refusal("shelf.commit", {"selection_id": selection_id})
                self.assertEqual((error["code"], error["message"]),
                                 ("not_pending", "That selection is not waiting to be shown."))
        self.changed("shelf.commit", {"selection_id": P}, *ON_SHELF)
        self.assertEqual(self.refusal("shelf.commit", {"selection_id": P})["code"], "not_pending")

    def test_what_it_refuses(self):
        for params in (None, {}, {"asked": True}, {"selection_id": None}, {"selection_id": 9},
                       {"selection_id": "S_TEST"}, {"selection_id": P, "asked": "yes"}, {"selection_id": P, "asked": 1},
                       {"selection_id": P, "asked": None}, {"selection_id": P, "also": 1}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("shelf.commit", params)["code"], "invalid_params")
        self.assertEqual(self.shelf()["pending"]["selection_id"], P)


class FirstCommit(Seeded):
    def test_every_row_is_new(self):
        self.hold(P, [1, 2], "pending")
        shelf = self.changed("shelf.commit", {"selection_id": P}, *ON_SHELF)
        self.assertEqual([row["state"]["new"] for row in shelf["selection"]["rows"]], [True, True])
        self.assertIsNone(shelf["first_launch"])
        self.assertEqual(shelf["selection"]["committed_at"], NOW)


class MarkSeen(Seeded):
    def setUp(self):
        super().setUp()
        self.hold(S1, [1, 2], new=True, created_at=EARLIER)

    def states(self) -> list:
        return [(row["state"]["new"], row["state"]["seen"]) for row in self.shelf()["selection"]["rows"]]

    def test_a_look_clears_the_markers_and_marks_the_articles_seen(self):
        self.assertEqual(self.states(), [(True, False), (True, False)])
        self.assertEqual(self.changed("shelf.mark_seen", {"selection_id": S1}, "shelf"), {})
        self.assertEqual(self.states(), [(False, True), (False, True)])
        self.assertTrue(self.state(a(1))["seen"])
        self.assertEqual(self.looked(), (1, EARLIER))

    def test_a_second_look_changes_nothing(self):
        self.changed("shelf.mark_seen", {"selection_id": S1}, "shelf")
        for _ in range(2):
            self.quiet("shelf.mark_seen", {"selection_id": S1})

    def test_a_look_at_rows_already_seen_and_not_new_is_still_noted(self):
        self.hold(S2, [3], created_at=NOW)
        self.changed("article.reading", {"id": a(3), "opened": True}, "shelf")
        self.quiet("shelf.mark_seen", {"selection_id": S2})
        self.assertEqual(self.looked(), (2, NOW))

    def test_naming_the_selection_that_waits_changes_nothing(self):
        self.hold(P, [3], "pending", new=True)
        self.quiet("shelf.mark_seen", {"selection_id": P})
        self.assertFalse(self.state(a(3))["seen"])
        self.assertEqual(self.looked(), (0, None))
        self.assertEqual(self.states(), [(True, False), (True, False)])

    def test_naming_an_earlier_selection_marks_seen_and_never_moves_the_note_back(self):
        self.hold(S2, [3], new=True, created_at=NOW)
        self.changed("shelf.mark_seen", {"selection_id": S2}, "shelf")
        self.assertEqual(self.looked(), (2, NOW))
        self.assertFalse(self.state(a(1))["seen"])
        self.changed("shelf.mark_seen", {"selection_id": S1}, "shelf")
        self.assertTrue(self.state(a(1))["seen"])
        self.assertEqual(self.looked(), (2, NOW))
        self.quiet("shelf.mark_seen", {"selection_id": S1})

    def test_a_selection_sill_does_not_hold(self):
        error = self.refusal("shelf.mark_seen", {"selection_id": "s_nothere0001"})
        self.assertEqual((error["code"], error["message"]), ("not_found", "Sill holds no such selection."))

    def test_what_it_refuses(self):
        for params in (None, {}, {"selection_id": None}, {"selection_id": 1}, {"selection_id": a(1) + "!"},
                       {"selection_id": S1, "also": 1}, {"id": S1}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("shelf.mark_seen", params)["code"], "invalid_params")
        self.assertEqual(self.states(), [(True, False), (True, False)])


class Refresh(Seeded):
    def setUp(self):
        super().setUp()
        self.hold(S1, [1, 2], new=True, created_at=EARLIER, committed_at=EARLIER)

    def different(self) -> dict:
        return self.shelf()["different"]

    def test_with_nothing_saved_unread_it_is_off_and_refused(self):
        self.assertEqual(self.different(), {"shown": True, "enabled": False, "hint": "none", "saved_unread": 0})
        error = self.refusal("shelf.different", {})
        self.assertEqual((error["code"], error["message"]), ("conflict", "No saved unread article remains."))
        self.assertEqual(self.ids(), [a(1), a(2)])

    def test_it_shows_the_three_newest_saved_unread_articles(self):
        self.put(*[article(n) for n in (7, 5, 3, 6, 4)])
        self.assertEqual(self.different(), {"shown": True, "enabled": True, "hint": "saved_unread", "saved_unread": 5})
        self.clock.set(LATER)
        shelf = self.changed("shelf.different", {}, *ON_SHELF)
        self.assertEqual(shelf, self.shelf())
        chosen = shelf["selection"]
        self.assertNotEqual(chosen["id"], S1)
        self.assertEqual((chosen["origin"], chosen["created_at"], chosen["committed_at"]), ("different", LATER, LATER))
        self.assertEqual([(row["position"], row["article_id"]) for row in chosen["rows"]],
                         [(0, a(3)), (1, a(4)), (2, a(5))])
        self.assertEqual([row["why"] for row in chosen["rows"]], [article(n)["why"] for n in (3, 4, 5)])
        self.assertEqual(shelf["different"]["saved_unread"], 2)
        self.assertIsNone(shelf["pending"])

    def test_it_is_a_look_at_the_selection_replaced_and_at_the_one_shown(self):
        self.put(article(3), article(4), article(5))
        chosen = self.changed("shelf.different", {}, *ON_SHELF)["selection"]
        self.assertEqual([(row["state"]["new"], row["state"]["seen"]) for row in chosen["rows"]], [(True, True)] * 3)
        replaced = self.quiet("selection.get", {"id": S1})
        self.assertEqual([(row["state"]["new"], row["state"]["seen"]) for row in replaced["rows"]],
                         [(False, True)] * 2)
        self.assertEqual(self.looked(), (2, NOW))
        self.changed("shelf.mark_seen", {"selection_id": chosen["id"]}, "shelf")
        self.assertEqual([row["state"]["new"] for row in self.shelf()["selection"]["rows"]], [False] * 3)

    def test_it_takes_what_is_left_and_then_is_refused(self):
        self.put(*[article(n) for n in (3, 4, 5, 6)])
        self.changed("shelf.different", {}, *ON_SHELF)
        self.assertEqual(self.ids(), [a(3), a(4), a(5)])
        last = self.changed("shelf.different", {}, *ON_SHELF)
        self.assertEqual(self.ids(), [a(6)])
        self.assertEqual(last["different"], {"shown": True, "enabled": False, "hint": "none", "saved_unread": 0})
        self.assertEqual(self.refusal("shelf.different", {})["code"], "conflict")
        self.assertEqual(self.ids(), [a(6)])

    def test_news_comes_before_primers_and_an_undated_article_last(self):
        self.put(article(3, kind="primer"), article(4, published_at=None), article(5), article(6))
        self.changed("shelf.different", {}, *ON_SHELF)
        self.assertEqual(self.ids(), [a(5), a(6), a(4)])
        self.changed("shelf.different", {}, *ON_SHELF)
        self.assertEqual(self.ids(), [a(3)])

    def test_what_is_not_saved_unread(self):
        self.put(article(3, state={"hidden": True}), article(4, state={"seen": True}),
                 article(5, state={"read": True}), article(7, state={"kept": True}))
        self.hold(P, [6], "pending")
        self.assertEqual(self.different()["saved_unread"], 1, "hidden, seen, read, waiting and shown do not count")
        self.changed("shelf.different", {}, *ON_SHELF)
        self.assertEqual(self.ids(), [a(7)])
        self.assertEqual(self.shelf()["pending"]["selection_id"], P, "the waiting selection still waits")

    def test_an_article_of_an_older_selection_that_was_never_seen_is_saved_unread(self):
        self.hold(S2, [3], new=True)                # replaces S1 on the shelf; nobody looked at S1
        self.assertEqual(self.different()["saved_unread"], 2)
        self.changed("shelf.different", {}, *ON_SHELF)
        self.assertEqual(self.ids(), [a(1), a(2)])

    def test_it_does_not_move_the_time_of_the_last_update(self):
        self.put(article(3))
        before = self.shelf()["status"]
        self.clock.set(LATER)
        after = self.changed("shelf.different", {}, *ON_SHELF)["status"]
        self.assertEqual((after["updated_at"], after["checked_at"]), (before["updated_at"], before["checked_at"]))
        self.assertEqual(after["updated_at"], EARLIER)

    def test_two_refreshes_get_two_ids(self):
        self.put(*[article(n) for n in (3, 4, 5, 6)])
        first = self.changed("shelf.different", {}, *ON_SHELF)["selection"]["id"]
        second = self.changed("shelf.different", {}, *ON_SHELF)["selection"]["id"]
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.quiet("selection.get", {"id": first})["rows"]), 3)

    def test_what_it_refuses(self):
        self.put(article(3))
        for params in ({"selection_id": S1}, {"count": 3}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("shelf.different", params)["code"], "invalid_params")
        self.assertEqual(self.ids(), [a(1), a(2)])


class RefreshWithNothingShown(Seeded):
    def test_saved_articles_alone_do_not_make_a_refresh(self):
        self.put(article(1), article(2))
        self.hold(P, [3], "pending")
        shelf = self.shelf()
        self.assertEqual((shelf["different"]["shown"], shelf["different"]["enabled"]), (False, False))
        error = self.refusal("shelf.different", {})
        self.assertEqual((error["code"], error["message"]), ("conflict", "No selection is shown yet."))


class Get(Seeded):
    def setUp(self):
        super().setUp()
        self.hold(S1, [1, 2, 3], "past", created_at=EARLIER)

    def test_a_row_is_read_from_its_article_as_it_is_now(self):
        self.put(article(2, headline_original="Changed since", prepared="waiting", ai=None))
        self.changed("article.set", {"id": a(1), "kept": True}, "shelf", "library", f"article:{a(1)}")
        rows = self.quiet("selection.get", {"id": S1})["rows"]
        self.assertTrue(rows[0]["state"]["kept"])
        self.assertEqual((rows[1]["headline_original"], rows[1]["prepared"], rows[1]["headline_rewritten"],
                          rows[1]["summary"]), ("Changed since", "waiting", None, None))

    def test_a_row_goes_with_its_article_and_the_rest_keep_their_positions(self):
        self.remove(2)
        rows = self.quiet("selection.get", {"id": S1})["rows"]
        self.assertEqual([(row["position"], row["article_id"]) for row in rows], [(0, a(1)), (2, a(3))])

    def test_a_selection_with_no_row_left_is_not_found(self):
        for n in (1, 2, 3):
            self.remove(n)
        error = self.refusal("selection.get", {"id": S1})
        self.assertEqual((error["code"], error["message"]), ("not_found", "Sill holds no such selection."))

    def test_no_row_is_new_outside_the_shelf(self):
        self.hold(S2, [4, 5], new=True)
        self.hold(P, [6], "pending", new=True)
        self.assertEqual([row["state"]["new"] for row in self.quiet("selection.get", {"id": S2})["rows"]], [True, True])
        for selection_id in (S1, P):
            with self.subTest(selection_id=selection_id):
                rows = self.quiet("selection.get", {"id": selection_id})["rows"]
                self.assertFalse(any(row["state"]["new"] for row in rows))

    def test_what_it_refuses(self):
        for params in (None, {}, {"id": None}, {"id": 7}, {"id": "S_TEST"}, {"id": S1, "also": 1},
                       {"selection_id": S1}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("selection.get", params)["code"], "invalid_params")
        self.assertEqual(self.refusal("selection.get", {"id": "s_nothere0001"})["code"], "not_found")


class Restart(Seeded):
    def test_the_shelf_and_every_selection_are_as_they_were(self):
        self.hold(S1, [1, 2], new=True, created_at=EARLIER)
        self.put(article(3), article(4), article(5))
        self.changed("shelf.mark_seen", {"selection_id": S1}, "shelf")
        refreshed = self.changed("shelf.different", {}, *ON_SHELF)["selection"]["id"]
        self.hold(P, [6, 7], "pending")
        self.changed("article.set", {"id": a(3), "kept": True}, "shelf", "library", f"article:{a(3)}")
        before = (self.shelf(), self.quiet("selection.get", {"id": S1}),
                  self.quiet("selection.get", {"id": refreshed}), self.quiet("selection.get", {"id": P}),
                  self.looked(), self.store.rev())
        self.open()
        after = (self.shelf(), self.quiet("selection.get", {"id": S1}),
                 self.quiet("selection.get", {"id": refreshed}), self.quiet("selection.get", {"id": P}),
                 self.looked(), self.store.rev())
        self.assertEqual(after, before)
        self.assertEqual(after[0]["pending"]["selection_id"], P)
        self.changed("shelf.commit", {"selection_id": P, "asked": True}, *ON_SHELF)


if __name__ == "__main__":
    unittest.main()


def most(ref: str) -> str:
    """A string of the length the contract allows at this place, in a script of four bytes a character."""
    return check.WIDE * check.resolve(ref)["maxLength"]


class Fullest(Seeded):
    """Eight rows with every string as long as the contract allows."""

    ROW = "shelf.json#/$defs/row/properties/"

    def full(self, n: int) -> dict:
        ai = dict(article(n)["ai"], headline_rewritten=most(self.ROW + "headline_rewritten"),
                  summary=most(self.ROW + "summary"))
        return article(
            n, topic=most(self.ROW + "topic"), subject=most(self.ROW + "subject"),
            neighbour_of=most("common.json#/$defs/topic_or_null"),
            source={"name": most("common.json#/$defs/source/properties/name"), "type": "research"},
            headline_original=most(self.ROW + "headline_original"), opening_lines=most(self.ROW + "opening_lines"),
            why={"code": "primer_for_subject", "text": most("common.json#/$defs/why/properties/text")}, ai=ai)

    def fill(self, selection_id: str, numbers, place: str) -> None:
        documents = [self.full(n) for n in numbers]
        self.put(*documents)
        # A stored article gives a row its text, so the request carries short rows and stays inside its own bound.
        rows = [article(n, why=document["why"]) for n, document in zip(numbers, documents)]
        self.place(selection_of(selection_id, rows, new=True, created_at=EARLIER), place)

    def whole(self, method: str, params: dict) -> tuple:
        """The bytes of an answer and its result, which fits the contract."""
        answer, _ = self.service.call(json.dumps({"v": 1, "id": "i" * 64, "method": method, "params": params}))
        response = json.loads(answer)
        self.assertTrue(response["ok"], response.get("error"))
        self.assertEqual(check.errors(response["result"], check.RESULT_SCHEMA[method]), [])
        return len(answer.encode("utf-8")), response["result"]

    def test_the_service_holds_the_bounds_the_contract_names(self):
        self.assertEqual((core.SMALL, core.SMALL_RESPONSE_BYTES, core.MAX_REQUEST_BYTES),
                         (check.SMALL, check.SMALL_BYTES, check.REQUEST_BYTES))
        self.assertEqual(check.check_bounds(), [])

    def test_the_fullest_shelf_the_contract_allows_is_answered_whole(self):
        self.fill(S1, range(1, 9), "shown")
        self.fill(P, range(11, 19), "pending")
        size, shelf = self.whole("shelf.get", {})
        self.assertEqual(len(shelf["selection"]["rows"]), 8)
        self.assertEqual(shelf["selection"]["rows"][7]["summary"], most(self.ROW + "summary"))
        # More than the 64 kB the bound was before r12, and inside the bound it is now.
        self.assertGreater(size, 64 * 1024)
        self.assertLessEqual(size, core.SMALL_RESPONSE_BYTES)
        size, selection = self.whole("selection.get", {"id": S1})
        self.assertEqual(len(selection["rows"]), 8)
        self.assertTrue(64 * 1024 < size <= core.SMALL_RESPONSE_BYTES, size)
        size, shelf = self.whole("shelf.commit", {"selection_id": P})
        self.assertEqual([row["article_id"] for row in shelf["selection"]["rows"]], [a(n) for n in range(11, 19)])
        self.assertTrue(64 * 1024 < size <= core.SMALL_RESPONSE_BYTES, size)
        size, shelf = self.whole("shelf.different", {})
        self.assertEqual(len(shelf["selection"]["rows"]), 3)
        self.assertLessEqual(size, core.SMALL_RESPONSE_BYTES)
