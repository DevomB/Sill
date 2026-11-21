"""More and Less: one note for each call, what the answer names, the one thing a note changes at once, and Undo."""

from __future__ import annotations

import unittest

from support import StoreCase, article, problems, selection_of

from sill import articles, settings

A1 = "a_test0001"
NEAR = "a_test0002"
RESULT = "methods.json#/$defs/feedback_add_result"
INTERESTS = ("settings", "shelf")


class Seeded(StoreCase):
    dev = True

    def setUp(self):
        super().setUp()
        self.put(
            article(1, topic="Economics", subject="Inflation", source={"name": "The Daily Example", "type": "news"}),
            article(2, topic="Energy markets", subject="Oil prices", neighbour_of="Economics"),
        )

    def note(self, article_id: str, direction: str, scope: str, **more) -> dict:
        return dict({"article_id": article_id, "direction": direction, "scope": scope}, **more)

    def topics(self) -> dict:
        return self.result("settings.get", {})["interests"]["topics"]

    def notes(self) -> list:
        return [dict(row) for row in self.store.db.execute("select * from feedback order by created_at, id")]


class Add(Seeded):
    def test_the_answer_repeats_the_note_and_names_what_it_applies_to(self):
        cases = (
            ("more", "topic", None, "Economics"), ("more", "subject", None, "Inflation"),
            ("more", "source", None, "The Daily Example"), ("more", "difficulty", None, None),
            ("less", "topic", None, "Economics"), ("less", "subject", None, "Inflation"),
            ("less", "source", None, "The Daily Example"),
            ("less", "difficulty", "too_basic", None), ("less", "difficulty", "too_advanced", None),
        )
        seen = set()
        for direction, scope, detail, name in cases:
            with self.subTest(direction=direction, scope=scope, detail=detail):
                params = self.note(A1, direction, scope)
                if detail is not None:
                    params["detail"] = detail
                answer = self.quiet("feedback.add", params)
                self.assertEqual(problems(answer, RESULT), [])
                feedback_id = answer.pop("feedback_id")
                self.assertTrue(feedback_id.startswith("f_"))
                self.assertEqual(answer, {"direction": direction, "scope": scope, "detail": detail, "name": name})
                seen.add(feedback_id)
        self.assertEqual(len(seen), len(cases))
        self.assertEqual(len(self.notes()), len(cases))

    def test_each_call_is_one_note_even_when_it_says_the_same(self):
        first = self.quiet("feedback.add", self.note(A1, "more", "topic"))["feedback_id"]
        second = self.quiet("feedback.add", self.note(A1, "more", "topic"))["feedback_id"]
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.notes()), 2)

    def test_nothing_on_the_shelf_or_in_the_library_moves(self):
        self.place(selection_of("s_test000001", [article(1), article(2)], new=True))
        before = (self.shelf(), self.result("library.list", {"view": "all", "limit": 10}),
                  self.result("article.get", {"id": A1}), self.result("settings.get", {}))
        for direction, scope in (("less", "topic"), ("less", "source"), ("more", "subject"), ("more", "difficulty")):
            self.quiet("feedback.add", self.note(A1, direction, scope))
        self.quiet("feedback.add", self.note(A1, "less", "difficulty", detail="too_advanced"))
        after = (self.shelf(), self.result("library.list", {"view": "all", "limit": 10}),
                 self.result("article.get", {"id": A1}), self.result("settings.get", {}))
        self.assertEqual(after, before)

    def test_a_note_records_what_the_article_was_called_then(self):
        self.clock.set("2026-11-15T13:30:00Z")
        feedback_id = self.quiet("feedback.add", self.note(A1, "less", "source"))["feedback_id"]
        self.assertEqual(self.notes(), [{
            "id": feedback_id, "article_id": A1, "direction": "less", "scope": "source", "detail": None,
            "topic": "Economics", "subject": "Inflation", "source_name": "The Daily Example",
            "added_topic": None, "created_at": "2026-11-15T13:30:00Z"}])

    def test_a_hidden_article_can_still_be_noted(self):
        self.changed("article.set", {"id": A1, "hidden": True}, "shelf", "library", f"article:{A1}")
        self.assertEqual(self.quiet("feedback.add", self.note(A1, "less", "topic"))["name"], "Economics")

    def test_an_article_sill_does_not_hold(self):
        error = self.refusal("feedback.add", self.note("a_nothere0001", "more", "topic"))
        self.assertEqual((error["code"], error["message"]), ("not_found", "Sill holds no such article."))
        self.assertEqual(self.notes(), [])

    def test_what_it_refuses(self):
        good = self.note(A1, "less", "difficulty", detail="too_basic")
        cases = (
            None, {}, {"article_id": A1}, {"article_id": A1, "direction": "more"}, {"article_id": A1, "scope": "topic"},
            {"direction": "more", "scope": "topic"},
            self.note(None, "more", "topic"), self.note(7, "more", "topic"), self.note("A_TEST", "more", "topic"),
            self.note(A1, "most", "topic"), self.note(A1, None, "topic"), self.note(A1, True, "topic"),
            self.note(A1, "more", "headline"), self.note(A1, "more", None), self.note(A1, "more", ["topic"]),
            self.note(A1, "less", "difficulty"), self.note(A1, "less", "difficulty", detail=None),
            self.note(A1, "less", "difficulty", detail="too_long"), self.note(A1, "less", "difficulty", detail=1),
            self.note(A1, "more", "difficulty", detail="too_basic"), self.note(A1, "less", "topic", detail="too_basic"),
            self.note(A1, "more", "topic", detail=None), dict(good, also=1), dict(good, feedback_id="f_0000000000000000"),
        )
        for params in cases:
            with self.subTest(params=params):
                self.assertEqual(self.refusal("feedback.add", params)["code"], "invalid_params")
        self.assertEqual(self.notes(), [])
        self.assertEqual(self.refusal("feedback.add", self.note(A1, "less", "difficulty"))["message"],
                         "detail is one of: too_basic, too_advanced.")
        self.assertEqual(self.refusal("feedback.add", self.note(A1, "less", "topic", detail="too_basic"))["message"],
                         "detail goes with less and difficulty only.")


class ANeighbouringTopic(Seeded):
    def test_more_on_it_adds_it_to_interests_at_normal(self):
        before = self.topics()
        answer = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)
        self.assertEqual(answer["name"], "Energy markets")
        self.assertEqual(list(self.topics().items()), list(before.items()) + [("Energy markets", "normal")])
        self.assertEqual(self.notes()[0]["added_topic"], "Energy markets")

    def test_only_more_on_the_topic_does(self):
        for direction, scope, more in (("less", "topic", {}), ("more", "subject", {}), ("more", "source", {}),
                                       ("more", "difficulty", {}), ("less", "difficulty", {"detail": "too_basic"})):
            with self.subTest(direction=direction, scope=scope):
                self.quiet("feedback.add", self.note(NEAR, direction, scope, **more))
        self.assertNotIn("Energy markets", self.topics())

    def test_more_on_the_topic_of_an_article_that_is_no_neighbour_adds_nothing(self):
        self.put(article(3, topic="A topic nobody follows"))
        self.quiet("feedback.add", self.note("a_test0003", "more", "topic"))
        self.assertNotIn("A topic nobody follows", self.topics())

    def test_a_topic_already_in_interests_keeps_its_weight(self):
        self.changed("settings.set", {"changes": {"interests": {"topics": {"Energy markets": "less"}}}}, *INTERESTS)
        feedback_id = self.quiet("feedback.add", self.note(NEAR, "more", "topic"))["feedback_id"]
        self.assertEqual(self.topics()["Energy markets"], "less")
        self.assertIsNone(self.notes()[0]["added_topic"])
        self.quiet("feedback.undo", {"feedback_id": feedback_id})
        self.assertEqual(self.topics()["Energy markets"], "less", "the Undo of a note that added nothing removes nothing")

    def test_a_second_more_adds_nothing_and_its_undo_removes_nothing(self):
        first = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)["feedback_id"]
        second = self.quiet("feedback.add", self.note(NEAR, "more", "topic"))["feedback_id"]
        self.quiet("feedback.undo", {"feedback_id": second})
        self.assertEqual(self.topics()["Energy markets"], "normal")
        self.changed("feedback.undo", {"feedback_id": first}, *INTERESTS)
        self.assertNotIn("Energy markets", self.topics())

    def test_the_topic_stays_while_another_more_on_it_stands(self):
        first = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)["feedback_id"]
        second = self.quiet("feedback.add", self.note(NEAR, "more", "topic"))["feedback_id"]
        self.quiet("feedback.undo", {"feedback_id": first})
        self.assertEqual(self.topics()["Energy markets"], "normal")
        self.assertEqual([note["id"] for note in self.notes()], [second])
        self.changed("feedback.undo", {"feedback_id": second}, *INTERESTS)
        self.assertNotIn("Energy markets", self.topics())

    def test_it_leaves_with_the_last_more_whatever_the_order(self):
        for order in ((0, 1, 2), (1, 0, 2), (2, 0, 1), (1, 2, 0)):
            with self.subTest(order=order):
                held = [self.result("feedback.add", self.note(NEAR, "more", "topic"))["feedback_id"]
                        for _ in range(3)]
                self.open()     # what holds the topic is stored, not remembered
                for at in order[:-1]:
                    self.quiet("feedback.undo", {"feedback_id": held[at]})
                    self.assertEqual(self.topics()["Energy markets"], "normal")
                self.changed("feedback.undo", {"feedback_id": held[order[-1]]}, *INTERESTS)
                self.assertNotIn("Energy markets", self.topics())
                self.assertEqual(self.notes(), [])

    def test_only_another_more_on_the_topic_holds_it(self):
        first = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)["feedback_id"]
        self.quiet("feedback.add", self.note(NEAR, "less", "topic"))
        self.quiet("feedback.add", self.note(NEAR, "more", "subject"))
        self.quiet("feedback.add", self.note(A1, "more", "topic"))     # another topic
        self.changed("feedback.undo", {"feedback_id": first}, *INTERESTS)
        self.assertNotIn("Energy markets", self.topics())

    def test_a_weight_the_user_gave_stays_through_both_undos(self):
        first = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)["feedback_id"]
        second = self.quiet("feedback.add", self.note(NEAR, "more", "topic"))["feedback_id"]
        self.changed("settings.set", {"changes": {"interests": {"topics": {"Energy markets": "more"}}}}, *INTERESTS)
        self.quiet("feedback.undo", {"feedback_id": first})
        self.quiet("feedback.undo", {"feedback_id": second})
        self.assertEqual(self.topics()["Energy markets"], "more")

    def test_interests_that_are_full_gain_nothing_and_the_note_is_kept(self):
        fill = {f"Filler topic {n}": "normal" for n in range(settings.MAX_TOPICS - len(self.topics()))}
        self.changed("settings.set", {"changes": {"interests": {"topics": fill}}}, *INTERESTS)
        self.assertEqual(len(self.topics()), settings.MAX_TOPICS)
        answer = self.quiet("feedback.add", self.note(NEAR, "more", "topic"))
        self.assertEqual(answer["name"], "Energy markets")
        self.assertNotIn("Energy markets", self.topics())
        self.assertEqual(len(self.notes()), 1)
        self.quiet("feedback.undo", {"feedback_id": answer["feedback_id"]})

    def test_the_shelf_changes_because_the_first_launch_line_names_the_topics(self):
        before = self.shelf()["first_launch"]["interests"]
        feedback_id = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)["feedback_id"]
        self.assertEqual(self.shelf()["first_launch"]["interests"], before + ["Energy markets"])
        self.changed("feedback.undo", {"feedback_id": feedback_id}, *INTERESTS)
        self.assertEqual(self.shelf()["first_launch"]["interests"], before)


class Undo(Seeded):
    def test_it_removes_the_note_and_a_second_undo_finds_none(self):
        feedback_id = self.quiet("feedback.add", self.note(A1, "less", "topic"))["feedback_id"]
        other = self.quiet("feedback.add", self.note(A1, "more", "source"))["feedback_id"]
        self.assertEqual(self.quiet("feedback.undo", {"feedback_id": feedback_id}), {})
        self.assertEqual([note["id"] for note in self.notes()], [other])
        error = self.refusal("feedback.undo", {"feedback_id": feedback_id})
        self.assertEqual((error["code"], error["message"]), ("not_found", "Sill holds no such note."))
        self.assertEqual([note["id"] for note in self.notes()], [other])

    def test_it_takes_the_topic_it_added_out_again(self):
        before = self.topics()
        feedback_id = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)["feedback_id"]
        self.changed("feedback.undo", {"feedback_id": feedback_id}, *INTERESTS)
        self.assertEqual(list(self.topics().items()), list(before.items()))
        self.assertEqual(self.notes(), [])

    def test_a_topic_the_user_has_since_weighted_stays(self):
        for weight in ("more", "less"):
            with self.subTest(weight=weight):
                feedback_id = self.result("feedback.add", self.note(NEAR, "more", "topic"))["feedback_id"]
                self.changed("settings.set", {"changes": {"interests": {"topics": {"Energy markets": weight}}}},
                             *INTERESTS)
                self.quiet("feedback.undo", {"feedback_id": feedback_id})
                self.assertEqual(self.topics()["Energy markets"], weight)
                self.assertEqual(self.notes(), [])

    def test_a_note_outlives_its_article_and_can_still_be_undone(self):
        feedback_id = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)["feedback_id"]
        kept = self.quiet("feedback.add", self.note(NEAR, "less", "source"))["feedback_id"]
        self.store.run(lambda: articles.remove(self.store, articles.find(self.store, NEAR)["n"]))
        self.assertEqual(self.refusal("article.get", {"id": NEAR})["code"], "not_found")
        self.assertEqual([note["id"] for note in self.notes()], sorted([feedback_id, kept]))
        self.assertEqual(self.refusal("feedback.add", self.note(NEAR, "more", "topic"))["code"], "not_found")
        self.changed("feedback.undo", {"feedback_id": feedback_id}, *INTERESTS)
        self.assertNotIn("Energy markets", self.topics())
        self.assertEqual([note["id"] for note in self.notes()], [kept])

    def test_a_note_is_still_there_after_a_restart(self):
        feedback_id = self.changed("feedback.add", self.note(NEAR, "more", "topic"), *INTERESTS)["feedback_id"]
        before = self.notes()
        self.open()
        self.assertEqual(self.notes(), before)
        self.assertEqual(self.topics()["Energy markets"], "normal")
        self.changed("feedback.undo", {"feedback_id": feedback_id}, *INTERESTS)
        self.assertNotIn("Energy markets", self.topics())

    def test_what_it_refuses(self):
        feedback_id = self.quiet("feedback.add", self.note(A1, "less", "topic"))["feedback_id"]
        for params in (None, {}, {"feedback_id": None}, {"feedback_id": 3}, {"feedback_id": "F_BAD"},
                       {"feedback_id": feedback_id + "\n"}, {"feedback_id": feedback_id, "also": 1},
                       {"id": feedback_id}):
            with self.subTest(params=params):
                self.assertEqual(self.refusal("feedback.undo", params)["code"], "invalid_params")
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.refusal("feedback.undo", {"feedback_id": "f_0000000000000000"})["code"], "not_found")


if __name__ == "__main__":
    unittest.main()
