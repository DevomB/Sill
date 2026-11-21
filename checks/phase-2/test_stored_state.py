"""What a new store holds, and what a store still holds after the service is killed.

The defaults are written out here from PRODUCT_BRIEF.md and plan/DESIGN_REQUESTS.md, not read
from the service or from the contract's vectors, so a default that drifts from the brief fails
here whichever side drifted. The rest is the user's own state — settings, the shown and the
waiting selection, seen and read marks, kept and hidden articles, notes and their Undo, the
call count — put in over the bus, then read again after the process was killed and started
with no network, raw and through the typed Rust client.

Evidence for acceptance rows A07, A08, A09, A14, A19, A32 and A38. Design rows 5, 16 and 33
of plan/DESIGN_REQUESTS.md are built as their suggestions say.
"""
from __future__ import annotations

import json
import io
import os
import shutil
import signal
import sqlite3
import subprocess
import tarfile
import threading
import time
import unittest

from gi.repository import GLib

import harness as h

check = h.check

# PRODUCT_BRIEF.md and the rows of plan/DESIGN_REQUESTS.md that settle a default.
BRIEF = {
    "interests": {
        "topics": {"Economics": "normal", "Finance and markets": "normal", "AI": "more",
                   "Technology": "normal", "Quantitative finance": "more"},  # row 31: Economics, not Macro
        "neighbouring": "some",
        "primers": "often",  # row 4
        "show_why": True,
    },
    "level": {
        "areas": {"Quantitative finance": "new", "Economics and finance": "new",  # row 35
                  "AI and technology": "confident"},
        "math": ["algebra", "statistics", "calculus", "linear_algebra"],  # row 26: all four
        "stretch": True,
        "notes": "key_terms",
    },
    "updates": {"interval_hours": 4, "articles": 8, "catch_up": True, "swap": "away", "paused": False},  # row 21
    "general": {"shelf_edge": "right", "start_at_login": False, "shortcut": "<Super><Shift>r"},
    "advanced": {
        "call_limit": 40,  # row 32
        "full_text_retrieval": True,  # the Wallhop switch defaults to on
        "prefer_free": True,  # the approved design's default; the brief does not name this setting
    },
    "reader": {"appearance": "system", "text_scale": 1.0, "notes_shown": True},
}
RANGES = {  # section.key: (accepted at each end, refused just outside)
    "updates.articles": ((3, 8), (2, 9)),  # a selection holds three to eight
    "advanced.call_limit": ((2, 64), (1, 65)),  # row 32
    "updates.interval_hours": ((2, 8), (1, 3, 10)),
    "reader.text_scale": ((0.8, 1.6), (0.79, 1.61)),
}


def ident(n: int) -> str:
    return f"a_qa{n:06d}"


def typed(seen: dict) -> dict:
    """The settings as the typed client read them, in the shape of the raw answer."""
    seen = h.public(seen) | {"interests": dict(seen["interests"]), "level": dict(seen["level"])}
    seen["interests"]["topics"] = dict(seen["interests"].pop("_topics_in_order"))
    seen["level"]["areas"] = dict(seen["level"].pop("_areas_in_order"))
    return seen


def change(name: str, value) -> dict:
    section, key = name.split(".")
    return {"changes": {section: {key: value}}}


class StateCase(h.Case):
    def cold(self, how: int = signal.SIGKILL, **start) -> None:
        """Ends the service as given and starts it again with no network, where the machine can."""
        status, _log = self.world.restart(how, no_network=h.no_network_prefix(), **dict({"now": h.NOW}, **start))
        self.assertEqual(status, -how if how == signal.SIGKILL else 0)

    def mark(self) -> int:
        return len(self.raw.hear())

    def settings(self) -> dict:
        return self.raw.result("settings.get")

    def state(self, n: int) -> dict:
        return self.raw.result("article.get", {"id": ident(n)})["state"]

    def listed(self, view: str = "all", **more) -> list[str]:
        rows = self.raw.result("library.list", dict({"view": view, "limit": 100}, **more))["rows"]
        return sorted(row["article_id"] for row in rows)

    def export(self, name: str = "out") -> dict:
        folder = self.world.scratch.path / name
        folder.mkdir(exist_ok=True)
        return h.read_export(self.raw.result("data.export", {"directory": str(folder)})["path"])


class Defaults(StateCase):
    def test_a_new_store_carries_the_briefs_defaults(self):
        for dev in (True, False):
            with self.subTest(dev=dev):
                world = h.World(profile="qa-new", dev=dev, now=h.NOW if dev else None)
                self.addCleanup(world.close)
                settings = world.session.result("settings.get")
                self.assertEqual(settings, BRIEF)
                self.assertEqual(list(settings["interests"]["topics"]), list(BRIEF["interests"]["topics"]))
                self.assertEqual(list(settings["level"]["areas"]), list(BRIEF["level"]["areas"]))
                self.assertEqual(check.errors(settings, {"$ref": "settings.json"}), [])
                shelf = world.session.result("shelf.get")
                self.assertEqual(shelf["status"]["state"], "first_launch")
                self.assertEqual((shelf["status"]["calls"]["limit"], shelf["status"]["calls"]["used"]), (40, 0))
                self.assertEqual(shelf["status"]["paused"], False)
                self.assertEqual(shelf["first_launch"]["start_at_login"], False)
                self.assertEqual((shelf["selection"], shelf["pending"]), (None, None))
                names = " ".join(settings["interests"]["topics"]) + " ".join(shelf["first_launch"]["interests"])
                self.assertNotIn("Macro", names)
                world.restart()
                self.assertEqual(world.session.result("settings.get"), BRIEF, "the same after a restart")
        seen = typed(self.client.seen("settings"))
        self.assertEqual(seen, BRIEF)
        self.assertEqual((list(seen["interests"]["topics"]), list(seen["level"]["areas"])),
                         (list(BRIEF["interests"]["topics"]), list(BRIEF["level"]["areas"])), "in the brief's order")

    def test_the_contracts_own_examples_carry_the_same_defaults(self):
        """A vector that still showed an old default would teach a client the wrong one."""
        found = 0
        for exchange in check_vectors("settings")["exchanges"]:
            if exchange["request"]["method"] == "settings.get":
                found += 1
                self.assertEqual(exchange["response"]["result"], BRIEF, exchange["name"])
        self.assertGreater(found, 0, "contract/vectors/settings.json has no settings.get exchange")

    def test_the_contracts_first_launch_examples_are_what_a_new_store_answers(self):
        """The call limit was sixteen before the user made it forty; an example of a new store shows the new one."""
        real = self.raw.result("shelf.get")
        self.assertEqual(real["status"]["state"], "first_launch")
        stale = []
        for exchange in check_vectors("shelf")["exchanges"]:
            result = exchange["response"].get("result")
            if not isinstance(result, dict) or not result.get("first_launch"):
                continue
            if result["first_launch"] != real["first_launch"]:
                stale.append(f"{exchange['name']}: first_launch {result['first_launch']}")
            if result["status"]["calls"]["limit"] != real["status"]["calls"]["limit"]:
                stale.append(f"{exchange['name']}: calls.limit {result['status']['calls']['limit']}")
        self.assertEqual(stale, [], "contract/vectors/shelf.json shows a new store with a default the brief no longer has")

    def test_no_example_shows_a_selection_the_service_refuses_to_hold(self):
        """The excerpt-only allowance is gone: a row of a selection is an article read in full."""
        stale = []

        def rows_of(value, name):
            if isinstance(value, dict):
                if str(value.get("id", "")).startswith("s_") and isinstance(value.get("rows"), list):
                    stale.extend(f"{name}: {row['article_id']} is {row['access']}"
                                 for row in value["rows"] if row["access"] != "full")
                for inner in value.values():
                    rows_of(inner, name)
            elif isinstance(value, list):
                for inner in value:
                    rows_of(inner, name)

        for file in sorted((h.REPO / "contract" / "vectors").glob("*.json")):
            for group in check_vectors(file.stem).values():
                for entry in group if isinstance(group, list) else []:
                    name = entry.get("name", "") if isinstance(entry, dict) else ""
                    rows_of(entry, f"contract/vectors/{file.name}, {name}")
        self.assertEqual(stale, [])

    def test_each_range_ends_where_the_brief_says(self):
        for name, (accepted, refused) in RANGES.items():
            section, key = name.split(".")
            for value in accepted:
                with self.subTest(name, accepted=value):
                    self.assertEqual(self.raw.result("settings.set", change(name, value))[section][key], value)
            for value in refused:
                with self.subTest(name, refused=value):
                    error = self.raw.error("settings.set", change(name, value))
                    self.assertEqual((error["code"], error["detail"]), ("invalid_params", {"invalid": [name]}))
        for name, value in (("updates.articles", 5.0), ("updates.articles", True), ("updates.articles", "5"),
                            ("advanced.call_limit", 40.0), ("updates.paused", 1), ("interests.primers", "always"),
                            ("general.start_at_login", "yes"), ("advanced.full_text_retrieval", 0)):
            with self.subTest(name, wrong_type=value):
                self.assertEqual(self.raw.error("settings.set", change(name, value))["detail"], {"invalid": [name]})


def check_vectors(name: str) -> dict:
    return json.loads((h.REPO / "contract" / "vectors" / f"{name}.json").read_text())


class Settings(StateCase):
    def test_a_change_is_all_or_none(self):
        before, rev, mark = self.settings(), self.raw.rev(), self.mark()
        changes = {
            "interests": {"topics": {"Rates": "more"}, "primers": "sometimes"},
            "level": {"areas": {"AI and technology": "new"}},
            "updates": {"articles": 5, "interval_hours": 3},
            "general": {"start_at_login": True},
            "advanced": {"call_limit": 65, "full_text_retrieval": False},
            "reader": {"text_scale": 1.2},
        }
        error = self.raw.error("settings.set", {"changes": changes})
        self.assertEqual((error["code"], sorted(error["detail"]["invalid"])),
                         ("invalid_params", ["advanced.call_limit", "updates.interval_hours"]))
        self.assertEqual((self.settings(), self.raw.rev(), self.raw.heard_since(mark)), (before, rev, []))

        with self.subTest("a name that is no setting refuses the whole change"):
            for bad in ({"updates": {"articles": 5, "speed": 1}}, {"updates": {"articles": 5}, "extra": {}},
                        {"level": {"areas": {"AI and technology": "new", "Cooking": "new"}}},
                        {"interests": {"topics": {"Rates": "most"}}}, {"interests": {"topics": ["Rates"]}}):
                self.assertEqual(self.raw.error("settings.set", {"changes": bad})["code"], "invalid_params", bad)
            self.assertEqual((self.settings(), self.raw.rev(), self.raw.heard_since(mark)), (before, rev, []))

        with self.subTest("the same change with nothing wrong in it applies whole, in one event"):
            changes["updates"]["interval_hours"], changes["advanced"]["call_limit"] = 6, 64
            after = self.raw.result("settings.set", {"changes": changes})
            self.assertEqual(self.raw.heard_since(mark), [["settings", "shelf", "status"]])
            self.assertEqual(self.raw.rev(), rev + 1)
            expected = {name: dict(section) for name, section in before.items()}
            expected["interests"] = dict(before["interests"], primers="sometimes",
                                         topics=dict(before["interests"]["topics"], Rates="more"))
            expected["level"] = dict(before["level"], areas=dict(before["level"]["areas"], **{"AI and technology": "new"}))
            expected["updates"].update(articles=5, interval_hours=6)
            expected["general"]["start_at_login"] = True
            expected["advanced"].update(call_limit=64, full_text_retrieval=False)
            expected["reader"]["text_scale"] = 1.2
            self.assertEqual(after, expected)
            self.assertEqual(self.settings(), expected)

        with self.subTest("a change that changes nothing is not announced"):
            rev, mark = self.raw.rev(), self.mark()
            self.assertEqual(self.raw.result("settings.set", {"changes": changes}), expected)
            self.assertEqual(self.raw.result("settings.set", {"changes": {}}), expected)
            self.assertEqual((self.raw.rev(), self.raw.heard_since(mark)), (rev, []))

        with self.subTest("each change is announced to whom it concerns"):
            for name, value, topics in (("reader.text_scale", 1.0, ["settings"]),
                                        ("updates.paused", True, ["settings", "status"]),
                                        ("advanced.call_limit", 40, ["settings", "status"]),
                                        ("general.start_at_login", False, ["settings", "shelf"]),
                                        ("interests.topics", {"Rates": "less"}, ["settings", "shelf"])):
                mark = self.mark()
                self.raw.result("settings.set", change(name, value))
                self.assertEqual(self.raw.heard_since(mark), [topics], name)

        with self.subTest("it is all there after the service is killed"):
            stored = self.settings()
            self.cold()
            self.assertEqual(self.settings(), stored)
            self.assertEqual(typed(self.client.seen("settings")), stored)

    def test_interests_hold_twenty_four_topics_of_forty_characters(self):
        longest = "T" * 40
        more = {f"Topic {n:02d}": "normal" for n in range(18)}
        more[longest] = "less"
        topics = self.raw.result("settings.set", {"changes": {"interests": {"topics": more}}})["interests"]["topics"]
        self.assertEqual((len(topics), topics[longest]), (24, "less"))
        self.assertEqual(list(topics)[:5], list(BRIEF["interests"]["topics"]), "the first topics keep their order")
        rev, mark = self.raw.rev(), self.mark()
        for what, bad in (("a twenty-fifth", {"One more": "normal"}), ("a name of forty-one", {"T" * 41: "normal"}),
                          ("an empty name", {"": "normal"}), ("a name with a line break", {"A\nB": "normal"}),
                          ("a name ending in a space", {"Rates ": "normal"})):
            with self.subTest(what):
                error = self.raw.error("settings.set", {"changes": {"interests": {"topics": bad}}})
                self.assertEqual((error["code"], error["detail"]), ("invalid_params", {"invalid": ["interests.topics"]}))
        self.assertEqual((self.settings()["interests"]["topics"], self.raw.rev(), self.raw.heard_since(mark)),
                         (topics, rev, []))

        with self.subTest("a full list takes a new weight, and More on a neighbouring topic adds nothing to it"):
            self.assertEqual(self.raw.result("settings.set", {"changes": {"interests": {"topics": {"Topic 03": "more"}}}})
                             ["interests"]["topics"]["Topic 03"], "more")
            self.put(h.article(1, topic="Shipping lanes", neighbour_of="Markets"))
            mark = self.mark()
            note = self.raw.result("feedback.add", {"article_id": ident(1), "direction": "more", "scope": "topic"})
            self.assertNotIn("Shipping lanes", self.settings()["interests"]["topics"])
            self.raw.result("feedback.undo", {"feedback_id": note["feedback_id"]})
            self.assertEqual(self.raw.heard_since(mark), [])
            self.assertEqual(len(self.settings()["interests"]["topics"]), 24)


class ColdStart(StateCase):
    """Acceptance row A14: after a restart with no network the last selection, its summaries and its articles open."""

    def fill(self) -> dict:
        vector = next(exchange["response"]["result"] for exchange in check_vectors("article")["exchanges"]
                      if exchange["name"] == "prepared article with every block type, written by the fallback")
        rich = dict(vector, state=h.article(1)["state"])
        plain = [h.article(n) for n in range(1, 7)]
        self.put(rich, *plain)
        shown = [rich] + plain[:3]
        self.show("s_qa000001", shown, new=True, committed_at=h.NOW)
        self.show("s_qa000002", plain[3:5], place="pending")
        self.raw.result("shelf.mark_seen", {"selection_id": "s_qa000001"})
        self.raw.result("article.set", {"id": ident(1), "kept": True})
        self.raw.result("article.set", {"id": ident(2), "hidden": True})
        self.raw.result("article.reading", {"id": ident(3), "opened": True, "reached_end": True})
        self.raw.result("article.reading", {"id": rich["id"], "opened": True})
        self.raw.result("feedback.add", {"article_id": ident(3), "direction": "more", "scope": "subject"})
        self.raw.result("feedback.add", {"article_id": ident(1), "direction": "less", "scope": "difficulty",
                                         "detail": "too_advanced"})
        self.raw.result("settings.set", {"changes": {"interests": {"topics": {"Rates": "more"}, "primers": "off"},
                                                     "updates": {"articles": 4}, "reader": {"appearance": "ink"}}})
        self.raw.result("dev.count_call", {"provider": "claude", "input_bytes": 4096})
        return {"ids": [rich["id"]] + [each["id"] for each in plain], "rich": rich["id"]}

    def everything(self, ids) -> dict:
        rev, shelf, settings, library, kept = self.stored()
        return {
            "rev": rev, "shelf": shelf, "settings": settings, "library": library, "kept": kept,
            "articles": {each: self.raw.result("article.get", {"id": each}) for each in ids},
            "selections": {each: self.raw.result("selection.get", {"id": each}) for each in ("s_qa000001", "s_qa000002")},
            "search": self.raw.result("library.list", {"view": "all", "query": "body text", "limit": 100}),
            "export": self.export()["bytes"],
        }

    def test_everything_stored_is_read_again_after_a_kill_with_no_network(self):
        filled = self.fill()
        before = self.everything(filled["ids"])
        self.assertEqual(before["shelf"]["selection"]["id"], "s_qa000001")
        self.assertEqual(before["shelf"]["pending"]["selection_id"], "s_qa000002")
        self.assertEqual(before["shelf"]["status"]["calls"]["used"], 1)
        self.assertEqual(len(before["articles"][filled["rich"]]["body"]) > 5, True, "the vector with every block type")

        for how, said in ((signal.SIGKILL, "killed"), (signal.SIGTERM, "ended in order")):
            with self.subTest(said):
                self.cold(how)
                after = self.everything(filled["ids"])
                for part in before:
                    self.assertEqual(after[part], before[part], part)

        with self.subTest("the typed client reads the same stored state"):
            self.assertEqual(h.public(self.client.seen("shelf")), before["shelf"])
            self.assertEqual(typed(self.client.seen("settings")), before["settings"])
            self.assertEqual(h.public(self.client.seen("selection", id="s_qa000001")), before["selections"]["s_qa000001"])
            seen = self.client.seen("article", id=filled["rich"])
            self.assertEqual((seen["_unknown_blocks"], seen["_marks_dropped"], seen["_terms_dropped"]), (0, 0, 0))
            self.assertEqual(seen["_blocks"], len(before["articles"][filled["rich"]]["body"]))
            self.assertEqual(seen["ai"], before["articles"][filled["rich"]]["ai"], "the summary and who wrote it")

        with self.subTest("the service can go on from there"):
            rev = self.raw.rev()
            self.assertEqual(rev, before["rev"])
            self.raw.result("shelf.commit", {"selection_id": "s_qa000002"})
            self.assertEqual(self.raw.rev(), rev + 1)
            self.assertEqual(self.raw.result("shelf.get")["selection"]["id"], "s_qa000002")

    def test_the_machine_took_the_network_away(self):
        """Says so in the run's output when the no-network start could not be made, so the row is not claimed."""
        prefix = h.no_network_prefix()
        if prefix is None:
            self.skipTest("this machine cannot start a process without a network; the cold starts ran with one")
        self.cold()
        self.assertEqual(self.raw.result("service.hello", {"client": "qa", "contract": 1})["profile"], "qa-c")

    def test_the_store_is_the_users_alone_even_under_a_lax_mask(self):
        world = h.World(profile="qa-mask", now=h.NOW, umask=0)
        self.addCleanup(world.close)
        world.session.result("dev.put_article", {"document": h.article(1)})
        world.session.result("article.set", {"id": ident(1), "kept": True})
        folder = world.scratch.path / "out"
        folder.mkdir()
        path = world.session.result("data.export", {"directory": str(folder)})["path"]
        data = world.service.data
        self.assertEqual(h.mode(data), 0o700)
        modes = {name: h.mode(data / name) for name in sorted(os.listdir(data))}
        self.assertEqual(set(modes.values()), {0o600}, modes)
        self.assertIn("sill.db", modes)
        self.assertEqual(h.mode(path), 0o600)
        world.restart(signal.SIGKILL, now=h.NOW, umask=0)
        modes = {name: h.mode(data / name) for name in sorted(os.listdir(data))}
        self.assertEqual(set(modes.values()), {0o600}, modes)


class Notes(StateCase):
    """Acceptance row A07: More and Less with Undo, kept through a restart."""

    CHIPS = [("more", "topic", None), ("more", "subject", None), ("more", "source", None), ("more", "difficulty", None),
             ("less", "topic", None), ("less", "subject", None), ("less", "source", None),
             ("less", "difficulty", "too_basic"), ("less", "difficulty", "too_advanced")]

    def note(self, n: int, direction: str, scope: str, detail: str | None = None) -> str:
        params = {"article_id": ident(n), "direction": direction, "scope": scope}
        if detail:
            params["detail"] = detail
        return self.raw.result("feedback.add", params)["feedback_id"]

    def test_every_note_is_kept_and_can_be_undone_after_a_kill(self):
        self.put(h.article(1, topic="Rates", subject="Term premium"))
        before, mark = self.settings(), self.mark()
        notes = [self.note(1, *chip) for chip in self.CHIPS]
        self.assertEqual(len(set(notes)), 9)
        self.assertEqual(self.raw.heard_since(mark), [], "a note about a followed topic changes no settings")
        self.assertEqual(self.settings(), before, "a note is not a penalty the settings show")

        self.cold()

        export = self.export()
        order = lambda chip: (chip[0], chip[1], chip[2] or "")
        self.assertEqual(sorted(((row["direction"], row["scope"], row["detail"]) for row in export["feedback"]), key=order),
                         sorted(self.CHIPS, key=order))
        for row in export["feedback"]:
            self.assertEqual((row["article_id"], row["topic"], row["subject"], row["source_name"], row["created_at"]),
                             (ident(1), "Rates", "Term premium", "Example Wire", h.NOW))
            self.assertRegex(row["id"], r"^f_[0-9a-z]{6,40}$")
        rev, mark = self.raw.rev(), self.mark()
        for note in notes[:5]:
            self.assertEqual(self.raw.result("feedback.undo", {"feedback_id": note}), {})
            self.assertEqual(self.raw.error("feedback.undo", {"feedback_id": note})["code"], "not_found")
        self.assertEqual(self.client.seen("undo", id=notes[5]), {})
        self.assertEqual(self.client.do("undo", id=notes[5])["error"]["code"], "not_found")
        self.assertEqual((self.raw.rev(), self.raw.heard_since(mark)), (rev, []))
        self.cold()
        self.assertEqual(sorted(row["id"] for row in self.export("again")["feedback"]), sorted(notes[6:]))

    def test_a_note_outlives_its_article(self):
        self.put(h.article(1, fetched_at=h.at(-20), published_at=h.at(-21)))
        note = self.note(1, "less", "source")
        self.assertEqual(self.raw.result("dev.sweep"), {"expired": 1})
        self.assertEqual([row["id"] for row in self.export()["feedback"]], [note])
        self.assertEqual(self.raw.result("feedback.undo", {"feedback_id": note}), {})
        self.assertEqual(self.export("again")["feedback"], [])

    def test_more_on_a_neighbouring_topic_joins_interests_until_it_is_undone(self):
        self.put(h.article(1, topic="Shipping lanes", neighbour_of="Markets"))
        mark = self.mark()
        note = self.note(1, "more", "topic")
        self.assertEqual(self.settings()["interests"]["topics"].get("Shipping lanes"), "normal")
        self.assertEqual(self.raw.heard_since(mark), [["settings", "shelf"]])
        self.cold()
        self.assertEqual(self.settings()["interests"]["topics"].get("Shipping lanes"), "normal")
        mark = self.mark()
        self.raw.result("feedback.undo", {"feedback_id": note})
        self.assertNotIn("Shipping lanes", self.settings()["interests"]["topics"])
        self.assertEqual(self.raw.heard_since(mark), [["settings", "shelf"]])

        with self.subTest("a topic the user has since weighted is theirs, and Undo leaves it"):
            note = self.note(1, "more", "topic")
            self.raw.result("settings.set", {"changes": {"interests": {"topics": {"Shipping lanes": "more"}}}})
            self.cold()
            mark = self.mark()
            self.raw.result("feedback.undo", {"feedback_id": note})
            self.assertEqual(self.settings()["interests"]["topics"].get("Shipping lanes"), "more")
            self.assertEqual(self.raw.heard_since(mark), [])

    def test_a_topic_two_notes_asked_for_stays_while_one_of_them_stands(self):
        """Defect D3, reported to the service's owner: Undo of the first More removes the topic the second still asks for."""
        self.put(h.article(1, topic="Shipping lanes", neighbour_of="Markets"),
                 h.article(2, topic="Shipping lanes", neighbour_of="Markets"))
        first, second = self.note(1, "more", "topic"), self.note(2, "more", "topic")
        self.raw.result("feedback.undo", {"feedback_id": first})
        self.assertIn("Shipping lanes", self.settings()["interests"]["topics"],
                      "one More on the topic still stands, and the topic it asked for is gone from Interests")
        self.raw.result("feedback.undo", {"feedback_id": second})
        self.assertNotIn("Shipping lanes", self.settings()["interests"]["topics"])


class Hidden(StateCase):
    """Acceptance row A08 and design rows 5, 16 and 34."""

    def test_hide_removes_one_article_says_nothing_of_its_topic_and_holds_through_a_kill(self):
        documents = [h.article(n, topic="Rates") for n in range(1, 5)]
        self.put(*documents, h.article(5, topic="Rates"))
        self.show("s_qa000001", documents, committed_at=h.NOW)
        self.raw.result("article.set", {"id": ident(2), "kept": True})
        settings, mark = self.settings(), self.mark()

        self.assertEqual(h.public(self.client.seen("hide", id=ident(1), to=True))["state"]["hidden"], True)
        self.raw.result("article.set", {"id": ident(2), "hidden": True})
        self.raw.result("article.set", {"id": ident(5), "hidden": True})

        self.assertEqual(self.raw.heard_since(mark), [[f"article:{ident(n)}", "library", "shelf"] for n in (1, 2, 5)])
        self.assertEqual(self.settings(), settings, "hiding an article is no word against its topic")

        def look():
            shelf = self.raw.result("shelf.get")
            rows = {row["article_id"]: row["state"]["hidden"] for row in shelf["selection"]["rows"]}
            return rows, shelf["different"]["saved_unread"], self.listed("all"), self.listed("kept"), self.export("look")

        def expect(seen):
            rows, unread, everything, kept, export = seen
            self.assertEqual(rows, {ident(1): True, ident(2): True, ident(3): False, ident(4): False},
                             "the row stays in the shown selection, so its Undo has somewhere to be (row 16)")
            self.assertEqual(unread, 0, "a hidden article is not offered by a Refresh")
            self.assertEqual(everything, [ident(3), ident(4)], "hidden articles are not in All saved (row 5)")
            self.assertEqual(kept, [ident(2)], "a kept article stays in Kept though hidden (row 5)")
            self.assertEqual(sorted(row["article_id"] for row in export["hidden"]), [ident(1), ident(2), ident(5)])
            self.assertEqual(export["feedback"], [], "Hide is not a note")

        expect(look())
        self.assertEqual(self.raw.error("shelf.different")["code"], "conflict")
        found = self.raw.result("library.list", {"view": "all", "query": "rewritten headline 1", "limit": 5})
        self.assertEqual(found["count"], 0)
        for how in (signal.SIGKILL, signal.SIGTERM):
            self.cold(how)
            expect(look())

        with self.subTest("Undo brings it back, after the restart too"):
            mark = self.mark()
            self.assertEqual(h.public(self.client.seen("hide", id=ident(1), to=False))["state"]["hidden"], False)
            self.assertEqual(self.raw.heard_since(mark), [[f"article:{ident(1)}", "library", "shelf"]])
            self.assertEqual(self.listed("all"), [ident(1), ident(3), ident(4)])
            self.assertEqual([row["article_id"] for row in self.export("undone")["hidden"]], [ident(2), ident(5)])
            rev, mark = self.raw.rev(), self.mark()
            self.raw.result("article.set", {"id": ident(1), "hidden": False})
            self.assertEqual((self.raw.rev(), self.raw.heard_since(mark)), (rev, []), "a second Undo changes nothing")

    def test_a_hidden_record_outlives_its_article(self):
        self.put(h.article(1, fetched_at=h.at(-20), published_at=h.at(-21)))
        self.raw.result("article.set", {"id": ident(1), "hidden": True})
        self.assertEqual(self.raw.result("dev.sweep"), {"expired": 1})
        self.cold()
        self.assertEqual(self.export()["hidden"], [{"article_id": ident(1), "hidden_at": h.NOW}])
        self.assertEqual(self.raw.error("article.get", {"id": ident(1)})["code"], "not_found")

    def test_an_article_fetched_again_is_still_hidden_and_one_read_to_the_end_is_still_read(self):
        """The records stay under the article's id (contract/README.md, Expiry), so a later fetch of it meets them."""
        def fetch(when_days: int, *numbers: int) -> None:
            for n in numbers:
                again = h.article(n, fetched_at=h.at(when_days), published_at=h.at(when_days, -3600))
                self.assertEqual(again["state"]["hidden"] or again["state"]["read"], False, "the document says nothing of them")
                self.raw.result("dev.put_article", {"document": again, "as": "fetched"})

        self.put(*(h.article(n, fetched_at=h.at(-13), published_at=h.at(-14)) for n in (1, 2, 3, 4)))
        shown = h.article(5)
        self.put(shown)
        self.show("s_qa000001", [shown], committed_at=h.NOW)
        self.raw.result("article.set", {"id": ident(1), "hidden": True})
        self.raw.result("article.reading", {"id": ident(2), "opened": True, "reached_end": True})
        self.raw.result("article.reading", {"id": ident(3), "opened": True})
        self.raw.result("dev.set_clock", {"now": h.at(2)})
        self.assertEqual(self.raw.result("dev.sweep"), {"expired": 4})
        self.assertEqual(self.listed(), [ident(5)])

        fetch(2, 1, 2, 3, 4)

        def held() -> None:
            self.assertEqual(self.state(1)["hidden"], True, "a hidden article came back with its next fetch")
            self.assertEqual(self.state(2)["read"], True, "read to the end was forgotten with the article")
            self.assertEqual(self.state(3)["read"], False, "an article that was only opened is not one read to the end")
            self.assertEqual({key: value for key, value in self.state(4).items() if value}, {})
            self.assertEqual(self.listed(), [ident(2), ident(3), ident(4), ident(5)], "All saved leaves the hidden one out")
            self.assertEqual(self.raw.result("shelf.get")["different"]["saved_unread"], 2,
                             "neither the hidden article nor the one read is offered as unread")
            for n in (1, 2):
                self.assertEqual(self.client.seen("article", id=ident(n))["state"], self.state(n))

        held()
        self.cold(now=h.at(2))
        held()
        rows = self.raw.result("shelf.different")["selection"]["rows"]
        self.assertEqual(sorted(row["article_id"] for row in rows), [ident(3), ident(4)],
                         "a selection the service makes holds neither")

        with self.subTest("Reset learning forgets what was read and not what was hidden"):
            self.raw.result("data.reset", {"scope": "learning", "confirm": "learning"})
            self.assertEqual((self.state(1)["hidden"], self.state(2)["read"]), (True, False))
            self.raw.result("dev.set_clock", {"now": h.at(22)})
            self.assertEqual(self.raw.result("dev.sweep"), {"expired": 3}, "the two rows of the shown selection stay")
            self.assertEqual(self.listed(), [ident(3), ident(4)])
            fetch(22, 1, 2)
            self.cold(now=h.at(22))
            self.assertEqual((self.state(1)["hidden"], self.state(2)["read"]), (True, False))
            self.assertEqual(self.listed(), [ident(2), ident(3), ident(4)])


class Kept(StateCase):
    """Acceptance rows A32 and A09: Keep, the two Library views, a search with no network and no model call, the marks."""

    def test_keep_and_search_work_from_the_store_alone(self):
        documents = [h.article(n, published_at=h.at(-n)) for n in range(1, 7)]
        documents[2]["body"] = [{"type": "paragraph", "text": "A zeppelin crossed the yield curve."}]
        self.put(*documents)
        self.raw.result("dev.set_clock", {"now": h.at(seconds=30)})
        self.assertEqual(h.public(self.client.seen("keep", id=ident(3), to=True))["state"],
                         dict(documents[2]["state"], kept=True, kept_at=h.at(seconds=30)))
        self.raw.result("article.set", {"id": ident(5), "kept": True})
        self.raw.result("article.set", {"id": ident(6), "kept": True})
        self.raw.result("article.set", {"id": ident(6), "kept": False})
        self.assertEqual(self.state(6)["kept_at"], None)

        def look():
            found = self.raw.result("library.list", {"view": "kept", "query": "zeppelin cross", "limit": 10})
            return (self.listed("kept"), self.listed("all"), found,
                    self.raw.result("library.list", {"view": "all", "query": "zeppelin", "limit": 10})["count"],
                    self.raw.result("library.list", {"view": "kept", "query": "article 5", "limit": 10})["count"],
                    self.raw.result("shelf.get")["status"]["calls"])

        before = look()
        kept, everything, found, in_all, other, calls = before
        self.assertEqual(kept, [ident(3), ident(5)])
        self.assertEqual(everything, [ident(n) for n in range(1, 7)])
        self.assertEqual(([row["article_id"] for row in found["rows"]], found["rows"][0]["match"]),
                         ([ident(3)], {"field": "text", "text": "A zeppelin crossed the yield curve.", "spans": [[2, 16]]}))
        self.assertEqual((in_all, other), (1, 1))
        self.assertEqual((calls["used"], calls["by_provider"]), (0, {"claude": 0, "codex": 0}), "a search asks no model")

        self.cold(now=h.at(seconds=30))

        self.assertEqual(look(), before)
        seen = self.client.seen("library", view="kept", query="zeppelin cross", limit=10)
        self.assertEqual(h.public(seen), found)
        self.assertEqual(seen["rows"][0]["match"]["_marked"], ["zeppelin cross"])
        self.assertEqual(self.export()["calls"], [], "nothing was counted against the day")

    def test_pages_list_each_article_once_in_the_contracts_order_while_the_library_changes(self):
        """Many articles share a time, so only the id tells them apart, and a page is asked for after the list moved."""
        def made(n: int) -> dict:
            return h.article(n, kind="primer" if n % 9 == 0 else "news", published_at=h.at(0, -3600 * (1 + n % 3)))

        def in_order(documents) -> list[str]:
            """News before primers, the newest first, then by id (contract/README.md, library.list)."""
            by_time = sorted(sorted(documents, key=lambda d: d["id"]), key=lambda d: d["published_at"], reverse=True)
            return [d["id"] for d in sorted(by_time, key=lambda d: d["kind"] == "primer")]

        def walk(view: str, limit: int, between=None, **more) -> list[str]:
            ids, cursor, count = [], None, None
            while True:
                params = dict({"view": view, "limit": limit}, **more) | ({} if cursor is None else {"cursor": cursor})
                page = self.raw.result("library.list", params)
                self.assertTrue(len(page["rows"]) == limit or page["next_cursor"] is None, "a short page that is not the last")
                count = page["count"] if count is None else count
                ids += [row["article_id"] for row in page["rows"]]
                cursor = page["next_cursor"]
                if cursor is None:
                    return ids
                if between is not None and len(ids) == 3 * limit:
                    between()

        documents = [made(n) for n in range(1, 91)]
        self.put(*documents)
        kept = [d for d in documents if int(d["id"][-3:]) % 4 == 0]
        for document in kept:
            self.raw.result("article.set", {"id": document["id"], "kept": True})
        order = in_order(documents)

        for limit in (1, 7, 100):
            with self.subTest(limit=limit):
                self.assertEqual(walk("all", limit), order)
                self.assertEqual(walk("kept", limit), in_order(kept))
                self.assertEqual(walk("all", limit, query="rewritten headline"), order, "a search lists in the same order")
        self.assertEqual(self.raw.result("library.list", {"view": "all", "limit": 7})["count"], 90)

        with self.subTest("the list moves between two pages"):
            ahead, behind = order[60], order[5]      # one still to come and one already listed, at a page size of ten
            early, late = made(91), made(92)
            early["published_at"], late["published_at"] = h.at(0, -60), h.at(-3)
            late["kind"] = "primer"

            def move() -> None:
                self.raw.result("article.set", {"id": ahead, "hidden": True})
                self.raw.result("article.set", {"id": behind, "hidden": True})
                self.put(early, late)

            listed = walk("all", 10, between=move)
            self.assertEqual(len(listed), len(set(listed)), "an article listed twice")
            self.assertEqual(listed, [each for each in order if each != ahead] + [late["id"]],
                             "what was hidden ahead is left out, what came in behind the place is not gone back for, "
                             "and nothing else is skipped")
            self.assertEqual(walk("all", 10), in_order([d for d in documents + [early, late]
                                                        if d["id"] not in (ahead, behind)]))
        with self.subTest("the typed client pages the same"):
            seen, cursor = [], None
            while True:
                page = self.client.seen("library", view="kept", limit=6, **({} if cursor is None else {"cursor": cursor}))
                seen += [row["article_id"] for row in page["rows"]]
                cursor = page["next_cursor"]
                if cursor is None:
                    break
            self.assertEqual(seen, walk("kept", 6))

    def test_seen_and_read_marks_only_ever_go_forward(self):
        documents = [h.article(n) for n in range(1, 5)]
        self.put(*documents)
        self.show("s_qa000001", documents[:3], new=True, committed_at=h.NOW)
        shelf = self.raw.result("shelf.get")
        self.assertEqual([(row["state"]["new"], row["state"]["seen"]) for row in shelf["selection"]["rows"]],
                         [(True, False)] * 3)

        mark = self.mark()
        self.raw.result("article.reading", {"id": ident(4), "opened": True})
        self.assertEqual(self.raw.heard_since(mark), [["shelf"]])
        self.raw.result("article.reading", {"id": ident(4), "reached_end": True})
        self.assertEqual(self.raw.heard_since(mark), [["shelf"], [f"article:{ident(4)}", "shelf"]])
        self.raw.result("article.reading", {"id": ident(4), "opened": True, "reached_end": True})
        self.assertEqual(len(self.raw.heard_since(mark)), 2, "marking again what is marked says nothing")
        for bad in ({"id": ident(4), "opened": False}, {"id": ident(4), "reached_end": False}, {"id": ident(4)},
                    {"id": ident(4), "opened": None}):
            self.assertEqual(self.raw.error("article.reading", bad)["code"], "invalid_params", bad)
        self.assertEqual((self.state(4)["seen"], self.state(4)["read"]), (True, True))

        with self.subTest("a look at the shelf"):
            mark = self.mark()
            self.assertEqual(self.client.seen("mark_seen", id="s_qa000001"), {})
            self.assertEqual(self.raw.heard_since(mark), [["shelf"]])
            rows = self.raw.result("shelf.get")["selection"]["rows"]
            self.assertEqual([(row["state"]["new"], row["state"]["seen"]) for row in rows], [(False, True)] * 3)
            self.raw.result("shelf.mark_seen", {"selection_id": "s_qa000001"})
            self.assertEqual(self.raw.heard_since(mark), [["shelf"]], "a second look changes nothing")
            self.assertEqual(self.raw.error("shelf.mark_seen", {"selection_id": "s_qa000009"})["code"], "not_found")

        with self.subTest("read to the end implies seen, and both hold through a kill"):
            self.raw.result("article.reading", {"id": ident(1), "reached_end": True})
            states = {n: self.state(n) for n in range(1, 5)}
            self.assertEqual((states[1]["seen"], states[1]["read"]), (True, True))
            self.cold()
            self.assertEqual({n: self.state(n) for n in range(1, 5)}, states)
            reading = {row["article_id"]: (row["seen_at"] is not None, row["read_at"] is not None)
                       for row in self.export()["reading"]}
            self.assertEqual(reading.get(ident(1)), (True, True))
            self.assertEqual(reading.get(ident(4)), (True, True))


class Killed(StateCase):
    """A change the service answered is in the store; a change it had not answered is there whole or not at all."""

    NUMBERS = range(1, 7)

    def setUp(self):
        super().setUp()
        self.put(*[h.article(n) for n in self.NUMBERS])
        self.raw.result("settings.set", change("advanced.call_limit", 64))
        self.model = {"scale": 1.0, "kept": {n: False for n in self.NUMBERS}, "notes": 0, "calls": 0}
        self.turn = 0

    def read(self) -> dict:
        export = self.export("killed")
        for old in (self.world.scratch.path / "killed").glob("sill-export*"):
            old.unlink()
        return {"scale": self.settings()["reader"]["text_scale"],
                "kept": {n: self.state(n)["kept"] for n in self.NUMBERS},
                "notes": len(export["feedback"]),
                "calls": self.raw.result("shelf.get")["status"]["calls"]["used"]}

    def write(self, caller, done: dict) -> None:
        """Changes of four kinds, one after another, until the service no longer answers."""
        model = self.model
        try:
            while True:
                self.turn += 1
                i = self.turn
                if i % 4 == 0:
                    scale = round(0.8 + (i // 4 % 9) / 10, 1)
                    done["flying"] = ("scale", scale)
                    answer = caller.ask("settings.set", change("reader.text_scale", scale))
                    model["scale"] = scale
                elif i % 4 == 1:
                    n, to = 1 + i % 6, not model["kept"][1 + i % 6]
                    done["flying"] = ("kept", (n, to))
                    answer = caller.ask("article.set", {"id": ident(n), "kept": to})
                    model["kept"][n] = to
                elif i % 4 == 2 or model["calls"] >= 60:
                    done["flying"] = ("notes", model["notes"] + 1)
                    answer = caller.ask("feedback.add", {"article_id": ident(1), "direction": "more", "scope": "subject"})
                    model["notes"] += 1
                else:
                    done["flying"] = ("calls", model["calls"] + 1)
                    answer = caller.ask("dev.count_call", {"provider": "claude"})
                    model["calls"] += 1
                if not answer["ok"]:
                    done["refused"] = answer
                    return
                done["flying"] = None
                done["rev"], done["count"] = answer["rev"], done["count"] + 1
        except GLib.Error:
            # The answer never came. The model was not moved: the lines after `ask` did not run.
            return

    def writing(self) -> tuple:
        """Starts the changes on a caller of their own."""
        caller = h.Session(self.world.bus, self.world.profile)
        done = {"rev": self.raw.rev(), "count": 0, "flying": None}
        writer = threading.Thread(target=self.write, args=(caller, done))
        writer.start()
        return caller, done, writer

    def sound(self, name: str) -> None:
        """A copy of the files as they were left opens as a whole database."""
        copy = self.world.scratch.path / name
        shutil.copytree(self.world.service.data, copy)
        db = sqlite3.connect(copy / "sill.db")
        try:
            self.assertEqual(db.execute("pragma integrity_check").fetchall(), [("ok",)])
            self.assertEqual(db.execute("pragma foreign_key_check").fetchall(), [])
        finally:
            db.close()

    def settle(self, done: dict) -> None:
        """The store holds every change answered and, of the one on its way, all or nothing."""
        model = self.model
        stored, rev = self.read(), self.raw.rev()
        if stored == model:
            self.assertEqual(rev, done["rev"], "the revision is that of the last change answered")
            return
        self.assertIsNotNone(done["flying"], f"no change was on its way, and the store holds {stored}, not {model}")
        kind, value = done["flying"]
        landed = {name: dict(part) if isinstance(part, dict) else part for name, part in model.items()}
        if kind == "kept":
            landed["kept"][value[0]] = value[1]
        else:
            landed[kind] = value
        self.assertEqual(stored, landed, "the store holds something no change that was sent accounts for")
        self.assertEqual(rev, done["rev"] + (0 if kind == "notes" else 1))
        model.update(landed)

    def test_nothing_acknowledged_is_lost_to_a_kill_in_the_middle_of_writing(self):
        answered = 0
        for delay in (0.03, 0.2, 0.07, 0.12, 0.01, 0.16):
            with self.subTest(killed_after=delay):
                caller, done, writer = self.writing()
                time.sleep(delay)
                status, _log = self.world.service.stop(signal.SIGKILL)
                writer.join(30)
                caller.close()
                self.assertEqual((status, writer.is_alive(), done.get("refused")), (-signal.SIGKILL, False, None))

                self.sound(f"copy-{delay}")
                self.world.start(now=h.NOW, no_network=h.no_network_prefix())
                self.settle(done)
                answered += done["count"]
        self.assertGreater(answered, 30, "too few changes were answered for the kills to have fallen among them")
        revs = [event["rev"] for event in self.raw.hear()]
        self.assertEqual(revs, sorted(set(revs)), "every event heard carried a later revision than the one before")

    def test_nothing_acknowledged_is_lost_when_the_bus_goes_from_under_the_service(self):
        """The session's bus ends, as at a logout or when its daemon fails, with the service in the middle of writing."""
        self.client.do("watch", articles=[])
        self.client.hear()
        self.client.heard.clear()
        caller, done, writer = self.writing()
        time.sleep(0.15)
        self.world.bus.daemon.kill()
        self.world.bus.daemon.wait()
        writer.join(30)
        self.assertEqual((writer.is_alive(), done.get("refused")), (False, None))
        self.assertGreater(done["count"], 5, "too few changes were answered before the bus went")

        try:
            status = self.world.service.child.wait(10)
        except subprocess.TimeoutExpired:
            status = "still running"
        _status, log = self.world.service.stop(signal.SIGKILL)
        self.assertEqual(status, 3, f"a service with no bus ends by itself and says the bus was the reason: {log}")
        self.assertIn("down", [heard for heard in self.client.hear(400) if not isinstance(heard, dict)],
                      "the client is told the service went")
        self.assertEqual(self.client.do("shelf")["error"]["code"], "transport", "which is no answer of the service's")
        self.sound("copy-no-bus")

        scratch = h.Scratch()
        self.addCleanup(scratch.close)
        bus = h.Bus(scratch)
        self.addCleanup(bus.close)
        service = h.Service(bus, scratch, self.world.profile, data=self.world.service.data)
        self.addCleanup(service.close)
        service.start(now=h.NOW, no_network=h.no_network_prefix())
        self.raw = h.Session(bus, self.world.profile)
        self.addCleanup(self.raw.close)
        self.settle(done)
        again = h.Probe(bus, self.world.profile)
        self.addCleanup(again.close)
        self.assertEqual(again.seen("settings")["reader"]["text_scale"], self.model["scale"],
                         "a client on the new bus reads what the old one wrote")


C1 = "0ba225be9b80d8c7d14a8208d409685e5da0a4a4"  # Phase 2, checkpoint C1: the first store the service wrote


class Upgrade(unittest.TestCase):
    """A store the service of checkpoint C1 wrote is opened by today's service, and never the other way round."""

    maxDiff = None

    def test_a_store_from_checkpoint_c1_is_carried_forward_whole(self):
        git = shutil.which("git")
        archive = git and subprocess.run([git, "-C", str(h.REPO), "archive", C1, "service/sill"], capture_output=True)
        if not archive or archive.returncode != 0:
            self.skipTest("the commit of checkpoint C1 cannot be read from this checkout")
        then = h.Scratch()
        self.addCleanup(then.close)
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(then.path, filter="data")
        old = then.path / "service"
        world = h.World(now=h.NOW, code=old)
        self.addCleanup(world.close)
        raw = world.session

        self.assertEqual(raw.error("library.list", {"view": "all", "limit": 5})["code"], "unknown_method",
                         "this is the service of checkpoint C1")
        changes = {"interests": {"topics": {"Rates": "more", "AI": "less"}, "primers": "off"},
                   "updates": {"articles": 3, "paused": True}, "advanced": {"call_limit": 2},
                   "general": {"start_at_login": True}, "reader": {"text_scale": 1.4}}
        settings = raw.ask("settings.set", {"changes": changes})["result"]
        rev = raw.rev()
        self.assertEqual((settings["updates"]["articles"], settings["interests"]["topics"]["Rates"], rev), (3, "more", 1))

        self.assertEqual(world.restart(signal.SIGKILL, now=h.NOW, no_network=h.no_network_prefix())[0], -signal.SIGKILL)
        self.assertEqual(raw.result("settings.get"), settings, "every setting the user had made")
        self.assertEqual(raw.rev(), rev)
        shelf = raw.result("shelf.get")
        self.assertEqual((shelf["status"]["state"], shelf["status"]["paused"], shelf["status"]["calls"]["limit"],
                          shelf["first_launch"]["start_at_login"]), ("first_launch", True, 2, True))
        raw.result("dev.put_article", {"document": h.article(1)})
        raw.result("article.set", {"id": ident(1), "kept": True})
        raw.result("feedback.add", {"article_id": ident(1), "direction": "more", "scope": "source"})
        raw.result("dev.count_call", {"provider": "claude"})
        folder = world.scratch.path / "out"
        folder.mkdir()
        export = h.read_export(raw.result("data.export", {"directory": str(folder)})["path"])
        self.assertEqual(export["settings"], settings)
        self.assertEqual(export["manifest"]["records"], {"feedback": 1, "hidden": 0, "reading": 0, "call_days": 1, "kept": 1})
        self.assertEqual(export["manifest"]["store_created_at"], h.NOW)

        with self.subTest("the older service leaves the newer store alone"):
            self.assertEqual(world.service.stop(signal.SIGTERM)[0], 0)
            data = world.service.data
            before = {each.name: each.read_bytes() for each in data.iterdir()}
            world.service.start(now=h.NOW, code=old, wait=False).wait(20)
            status, log = world.service.stop()
            self.assertEqual(status, 5)
            self.assertIn("later version", log)
            self.assertEqual({each.name: each.read_bytes() for each in data.iterdir()}, before)
            world.start(now=h.NOW)
            self.assertEqual(raw.result("settings.get"), settings)
            self.assertEqual([row["article_id"] for row in raw.result("library.list", {"view": "kept", "limit": 5})["rows"]],
                             [ident(1)])


if __name__ == "__main__":
    unittest.main()
