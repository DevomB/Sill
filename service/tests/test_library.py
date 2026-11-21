"""The library: Kept and All saved, their order, pages, and the search over them."""

from __future__ import annotations

import unicodedata
import unittest

from support import StoreCase, article, fixture_article, selection_of

from sill import articles

KEPT = {"kept": True, "kept_at": "2026-11-15T09:00:00Z"}
I_DIAERESIS = chr(0xEF)
NAIVE = "na" + I_DIAERESIS + "ve"
NAIVE_IN_TWO = "nai" + chr(0x308) + "ve"


def a(n: int) -> str:
    return f"a_test{n:04d}"


def prose(n: int, *paragraphs: str, **changes) -> dict:
    """An article whose retrieved text is these paragraphs."""
    return article(n, body=[{"type": "paragraph", "text": text} for text in paragraphs], **changes)


def rates(n: int = 1, **changes) -> dict:
    """An article with a different word in each place a search looks."""
    document = article(
        n, topic="Monetary policy", subject="Interest rates", source={"name": "Ledger Daily", "type": "news"},
        headline_original="Central bank holds", body=[{"type": "paragraph", "text": "Officials cited sticky inflation."}],
        state=changes.pop("state", {}))
    document["ai"] = dict(document["ai"], headline_rewritten="Rates stay put",
                          summary="The committee kept borrowing costs unchanged.")
    document.update(changes)
    return document


class Seeded(StoreCase):
    dev = True

    def list(self, view: str = "all", query=None, limit: int = 100, cursor=None) -> dict:
        params = {"view": view, "limit": limit}
        if query is not None:
            params["query"] = query
        if cursor is not None:
            params["cursor"] = cursor
        return self.quiet("library.list", params)

    def ids(self, view: str = "all", query=None) -> list:
        return [row["article_id"] for row in self.list(view, query)["rows"]]

    def match(self, query: str, view: str = "all"):
        """The match of the one article the query finds, or None when it finds none."""
        answer = self.list(view, query)
        self.assertEqual(answer["count"], len(answer["rows"]))
        self.assertLessEqual(len(answer["rows"]), 1, query)
        return answer["rows"][0]["match"] if answer["rows"] else None

    def walk(self, view: str, limit: int, query=None) -> list:
        """Every id, read a page at a time."""
        found, cursor, count = [], None, None
        for _ in range(50):
            page = self.list(view, query, limit, cursor)
            self.assertLessEqual(len(page["rows"]), limit)
            count = page["count"] if count is None else count
            self.assertEqual(page["count"], count, "count is the whole list on every page")
            found += [row["article_id"] for row in page["rows"]]
            cursor = page["next_cursor"]
            if cursor is None:
                self.assertEqual(len(found), count)
                return found
            self.assertEqual(len(page["rows"]), limit, "a page that is not the last is full")
        self.fail("the pages never ended")

    def remove(self, n: int) -> None:
        self.store.run(lambda: articles.remove(self.store, articles.find(self.store, a(n))["n"]))


class Empty(StoreCase):
    def test_an_empty_library_answers_an_empty_list(self):
        for view in ("kept", "all"):
            for query in (None, "anything"):
                with self.subTest(view=view, query=query):
                    params = {"view": view, "limit": 20, "query": query}
                    self.assertEqual(self.quiet("library.list", params),
                                     {"view": view, "query": query, "count": 0, "rows": [], "next_cursor": None})


class Views(Seeded):
    def setUp(self):
        super().setUp()
        self.put(article(1), article(2, state=KEPT), article(3, state={"hidden": True}),
                 article(4, state=dict(KEPT, hidden=True)))

    def test_all_saved_is_every_article_that_is_not_hidden(self):
        self.assertEqual(self.ids("all"), [a(1), a(2)])
        self.assertEqual([row["kept"] for row in self.list("all")["rows"]], [False, True])

    def test_kept_is_every_kept_article_a_hidden_one_included(self):
        self.assertEqual(self.ids("kept"), [a(2), a(4)])
        self.assertEqual([row["kept"] for row in self.list("kept")["rows"]], [True, True])

    def test_keep_and_hide_move_an_article_between_them(self):
        self.changed("article.set", {"id": a(1), "kept": True}, "shelf", "library", f"article:{a(1)}")
        self.assertEqual(self.ids("kept"), [a(1), a(2), a(4)])
        self.changed("article.set", {"id": a(1), "hidden": True}, "shelf", "library", f"article:{a(1)}")
        self.assertEqual((self.ids("all"), self.ids("kept")), ([a(2)], [a(1), a(2), a(4)]))
        self.changed("article.set", {"id": a(1), "kept": False, "hidden": False}, "shelf", "library", f"article:{a(1)}")
        self.assertEqual((self.ids("all"), self.ids("kept")), ([a(1), a(2)], [a(2), a(4)]))

    def test_the_articles_of_the_shelf_and_of_a_waiting_selection_are_saved_too(self):
        self.put(article(5), article(6))
        self.place(selection_of("s_test000001", [article(5)]))
        self.place(selection_of("s_test000009", [article(6)]), "pending")
        self.assertEqual(self.ids("all"), [a(1), a(2), a(5), a(6)])

    def test_the_answer_says_which_view_and_how_many(self):
        for view, count in (("all", 2), ("kept", 2)):
            answer = self.list(view)
            self.assertEqual((answer["view"], answer["query"], answer["count"], answer["next_cursor"]),
                             (view, None, count, None))
            self.assertTrue(all(row["match"] is None for row in answer["rows"]))


class Order(Seeded):
    ORDER = [a(3), a(15), a(5), a(2), a(14), a(1), a(4)]

    def setUp(self):
        super().setUp()
        # 3 and 15 share an hour; 2 and 14 have no date; 1 and 4 are primers, 4 with no date.
        self.put(article(5), article(1, kind="primer"), article(15), article(2, published_at=None),
                 article(4, kind="primer", published_at=None), article(3), article(14, published_at=None))

    def test_news_comes_before_primers_newest_first_with_the_undated_last(self):
        self.assertEqual(article(3)["published_at"], article(15)["published_at"])
        self.assertEqual(self.ids("all"), self.ORDER)

    def test_kept_runs_in_the_same_order_whenever_each_was_kept(self):
        for n, hour in ((4, 1), (2, 2), (15, 3), (1, 4), (3, 5)):
            self.clock.set(f"2026-11-15T{12 + hour}:00:00Z")
            self.changed("article.set", {"id": a(n), "kept": True}, "shelf", "library", f"article:{a(n)}")
        self.assertEqual(self.ids("kept"), [a(3), a(15), a(2), a(1), a(4)])

    def test_pages_of_any_size_give_the_same_order(self):
        for limit in (1, 2, 3, 6, 7, 8, 100):
            with self.subTest(limit=limit):
                self.assertEqual(self.walk("all", limit), self.ORDER)

    def test_a_search_keeps_the_order(self):
        self.assertEqual(self.ids("all", "test topic"), self.ORDER)
        self.assertEqual(self.walk("all", 2, "test topic"), self.ORDER)


class Rows(Seeded):
    def test_a_row_says_what_the_list_shows(self):
        self.put(rates(1, state=KEPT))
        self.assertEqual(self.list("all")["rows"], [{
            "article_id": a(1), "kind": "news", "topic": "Monetary policy", "subject": "Interest rates",
            "source": {"name": "Ledger Daily", "type": "news"}, "published_at": article(1)["published_at"],
            "access": "full", "prepared": "ready", "headline": "Rates stay put", "headline_is": "rewritten",
            "kept": True, "match": None}])

    def test_an_article_that_is_not_prepared_shows_its_own_headline(self):
        for prepared in ("waiting", "none"):
            with self.subTest(prepared=prepared):
                self.put(rates(1, prepared=prepared, ai=None))
                row = self.list("all")["rows"][0]
                self.assertEqual((row["headline"], row["headline_is"], row["prepared"]),
                                 ("Central bank holds", "original", prepared))


class Pages(Seeded):
    def setUp(self):
        super().setUp()
        self.put(*[article(n) for n in range(1, 8)])

    def test_a_page_holds_at_most_the_limit_and_the_count_is_the_whole_list(self):
        first = self.list("all", limit=3)
        self.assertEqual(([row["article_id"] for row in first["rows"]], first["count"]), ([a(1), a(2), a(3)], 7))
        second = self.list("all", limit=3, cursor=first["next_cursor"])
        self.assertEqual([row["article_id"] for row in second["rows"]], [a(4), a(5), a(6)])
        third = self.list("all", limit=3, cursor=second["next_cursor"])
        self.assertEqual(([row["article_id"] for row in third["rows"]], third["next_cursor"]), ([a(7)], None))

    def test_a_page_that_ends_the_list_has_no_cursor(self):
        for limit in (7, 8, 100):
            with self.subTest(limit=limit):
                self.assertIsNone(self.list("all", limit=limit)["next_cursor"])
        self.assertIsNotNone(self.list("all", limit=6)["next_cursor"])

    def test_a_cursor_stays_good_when_articles_come_and_go(self):
        first = self.list("all", limit=3)
        self.remove(3)                                                  # the article the cursor stands on
        self.remove(5)
        self.put(article(0), article(20, published_at="2026-11-15T06:30:00Z"))   # one before, one after
        rest = self.list("all", limit=10, cursor=first["next_cursor"])
        self.assertEqual([row["article_id"] for row in rest["rows"]], [a(4), a(20), a(6), a(7)])
        self.assertEqual(rest["count"], 7)

    def test_a_cursor_is_a_place_so_it_serves_a_search_and_the_other_view_too(self):
        cursor = self.list("all", limit=2)["next_cursor"]
        self.changed("article.set", {"id": a(6), "kept": True}, "shelf", "library", f"article:{a(6)}")
        kept = self.list("kept", limit=5, cursor=cursor)
        self.assertEqual(([row["article_id"] for row in kept["rows"]], kept["count"]), ([a(6)], 1))
        found = self.list("all", "summary of article", limit=2, cursor=cursor)
        self.assertEqual([row["article_id"] for row in found["rows"]], [a(3), a(4)])

    def test_a_cursor_sill_did_not_give_is_refused(self):
        good = self.list("all", limit=2)["next_cursor"]
        for cursor in ("", "x", "2|-|" + a(1), "0|2026-11-15|" + a(1), "0|-|A_TEST", "0|-", good + " ", " " + good,
                       good + "\n", 5, True, [good], {"at": good}, "0|-|" + "a_" + "z" * 96):
            with self.subTest(cursor=cursor):
                error = self.refusal("library.list", {"view": "all", "limit": 2, "cursor": cursor})
                self.assertEqual((error["code"], error["message"]), ("invalid_params", "cursor is not one Sill gave."))
        self.assertEqual(len(self.list("all", limit=2, cursor=good)["rows"]), 2)

    def test_a_null_cursor_is_the_first_page(self):
        answer = self.quiet("library.list", {"view": "all", "limit": 2, "cursor": None, "query": None})
        self.assertEqual([row["article_id"] for row in answer["rows"]], [a(1), a(2)])


class WhereAMatchIsReported(Seeded):
    def test_the_first_field_that_holds_the_query_in_the_contracts_order(self):
        self.put(rates())
        cases = (
            ("rates stay", "headline", "Rates stay put", [[0, 10]]),
            ("rates", "headline", "Rates stay put", [[0, 5]]),          # the subject holds it too
            ("monetary", "topic", "Monetary policy", [[0, 8]]),
            ("interest rates", "subject", "Interest rates", [[0, 14]]),
            ("ledger", "source", "Ledger Daily", [[0, 6]]),
            ("central bank", "headline_original", "Central bank holds", [[0, 12]]),
            ("borrowing costs", "summary", "The committee kept borrowing costs unchanged.", [[19, 34]]),
            ("sticky", "text", "Officials cited sticky inflation.", [[16, 22]]),
        )
        for query, field, text, spans in cases:
            with self.subTest(query=query):
                self.assertEqual(self.match(query), {"field": field, "text": text, "spans": spans})

    def test_an_article_that_is_not_prepared_is_found_by_its_own_headline_and_text_only(self):
        self.put(rates(prepared="waiting", ai=None))
        self.assertEqual(self.match("central bank"),
                         {"field": "headline", "text": "Central bank holds", "spans": [[0, 12]]})
        self.assertEqual(self.match("sticky")["field"], "text")
        self.assertEqual(self.match("monetary")["field"], "topic")
        self.assertIsNone(self.match("rates stay"))
        self.assertIsNone(self.match("borrowing costs"))

    def test_every_kind_of_block_with_words_is_searched(self):
        self.put(fixture_article())
        cases = (
            ("fixture section", "Fixture section"),
            ("committee held", "The committee held its rate at 4.25%, a change of 25 basis points from June."),
            ("fixture quotation", "A fixture quotation from the source."),
            ("nested fixture", "A nested fixture point."),
            ("fixture table", "Fixture table"),
            ("q3", "Q3"),
            ("print row", "    print(row)"),
            ("chart caption", "Fixture chart caption from the source."),
            ("earlier version", "Fixture correction: an earlier version gave the wrong quarter."),
        )
        for query, text in cases:
            with self.subTest(query=query):
                found = self.match(query)
                self.assertEqual((found["field"], found["text"]), ("text", text))
        self.assertIsNone(self.match("epsilon"), "mathematics written in TeX is not searched")
        self.assertIsNone(self.match("interactive"), "what was left out has no words")

    def test_plain_text_mathematics_and_a_figures_description_are_searched(self):
        self.put(article(1, body=[
            {"type": "math", "notation": "text", "source": "revenue minus cost", "display": False},
            {"type": "figure", "media": "chart", "caption": None, "alt": "Bars rising to the right."}]))
        self.assertEqual(self.match("minus cost"), {"field": "text", "text": "revenue minus cost", "spans": [[8, 18]]})
        self.assertEqual(self.match("bars rising")["text"], "Bars rising to the right.")

    def test_a_match_in_the_text_is_reported_in_its_own_paragraph(self):
        self.put(prose(1, "The first paragraph says little.", "The second one names the needle twice: needle."))
        self.assertEqual(self.match("needle"), {
            "field": "text", "text": "The second one names the needle twice: needle.", "spans": [[25, 31], [39, 45]]})

    def test_a_long_paragraph_is_cut_around_the_first_match(self):
        long = "filler " * 100 + "the needle here" + " tail" * 100
        self.put(prose(1, long))
        found = self.match("needle here")
        self.assertLessEqual(len(found["text"]), 400)
        self.assertIn(found["text"], long)
        (start, end), = found["spans"]
        self.assertEqual(found["text"][start:end], "needle here")
        self.assertLessEqual(start, 80)
        self.assertGreater(start, 0)

    def test_a_character_longer_than_a_snippet_is_still_a_match(self):
        long = "\u017a" + "\u0301" * 449 + " and more"
        self.put(prose(1, long))
        self.assertEqual(self.match("\u017a"), {"field": "text", "text": long[:400], "spans": [[0, 400]]})

    def test_a_match_covers_whole_characters(self):
        self.put(prose(1, "\u0e01\u0e33\u0e25\u0e31\u0e07 No \u0600\u0661\u0662\u0663"))
        self.assertEqual(self.match("\u0e01")["spans"], [[0, 2]])
        self.assertEqual(self.match("\u0661\u0662")["spans"], [[9, 12]])

    def test_a_match_carries_at_most_eight_spans(self):
        self.put(prose(1, "echo " * 12))
        self.assertEqual(self.match("echo")["spans"], [[i * 5, i * 5 + 4] for i in range(8)])


class TheWordRule(Seeded):
    def setUp(self):
        super().setUp()
        self.put(rates(1, body=[
            {"type": "paragraph", "text": f"A {NAIVE} forecast ends with alpha"},
            {"type": "paragraph", "text": "beta starts the next, where an x marks the spot."}]))

    def found(self, query: str) -> bool:
        return self.match(query) is not None

    def test_the_words_stand_next_to_each_other_and_in_order(self):
        self.assertTrue(self.found("rates stay put"))
        self.assertFalse(self.found("stay rates"))
        self.assertFalse(self.found("rates put"))

    def test_a_match_starts_at_the_start_of_a_word(self):
        self.assertFalse(self.found("ates"))
        self.assertFalse(self.found("tay put"))

    def test_only_the_last_word_may_end_inside_one(self):
        self.assertEqual(self.match("rates st"), {"field": "headline", "text": "Rates stay put", "spans": [[0, 8]]})
        self.assertTrue(self.found("r"))
        self.assertFalse(self.found("rat stay"))

    def test_case_is_ignored_and_nothing_else(self):
        self.assertTrue(self.found("RATES Stay"))
        self.assertTrue(self.found(NAIVE.upper()))
        self.assertFalse(self.found("naive"))
        self.assertFalse(self.found("rate's"))

    def test_the_query_is_read_in_nfc(self):
        answer = self.list("all", NAIVE_IN_TWO + " forecast")
        self.assertEqual(answer["query"], NAIVE + " forecast")
        self.assertEqual(answer["rows"][0]["match"]["spans"], [[2, 16]])
        self.assertNotEqual(NAIVE_IN_TWO, unicodedata.normalize("NFC", NAIVE_IN_TWO))

    def test_what_stands_between_the_words_does_not_matter(self):
        for query in ("rates, stay: put!", "rates-stay/put", "  rates   stay  ", "(rates) [stay]"):
            with self.subTest(query=query):
                self.assertTrue(self.found(query))

    def test_no_match_runs_from_one_piece_of_text_into_the_next(self):
        self.assertTrue(self.found("with alpha"))
        self.assertTrue(self.found("beta starts"))
        self.assertFalse(self.found("alpha beta"))
        self.assertFalse(self.found("put monetary"), "from the headline into the topic")
        self.assertFalse(self.found("policy interest"), "from the topic into the subject")

    def test_a_query_that_looks_like_search_syntax_is_only_its_words(self):
        for query, finds in (('"rates stay"', True), ("rates*", True), ("^rates", True), ("-rates", True),
                             ("rates AND stay", False), ("rates OR nothing", False), ("NEAR(rates stay)", False),
                             ("headline:rates", False), ("rates stay)", True), ('rates" OR "1', False),
                             ("x marks", True), ("x", True), ("xx", False), ("and", False), ("or", False)):
            with self.subTest(query=query):
                self.assertEqual(self.found(query), finds)

    def test_a_query_with_no_word_asks_for_nothing(self):
        for query in ("", "   ", "?!", "--", "\t", '"*"'):
            with self.subTest(query=query):
                answer = self.list("all", query)
                self.assertEqual((answer["query"], answer["count"], answer["rows"][0]["match"]), (None, 1, None))

    def test_the_answers_query_is_the_query_as_read(self):
        for query, read in (("  rates stay ", "rates stay"), ("rates\tstay\n", "rates stay"),
                            ("Rates  Stay", "Rates  Stay"), ("rates" + chr(0x2028) + "stay", "rates stay")):
            with self.subTest(query=query):
                answer = self.list("all", query)
                self.assertEqual((answer["query"], answer["count"]), (read, 1))

    def test_a_query_of_many_words(self):
        self.put(prose(2, " ".join(f"w{n}" for n in range(120))))
        self.assertEqual(self.ids("all", " ".join(f"w{n}" for n in range(40, 80))), [a(2)])
        self.assertEqual(self.ids("all", " ".join(f"w{n}" for n in range(40, 80)) + " w81"), [])


class WhatASearchFinds(Seeded):
    def test_it_looks_only_in_the_view_asked_for(self):
        self.put(prose(1, "A shared needle."), prose(2, "A shared needle.", state=KEPT),
                 prose(3, "A shared needle.", state={"hidden": True}),
                 prose(4, "A shared needle.", state=dict(KEPT, hidden=True)), prose(5, "Nothing of the kind."))
        self.assertEqual(self.ids("all", "shared needle"), [a(1), a(2)])
        self.assertEqual(self.ids("kept", "shared needle"), [a(2), a(4)])
        self.assertEqual(self.list("kept", "shared needle")["count"], 2)
        self.assertEqual(self.ids("all", "nothing of the kind"), [a(5)])
        self.assertEqual(self.ids("kept", "nothing of the kind"), [])

    def test_the_index_follows_the_article(self):
        self.put(prose(1, "The old wording."))
        self.assertEqual(self.ids("all", "old wording"), [a(1)])
        self.put(prose(1, "The new wording."))
        self.assertEqual((self.ids("all", "old wording"), self.ids("all", "new wording")), ([], [a(1)]))
        self.remove(1)
        self.assertEqual(self.ids("all", "new wording"), [])
        self.assertEqual(self.ids("all", "wording"), [])

    def test_ai_text_is_found_once_the_article_is_prepared(self):
        self.put(rates(prepared="waiting", ai=None))
        self.assertEqual(self.ids("all", "borrowing costs"), [])
        self.put(rates())
        self.assertEqual(self.ids("all", "borrowing costs"), [a(1)])
        self.assertEqual(self.match("central bank")["field"], "headline_original")

    def test_hiding_and_keeping_do_not_touch_the_index(self):
        self.put(prose(1, "A needle to keep."))
        self.changed("article.set", {"id": a(1), "kept": True, "hidden": True}, "shelf", "library", f"article:{a(1)}")
        self.assertEqual((self.ids("all", "needle"), self.ids("kept", "needle")), ([], [a(1)]))
        self.changed("article.set", {"id": a(1), "hidden": False}, "shelf", "library", f"article:{a(1)}")
        self.assertEqual(self.ids("all", "needle"), [a(1)])

    def test_a_search_works_after_a_restart(self):
        self.put(rates(1), prose(2, "Something else entirely."))
        before = self.list("all", "sticky inflation")
        self.open()
        self.assertEqual(self.list("all", "sticky inflation"), before)
        self.assertEqual(before["rows"][0]["article_id"], a(1))
        self.assertEqual(self.ids("all"), [a(1), a(2)])


class Refusals(Seeded):
    def test_what_it_refuses(self):
        self.put(article(1))
        good = {"view": "all", "limit": 10}
        cases = (
            None, {}, {"view": "all"}, {"limit": 10}, dict(good, view="saved"), dict(good, view=None),
            dict(good, view=["all"]), dict(good, limit=0), dict(good, limit=101), dict(good, limit=-1),
            dict(good, limit="10"), dict(good, limit=True), dict(good, limit=10.0), dict(good, limit=None),
            dict(good, query=7), dict(good, query=["rates"]), dict(good, query="q" * 201), dict(good, also=1),
            dict(good, offset=10), dict(good, order="oldest"),
        )
        for params in cases:
            with self.subTest(params=str(params)[:80]):
                self.assertEqual(self.refusal("library.list", params)["code"], "invalid_params")

    def test_the_bounds_it_accepts(self):
        self.put(article(1))
        for params in ({"view": "all", "limit": 1}, {"view": "kept", "limit": 100},
                       {"view": "all", "limit": 5, "query": "q" * 200}):
            with self.subTest(params=str(params)[:60]):
                self.quiet("library.list", params)


if __name__ == "__main__":
    unittest.main()
