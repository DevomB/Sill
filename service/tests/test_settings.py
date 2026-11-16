"""Settings: the brief's defaults, every setting's bounds, all-or-none changes, what persists."""

from __future__ import annotations

import json
import unicodedata

from support import StoreCase, problems, vectors

from sill import settings

# One accepted value for each setting, different from its default.
VALID = {
    "interests.neighbouring": "more",
    "interests.primers": "sometimes",
    "interests.show_why": False,
    "level.math": ["calculus", "algebra"],
    "level.stretch": False,
    "level.notes": "detailed",
    "updates.interval_hours": 6,
    "updates.articles": 3,
    "updates.catch_up": False,
    "updates.swap": "ask",
    "updates.paused": True,
    "general.shelf_edge": "left",
    "general.start_at_login": True,
    "general.shortcut": "<Control><Alt>F9",
    "advanced.call_limit": 64,
    "advanced.full_text_retrieval": False,
    "advanced.prefer_free": False,
    "reader.appearance": "paper",
    "reader.text_scale": 1.25,
    "reader.notes_shown": False,
}

# Values each setting refuses. True and 1.0 are here because a careless reader takes them for 1.
INVALID = {
    "interests.topics": [None, [], "AI", {"AI": "most"}, {"AI": None}, {"": "more"}, {" AI": "more"},
                         {"AI ": "more"}, {"x" * 41: "more"}, {"two lines": "more"}, {"tab\there": "more"}],
    "interests.neighbouring": [None, "many", True, 1, ["some"]],
    "interests.primers": [None, "always", False],
    "interests.show_why": [None, "true", 1, 0],
    "level.areas": [None, [], {"Quantitative finance": "expert"}, {"Law": "new"}, {"Quantitative finance": None}],
    "level.math": [None, "algebra", ["algebra", "algebra"], ["topology"], [1], {"algebra": True},
                   ["algebra", "statistics", "calculus", "linear_algebra", "algebra"]],
    "level.stretch": [None, "yes", 1],
    "level.notes": [None, "all", True],
    "updates.interval_hours": [None, 3, 4.0, "4", True, 0, 24],
    "updates.articles": [None, 2, 9, 5.0, "5", True, -3],
    "updates.catch_up": [None, 0, "false"],
    "updates.swap": [None, "now", False],
    "updates.paused": [None, 1, "true"],
    "general.shelf_edge": [None, "top", True],
    "general.start_at_login": [None, 1, "false"],
    "general.shortcut": [None, "", "<Super>", "<Super> r", "<Super><Shift>r\u0000", "r" * 61, 7,
                         "<Super><Shift>r; rm -rf", "<Sup er>r"],
    "advanced.call_limit": [None, 1, 65, 0, -1, 16.0, "16", True, 10 ** 30],
    "advanced.full_text_retrieval": [None, 1, "true"],
    "advanced.prefer_free": [None, 0, "false"],
    "reader.appearance": [None, "dark", True],
    "reader.text_scale": [None, 0.79, 1.61, "1.0", True, -1, 1e308, [1.0]],
    "reader.notes_shown": [None, 1, "true"],
}


def change(path: str, value) -> dict:
    section, key = path.split(".")
    return {section: {key: value}}


def at(document: dict, path: str):
    section, key = path.split(".")
    return document[section][key]


class Defaults(StoreCase):
    def test_a_new_store_answers_the_briefs_defaults(self):
        document = self.result("settings.get")
        self.assertEqual(document["advanced"]["call_limit"], 40)
        self.assertEqual(document["updates"]["articles"], 8)
        self.assertEqual(document["level"]["math"], ["algebra", "statistics", "calculus", "linear_algebra"])
        self.assertEqual(document["interests"]["primers"], "often")
        self.assertIs(document["advanced"]["full_text_retrieval"], True)
        self.assertIs(document["general"]["start_at_login"], False)
        self.assertEqual(list(document["interests"]["topics"]),
                         ["Economics", "Finance and markets", "AI", "Technology", "Quantitative finance"])
        self.assertEqual(list(document["level"]["areas"]),
                         ["Quantitative finance", "Economics and finance", "AI and technology"])
        self.assertEqual(document, settings.defaults())

    def test_reading_stores_nothing(self):
        self.result("settings.get")
        self.assertEqual(self.store.rev(), 0)
        self.assertIsNone(self.store.db.execute("select 1 from settings").fetchone())

    def test_the_tables_cover_every_setting(self):
        paths = {f"{section}.{key}" for section, part in settings.defaults().items() for key in part}
        self.assertEqual(set(INVALID), paths)
        self.assertEqual(set(VALID) | {"interests.topics", "level.areas"}, paths)


class Changes(StoreCase):
    def test_each_setting_changes_persists_and_is_read_back_after_a_restart(self):
        expected = settings.defaults()
        for number, (path, value) in enumerate(VALID.items(), start=1):
            with self.subTest(path):
                self.assertNotEqual(at(expected, path), value)
                document = self.result("settings.set", {"changes": change(path, value)})
                section, key = path.split(".")
                expected[section][key] = sorted(value, key=settings.MATH.index) if key == "math" else value
                self.assertEqual(document, expected)
                self.assertEqual(self.store.rev(), number)
        self.open()
        self.assertEqual(self.result("settings.get"), expected)
        self.assertEqual(self.store.rev(), len(VALID))

    def test_each_setting_refuses_what_it_does_not_allow_and_stores_nothing(self):
        for path, values in INVALID.items():
            for value in values:
                with self.subTest(path=path, value=value):
                    error = self.refusal("settings.set", {"changes": change(path, value)})
                    self.assertEqual(error["code"], "invalid_params")
                    self.assertEqual(error["detail"], {"invalid": [path]})
        self.assertEqual(self.result("settings.get"), settings.defaults())
        self.assertIsNone(self.store.db.execute("select 1 from settings").fetchone())

    def test_one_refused_setting_refuses_the_whole_change(self):
        self.result("settings.set", {"changes": {"general": {"shelf_edge": "left"}}})
        before = self.result("settings.get")
        error = self.refusal("settings.set", {"changes": {
            "general": {"shelf_edge": "right", "start_at_login": True},
            "updates": {"articles": 99, "paused": True},
            "advanced": {"call_limit": 1},
            "interests": {"topics": {"Shipping": "more"}},
        }})
        self.assertEqual(error["detail"], {"invalid": ["updates.articles", "advanced.call_limit"]})
        self.assertEqual(self.result("settings.get"), before)
        self.open()
        self.assertEqual(self.result("settings.get"), before)

    def test_something_that_is_not_a_setting_is_refused(self):
        for changes in (None, [], "x", 3, {"nothing": {}}, {"general": {"colour": "red"}},
                        {"general": "left"}, {"general": None}, {"general": []},
                        {"general": {"shelf_edge": "left"}, "extra": {"a": 1}}):
            with self.subTest(changes=changes):
                error = self.refusal("settings.set", {"changes": changes})
                self.assertEqual(error["code"], "invalid_params")
                self.assertNotIn("detail", error)
        self.assertEqual(self.refusal("settings.set", {})["code"], "invalid_params")
        self.assertEqual(self.refusal("settings.set")["code"], "invalid_params")
        self.assertEqual(
            self.refusal("settings.set", {"changes": {}, "force": True})["code"], "invalid_params")
        self.assertEqual(self.refusal("settings.get", {"section": "general"})["code"], "invalid_params")

    def test_a_change_that_changes_nothing_moves_nothing(self):
        for changes in ({}, {"general": {}}, {"general": {"shelf_edge": "right"}},
                        {"interests": {"topics": {"AI": "more"}}}, {"reader": {"text_scale": 1}}):
            with self.subTest(changes=changes):
                self.assertEqual(self.result("settings.set", {"changes": changes}), settings.defaults())
        self.assertEqual(self.store.rev(), 0)
        self.assertEqual(self.events, [])

    def test_what_a_change_announces(self):
        cases = [
            ({"reader": {"appearance": "ink"}}, ["settings"]),
            ({"updates": {"paused": True}}, ["settings", "status"]),
            ({"advanced": {"call_limit": 12}}, ["settings", "status"]),
            ({"general": {"start_at_login": True}}, ["settings", "shelf"]),
            ({"interests": {"topics": {"AI": "less"}}}, ["settings", "shelf"]),
            ({"updates": {"paused": False}, "interests": {"topics": {"Shipping": "normal"}}},
             ["settings", "status", "shelf"]),
        ]
        for number, (changes, topics) in enumerate(cases, start=1):
            with self.subTest(changes=changes):
                self.result("settings.set", {"changes": changes})
                self.assertEqual(self.events[-1], {"v": 1, "event": "changed", "rev": number, "topics": topics})
        self.assertEqual(len(self.events), len(cases))

    def test_the_vectors_change_and_its_refusal(self):
        by_name = {ex["name"]: ex for ex in vectors("settings")["exchanges"]}
        accepted = next(ex for ex in by_name.values()
                        if ex["request"]["method"] == "settings.set" and ex["response"]["ok"])
        document = self.result("settings.set", accepted["request"]["params"])
        self.assertEqual(document["general"]["shelf_edge"], accepted["response"]["result"]["general"]["shelf_edge"])
        refused = next(ex for ex in by_name.values() if not ex["response"]["ok"])
        error = self.refusal("settings.set", refused["request"]["params"])
        self.assertEqual(error, refused["response"]["error"])


class Topics(StoreCase):
    def set_topics(self, topics: dict) -> dict:
        return self.result("settings.set", {"changes": {"interests": {"topics": topics}}})["interests"]["topics"]

    def test_a_weight_changes_in_place_and_a_new_topic_goes_last(self):
        topics = self.set_topics({"Shipping": "more", "Economics": "less"})
        self.assertEqual(list(topics.items()), [
            ("Economics", "less"), ("Finance and markets", "normal"), ("AI", "more"),
            ("Technology", "normal"), ("Quantitative finance", "more"), ("Shipping", "more")])
        topics = self.set_topics({"Energy": "normal", "Shipping": "normal"})
        self.assertEqual(list(topics)[-2:], ["Shipping", "Energy"])
        self.open()
        again = self.result("settings.get")["interests"]["topics"]
        self.assertEqual(list(again.items()), list(topics.items()))

    def test_nothing_removes_a_topic(self):
        topics = self.set_topics({"Shipping": "less"})
        self.assertEqual(len(topics), 6)
        self.assertEqual(topics["Shipping"], "less")

    def test_a_name_is_stored_composed_and_one_name_is_one_topic(self):
        decomposed = unicodedata.normalize("NFD", "Économie")
        topics = self.set_topics({decomposed: "more"})
        self.assertIn("Économie", topics)
        self.assertNotIn(decomposed, topics)
        self.assertEqual(len(self.set_topics({decomposed: "less"})), 6)
        error = self.refusal("settings.set", {"changes": {"interests": {"topics": {
            decomposed: "more", "Économie": "normal"}}}})
        self.assertEqual(error["detail"], {"invalid": ["interests.topics"]})

    def test_names_of_forty_characters_and_other_scripts_are_kept(self):
        for name in ("x" * 40, "半导体", "Marchés émergents", "Rates 📉"):
            with self.subTest(name):
                self.assertIn(name, self.set_topics({name: "normal"}))
        document = self.result("settings.get")
        self.assertEqual(problems(document, "settings.json"), [])

    def test_twenty_four_topics_and_no_more(self):
        self.set_topics({f"Topic {number}": "normal" for number in range(19)})
        self.assertEqual(len(self.result("settings.get")["interests"]["topics"]), settings.MAX_TOPICS)
        error = self.refusal("settings.set", {"changes": {"interests": {"topics": {"One more": "more"}}}})
        self.assertEqual(error["detail"], {"invalid": ["interests.topics"]})
        # A topic the store already has can still change.
        self.assertEqual(self.set_topics({"Topic 3": "less"})["Topic 3"], "less")

    def test_the_areas_are_fixed(self):
        areas = self.result("settings.set", {"changes": {"level": {"areas": {
            "AI and technology": "comfortable"}}}})["level"]["areas"]
        self.assertEqual(list(areas.items()), [
            ("Quantitative finance", "new"), ("Economics and finance", "new"),
            ("AI and technology", "comfortable")])

    def test_math_is_kept_in_the_order_settings_lists_it_and_may_be_empty(self):
        math = self.result("settings.set", {"changes": {"level": {"math": [
            "linear_algebra", "algebra"]}}})["level"]["math"]
        self.assertEqual(math, ["algebra", "linear_algebra"])
        self.assertEqual(self.result("settings.set", {"changes": {"level": {"math": []}}})["level"]["math"], [])


class TakesEffect(StoreCase):
    """A changed setting is in force in what the shelf is told, at once and after a restart."""

    def test_the_shelf_document_follows_the_settings(self):
        self.result("settings.set", {"changes": {
            "advanced": {"call_limit": 12},
            "updates": {"paused": True},
            "general": {"start_at_login": True},
            "interests": {"topics": {"Economics": "less", "Shipping": "more"}},
        }})
        for _ in range(2):
            shelf = self.result("shelf.get")
            self.assertEqual(shelf["status"]["calls"]["limit"], 12)
            self.assertIs(shelf["status"]["paused"], True)
            self.assertEqual(shelf["first_launch"], {
                "interests": ["Finance", "AI", "Technology", "Quantitative finance", "Shipping"],
                "start_at_login": True})
            self.open()

    def test_the_first_launch_line_names_twelve_topics_at_most(self):
        self.result("settings.set", {"changes": {"interests": {"topics": {
            f"Topic {number}": "more" for number in range(19)}}}})
        self.assertEqual(len(self.result("shelf.get")["first_launch"]["interests"]), 12)


class StoredDocument(StoreCase):
    """A document written by another version of Sill."""

    def put(self, document: dict) -> None:
        self.store.db.execute(
            "insert into settings (id, document, updated_at) values (1, ?, ?)",
            (json.dumps(document), self.clock.stamp()))

    def test_a_setting_it_lacks_takes_the_default_and_one_it_should_not_have_is_left_out(self):
        self.put({"general": {"shelf_edge": "left", "gone": 1}, "retired": {"a": 1},
                  "level": {"areas": {"AI and technology": "new", "Law": "confident"}}})
        document = self.result("settings.get")
        expected = settings.defaults()
        expected["general"]["shelf_edge"] = "left"
        expected["level"]["areas"]["AI and technology"] = "new"
        self.assertEqual(document, expected)


if __name__ == "__main__":
    import unittest
    unittest.main()
