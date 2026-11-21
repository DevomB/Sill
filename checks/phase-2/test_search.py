"""Search in the Library, as the service answers it and as the Rust client would draw it.

The contract puts every span on a grapheme-cluster boundary and tells the client to drop a span
that is not. The client applies the whole of UAX #29 (the `unicode-segmentation` crate), so it
is the judge here: a span the service sends and the client drops is a row the user sees found
with nothing marked. The checker in `contract/check.py` knows part of the rule only and is not
relied on for this.

Evidence for acceptance row A32, and for A24 where the two sides must read one text alike.
"""
from __future__ import annotations

import itertools
import random
import re
import unicodedata
import unittest

import harness as h

ZWNJ, ZWJ = "‌", "‍"


def key(text: str) -> str:
    """The letters, digits and marks of a text, case folded: what a phrase match compares."""
    folded = unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())
    return "".join(char for char in folded
                   if char.isalnum() or unicodedata.category(char).startswith("M") or char in (ZWNJ, ZWJ))


class Search(h.Case):
    def headline(self, n: int, text: str, **changes) -> dict:
        """Stores an article whose shown headline is `text`."""
        document = h.article(n, **changes)
        document["ai"]["headline_rewritten"] = text
        self.put(document)
        return document

    def body(self, n: int, text: str, **changes) -> dict:
        document = h.article(n, body=[{"type": "paragraph", "text": text}], **changes)
        self.put(document)
        return document

    def search(self, query: str, view: str = "all", limit: int = 50) -> dict:
        """One search, asked raw and through the client; both must read the same."""
        params = {"view": view, "query": query, "limit": limit}
        raw = self.raw.result("library.list", params)
        seen = self.client.seen("library", **params)
        self.assertEqual(h.public(seen), raw)
        return seen

    def assert_drawn(self, seen: dict, query: str) -> None:
        """Every span of every match is one the client draws, and it marks the words asked for."""
        for row in seen["rows"]:
            found = row["match"]
            self.assertIsNotNone(found, row)
            self.assertLessEqual(len(found["text"]), 400)
            self.assertTrue(1 <= len(found["spans"]) <= 8, found["spans"])
            for span, marked in zip(found["spans"], found["_marked"]):
                self.assertIsNotNone(
                    marked, f"query {query!r}: the service marks {span} of {found['text']!r} "
                            f"({[f'U+{ord(c):04X}' for c in found['text'][:12]]}); the client drops that span")
                self.assertTrue(key(marked).startswith(key(query)), (query, marked, found))

    def test_a_match_ending_inside_a_word_never_ends_inside_a_cluster(self):
        """The last word of a query may end inside a word of the text, and not inside a character."""
        cases = [
            ("Thai vowel sign AM after a tone mark", "น้ำ ท่วม กรุงเทพ", "น"),
            ("Thai vowel sign AM", "กำไร profit", "ก"),
            ("Persian zero width non-joiner", f"می{ZWNJ}خواهم بازار", "می"),
            ("Devanagari conjunct", "क्षत्रिय बाज़ार", "क"),
            ("Bengali conjunct", "ক্ষতি loss", "ক"),
            ("Hangul jamo that do not compose", "ᅀᅡ archaic", "ᅀ"),
            ("Arabic number sign before digits", "No ؀١٢٣ today", "١٢"),
            ("Devanagari with a joiner", f"क्{ZWJ}ष form", "क"),
            ("combining acute, asked without it", "école normale", "e"),
        ]
        for n, (what, text, query) in enumerate(cases, 1):
            self.headline(n, text)
        for what, text, query in cases:
            with self.subTest(what, query=query):
                seen = self.search(query)
                rows = [row for row in seen["rows"] if row["match"]["text"] == unicodedata.normalize("NFC", text)]
                self.assert_drawn(dict(seen, rows=rows), query)

    def test_matches_that_end_on_a_boundary_are_found_and_marked_where_they_are(self):
        cases = [
            ("Hangul syllables", "한국 경제", "한", [[0, 1]], ["한"]),
            ("a phrase after an emoji with a skin tone", "\U0001f44d\U0001f3fd ok okay", "ok", [[3, 5], [6, 8]], ["ok", "ok"]),
            ("after a flag", "\U0001f1eb\U0001f1f7 France franc", "franc", [[3, 8], [10, 15]], ["Franc", "franc"]),
            ("after letters outside the basic plane", "\U0001d518\U0001d52b\U0001d526 rate rise", "rate", [[4, 8]], ["rate"]),
            ("a composed letter asked decomposed", "École normale", "éc", [[0, 2]], ["Éc"]),
            ("sharp s asked as two letters", "Die Straße", "strasse", [[4, 10]], ["Straße"]),
            ("a whole phrase across punctuation", "Bond-yields, again", "bond yields", [[0, 11]], ["Bond-yields"]),
        ]
        for n, (what, text, query, spans, marked) in enumerate(cases, 1):
            self.headline(n, text)
        for what, text, query, spans, marked in cases:
            with self.subTest(what, query=query):
                seen = self.search(query)
                found = [row["match"] for row in seen["rows"] if row["match"]["text"] == text]
                self.assertEqual(len(found), 1, seen["rows"])
                self.assertEqual((found[0]["field"], found[0]["spans"], found[0]["_marked"]), ("headline", spans, marked))

    def test_a_long_run_of_combining_marks_is_answered(self):
        """A word made of one letter and more marks than a snippet holds is still a row or no row."""
        self.body(1, "z" + "́" * 450 + " tail word")
        for query in ("ź", "z", "tail"):
            with self.subTest(query=query):
                raw = self.raw.ask("library.list", {"view": "all", "query": query, "limit": 5})
                self.assertTrue(raw["ok"], raw.get("error"))
                answer = self.client.do("library", view="all", query=query, limit=5)
                self.assertTrue(answer["ok"], answer.get("error"))
                self.assertEqual(h.public(answer["seen"]), raw["result"])
                for row in answer["seen"]["rows"]:
                    self.assertNotIn(None, row["match"]["_marked"], row["match"]["spans"])

    def test_a_long_text_is_cut_to_a_snippet_the_client_can_draw(self):
        self.body(1, "a" * 1000 + " needle " + "b" * 1000)
        self.body(2, "rate " * 300)
        self.body(3, " ".join(f"\U0001f600 w{n}" for n in range(300)) + " needle \U0001f600")
        self.body(4, ("क्षत्रिय " * 120) + "needle " + ("क्षत्रिय " * 120))
        for query in ("aaaa", "needle", "rate", "bbb", "w299 needle"):
            with self.subTest(query=query):
                seen = self.search(query)
                self.assertGreaterEqual(len(seen["rows"]), 1)
                self.assert_drawn(seen, query)
                for row in seen["rows"]:
                    self.assertEqual(row["match"]["field"], "text")
        self.assertEqual([len(row["match"]["spans"]) for row in self.search("rate")["rows"]], [8])

    def test_the_query_as_read_and_the_rules_of_a_match(self):
        self.headline(1, "Rates rise as article 12 lands")
        self.headline(2, "A melody of bonds")
        with self.subTest("read in NFC with the ends trimmed"):
            seen = self.search("   ÉCOLE\tnormale \x00 ")
            self.assertEqual(seen["query"], "ÉCOLE normale")
        for query in ("", "   ", "!!!", " ", "‍"):
            with self.subTest("no letter or digit is no query", query=query):
                seen = self.search(query)
                self.assertIsNone(seen["query"])
                self.assertEqual(seen["count"], 2)
                self.assertEqual([row["match"] for row in seen["rows"]], [None, None])
        for query, count in (("ody", 0), ("melody", 1), ("MELO", 1), ("article 1", 1), ("artic 12", 0),
                             ("rise rates", 0), ("rates rise", 1), ("a", 2), ("x" * 200, 0)):
            with self.subTest("a match starts at a word start and only the last word may be cut", query=query):
                self.assertEqual(self.search(query)["count"], count)
        with self.subTest("a query over its bound is refused"):
            refused = self.raw.error("library.list", {"view": "all", "query": "x" * 201, "limit": 5})
            self.assertEqual(refused["code"], "invalid_params")
            self.assertEqual(self.client.do("library", view="all", query="x" * 201, limit=5)["error"]["code"], "invalid_params")

    def test_a_search_keeps_to_its_view(self):
        """Kept lists a kept article even when hidden; All saved never lists a hidden one."""
        self.headline(1, "Copper kept")
        self.headline(2, "Copper kept and hidden")
        self.headline(3, "Copper hidden")
        self.headline(4, "Copper plain")
        self.client.seen("keep", id="a_qa000001", to=True)
        self.client.seen("keep", id="a_qa000002", to=True)
        self.client.seen("hide", id="a_qa000002", to=True)
        self.client.seen("hide", id="a_qa000003", to=True)
        ids = lambda seen: sorted(row["article_id"] for row in seen["rows"])
        self.assertEqual(ids(self.search("copper", view="kept")), ["a_qa000001", "a_qa000002"])
        self.assertEqual(ids(self.search("copper", view="all")), ["a_qa000001", "a_qa000004"])
        self.client.seen("hide", id="a_qa000003", to=False)
        self.assertEqual(ids(self.search("copper", view="all")), ["a_qa000001", "a_qa000003", "a_qa000004"])


if __name__ == "__main__":
    unittest.main()


# A text before and a text after a character. Between them they tell every class of the rule from every other.
AROUND = (
    ("a", "\u0301a"),                               # a control stands alone; a mark joins what is before it
    ("", "a"),                                      # a prepended sign joins what is after it
    ("\r", "\n"),
    ("\u1100", "\u11a8"),                           # Hangul: a leading consonant before, a trailing one after
    ("\u1161", "\u1161"),                           # and a vowel on each side
    ("\U0001f1e6", "\U0001f1e6\U0001f1e6"),          # flags pair off from the left
    ("\U0001f600\u200d", ""),                       # an emoji joined to the next by ZWJ
    ("\U0001f600", "\u200d\U0001f600"),
    ("\u0915\u094d", "\u0915"),                     # a conjunct: consonant, virama, consonant
    ("\u0915", "\u0915"),                           # and what stands where the virama does
    ("\u0915\u094d", "\u094d\u0915"),
)

# One character of each class, and of each kind of mark a conjunct tells apart.
PARTS = ("a", "\r", "\n", "\u00ad", "\u0301", "\u200c", "\u094d", "\u200d", "\U0001f1e6", "\u0600", "\u0903",
         "\u1100", "\u1161", "\u11a8", "\uac00", "\uac01", "\U0001f600", "\u0915", "\U0001f3fb")


def packages(lock: str) -> dict:
    return dict(re.findall(r'\[\[package\]\]\nname = "([^"]+)"\nversion = "([^"]+)"', lock))


class Clusters(h.Case):
    """A highlight is drawn only where the service and the client cut a text at the same places. The service
    and the contract's checker go by clusters.py; the client goes by the crate it is pinned to."""

    def cut(self, text: str) -> list[int]:
        rule = h.check.clusters
        return [at for at in range(1, len(text)) if rule.boundary(text, at)]

    def test_the_rule_is_one_file_kept_twice_and_is_made_from_the_crate_the_client_is_pinned_to(self):
        rule = (h.REPO / "contract" / "clusters.py").read_bytes()
        self.assertEqual((h.REPO / "service" / "sill" / "clusters.py").read_bytes(), rule)
        pinned = packages((h.REPO / "app" / "Cargo.lock").read_text())
        self.assertEqual(h.check.clusters.SOURCE, f"unicode-segmentation {pinned['unicode-segmentation']}",
                         "the client's crate moved and clusters.py was not written again from it")
        probe = packages((h.PROBE_DIR / "Cargo.lock").read_text())
        probe.pop("sill-qa-probe")
        self.assertEqual({name: version for name, version in probe.items() if pinned.get(name) != version}, {},
                         "the probe of these checks is built from other crates than the application")

    def test_every_scalar_value_is_cut_the_same_by_the_service_and_the_client(self):
        rule = h.check.clusters

        def kind(char: str) -> tuple:
            """All the rule knows of one character."""
            return rule.category(char), rule._in(rule._EXTEND_FIRST, rule._EXTEND_LAST, char), char in rule._LINKERS

        def cuts(char: str) -> list:
            return [self.cut(before + char + after) for before, after in AROUND]

        runs = self.client.seen("scan", around=[list(pair) for pair in AROUND])
        by_kind, differ, values = {}, [], 0
        for first, last, seen in runs:
            values += last - first + 1
            for value in range(first, last + 1):
                char = chr(value)
                expected = by_kind.get(kind(char))
                if expected is None:
                    expected = by_kind[kind(char)] = cuts(char)
                if expected != seen:
                    differ.append((f"U+{value:04X}", kind(char), [pair for pair, a, b in zip(AROUND, expected, seen) if a != b]))
        self.assertEqual(values, 0x110000 - 0x800, "every scalar value, which leaves out the surrogates")
        self.assertEqual((len(differ), differ[:12]), (0, []))

        self.assertGreaterEqual(len(by_kind), 18)
        told_apart = {repr(cuts) for cuts in by_kind.values()}
        self.assertEqual(len(told_apart), len(by_kind),
                         "two classes these texts cannot tell apart would hide a misfiled character")
        # The answers above were worked out once for each class. At every edge of every range they are worked out directly.
        edges = {value for first, last in zip(rule._FIRST + rule._EXTEND_FIRST, rule._LAST + rule._EXTEND_LAST)
                 for value in (first - 1, first, last, last + 1)} | set(map(ord, rule._LINKERS))
        edges = [chr(value) for value in sorted(edges) if 0 <= value <= 0x10FFFF and not 0xD800 <= value <= 0xDFFF]
        self.assertGreater(len(edges), 3000)
        self.assertEqual([char for char in edges if cuts(char) != by_kind[kind(char)]], [])

    def test_runs_of_every_class_are_cut_the_same(self):
        """The parts of the rule that look back over a run: conjuncts, emoji joined by ZWJ, flags, Hangul syllables."""
        texts = ["".join(parts) for length in (2, 3, 4) for parts in itertools.product(PARTS, repeat=length)]
        self.assertEqual(len(set(texts)), sum(len(PARTS) ** length for length in (2, 3, 4)))
        chance = random.Random(2026)
        texts += ["".join(chance.choice(PARTS) for _ in range(chance.randint(5, 12))) for _ in range(30000)]

        differ = []
        for start in range(0, len(texts), 20000):
            batch = texts[start:start + 20000]
            for text, seen in zip(batch, self.client.seen("cuts", texts=batch), strict=True):
                if self.cut(text) != seen:
                    differ.append(([f"U+{ord(char):04X}" for char in text], self.cut(text), seen))
        self.assertEqual((len(differ), differ[:8]), (0, []))
