"""The word rules the library's search rests on. No store."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import support  # noqa: F401  (puts the service on the path)
from support import REPO, check

from sill import clusters, words


def found(text: str, query: str, **kw):
    return words.find(text, words.query(query), **kw)


class Words(unittest.TestCase):
    def test_a_word_is_a_run_of_letters_and_digits(self):
        text = "Q3 growth: 0.3 σ, the naïve—forecast"
        self.assertEqual(
            [text[a:b] for a, b in words.spans_of_words(text)],
            ["Q3", "growth", "0", "3", "σ", "the", "naïve", "forecast"])

    def test_positions_are_code_points(self):
        text = "the 𝛼 series 📉 slowed"
        self.assertEqual([text[a:b] for a, b in words.spans_of_words(text)], ["the", "𝛼", "series", "slowed"])
        self.assertEqual(found(text, "slowed"), [(15, 21)])

    def test_a_mark_that_follows_a_letter_belongs_to_its_word(self):
        text = "x\u0301y and z"          # no single character stands for x with an acute
        self.assertEqual(words.spans_of_words(text), [(0, 3), (4, 7), (8, 9)])
        self.assertEqual(words.spans_of_words("\u0301 a"), [(2, 3)], "a mark with no letter before it is no word")

    def test_case_is_ignored_and_nothing_else(self):
        self.assertEqual(found("The THIRD Quarter", "third quarter"), [(4, 17)])
        self.assertEqual(found("Straße", "STRASSE"), [(0, 6)])
        self.assertEqual(found("the naïve forecast", "naive"), [])
        self.assertEqual(found("the naïve forecast", "NAÏVE"), [(4, 9)])

    def test_a_query_with_no_letter_or_digit_has_no_words(self):
        for text in ("", "   ", " … ", "—", "📉"):
            with self.subTest(text=text):
                self.assertEqual(words.query(text), [])


class Finding(unittest.TestCase):
    def test_the_words_stand_next_to_each_other_and_in_order(self):
        self.assertEqual(found("third, quarter", "third quarter"), [(0, 14)])
        self.assertEqual(found("third - (quarter)", "third quarter"), [(0, 16)])
        self.assertEqual(found("third big quarter", "third quarter"), [])
        self.assertEqual(found("quarter third", "third quarter"), [])

    def test_a_match_starts_at_the_start_of_a_word(self):
        self.assertEqual(found("unrewritten headline", "rewritten"), [])
        self.assertEqual(found("un-rewritten headline", "rewritten"), [(3, 12)])

    def test_only_the_last_word_may_end_inside_a_word(self):
        self.assertEqual(found("rewritten headline", "rewritten head"), [(0, 14)])
        self.assertEqual(found("rewrittens headline", "rewritten head"), [])
        self.assertEqual(found("rewritten headline", "rewritten headline"), [(0, 18)])
        self.assertEqual(found("headline", "head"), [(0, 4)])

    def test_a_match_that_ends_inside_a_word_does_not_split_a_cluster(self):
        text = "ax\u0301b"                   # the query "ax" ends between x and its mark
        spans = found(text, "ax")
        self.assertEqual(spans, [(0, 3)])
        self.assertEqual(check.span_problems(text, [list(s) for s in spans], "match"), [])

    def test_a_match_that_ends_inside_a_folded_letter_covers_the_letter(self):
        # "ß" folds to "ss", so a query ending in one "s" ends inside the letter.
        text = "Straße"
        spans = found(text, "stras")
        self.assertEqual(spans, [(0, 5)])

    def test_a_match_covers_whole_characters_in_every_script(self):
        cases = (
            ("Thai, a vowel sign that is a letter", "\u0e01\u0e33\u0e25\u0e31\u0e07", "\u0e01", (0, 2)),
            ("Thai, two characters", "\u0e01\u0e33\u0e25\u0e31\u0e07", "\u0e01\u0e33\u0e25", (0, 4)),
            ("Persian, a zero width non-joiner", "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",
             "\u0645\u06cc", (0, 3)),
            ("Devanagari, a conjunct", "\u0915\u094d\u0937\u0924\u094d\u0930\u093f\u092f", "\u0915", (0, 3)),
            ("Devanagari, into the second conjunct", "\u0915\u094d\u0937\u0924\u094d\u0930\u093f\u092f",
             "\u0915\u094d\u0937\u0924", (0, 7)),
            ("Bengali, a conjunct", "\u0995\u09cd\u09b7 \u0995", "\u0995", (0, 3)),
            ("Hangul, old jamo", "\u1140\u1161", "\u1140", (0, 2)),
            ("a sign that binds to the digits after it", "No \u0600\u0661\u0662\u0663", "\u0661\u0662", (3, 6)),
        )
        for name, text, query, span in cases:
            with self.subTest(name):
                spans = found(text, query)
                self.assertEqual(spans[0], span)
                self.assertEqual(check.span_problems(text, [list(s) for s in spans], "match"), [])

    def test_matches_do_not_overlap_and_come_in_order(self):
        self.assertEqual(found("a a a a a", "a a"), [(0, 3), (4, 7)])
        self.assertEqual(found("one two one two", "one"), [(0, 3), (8, 11)])

    def test_at_most_eight_matches_are_reported(self):
        self.assertEqual(len(found("x " * 30, "x")), 8)
        self.assertEqual(len(found("x " * 30, "x", most=3)), 3)

    def test_every_span_stands_on_cluster_boundaries(self):
        text = "e\u0301te\u0301 👩\u200d👩\u200d👧 été 🇫🇷 naïve 한글 x\u0301x\u0301"
        for query in ("e", "été", "naï", "한", "x", "x\u0301x"):
            with self.subTest(query=query):
                spans = found(text, query)
                self.assertEqual(check.span_problems(text, [list(s) for s in spans], "match"), [])


class Snippets(unittest.TestCase):
    def cut(self, text: str, query: str):
        got = words.snippet(text, words.query(query))
        self.assertIsNotNone(got)
        part, spans = got
        self.assertLessEqual(len(part), words.SNIPPET)
        self.assertIn(part, text)
        self.assertTrue(spans, "a snippet with no match in it")
        self.assertLessEqual(len(spans), words.MAX_SPANS)
        self.assertEqual(check.span_problems(part, [list(s) for s in spans], "match"), [])
        self.assertEqual(check.control_chars(part), [])
        return part, spans

    def test_a_text_that_fits_is_given_whole(self):
        text = "Growth in the 𝛼 series slowed in the third quarter."
        part, spans = self.cut(text, "third quarter")
        self.assertEqual(part, text)
        self.assertEqual(part[spans[0][0]:spans[0][1]], "third quarter")

    def test_a_text_of_exactly_four_hundred_code_points_is_given_whole(self):
        text = ("word " * 80)[:-1] + "x"
        self.assertEqual(len(text), 400)
        self.assertEqual(self.cut(text, "word")[0], text)

    def test_no_match_is_no_snippet(self):
        self.assertIsNone(words.snippet("nothing of the kind", words.query("third quarter")))
        self.assertIsNone(words.snippet("lorem " * 200, words.query("third quarter")))

    def test_a_long_text_is_cut_at_words_around_the_first_match(self):
        text = "lorem ipsum " * 60 + "the third quarter was slow " + "dolor sit amet " * 60
        part, spans = self.cut(text, "third quarter")
        at = text.index(part)
        self.assertEqual(part[spans[0][0]:spans[0][1]], "third quarter")
        self.assertLessEqual(spans[0][0], words.LEAD)
        starts = {a for a, _ in words.spans_of_words(text)}
        ends = {b for _, b in words.spans_of_words(text)}
        self.assertIn(at, starts, "the snippet begins inside a word")
        self.assertIn(at + len(part), ends, "the snippet ends inside a word")
        self.assertNotIn("…", part)

    def test_a_match_at_the_very_start_of_a_long_text(self):
        text = "third quarter " + "dolor sit amet " * 60
        part, spans = self.cut(text, "third quarter")
        self.assertTrue(text.startswith(part))
        self.assertEqual(spans[0], (0, 13))

    def test_a_match_at_the_very_end_of_a_long_text(self):
        text = "dolor sit amet " * 60 + "third quarter"
        part, spans = self.cut(text, "third quarter")
        self.assertTrue(text.endswith(part))
        self.assertEqual(part[spans[0][0]:spans[0][1]], "third quarter")

    def test_only_the_matches_inside_the_snippet_are_reported(self):
        text = "alpha " + "filler " * 100 + "alpha"
        part, spans = self.cut(text, "alpha")
        self.assertEqual(spans, [(0, 5)])

    def test_a_word_longer_than_a_snippet_is_cut_where_a_character_ends(self):
        text = "start " + "e\u0301" * 300 + " end"
        part, spans = self.cut(text, "e\u0301e\u0301")
        self.assertEqual(part[spans[0][0]:spans[0][1]], "e\u0301e\u0301")
        self.assertFalse(check.splits_cluster(text, text.index(part) + len(part)))

    def test_a_character_longer_than_a_snippet_is_shown_as_far_as_a_snippet_goes(self):
        text = "z" + "\u0301" * 450 + " and more"
        part, spans = self.cut(text, "\u017a")
        self.assertEqual((part, spans), (text[:400], [(0, 400)]))
        # With words before it, the snippet starts at the match: no word before it fits beside it.
        part, spans = self.cut("before it " + text, "\u017a")
        self.assertEqual((part, spans), (text[:400], [(0, 400)]))

    def test_a_match_spread_over_a_long_gap_still_gives_a_span(self):
        text = "filler " * 20 + "third" + " " * 500 + "quarter and more"
        part, spans = self.cut(text, "third quarter")
        self.assertTrue(part)

    def test_non_bmp_text_before_the_match(self):
        text = "📉 " * 250 + "Growth in the 𝛼 series slowed in the third quarter 📉"
        part, spans = self.cut(text, "third quarter")
        self.assertEqual(part[spans[0][0]:spans[0][1]], "third quarter")


class Clusters(unittest.TestCase):
    """What one character is. The client asks a crate; the service and the checker ask clusters.py."""

    def cuts(self, text: str) -> list[int]:
        return [i for i in range(len(text) + 1) if clusters.boundary(text, i)]

    def test_the_service_and_the_checker_hold_one_file(self):
        self.assertEqual(Path(clusters.__file__).read_bytes(), (check.HERE / "clusters.py").read_bytes())
        self.assertIs(words.splits, clusters.splits)
        for text, at in (("e\u0301", 1), ("\u0e01\u0e33", 1), ("ab", 1)):
            self.assertEqual(check.splits_cluster(text, at), clusters.splits(text, at))

    def test_its_data_is_that_of_the_crate_the_client_is_pinned_to(self):
        name, version = clusters.SOURCE.split()
        lock = (REPO / "app" / "Cargo.lock").read_text()
        pinned = re.findall(r'name = "%s"\nversion = "([^"]+)"' % re.escape(name), lock)
        self.assertEqual(pinned, [version], "regenerate with contract/make_clusters.py when the client's crate moves")

    def test_where_characters_start(self):
        cases = (
            ("", [0]),
            ("ab", [0, 1, 2]),
            ("e\u0301a", [0, 2, 3]),
            ("\r\na", [0, 2, 3]),
            ("\u0645\u06cc\u200c\u062e", [0, 1, 3, 4]),
            ("\u0915\u094d\u0937\u0924\u094d\u0930\u093f\u092f", [0, 3, 7, 8]),
            ("\u0e01\u0e33\u0e25\u0e31\u0e07", [0, 2, 4, 5]),
            ("No \u0600\u0661\u0662\u0663", [0, 1, 2, 3, 5, 6, 7]),
            ("\u1140\u1161\u11a8\u1100", [0, 3, 4]),
            ("\U0001f1eb\U0001f1f7\U0001f1e9\U0001f1ea\U0001f1eb", [0, 2, 4, 5]),
            ("\U0001f469\u200d\U0001f52c!", [0, 3, 4]),
            ("a\u200d\U0001f52c", [0, 2, 3]),
            ("\U0001f44d\U0001f3fd.", [0, 2, 3]),
            ("\u2764\ufe0f", [0, 2]),
        )
        for text, expected in cases:
            with self.subTest(text=text.encode("unicode_escape").decode()):
                self.assertEqual(self.cuts(text), expected)
                self.assertEqual("".join(clusters.clusters(text)), text)
                self.assertEqual(len(clusters.clusters(text)), len(expected) - 1)

    def test_a_cut_at_a_boundary_moves_no_other_boundary(self):
        text = "No \u0600\u0661 \u0915\u094d\u0937 \U0001f469\u200d\U0001f52c \U0001f1eb\U0001f1f7\U0001f1e9\U0001f1ea z\u0301"
        cuts = self.cuts(text)
        for a in cuts:
            for b in cuts:
                if a < b:
                    self.assertEqual([a + i for i in self.cuts(text[a:b])], [c for c in cuts if a <= c <= b])


class Keys(unittest.TestCase):
    def test_the_index_keys_hold_no_word(self):
        keyed = words.keys(["Third quarter", "naïve"])
        self.assertRegex(keyed, r"^[0-9a-fx ]+$")
        self.assertNotIn("third", keyed)

    def test_a_phrase_cannot_run_from_one_piece_into_the_next(self):
        keyed = words.keys(["ends with third", "quarter begins"]).split()
        third, quarter = (words.keys([w]) for w in ("third", "quarter"))
        self.assertNotEqual(keyed.index(quarter), keyed.index(third) + 1)

    def test_the_same_word_in_any_case_has_one_key(self):
        self.assertEqual(words.keys(["Quarter"]), words.keys(["QUARTER"]))
        self.assertNotEqual(words.keys(["naive"]), words.keys(["naïve"]))

    def test_the_phrase_asks_for_the_words_in_order_with_a_prefix_on_the_last(self):
        phrase = words.phrase(words.query("Third quar"))
        self.assertTrue(phrase.startswith('"') and phrase.rstrip().endswith("*"), phrase)


if __name__ == "__main__":
    unittest.main()
