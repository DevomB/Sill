"""Ranker tests: rules and explicit feedback only, no model call, size and composition."""

from __future__ import annotations

import unittest

from support import NOW, StoreCase, article, problems

from sill import articles, ranker, settings


class RankerCase(StoreCase):
    dev = True

    def current(self):
        return settings.read(self.store)

    def choose(self, now=NOW, candidates=None):
        if candidates is None:
            candidates = [row["id"] for row in self.store.db.execute("select id from article order by n")]
        return ranker.choose(self.store, now, candidates, self.current())


class LocalRulesTests(RankerCase):
    def test_only_full_read_articles_are_candidates(self):
        self.put(article(1, access="full"), article(2, access="partial"), article(3, access="none"))
        picked = self.choose()
        self.assertIsNotNone(picked)
        self.assertEqual(len(picked["rows"]), 1)
        self.assertEqual(picked["rows"][0]["article_id"], "a_test0001")
        self.assertIn(picked["rows"][0]["why"]["code"], ("follows_topic", "stretch"))

    def test_selection_has_primer_and_neighbour_and_at_most_the_configured_size(self):
        current = self.current()
        current["updates"]["articles"] = 4
        self.store.run(lambda: settings.write(self.store, current, NOW))
        self.put(article(1, kind="primer"), article(2), article(3), article(4),
                 article(5, neighbour_of="Economics"), article(6))
        picked = self.choose()
        self.assertEqual(len(picked["rows"]), 4)
        ids = [row["article_id"] for row in picked["rows"]]
        self.assertIn("a_test0001", ids)
        self.assertIn("a_test0005", ids)
        self.assertEqual(picked["rows"][0]["article_id"], "a_test0001")

    def test_less_feedback_reduces_neighbouring_composition(self):
        current = self.current()
        current["interests"]["neighbouring"] = "more"
        self.store.run(lambda: settings.write(self.store, current, NOW))
        self.put(article(1, neighbour_of="Test topic"), article(2, neighbour_of="AI"),
                 article(3, neighbour_of="Finance"), article(4))
        self.store.run(lambda: self.store.db.execute(
            "insert into feedback (id, article_id, direction, scope, detail, topic, subject, source_name, added_topic, created_at)"
            " values ('f_test0001', ?, 'less', 'topic', null, 'Test topic', 's', 'Test Source', null, ?)",
            ("a_test0001", NOW)))
        picked = self.choose(candidates=["a_test0001", "a_test0002", "a_test0003", "a_test0004"])
        selected = [row["article_id"] for row in picked["rows"]]
        self.assertNotIn("a_test0001", selected)

    def test_refresh_soon_uses_three_but_scheduled_uses_five_after_a_day(self):
        self.store.keep("looked_chosen", "2026-11-15T00:00:00Z")
        self.assertEqual(ranker.selection_size(self.store, NOW, 8), 5)
        self.assertEqual(ranker.selection_size(self.store, "2026-11-15T02:00:00Z", 8), 3)
        self.assertEqual(ranker.selection_size(self.store, NOW, 8, refresh=True), 3)
        self.store.keep("looked_chosen", "2026-11-14T12:00:00Z")
        self.assertEqual(ranker.selection_size(self.store, NOW, 8), 6)

    def test_why_lines_cover_principal_explicit_reasons(self):
        current = self.current()
        notes = [
            {"direction": "more", "scope": "topic", "topic": "AI", "subject": "AI", "source_name": "Test Source"},
            {"direction": "more", "scope": "subject", "topic": "AI", "subject": "Agents", "source_name": "Test Source"},
            {"direction": "more", "scope": "source", "topic": "AI", "subject": "Agents", "source_name": "Test Source"},
        ]
        row = {"kind": "news", "topic": "AI", "subject": "Agents", "neighbour_of": None,
               "source_type": "news", "source_name": "Test Source", "read_minutes": 3}
        self.assertEqual(ranker.why_for(row, current, notes), ("asked_more_topic", "You asked for more on AI."))
        row["topic"] = "Other"
        self.assertEqual(ranker.why_for(row, current, notes), ("asked_more_subject", "You asked for more on Agents."))
        self.assertEqual(ranker.why_for(dict(row, kind="primer"), current, notes),
                         ("primer", "A primer. It uses arithmetic only."))
        self.assertEqual(ranker.why_for(dict(row, neighbour_of="Economics"), current, notes),
                         ("neighbour", "Next to Economics, which you follow."))
        self.assertEqual(ranker.why_for(dict(row, topic="Other", subject="Different", source_type="primary"),
                                        current, []),
                         ("primary_source", "A primary source, Test Source."))

    def test_deeper_links_are_real_and_limited_to_one_primer_and_one_harder(self):
        self.put(article(1), article(2, kind="primer"), article(3, kind="primer"),
                 article(4, read_minutes=10), article(5, read_minutes=12))
        left = articles.find(self.store, "a_test0001")
        links = ranker.deeper_for(self.store, left)
        self.assertEqual(len(links), 2)
        self.assertTrue(all(articles.find(self.store, link["article_id"]) is not None for link in links))
        self.assertEqual({link["label"] for link in links}, {"primer", "harder"})

    def test_choose_returns_a_contract_selection_document(self):
        self.put(article(1), article(2), article(3), article(4), article(5))
        picked = self.choose()
        stored = self.result("dev.put_selection", {"document": dict(picked), "as": "pending"})
        self.assertEqual(stored, {})
        self.assertEqual(problems(picked, "shelf.json#/$defs/selection"), [])
        document = self.result("selection.get", {"id": picked["id"]})
        self.assertEqual(problems(document, "shelf.json#/$defs/selection"), [])

    def test_why_lines_are_written_to_articles_and_rows(self):
        self.put(article(1), article(2, kind="primer"), article(3, neighbour_of="Economics"))
        picked = self.choose()
        self.assertTrue(all(row["why"]["code"] and row["why"]["text"] for row in picked["rows"]))
        for row in picked["rows"]:
            stored = articles.find(self.store, row["article_id"])
            self.assertEqual(stored["why_code"], row["why"]["code"])


if __name__ == "__main__":
    unittest.main()
