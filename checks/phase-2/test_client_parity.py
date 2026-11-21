"""The shared Rust client and a raw caller, on one bus, against one running service.

Each case asks the Python service the same thing twice: once as a raw request text, checked with
`contract/check.py`, and once through the typed Rust client by way of the probe in `probe/`.
What the client read must be what the service said.

Evidence for acceptance rows A24 (one contract on both sides) and A32 (search as the client
draws it).
"""
from __future__ import annotations

import json
import unittest

import harness as h

# The probe command that makes the typed client's call for each method of the contract.
# A method named here with None has no typed call yet and goes through the client's generic call.
TYPED = {
    "service.hello": "hello", "shelf.get": "shelf", "shelf.commit": "commit", "shelf.mark_seen": "mark_seen",
    "shelf.different": "different", "selection.get": "selection", "article.get": "article",
    "article.set": "keep", "article.reading": "opened", "feedback.add": "feedback", "feedback.undo": "undo",
    "library.list": "library", "settings.get": "settings", "settings.set": "set",
    "data.clear": None, "data.export": None, "data.reset": None,
}


def vector(name: str, title: str) -> dict:
    exchanges = json.loads((h.REPO / "contract" / "vectors" / f"{name}.json").read_text())["exchanges"]
    return next(exchange for exchange in exchanges if exchange["name"] == title)


def settings_as_raw(seen: dict) -> dict:
    """The settings the client read, with its ordered topics and areas as the objects the wire has."""
    seen = json.loads(json.dumps(seen))
    seen["interests"]["topics"] = dict(seen["interests"].pop("_topics_in_order"))
    seen["level"]["areas"] = dict(seen["level"].pop("_areas_in_order"))
    return seen


public = h.public


def most(ref: str) -> int:
    """The most code points the schema lets the string at `ref` hold."""
    schema = h.check.resolve(ref)
    while "$ref" in schema:
        schema = h.check.resolve(schema["$ref"])
    return schema["maxLength"]


def fullest(n: int) -> dict:
    """An article whose row on the shelf is as long as the schema lets a row be, in a script of four bytes a letter."""
    row = "shelf.json#/$defs/row/properties/"
    long = lambda ref: h.check.WIDE * most(ref)
    document = h.article(
        n, topic=long(row + "topic"), subject=long(row + "subject"), neighbour_of=long(row + "neighbour_of"),
        headline_original=long(row + "headline_original"), opening_lines=long(row + "opening_lines"))
    document["id"] = f"a_{n:040d}"
    document["source"]["name"] = long("common.json#/$defs/source/properties/name")
    document["ai"]["headline_rewritten"] = long(row + "headline_rewritten")
    document["ai"]["summary"] = long(row + "summary")
    document["why"] = {"code": "primer_for_subject", "text": long("common.json#/$defs/why/properties/text")}
    return document


class Parity(h.Case):
    def fill(self, count: int = 4, shown: str = "s_qa000001") -> list[dict]:
        documents = [h.article(n) for n in range(1, count + 1)]
        for document in documents:
            self.raw.result("dev.put_article", {"document": document})
        self.raw.result("dev.put_selection", {"document": h.selection_of(shown, documents, new=True), "as": "shown"})
        return documents

    def test_every_method_of_the_contract_has_a_way_through_the_client(self):
        methods = set(h.check.PARAMS_SCHEMA)
        self.assertEqual(methods - set(TYPED), set(), "methods this check has no client call for")
        self.assertEqual(set(TYPED) - methods, set(), "methods this check names that the contract no longer has")

    def test_the_client_greets_and_reads_who_answers(self):
        self.assertEqual(self.client.seen("hello"), self.raw.result("service.hello", {"client": "probe", "contract": 1}))

    def test_the_first_launch_shelf_reads_the_same(self):
        raw = self.raw.result("shelf.get")
        self.assertIsNotNone(raw["first_launch"])
        self.assertEqual(self.client.seen("shelf"), raw)

    def test_a_filled_shelf_its_selection_and_its_articles_read_the_same(self):
        documents = self.fill()
        raw = self.raw.result("shelf.get")
        self.assertEqual(len(raw["selection"]["rows"]), 4)
        self.assertEqual(self.client.seen("shelf"), raw)
        self.assertEqual(self.client.seen("selection", id="s_qa000001"), self.raw.result("selection.get", {"id": "s_qa000001"}))
        for document in documents:
            raw = self.raw.result("article.get", {"id": document["id"]})
            seen = self.client.seen("article", id=document["id"])
            for key in ("body", "alternatives", "deeper"):
                self.assertEqual(seen["_" + ("blocks" if key == "body" else key)], len(raw.pop(key)))
            self.assertEqual(public(seen), raw)
            self.assertEqual((seen["_unknown_blocks"], seen["_marks_dropped"], seen["_terms_dropped"]), (0, 0, 0))

    def test_the_contracts_own_articles_are_read_whole_by_the_client(self):
        """Every block type, mark and term span of the contract's vectors, stored and read back."""
        for title in ("prepared article with every block type, written by the fallback",
                      "excerpt-only article with no AI text"):
            with self.subTest(title):
                document = vector("article", title)["response"]["result"]
                document = dict(document, state=dict(document["state"], new=False))
                self.raw.result("dev.put_article", {"document": document})
                raw = self.raw.result("article.get", {"id": document["id"]})
                self.assertEqual(raw, document)
                seen = self.client.seen("article", id=document["id"])
                self.assertEqual(seen["_blocks"], len(raw["body"]))
                self.assertEqual(seen["_unknown_blocks"], 0, "a block type of the contract the client does not know")
                self.assertEqual(seen["_marks_dropped"], 0, "a mark of the contract's own vector the client would not draw")
                self.assertEqual(seen["_terms_dropped"], 0, "a term span of the contract's own vector the client would not draw")
                for key in ("body", "alternatives", "deeper"):
                    raw.pop(key)
                self.assertEqual(public(seen), raw)

    def test_settings_read_the_same_in_the_same_order(self):
        raw = self.raw.result("settings.get")
        seen = self.client.seen("settings")
        self.assertEqual(settings_as_raw(seen), raw)
        self.assertEqual([name for name, _ in seen["interests"]["_topics_in_order"]], list(raw["interests"]["topics"]))
        self.assertEqual([name for name, _ in seen["level"]["_areas_in_order"]], list(raw["level"]["areas"]))

    def test_every_setting_the_client_can_change_arrives_and_reads_back(self):
        changes = [
            ["topic", "Shipping", "more"], ["neighbouring", "more"], ["primers", "sometimes"], ["show_why", False],
            ["area", "AI and technology", "comfortable"], ["math", ["algebra"]], ["stretch", False],
            ["notes", "detailed"], ["interval_hours", 8], ["articles", 3], ["catch_up", False], ["swap", "ask"],
            ["paused", True], ["shelf_edge", "left"], ["start_at_login", True], ["shortcut", "<Control><Alt>s"],
            ["call_limit", 64], ["full_text_retrieval", False], ["prefer_free", False], ["appearance", "ink"],
            ["text_scale", 1.25], ["notes_shown", False],
        ]
        before = self.raw.result("settings.get")
        for change in changes:
            with self.subTest(change[0]):
                seen = settings_as_raw(self.client.seen("set", changes=[change]))
                raw = self.raw.result("settings.get")
                self.assertEqual(seen, raw)
                self.assertNotEqual(raw, before, "the change changed nothing")
                before = raw

    def test_a_refused_change_reads_as_the_same_refusal_and_changes_nothing(self):
        before = self.raw.ask("settings.get")
        answer = self.client.do("set", changes=[["articles", 5], ["call_limit", 65], ["text_scale", 9.0]])
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["error"]["code"], "invalid_params")
        self.assertEqual(sorted(answer["error"]["_invalid"]), ["advanced.call_limit", "reader.text_scale"])
        raw = self.raw.error("settings.set", {"changes": {"updates": {"articles": 5}, "advanced": {"call_limit": 65},
                                                           "reader": {"text_scale": 9.0}}})
        self.assertEqual(answer["error"]["detail"], raw["detail"])
        self.assertEqual(answer["error"]["message"], raw["message"])
        after = self.raw.ask("settings.get")
        self.assertEqual((after["rev"], after["result"]), (before["rev"], before["result"]))

    def test_each_refusal_reads_as_its_own_code(self):
        self.fill()
        cases = [
            ("article", {"id": "a_none00000"}, "article.get", {"id": "a_none00000"}, "not_found"),
            ("selection", {"id": "s_none00000"}, "selection.get", {"id": "s_none00000"}, "not_found"),
            ("commit", {"id": "s_qa000001", "asked": False}, "shelf.commit", {"selection_id": "s_qa000001"}, "not_pending"),
            ("mark_seen", {"id": "s_none00000"}, "shelf.mark_seen", {"selection_id": "s_none00000"}, "not_found"),
            ("different", {}, "shelf.different", {}, "conflict"),
            ("undo", {"id": "f_none00000"}, "feedback.undo", {"feedback_id": "f_none00000"}, "not_found"),
            ("library", {"view": "all", "limit": 5, "cursor": "nonsense"}, "library.list",
             {"view": "all", "limit": 5, "cursor": "nonsense"}, "invalid_params"),
            ("call", {"method": "shelf.explode", "params": {}}, "shelf.explode", {}, "unknown_method"),
        ]
        for command, fields, method, params, code in cases:
            with self.subTest(method=method, code=code):
                raw = self.raw.error(method, params)
                self.assertEqual(raw["code"], code)
                answer = self.client.do(command, **fields)
                self.assertFalse(answer["ok"])
                self.assertEqual((answer["error"]["code"], answer["error"]["message"]), (code, raw["message"]))

    def test_what_the_user_does_reads_the_same_and_is_heard_the_same(self):
        self.fill()
        self.raw.result("dev.put_article", {"document": h.article(9, topic="Shipping", neighbour_of="Markets")})
        self.client.do("watch", articles=["a_qa000001", "a_qa000002", "a_qa000009"])
        self.client.hear()
        self.client.heard.clear()
        mark = len(self.raw.hear())

        def heard() -> tuple[list, list]:
            """Events since the last look: the raw texts, and the same events as the client told them."""
            nonlocal mark
            told = [event for event in self.client.hear() if isinstance(event, dict)]
            self.client.heard.clear()
            events = self.raw.hear()[mark:]
            mark = len(self.raw.events)
            expected = [{
                "rev": event["rev"], "shelf": "shelf" in event["topics"], "status": "status" in event["topics"],
                "settings": "settings" in event["topics"], "library": "library" in event["topics"],
                "articles": [article for article in ("a_qa000001", "a_qa000002", "a_qa000009")
                             if f"article:{article}" in event["topics"]],
            } for event in events]
            self.assertEqual(told, expected)
            return [sorted(event["topics"]) for event in events], told

        with self.subTest("keep"):
            kept = self.client.do("keep", id="a_qa000001", to=True)
            self.assertEqual(kept["seen"]["state"], self.raw.result("article.get", {"id": "a_qa000001"})["state"])
            self.assertTrue(kept["seen"]["state"]["kept"])
            self.assertEqual(heard()[0], [["article:a_qa000001", "library", "shelf"]])
            self.assertEqual(kept["rev"], self.raw.rev())
        with self.subTest("hide and its undo"):
            hidden = self.client.seen("hide", id="a_qa000002", to=True)
            self.assertTrue(hidden["state"]["hidden"])
            self.assertEqual(self.raw.result("article.get", {"id": "a_qa000002"})["state"], hidden["state"])
            shown = self.client.seen("hide", id="a_qa000002", to=False)
            self.assertFalse(shown["state"]["hidden"])
            self.assertEqual(heard()[0], [["article:a_qa000002", "library", "shelf"]] * 2)
        with self.subTest("opened and reached the end"):
            self.client.seen("opened", id="a_qa000001")
            self.client.seen("reached_end", id="a_qa000001")
            state = self.raw.result("article.get", {"id": "a_qa000001"})["state"]
            self.assertEqual((state["seen"], state["read"]), (True, True))
            self.assertEqual(heard()[0], [["shelf"], ["article:a_qa000001", "shelf"]])
        with self.subTest("the nine chips and their undo"):
            wanted = {
                "more_topic": ("more", "topic", None), "more_subject": ("more", "subject", None),
                "more_source": ("more", "source", None), "more_difficulty": ("more", "difficulty", None),
                "less_topic": ("less", "topic", None), "less_subject": ("less", "subject", None),
                "less_source": ("less", "source", None), "too_basic": ("less", "difficulty", "too_basic"),
                "too_advanced": ("less", "difficulty", "too_advanced"),
            }
            for chip, (direction, scope, detail) in wanted.items():
                noted = self.client.seen("feedback", id="a_qa000001", chip=chip)
                self.assertEqual((noted["direction"], noted["scope"], noted["detail"]), (direction, scope, detail), chip)
                self.client.seen("undo", id=noted["feedback_id"])
                again = self.client.do("undo", id=noted["feedback_id"])
                self.assertEqual(again["error"]["code"], "not_found", chip)
            self.assertEqual(heard()[0], [], "a note on a followed topic and its undo raise nothing")
        with self.subTest("More on a neighbouring topic"):
            noted = self.client.seen("feedback", id="a_qa000009", chip="more_topic")
            self.assertEqual(noted["name"], "Shipping")
            self.assertEqual(self.client.seen("settings")["interests"]["_topics_in_order"][-1], ["Shipping", "normal"])
            self.client.seen("undo", id=noted["feedback_id"])
            self.assertNotIn("Shipping", self.raw.result("settings.get")["interests"]["topics"])
            self.assertEqual(heard()[0], [["settings", "shelf"]] * 2)
        with self.subTest("a waiting selection, committed"):
            fresh = [h.article(n) for n in (11, 12, 13)]
            for document in fresh:
                self.raw.result("dev.put_article", {"document": document})
            self.raw.result("dev.put_selection", {"document": h.selection_of("s_qa000002", fresh, new=True), "as": "pending"})
            heard()
            self.assertEqual(self.client.seen("shelf"), self.raw.result("shelf.get"))
            committed = self.client.do("commit", id="s_qa000002", asked=True)
            raw = self.raw.ask("shelf.get")
            self.assertEqual((committed["rev"], committed["seen"]), (raw["rev"], raw["result"]))
            self.assertEqual(raw["result"]["selection"]["id"], "s_qa000002")
            self.assertEqual(heard()[0], [["shelf", "status"]])
            self.client.seen("mark_seen", id="s_qa000002")
        with self.subTest("Refresh"):
            before = self.raw.result("shelf.get")
            self.assertTrue(before["different"]["enabled"], before["different"])
            different = self.client.do("different")
            raw = self.raw.ask("shelf.get")
            self.assertEqual((different["rev"], different["seen"]), (raw["rev"], raw["result"]))
            self.assertEqual(raw["result"]["selection"]["origin"], "different")

    def test_the_library_and_a_search_read_the_same_page_by_page(self):
        documents = [h.article(n) for n in range(1, 8)]
        for document in documents:
            self.raw.result("dev.put_article", {"document": document})
        self.client.seen("keep", id="a_qa000003", to=True)
        self.client.seen("hide", id="a_qa000005", to=True)
        for view, query in (("all", None), ("kept", None), ("all", "rewritten head"), ("all", "body text"), ("kept", "summary")):
            with self.subTest(view=view, query=query):
                cursor, pages = None, 0
                while True:
                    params = {"view": view, "limit": 3}
                    params.update({} if query is None else {"query": query})
                    params.update({} if cursor is None else {"cursor": cursor})
                    raw = self.raw.result("library.list", params)
                    seen = self.client.seen("library", **params)
                    self.assertEqual(public(seen), raw)
                    for row in seen["rows"]:
                        if row["match"] is not None:
                            self.assertNotIn(None, row["match"]["_usable"], row["match"])
                    cursor, pages = raw["next_cursor"], pages + 1
                    if cursor is None:
                        break
                self.assertEqual(pages, -(-raw["count"] // 3) or 1)

    def test_a_client_for_another_profile_does_not_read_this_service(self):
        other = self.probe("qa-other")
        answer = other.do("shelf")
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["error"]["code"], "transport", "no service of that profile is on the bus")

    def test_the_fullest_shelf_the_schema_allows_is_answered_and_read(self):
        """Eight rows with every string at its bound, in a script of four bytes a letter: the service answers
        within the bound of a small answer, and the client reads what it answered. A Refresh is read too,
        though in this phase it shows three rows and so stays small."""
        documents = [fullest(n) for n in range(1, 17)]
        self.put(*documents)
        shown, waiting, rows = "s_" + "1" * 40, "s_" + "2" * 40, {}
        for selection_id, place, part in ((shown, "shown", documents[:8]), (waiting, "pending", documents[:8])):
            # A row whose article is stored takes its text from the article, so the request stays small.
            short = [dict(h.article(n), id=document["id"]) for n, document in enumerate(part, 1)]
            selection = h.selection_of(selection_id, short, new=True)
            for row, document in zip(selection["rows"], part):
                row["why"] = document["why"]
            self.raw.result("dev.put_selection", {"document": selection, "as": place})
            rows[selection_id] = h.check.size(h.check.largest(h.check.resolve("shelf.json#/$defs/selection"), []))

        def held(method: str, params: dict, command: str, **fields) -> dict:
            raw = self.raw.ask(method, params)
            self.assertTrue(raw["ok"], (method, raw.get("error")))
            self.assertEqual(h.result_problems(method, raw), [])
            self.assertGreater(h.check.size(raw["result"]["selection"] if "selection" in raw["result"] else raw["result"]),
                               0.9 * rows[shown], f"{method}: this check no longer fills what the schema allows")
            seen = self.client.do(command, **fields)
            self.assertTrue(seen["ok"], f"{method}: the service answers {raw['_bytes']} bytes, within the contract's "
                                        f"{h.check.SMALL_BYTES}; the client refuses it: {seen.get('error')}")
            return raw, seen

        raw, seen = held("shelf.get", {}, "shelf")
        self.assertGreater(raw["_bytes"], 64 * 1024, "larger than the bound the contract had before r12")
        self.assertEqual(seen["seen"], raw["result"])
        raw, seen = held("selection.get", {"id": shown}, "selection", id=shown)
        self.assertEqual(seen["seen"], raw["result"])
        _raw, seen = held("shelf.get", {}, "commit", id=waiting, asked=True)
        self.assertEqual(seen["seen"], self.raw.result("shelf.get"))
        self.assertEqual(seen["seen"]["selection"]["id"], waiting)
        _raw, seen = held("shelf.get", {}, "different")
        raw = self.raw.ask("shelf.get")
        self.assertEqual((seen["seen"], seen["seen"]["selection"]["origin"]), (raw["result"], "different"))
        self.assertEqual(h.result_problems("shelf.get", raw), [])
        newest = sorted(sorted(documents[8:], key=lambda document: document["id"]),
                        key=lambda document: document["published_at"], reverse=True)[:3]
        self.assertEqual([row["article_id"] for row in raw["result"]["selection"]["rows"]],
                         [document["id"] for document in newest],
                         "until phase 3 a Refresh shows the three newest saved unread (contract/README.md, shelf.different)")

    def test_the_shelf_caller_reads_the_same_shelf(self):
        self.fill()
        shelf = self.probe(caller="shelf")
        self.assertEqual(shelf.seen("shelf"), self.raw.result("shelf.get"))


if __name__ == "__main__":
    unittest.main()
