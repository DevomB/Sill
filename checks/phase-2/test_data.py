"""What the service keeps, what it lets go, and what leaves with the user.

Retention on a clock the check sets, Clear, the export file, both resets, the call ledger and
the full-text rule, each through a real service process on a bus of the check's own. Where
the service's own tests look inside one process, these look from outside: the store is read
only through the contract and through the export file, the process is killed and started cold,
the typed Rust client hears the events and reads the refusals, and the files of the data
directory are searched for what should have left them.

The requirements are in PRODUCT_BRIEF.md under Data, Model and Sources; the undefined cases
built here are rows 5, 6 and 34 of plan/DESIGN_REQUESTS.md. Evidence for acceptance rows A33,
A36 and A38, and for the ledger half of A21 without any model request.

An export is only ever asked for in a directory inside the check's own scratch directory.
"""
from __future__ import annotations

import os
import shutil
import signal
import threading
import time
import unittest
from pathlib import Path

from gi.repository import GLib

import harness as h

check = h.check

FALLBACK = {"provider": "codex", "model": "gpt-6.1-terra"}
STAMP = "20261120T120000Z"  # h.NOW as an export name writes it


def aged(n: int, days: float = 0, seconds: int = 0, **changes) -> dict:
    """Article n, fetched so long before the check's noon and published an hour before that."""
    changes.setdefault("fetched_at", h.at(-days, -seconds))
    changes.setdefault("published_at", h.at(-days, -seconds - 3600))
    return h.article(n, **changes)


def ident(n: int) -> str:
    return f"a_qa{n:06d}"


def paragraph(text: str) -> list:
    return [{"type": "paragraph", "text": text, "marks": []}]


class DataCase(h.Case):
    def held(self, n: int) -> bool:
        answer = self.raw.ask("article.get", {"id": ident(n)})
        if not answer["ok"]:
            self.assertEqual(answer["error"]["code"], "not_found", answer)
        return answer["ok"]

    def holds(self, numbers) -> list[int]:
        return [n for n in numbers if self.held(n)]

    def mark(self) -> int:
        return len(self.raw.hear())

    def export(self, name: str = "out") -> dict:
        folder = self.world.scratch.path / name
        folder.mkdir(exist_ok=True)
        return h.read_export(self.raw.result("data.export", {"directory": str(folder)})["path"])

    def told(self) -> list:
        """The changes the client heard since the last look."""
        told = [event for event in self.client.hear() if isinstance(event, dict)]
        self.client.heard.clear()
        return told

    def calls(self) -> dict:
        return self.raw.result("shelf.get")["status"]["calls"]

    def state(self) -> str:
        return self.raw.result("shelf.get")["status"]["state"]

    def cold(self, how: int = signal.SIGKILL, **start) -> None:
        """Ends the service as given and starts it again with no network, where the machine can."""
        status, _log = self.world.restart(how, no_network=h.no_network_prefix(), **dict({"now": h.NOW}, **start))
        self.assertEqual(status, -how if how == signal.SIGKILL else 0)


class Retention(DataCase):
    def test_an_article_goes_fourteen_days_after_its_fetch_and_not_a_second_before(self):
        fresh = aged(1)
        self.put(fresh, aged(2, days=7), aged(3, days=14, seconds=-1), aged(4, days=14), aged(5, days=30))
        self.show("s_qa000001", [fresh], committed_at=h.NOW)
        self.client.do("watch", articles=[ident(n) for n in range(1, 6)])
        self.told()
        mark, rev = self.mark(), self.raw.rev()

        self.assertEqual(self.raw.result("dev.sweep"), {"expired": 2})
        self.assertEqual(self.holds(range(1, 6)), [1, 2, 3], "a week old and a second short of fourteen days stay")
        self.assertEqual(self.raw.heard_since(mark), [[f"article:{ident(4)}", f"article:{ident(5)}", "library", "shelf"]])
        self.assertEqual(self.told(), [{"rev": rev + 1, "shelf": True, "status": False, "settings": False,
                                        "library": True, "articles": [ident(4), ident(5)]}])
        for n in (4, 5):
            self.assertEqual(self.client.do("article", id=ident(n))["error"]["code"], "not_found")
        self.assertEqual(self.raw.result("library.list", {"view": "all", "limit": 10})["count"], 3)

        with self.subTest("the clock alone removes nothing, and a check with nothing due says nothing"):
            mark, rev = self.mark(), self.raw.rev()
            self.raw.result("dev.set_clock", {"now": h.at(seconds=1)})
            self.assertEqual(self.holds(range(1, 4)), [1, 2, 3])
            self.assertEqual(self.raw.result("dev.sweep"), {"expired": 1})
            self.assertEqual(self.holds(range(1, 4)), [1, 2])
            self.assertEqual(self.raw.result("dev.sweep"), {"expired": 0})
            self.assertEqual(self.raw.rev(), rev + 1)
            self.assertEqual(self.raw.heard_since(mark), [[f"article:{ident(3)}", "library", "shelf"]])

        with self.subTest("an article a week old is not due: fourteen days, not seven"):
            self.raw.result("dev.set_clock", {"now": h.at(days=7, seconds=-1)})
            self.assertEqual(self.raw.result("dev.sweep"), {"expired": 0})
            self.raw.result("dev.set_clock", {"now": h.at(days=7)})
            self.assertEqual(self.raw.result("dev.sweep"), {"expired": 1})
            self.assertEqual(self.holds(range(1, 6)), [1], "the row of the shown selection stays")

    def test_what_is_exempt_stays_through_a_cold_start_and_the_records_outlive_what_goes(self):
        """Killed, then started thirteen days later with no network: the check at the start does the work."""
        gone_text = "Quokka zeppelins overtook wistful marmosets"
        kept, primer, shown, waiting, young = (
            aged(n, days=1, **more) for n, more in ((1, {}), (2, {"kind": "primer"}), (3, {}), (4, {}), (5, {"seconds": -1})))
        past = aged(6, days=1)
        hidden = aged(7, days=1, topic="Shipping", subject="Port strikes")
        read = aged(8, days=1, topic="Rates", subject="Term premium", body=paragraph(gone_text))
        self.put(kept, primer, shown, waiting, young, past, hidden, read)
        self.show("s_qa000000", [past], place="past", created_at=h.at(-1), committed_at=h.at(-1))
        self.show("s_qa000001", [shown], committed_at=h.NOW)
        self.show("s_qa000002", [waiting], place="pending")
        self.raw.result("article.set", {"id": ident(1), "kept": True})
        self.raw.result("article.set", {"id": ident(7), "hidden": True})
        self.raw.result("article.reading", {"id": ident(8), "opened": True, "reached_end": True})
        note = self.raw.result("feedback.add", {"article_id": ident(8), "direction": "more", "scope": "subject"})
        self.assertNotEqual(h.traces(self.world.service.data, [gone_text]), [], "the search for stored text finds it")

        self.cold(now=h.at(days=13))

        self.assertEqual(self.holds(range(1, 9)), [1, 2, 3, 4, 5],
                         "kept, an explainer, the shown and the waiting row, and one a second short of fourteen days")
        shelf = self.raw.result("shelf.get")
        self.assertEqual([row["article_id"] for row in shelf["selection"]["rows"]], [ident(3)])
        self.assertEqual(shelf["pending"]["selection_id"], "s_qa000002")
        self.assertEqual(self.raw.error("selection.get", {"id": "s_qa000000"})["code"], "not_found")
        self.assertEqual(h.public(self.client.seen("shelf")), shelf)
        listed = self.raw.result("library.list", {"view": "all", "limit": 10})
        self.assertEqual(sorted(row["article_id"] for row in listed["rows"]), [ident(n) for n in range(1, 6)])
        self.assertEqual(self.raw.result("library.list", {"view": "all", "query": "quokka", "limit": 10})["count"], 0)

        export = self.export()
        self.assertEqual([row["article_id"] for row in export["hidden"]], [ident(7)])
        self.assertEqual([(row["article_id"], row["topic"], row["subject"], row["read_at"]) for row in export["reading"]
                          if row["read_at"]], [(ident(8), "Rates", "Term premium", h.NOW)])
        self.assertEqual([(row["id"], row["article_id"], row["direction"], row["scope"], row["subject"])
                          for row in export["feedback"]], [(note["feedback_id"], ident(8), "more", "subject", "Term premium")])
        self.assertEqual(list(export["kept"]), [ident(1)])
        self.assertEqual(h.traces(self.world.service.data, [gone_text]), [], "the expired text has left the files")

    def test_what_the_check_at_the_start_removed_is_not_missed_by_a_client_that_was_listening(self):
        """No event can reach a client before the service has its name, so the count of changes has to show it."""
        self.put(aged(1, days=13), aged(2, days=13), aged(3))
        self.client.do("watch", articles=[ident(1), ident(2), ident(3)])
        self.told()
        self.client.heard.clear()
        rev = self.raw.rev()

        self.cold(now=h.at(2))

        self.assertEqual(self.holds((1, 2, 3)), [3])
        self.assertGreater(self.raw.rev(), rev, "a client that kept what it read at the old count would take it as current")
        self.assertEqual([heard for heard in self.client.hear() if not isinstance(heard, dict)][-2:], ["down", "up"],
                         "the client is told the service went and came, which is when it reads again")
        rev = self.raw.rev()
        self.cold(now=h.at(2))
        self.assertEqual(self.raw.rev(), rev, "a start that removes nothing changes nothing")

    def test_a_kept_article_let_go_is_due_at_the_next_check(self):
        self.put(aged(1, days=40), aged(2, days=40))
        for n in (1, 2):
            self.raw.result("article.set", {"id": ident(n), "kept": True})
        self.assertEqual(self.raw.result("dev.sweep"), {"expired": 0})
        self.raw.result("article.set", {"id": ident(2), "kept": False})
        self.assertEqual(self.holds((1, 2)), [1, 2], "letting go removes nothing by itself")
        self.assertEqual(self.raw.result("dev.sweep"), {"expired": 1})
        self.assertEqual(self.holds((1, 2)), [1])


class Clear(DataCase):
    def test_it_removes_what_is_saved_and_leaves_what_the_user_holds(self):
        p1, p2, p3 = (aged(n, kind="primer") for n in (11, 12, 13))
        link = lambda primer: [{"label": "primer", "article_id": primer["id"], "headline": primer["ai"]["headline_rewritten"]}]
        kept = aged(1, deeper=link(p1))
        loose = aged(2, deeper=link(p3))
        hidden, read, shown, waiting = aged(3), aged(4, subject="Term premium"), aged(5), aged(6)
        self.put(p1, p2, p3, kept, loose, hidden, read, shown, waiting)
        self.show("s_qa000001", [shown], committed_at=h.NOW)
        self.show("s_qa000002", [waiting], place="pending")
        self.raw.result("article.set", {"id": ident(1), "kept": True})
        self.raw.result("article.set", {"id": ident(3), "hidden": True})
        self.raw.result("article.reading", {"id": ident(4), "opened": True, "reached_end": True})
        note = self.raw.result("feedback.add", {"article_id": ident(4), "direction": "less", "scope": "source"})
        self.raw.result("settings.set", {"changes": {"updates": {"articles": 5}, "interests": {"topics": {"Rates": "more"}}}})
        self.raw.result("dev.count_call", {"provider": "claude", "input_bytes": 900})
        settings, calls = self.raw.result("settings.get"), self.calls()
        everything = (1, 2, 3, 4, 5, 6, 11, 12, 13)
        self.client.do("watch", articles=[ident(n) for n in everything])
        self.told()
        mark, rev = self.mark(), self.raw.rev()

        self.assertEqual(self.client.seen("call", method="data.clear", params={}), {"removed": 5, "remaining": 4})

        self.assertEqual(self.holds(everything), [1, 5, 6, 11],
                         "kept, the shown and the waiting row, and the explainer a kept article links to")
        gone = [ident(n) for n in (2, 3, 4, 12, 13)]
        self.assertEqual(self.raw.heard_since(mark), [sorted([f"article:{each}" for each in gone] + ["library", "shelf"])])
        self.assertEqual(self.told(), [{"rev": rev + 1, "shelf": True, "status": False, "settings": False,
                                        "library": True, "articles": gone}])
        self.assertEqual(self.raw.result("settings.get"), settings)
        self.assertEqual(self.calls(), calls)
        export = self.export()
        self.assertEqual([row["article_id"] for row in export["hidden"]], [ident(3)])
        self.assertEqual([row["article_id"] for row in export["reading"] if row["read_at"]], [ident(4)])
        self.assertEqual([row["id"] for row in export["feedback"]], [note["feedback_id"]])

        with self.subTest("a second Clear finds nothing and says nothing"):
            mark, rev = self.mark(), self.raw.rev()
            self.assertEqual(self.raw.result("data.clear"), {"removed": 0, "remaining": 4})
            self.assertEqual((self.raw.rev(), self.raw.heard_since(mark)), (rev, []))

        with self.subTest("it is so after a cold start"):
            before = self.stored()
            self.cold()
            self.assertEqual(self.stored(), before)
            self.assertEqual(self.holds(everything), [1, 5, 6, 11])

    def test_a_change_too_large_for_one_event_reaches_a_client_watching_any_article_of_it(self):
        """An event holds sixteen topics and leaves articles out beyond that; the client must not read that as no change."""
        numbers = list(range(1, 22))
        self.put(*(aged(n) for n in numbers))
        self.raw.result("article.set", {"id": ident(21), "kept": True})
        self.client.do("watch", articles=[ident(n) for n in numbers])
        self.told()
        mark, rev = self.mark(), self.raw.rev()

        self.assertEqual(self.raw.result("data.clear"), {"removed": 20, "remaining": 1})

        events = self.raw.hear()[mark:]
        self.assertEqual([(event["rev"], len(event["topics"])) for event in events], [(rev + 1, 16)])
        named = sorted(topic for topic in events[0]["topics"] if topic.startswith("article:"))
        self.assertEqual((len(named), sorted(set(events[0]["topics"]) - set(named))), (14, ["library", "shelf"]),
                         "the topics that name no article are never the ones left out")
        self.assertEqual(h.check.errors(events[0], {"$ref": "envelope.json#/$defs/event"}), [])
        told = self.told()
        self.assertEqual(len(told), 1)
        unnamed = [ident(n) for n in numbers[:20] if f"article:{ident(n)}" not in named]
        self.assertEqual(len(unnamed), 6)
        self.assertEqual([each for each in unnamed if each not in told[0]["articles"]], [],
                         "articles that went, which the event had no room to name and the client was not told of")
        self.assertEqual((told[0]["rev"], told[0]["shelf"], told[0]["library"]), (rev + 1, True, True))

    def test_an_old_article_the_user_keeps_is_not_cleared(self):
        self.put(aged(1, days=400), aged(2, days=400))
        self.raw.result("article.set", {"id": ident(1), "kept": True})
        self.assertEqual(self.raw.result("data.clear"), {"removed": 1, "remaining": 1})
        self.assertEqual(self.raw.result("dev.sweep"), {"expired": 0})
        kept = self.raw.result("library.list", {"view": "kept", "limit": 10})
        self.assertEqual([row["article_id"] for row in kept["rows"]], [ident(1)])


class Filled(DataCase):
    """A store with one of everything the brief says an export holds."""

    PHRASES = ["Quizzical marmoset ledgers overturned", "Xylographic turbulence reconsidered", "Heliotrope futures"]

    def fill(self) -> dict:
        ai = dict(h.article(1)["ai"], written_by=FALLBACK, headline_rewritten=self.PHRASES[1])
        kept = aged(1, ai=ai, body=paragraph(self.PHRASES[0]))
        hidden, read, plain = aged(2, topic="Shipping"), aged(3, subject="Term premium"), aged(4)
        neighbour = aged(9, topic="Shipping lanes", neighbour_of="Markets")
        self.put(kept, hidden, read, plain, neighbour)
        self.show("s_qa000001", [kept, read, plain], committed_at=h.NOW)
        self.raw.result("article.set", {"id": ident(1), "kept": True})
        self.raw.result("article.set", {"id": ident(2), "hidden": True})
        self.raw.result("article.reading", {"id": ident(3), "opened": True, "reached_end": True})
        notes = [self.raw.result("feedback.add", params)["feedback_id"] for params in (
            {"article_id": ident(3), "direction": "more", "scope": "subject"},
            {"article_id": ident(4), "direction": "less", "scope": "difficulty", "detail": "too_basic"},
            {"article_id": ident(9), "direction": "more", "scope": "topic"},
        )]
        self.raw.result("settings.set", {"changes": {
            "interests": {"topics": {self.PHRASES[2]: "more"}, "primers": "sometimes"},
            "level": {"areas": {"AI and technology": "new"}, "math": ["algebra"]},
            "updates": {"articles": 5}, "advanced": {"call_limit": 7}, "reader": {"text_scale": 1.2},
        }})
        self.raw.result("dev.count_call", {"provider": "claude", "input_bytes": 1000})
        self.raw.result("dev.count_call", {"provider": "codex", "input_bytes": 500})
        return {"notes": notes, "held": (1, 2, 3, 4, 9)}


class Export(Filled):
    def test_one_new_private_file_holds_what_the_brief_lists(self):
        filled = self.fill()
        folder = self.folder("out")
        mark, rev = self.mark(), self.raw.rev()

        path = Path(self.client.seen("call", method="data.export", params={"directory": str(folder)})["path"])

        self.assertEqual((path.parent, path.name), (folder, f"sill-export-{STAMP}.zip"))
        self.assertEqual(os.listdir(folder), [path.name])
        self.assertEqual(h.mode(path), 0o600)
        self.assertEqual((self.raw.rev(), self.raw.heard_since(mark)), (rev, []), "an export changes nothing")
        export = h.read_export(path)
        self.assertEqual(export["names"], sorted(["manifest.json", "settings.json", "feedback.jsonl", "hidden.jsonl",
                                                  "reading.jsonl", "calls.jsonl", f"kept/{ident(1)}.json"]))
        self.assertEqual(set(export["modes"].values()), {0o600})

        with self.subTest("settings"):
            self.assertEqual(export["settings"], self.raw.result("settings.get"))
            self.assertEqual(check.errors(export["settings"], {"$ref": "settings.json"}), [])
        with self.subTest("kept articles with the AI text and who wrote it"):
            article = self.raw.result("article.get", {"id": ident(1)})
            self.assertEqual(export["kept"], {ident(1): article})
            self.assertEqual(article["ai"]["written_by"], FALLBACK)
            self.assertEqual(article["ai"]["headline_rewritten"], self.PHRASES[1])
            self.assertEqual(check.errors(article, {"$ref": "article.json"}), [])
        with self.subTest("feedback"):
            rows = sorted(export["feedback"], key=lambda row: row["article_id"])  # the three were noted in one second
            self.assertEqual(
                [(row["id"], row["article_id"], row["direction"], row["scope"], row["detail"], row["created_at"])
                 for row in rows],
                [(filled["notes"][0], ident(3), "more", "subject", None, h.NOW),
                 (filled["notes"][1], ident(4), "less", "difficulty", "too_basic", h.NOW),
                 (filled["notes"][2], ident(9), "more", "topic", None, h.NOW)])
            self.assertEqual([row["topic"] for row in rows], ["Markets", "Markets", "Shipping lanes"])
        with self.subTest("hidden-article records"):
            self.assertEqual(export["hidden"], [{"article_id": ident(2), "hidden_at": h.NOW}])
        with self.subTest("reading state"):
            self.assertEqual([row for row in export["reading"] if row["read_at"]],
                             [{"article_id": ident(3), "topic": "Markets", "subject": "Term premium",
                               "seen_at": h.NOW, "read_at": h.NOW}])
            for row in export["reading"]:
                self.assertEqual(sorted(row), ["article_id", "read_at", "seen_at", "subject", "topic"])
        with self.subTest("daily call counts"):
            self.assertEqual(export["calls"], [{"day": "2026-11-20", "calls": 2,
                                                "by_provider": {"claude": 1, "codex": 1}, "input_bytes": 1500}])
        with self.subTest("the manifest"):
            manifest = export["manifest"]
            hello = self.raw.result("service.hello", {"client": "qa", "contract": 1})
            self.assertEqual((manifest["service"], manifest["contract"], manifest["exported_at"]),
                             (hello["service"], hello["contract"], h.NOW))
            self.assertEqual(manifest["records"], {"feedback": 3, "hidden": 1, "reading": len(export["reading"]),
                                                   "call_days": 1, "kept": 1})
            self.assertEqual([each["article_id"] for each in manifest["kept"]], [ident(1)])
        with self.subTest("no credential and nothing of the machine"):
            whole = b"\n".join(export["bytes"].values()).lower()
            private = [str(self.world.scratch.path), self.world.bus.address, os.environ.get("HOME", "/home/"),
                       os.environ.get("USER", "") or "\u0000", "password", "passwd", "secret", "api_key", "apikey",
                       "authorization", "bearer", "cookie", "credential", "dbus_session", "oauth"]
            self.assertEqual([word for word in private if word.lower().encode() in whole], [])

    def test_an_empty_store_exports_too(self):
        export = self.export()
        self.assertEqual(export["names"], sorted(["manifest.json", "settings.json", "feedback.jsonl", "hidden.jsonl",
                                                  "reading.jsonl", "calls.jsonl"]))
        self.assertEqual((export["feedback"], export["hidden"], export["reading"], export["calls"]), ([], [], [], []))
        self.assertEqual(export["settings"], self.raw.result("settings.get"))

    def test_it_never_writes_over_what_is_there(self):
        self.fill()
        folder = self.folder("out")
        first = Path(self.raw.result("data.export", {"directory": str(folder)})["path"])
        content = first.read_bytes()
        again = [Path(self.raw.result("data.export", {"directory": str(folder)})["path"]).name for _ in range(2)]
        self.assertEqual(again, [f"sill-export-{STAMP}-2.zip", f"sill-export-{STAMP}-3.zip"])
        self.assertEqual(first.read_bytes(), content)

        self.raw.result("dev.set_clock", {"now": h.at(seconds=1)})
        name = "sill-export-20261120T120001Z"
        victim, ghost = self.world.scratch.path / "victim", self.world.scratch.path / "ghost"
        victim.write_text("the user's own file")
        (folder / f"{name}.zip").write_text("already here")
        os.symlink(victim, folder / f"{name}-2.zip")
        os.symlink(ghost, folder / f"{name}-3.zip")
        (folder / f"{name}-4.zip").mkdir()

        path = Path(self.raw.result("data.export", {"directory": str(folder)})["path"])

        self.assertEqual(path.name, f"{name}-5.zip")
        self.assertEqual(h.mode(path), 0o600)
        self.assertEqual((folder / f"{name}.zip").read_text(), "already here")
        self.assertEqual(victim.read_text(), "the user's own file", "a link with the name is not followed")
        self.assertFalse(ghost.exists(), "a link to nothing is not written through")
        self.assertEqual(os.listdir(folder / f"{name}-4.zip"), [])
        self.assertEqual(h.read_export(path)["bytes"].keys(), h.read_export(first)["bytes"].keys())

    def test_a_directory_sill_cannot_use_is_refused_and_nothing_is_written(self):
        self.fill()
        data = self.world.service.data
        inside = data / "sub"
        inside.mkdir(mode=0o700)
        out, locked, afile = self.folder("out"), self.folder("locked"), self.world.scratch.path / "afile"
        afile.write_text("x")
        os.chmod(locked, 0o500)
        self.addCleanup(os.chmod, locked, 0o700)
        os.symlink(data, self.world.scratch.path / "link")
        os.symlink(inside, self.world.scratch.path / "deeplink")
        listing = sorted(os.listdir(data))
        mark, rev = self.mark(), self.raw.rev()
        refused = {
            "Sill's own data directory": str(data),
            "the same with a slash": f"{data}/",
            "a directory inside it": str(inside),
            "a link to it": str(self.world.scratch.path / "link"),
            "a link into it": str(self.world.scratch.path / "deeplink"),
            "a path that comes back into it": f"{out}/../data",
            "a directory that is not there": str(self.world.scratch.path / "nowhere"),
            "a file": str(afile),
            "a relative path": "out",
            "nothing": "",
            "a line break": f"{out}\n",
            "a path too long": "/" + "a" * 5000,
            "a directory that cannot be written to": str(locked),
            "a number": 7, "null": None, "a list": [str(out)],
        }
        for what, directory in refused.items():
            with self.subTest(what):
                self.assertEqual(self.raw.error("data.export", {"directory": directory})["code"], "invalid_params")
        self.assertEqual(self.raw.error("data.export", {})["code"], "invalid_params")
        self.assertEqual(self.raw.error("data.export", {"directory": str(out), "name": "x.zip"})["code"], "invalid_params")
        self.assertEqual(self.client.do("call", method="data.export", params={"directory": str(data)})["error"]["code"],
                         "invalid_params")
        self.assertEqual(self.exports(), [])
        self.assertEqual((sorted(os.listdir(data)), os.listdir(inside), os.listdir(out)), (listing, [], []))
        self.assertEqual((self.raw.rev(), self.raw.heard_since(mark)), (rev, []))


class Reset(Filled):
    def test_reset_learning_removes_what_sill_learned_and_nothing_else(self):
        fresh = self.raw.result("settings.get")
        filled = self.fill()
        before = self.raw.result("settings.get")
        self.assertIn("Shipping lanes", before["interests"]["topics"], "More on a neighbouring topic joined Interests")
        calls = self.calls()
        self.client.do("watch", articles=[ident(n) for n in filled["held"]])
        self.told()
        mark, rev = self.mark(), self.raw.rev()

        answer = self.client.seen("call", method="data.reset", params={"scope": "learning", "confirm": "learning"})

        self.assertEqual(answer, {"export": None})
        self.assertEqual(self.exports(), [], "Reset learning writes no file")
        self.assertEqual(self.raw.heard_since(mark), [[f"article:{ident(3)}", "library", "settings", "shelf"]])
        self.assertEqual(self.told(), [{"rev": rev + 1, "shelf": True, "status": False, "settings": True,
                                        "library": True, "articles": [ident(3)]}])
        after = self.raw.result("settings.get")
        self.assertEqual((after["interests"], after["level"]), (fresh["interests"], fresh["level"]))
        for section in ("updates", "general", "advanced", "reader"):
            self.assertEqual(after[section], before[section], section)
        states = {n: self.raw.result("article.get", {"id": ident(n)})["state"] for n in filled["held"]}
        self.assertEqual((states[3]["read"], states[3]["seen"]), (False, True), "read to the end is forgotten, seen is not")
        self.assertEqual((states[1]["kept"], states[2]["hidden"]), (True, True), "kept and hidden are the user's, not learned")
        for note in filled["notes"]:
            self.assertEqual(self.raw.error("feedback.undo", {"feedback_id": note})["code"], "not_found")
        self.assertEqual(self.calls(), calls, "the ledger is not learning")
        export = self.export()
        self.assertEqual(export["feedback"], [])
        self.assertEqual([row for row in export["reading"] if row["read_at"]], [])
        self.assertEqual([row["article_id"] for row in export["hidden"]], [ident(2)])
        self.assertEqual(list(export["kept"]), [ident(1)])

        with self.subTest("a second reset finds nothing and says nothing"):
            mark, rev = self.mark(), self.raw.rev()
            self.assertEqual(self.raw.result("data.reset", {"scope": "learning", "confirm": "learning"}), {"export": None})
            self.assertEqual((self.raw.rev(), self.raw.heard_since(mark)), (rev, []))
        with self.subTest("it is so after a cold start"):
            stored = self.stored()
            self.cold()
            self.assertEqual(self.stored(), stored)

    def test_reset_everything_writes_the_export_first_and_leaves_nothing(self):
        fresh = (self.raw.result("settings.get"), self.raw.result("shelf.get"))
        filled = self.fill()
        data = self.world.service.data
        earlier = self.export("earlier")
        self.assertNotEqual(h.traces(data, self.PHRASES), [], "the search for stored text finds it before the reset")
        folder = self.folder("out")
        self.client.do("watch", articles=[ident(n) for n in filled["held"]])
        self.told()
        mark, rev = self.mark(), self.raw.rev()

        answer = self.client.seen("call", method="data.reset",
                                  params={"scope": "everything", "confirm": "everything", "directory": str(folder)})

        path = Path(answer["export"])
        self.assertEqual((path.parent, path.name, h.mode(path)), (folder, f"sill-export-{STAMP}.zip", 0o600))
        self.assertEqual(h.read_export(path)["bytes"], earlier["bytes"], "the export holds the store as it was")
        topics = sorted([f"article:{ident(n)}" for n in filled["held"]] + ["library", "settings", "shelf", "status"])
        self.assertEqual(self.raw.heard_since(mark), [topics])
        self.assertEqual(self.told(), [{"rev": rev + 1, "shelf": True, "status": True, "settings": True,
                                        "library": True, "articles": [ident(n) for n in filled["held"]]}])

        with self.subTest("nothing is left to read"):
            self.assertEqual((self.raw.result("settings.get"), self.raw.result("shelf.get")), fresh)
            self.assertEqual(self.raw.result("shelf.get")["status"]["state"], "first_launch")
            for view in ("all", "kept"):
                self.assertEqual(self.raw.result("library.list", {"view": view, "limit": 10})["count"], 0)
            self.assertEqual(self.holds(filled["held"]), [])
            self.assertEqual(self.raw.error("selection.get", {"id": "s_qa000001"})["code"], "not_found")
            for note in filled["notes"]:
                self.assertEqual(self.raw.error("feedback.undo", {"feedback_id": note})["code"], "not_found")
            after = self.export("after")
            self.assertEqual((after["feedback"], after["hidden"], after["reading"], after["calls"], after["kept"]),
                             ([], [], [], [], {}))
        with self.subTest("nothing is left in the files"):
            self.assertEqual(h.traces(data, self.PHRASES), [])
        with self.subTest("the revision goes on, and the store works, through a cold start"):
            reached = self.raw.rev()
            self.assertEqual(reached, rev + 1)
            self.cold()
            self.assertEqual(self.raw.rev(), reached)
            self.assertEqual(h.traces(data, self.PHRASES), [])
            self.assertEqual((self.raw.result("settings.get"), self.raw.result("shelf.get")), fresh)
            again = aged(1)
            self.put(again)
            self.show("s_qa000001", [again], committed_at=h.NOW)
            self.assertGreater(self.raw.rev(), reached)
            state = self.raw.result("article.get", {"id": ident(1)})["state"]
            self.assertEqual((state["kept"], state["hidden"], state["read"]), (False, False, False))
            self.assertEqual(h.read_export(path)["bytes"], earlier["bytes"], "the export is as it was written")

    def test_a_reset_that_is_refused_removes_nothing(self):
        self.fill()
        data, out = self.world.service.data, self.folder("out")
        before, mark = self.stored(), self.mark()
        articles = [self.raw.result("article.get", {"id": ident(n)}) for n in (1, 2, 3, 4, 9)]
        refused = {
            "everything with no directory": {"scope": "everything", "confirm": "everything"},
            "a directory of Sill's own": {"scope": "everything", "confirm": "everything", "directory": str(data)},
            "a directory that is not there": {"scope": "everything", "confirm": "everything", "directory": f"{out}/no"},
            "a relative directory": {"scope": "everything", "confirm": "everything", "directory": "out"},
            "a confirmation that is not the scope": {"scope": "everything", "confirm": "yes", "directory": str(out)},
            "the other scope's confirmation": {"scope": "everything", "confirm": "learning", "directory": str(out)},
            "learning confirmed as everything": {"scope": "learning", "confirm": "everything"},
            "no confirmation": {"scope": "learning"},
            "a confirmation of true": {"scope": "learning", "confirm": True},
            "learning with a directory": {"scope": "learning", "confirm": "learning", "directory": str(out)},
            "a scope Sill has not": {"scope": "all", "confirm": "all"},
            "no scope": {"confirm": "learning"},
            "a name the contract has not": {"scope": "learning", "confirm": "learning", "force": True},
        }
        for what, params in refused.items():
            with self.subTest(what):
                self.assertEqual(self.raw.error("data.reset", params)["code"], "invalid_params")
        self.assertEqual(self.client.do("call", method="data.reset",
                                        params={"scope": "everything", "confirm": "everything"})["error"]["code"],
                         "invalid_params")
        self.assertEqual(self.stored(), before)
        self.assertEqual([self.raw.result("article.get", {"id": ident(n)}) for n in (1, 2, 3, 4, 9)], articles)
        self.assertEqual((self.raw.heard_since(mark), self.exports(), os.listdir(out)), ([], [], []))


class Ledger(DataCase):
    def count(self, provider: str, input_bytes: int) -> dict:
        return self.raw.ask("dev.count_call", {"provider": provider, "input_bytes": input_bytes})

    def test_each_attempt_is_stored_and_the_limit_holds_through_a_kill(self):
        documents = [aged(1), aged(2)]
        self.put(*documents)
        self.show("s_qa000001", documents, committed_at=h.NOW)
        self.assertEqual(self.calls(), {"day": "2026-11-20", "used": 0, "limit": 40,
                                        "by_provider": {"claude": 0, "codex": 0}, "recent_per_update": None})
        self.raw.result("settings.set", {"changes": {"advanced": {"call_limit": 2}}})
        self.client.do("watch", articles=[])
        self.told()

        self.assertEqual(self.count("claude", 1200)["result"], {"used": 1})
        self.assertEqual(self.state(), "up_to_date")
        mark, rev = self.mark(), self.raw.rev()
        self.assertEqual(self.count("codex", 800)["result"], {"used": 2})
        self.assertEqual(self.raw.heard_since(mark), [["status"]])
        self.assertEqual(self.told()[-1], {"rev": rev + 1, "shelf": False, "status": True, "settings": False,
                                           "library": False, "articles": []})
        reached = {"day": "2026-11-20", "used": 2, "limit": 2, "by_provider": {"claude": 1, "codex": 1},
                   "recent_per_update": None}
        self.assertEqual((self.state(), self.calls()), ("processing_limit", reached))

        with self.subTest("at the limit an attempt is refused and not stored"):
            mark, rev = self.mark(), self.raw.rev()
            refusal = self.client.do("call", method="dev.count_call", params={"provider": "claude", "input_bytes": 5})
            self.assertEqual(refusal["error"]["code"], "limit_reached")
            self.assertEqual(self.count("codex", 5)["error"]["code"], "limit_reached")
            self.assertEqual((self.calls(), self.raw.rev(), self.raw.heard_since(mark)), (reached, rev, []))
        with self.subTest("what is saved still opens, with no network"):
            self.cold()
            self.assertEqual((self.state(), self.calls()), ("processing_limit", reached))
            self.assertEqual(h.public(self.client.seen("shelf"))["status"]["calls"], reached)
            self.assertTrue(self.held(1))
            self.assertEqual(self.raw.result("library.list", {"view": "all", "query": "body", "limit": 5})["count"], 2)
            self.assertEqual(self.count("claude", 5)["error"]["code"], "limit_reached")
        with self.subTest("raising the limit lets attempts through again"):
            mark = self.mark()
            self.raw.result("settings.set", {"changes": {"advanced": {"call_limit": 3}}})
            self.assertEqual(self.raw.heard_since(mark), [["settings", "status"]])
            self.assertEqual(self.state(), "up_to_date")
            self.assertEqual(self.count("claude", 100)["result"], {"used": 3})
            self.assertEqual(self.state(), "processing_limit")
        with self.subTest("the local day ends the count, and the days are in the export"):
            self.raw.result("dev.set_clock", {"now": "2026-11-21T00:00:00Z"})
            self.assertEqual((self.state(), self.calls()), ("up_to_date", {
                "day": "2026-11-21", "used": 0, "limit": 3, "by_provider": {"claude": 0, "codex": 0},
                "recent_per_update": None}))
            self.assertEqual(self.count("codex", 40)["result"], {"used": 1})
            self.assertEqual(self.export()["calls"], [
                {"day": "2026-11-20", "calls": 3, "by_provider": {"claude": 2, "codex": 1}, "input_bytes": 2100},
                {"day": "2026-11-21", "calls": 1, "by_provider": {"claude": 0, "codex": 1}, "input_bytes": 40}])

    def test_the_day_is_the_users_local_day(self):
        zones = {
            "Asia/Tokyo": ("2026-11-20T14:59:59Z", "2026-11-20", "2026-11-20T15:00:00Z", "2026-11-21"),
            "America/Los_Angeles": ("2026-11-21T07:59:59Z", "2026-11-20", "2026-11-21T08:00:00Z", "2026-11-21"),
        }
        for zone, (late, day, midnight, tomorrow) in zones.items():
            with self.subTest(zone):
                world = h.World(profile="qa-tz", now=late, tz=zone)
                self.addCleanup(world.close)
                raw = world.session
                calls = lambda: raw.result("shelf.get")["status"]["calls"]
                self.assertEqual(raw.result("dev.count_call", {"provider": "claude", "input_bytes": 1}), {"used": 1})
                self.assertEqual((calls()["day"], calls()["used"]), (day, 1))
                raw.result("dev.set_clock", {"now": midnight})
                self.assertEqual((calls()["day"], calls()["used"]), (tomorrow, 0))
                raw.result("dev.set_clock", {"now": late})
                self.assertEqual((calls()["day"], calls()["used"]), (day, 1), "the day before still holds its count")

    def test_a_day_the_clocks_change_is_one_day_of_calls(self):
        """America/Los_Angeles: 1 November 2026 lasts twenty-five hours and 14 March 2027 twenty-three."""
        world = h.World(profile="qa-dst", now="2026-11-01T06:59:59Z", tz="America/Los_Angeles")
        self.addCleanup(world.close)
        raw = world.session
        raw.result("settings.set", {"changes": {"advanced": {"call_limit": 3}}})
        steps = (
            ("2026-11-01T06:59:59Z", "2026-10-31", 1),               # 23:59:59 the evening before
            ("2026-11-01T07:00:00Z", "2026-11-01", 1),               # midnight
            ("2026-11-01T08:30:00Z", "2026-11-01", 2),               # 01:30, the first time
            ("2026-11-01T09:30:00Z", "2026-11-01", 3),               # 01:30 again, an hour later
            ("2026-11-02T07:59:59Z", "2026-11-01", "limit_reached"),  # the twenty-fifth hour is the same day
            ("2026-11-02T08:00:00Z", "2026-11-02", 1),
            ("2027-03-14T07:59:59Z", "2027-03-13", 1),
            ("2027-03-14T08:00:00Z", "2027-03-14", 1),
            ("2027-03-14T10:30:00Z", "2027-03-14", 2),               # 03:30, after the hour that is skipped
            ("2027-03-15T06:59:59Z", "2027-03-14", 3),
            ("2027-03-15T07:00:00Z", "2027-03-15", 1),               # midnight comes after twenty-three hours
        )
        for now, day, counted in steps:
            with self.subTest(now):
                raw.result("dev.set_clock", {"now": now})
                answer = raw.ask("dev.count_call", {"provider": "claude", "input_bytes": 1})
                self.assertEqual(answer["result"]["used"] if answer["ok"] else answer["error"]["code"], counted)
                calls = raw.result("shelf.get")["status"]["calls"]
                self.assertEqual((calls["day"], calls["used"]), (day, 3 if counted == "limit_reached" else counted))

    def test_a_clock_set_back_loses_nothing_and_removes_nothing(self):
        self.put(aged(1, days=-30))
        self.assertEqual(self.count("claude", 10)["result"], {"used": 1})
        self.raw.result("dev.set_clock", {"now": "2020-01-01T00:00:00Z"})
        self.assertEqual(self.raw.result("dev.sweep"), {"expired": 0},
                         "an article fetched after the clock's time is not an old one")
        self.assertTrue(self.held(1))
        self.assertEqual((self.calls()["day"], self.calls()["used"]), ("2020-01-01", 0))
        self.assertEqual(self.count("codex", 10)["result"], {"used": 1})
        self.raw.result("dev.set_clock", {"now": h.NOW})
        self.assertEqual((self.calls()["day"], self.calls()["used"], self.calls()["by_provider"]),
                         ("2026-11-20", 1, {"claude": 1, "codex": 0}), "the day's own count is still there")
        self.assertEqual([record["day"] for record in self.export()["calls"]], ["2020-01-01", "2026-11-20"])

    def test_what_is_not_an_attempt_is_refused(self):
        refused = [{}, {"provider": "gemini"}, {"provider": "claude", "input_bytes": -1},
                   {"provider": "claude", "input_bytes": 1.5}, {"provider": "claude", "input_bytes": True},
                   {"provider": "claude", "input_bytes": "9"}, {"provider": "claude", "x": 1}, {"provider": None},
                   {"provider": "claude", "input_bytes": 2 ** 63}, {"provider": "claude", "input_bytes": 10 ** 400},
                   {"provider": "Claude"}, {"provider": ""}]
        for params in refused:
            with self.subTest(params=params):
                self.assertEqual(self.raw.error("dev.count_call", params)["code"], "invalid_params")
        self.assertEqual(self.calls()["used"], 0)

    def test_without_dev_no_call_can_be_counted_or_swept_over_the_bus(self):
        world = h.World(profile="qa-plain", dev=False)
        self.addCleanup(world.close)
        raw = world.session
        for method, params in (("dev.count_call", {"provider": "claude"}), ("dev.sweep", {}),
                               ("dev.set_clock", {"now": h.NOW}), ("dev.put_article", {"document": aged(1)}),
                               ("dev.put_selection", {"document": {}, "as": "shown"})):
            with self.subTest(method):
                self.assertEqual(raw.error(method, params)["code"], "unknown_method")
        calls = raw.result("shelf.get")["status"]["calls"]
        self.assertEqual((calls["used"], calls["limit"], calls["by_provider"]), (0, 40, {"claude": 0, "codex": 0}))
        self.assertEqual(raw.result("data.clear"), {"removed": 0, "remaining": 0})


class FullText(DataCase):
    def test_only_an_article_read_in_full_is_offered(self):
        shown, partial, none = aged(1), aged(2, access="partial"), aged(3, access="none")
        for document in (partial, none):
            document.update(prepared="none", ai=None, body=[])
        self.put(shown, partial, none)
        for document in (partial, none):
            with self.subTest("a selection is refused a row that is not full", access=document["access"]):
                for place in ("shown", "pending", "past"):
                    refusal = self.raw.error("dev.put_selection", {
                        "document": h.selection_of("s_qa000007", [shown, document]), "as": place})
                    self.assertEqual(refusal["code"], "invalid_params")
        self.show("s_qa000001", [shown], committed_at=h.NOW)

        with self.subTest("nothing but excerpts saved: no other selection is offered"):
            shelf = self.raw.result("shelf.get")
            self.assertEqual(shelf["different"], {"shown": True, "enabled": False, "hint": "none", "saved_unread": 0})
            self.assertEqual(self.raw.error("shelf.different")["code"], "conflict")
            self.assertEqual(self.client.do("different")["error"]["code"], "conflict")
            self.assertEqual(h.public(self.client.seen("shelf")), shelf)
        with self.subTest("the states are still recorded, and the Library still lists the articles"):
            listed = self.raw.result("library.list", {"view": "all", "limit": 10})
            self.assertEqual(sorted((row["article_id"], row["access"]) for row in listed["rows"]),
                             [(ident(1), "full"), (ident(2), "partial"), (ident(3), "none")])
            self.assertEqual(h.public(self.client.seen("library", view="all", limit=10)), listed)
            self.assertEqual(self.raw.result("article.get", {"id": ident(2)})["access"], "partial")
        with self.subTest("the other selection takes only what was read in full"):
            self.put(aged(4), aged(5))
            self.assertEqual(self.raw.result("shelf.get")["different"],
                             {"shown": True, "enabled": True, "hint": "saved_unread", "saved_unread": 2})
            rows = self.raw.result("shelf.different")["selection"]["rows"]
            self.assertEqual(sorted(row["article_id"] for row in rows), [ident(4), ident(5)])
            self.assertEqual({row["access"] for row in rows}, {"full"})


class CutShort(unittest.TestCase):
    """A removal that was stored, with the process killed before it had tidied its files.

    The store then reads as emptied, and nothing tells the user that the text is still on the
    disk. The kill is aimed by watching the write-ahead log: it grows while the change is being
    stored and the tidying cuts it to nothing, so a log that grew and then stood still is the
    moment between the two. A try counts only when the removal was stored and the files still
    held the text straight after the kill; what is asked is that they do not once Sill runs again.
    """

    PHRASE = "Quizzical marmoset ledgers overturned"
    PAUSES = (0.00005, 0.0001, 0.0002, 0.0004)  # how long the log stands still before the kill, in turn
    TRIES, ENOUGH = 24, 3

    def setUp(self):
        self.scratch = h.Scratch()
        self.addCleanup(self.scratch.close)
        self.bus = h.Bus(self.scratch)
        self.addCleanup(self.bus.close)
        self.out = self.scratch.path / "out"
        self.out.mkdir()
        service, caller = self.service(self.scratch.path / "data")
        for n in range(1, 151):
            caller.result("dev.put_article", {"document": aged(n, days=13, body=paragraph((self.PHRASE + " ") * 200))})
        caller.close()
        self.assertEqual(service.stop(signal.SIGTERM)[0], 0)
        self.template = self.scratch.path / "template"
        shutil.copytree(service.data, self.template)
        self.assertTrue(h.traces(self.template, [self.PHRASE]), "the store that is copied holds the text to begin with")

    def service(self, data: Path, **start) -> tuple[h.Service, h.Session]:
        service = h.Service(self.bus, self.scratch, "qa-c", data=data)
        self.addCleanup(service.close)
        service.start(**dict({"now": h.NOW}, **start))
        caller = h.Session(self.bus, "qa-c")
        self.addCleanup(caller.close)
        return service, caller

    def cut_short(self, number: int, method: str, params: dict, clock: str | None) -> tuple[bool, list, list]:
        """One removal with the kill aimed at it: whether it was stored, and what the files held
        straight after the kill and after the next start."""
        data = self.scratch.path / f"data-{number}"
        shutil.copytree(self.template, data)
        service, caller = self.service(data)
        caller.result("settings.set", {"changes": {"reader": {"text_scale": 1.3}}})
        if clock:
            caller.result("dev.set_clock", {"now": clock})
        log = data / "sill.db-wal"
        before = log.stat().st_size

        def ask():
            try:
                caller.ask(method, params)
            except GLib.Error:
                pass  # the service was killed before it answered

        asking = threading.Thread(target=ask)
        asking.start()
        pause, size, since = self.PAUSES[number % len(self.PAUSES)], before, time.perf_counter()
        deadline = since + 5
        while asking.is_alive() and time.perf_counter() < deadline:
            now = log.stat().st_size
            if now != size:
                size, since = now, time.perf_counter()
            elif size > before and time.perf_counter() - since >= pause:
                break
        self.assertEqual(service.stop(signal.SIGKILL)[0], -signal.SIGKILL)
        asking.join(30)
        caller.close()
        dead = h.traces(data, [self.PHRASE])

        # The start is at the check's noon, when nothing is due: an empty library is the removal that was cut short.
        service, caller = self.service(data, no_network=h.no_network_prefix())
        stored = caller.result("library.list", {"view": "all", "limit": 1})["count"] == 0
        left = h.traces(data, [self.PHRASE])
        caller.close()
        self.assertEqual(service.stop(signal.SIGTERM)[0], 0)
        shutil.rmtree(data)
        return stored, dead, left

    def cut_short_leaves_nothing(self, method: str, params: dict, clock: str | None = None) -> None:
        fell, kept = 0, {}
        for number in range(self.TRIES):
            stored, dead, left = self.cut_short(number, method, params, clock)
            if stored and dead:
                fell += 1
                if left:
                    kept[number] = left
            if fell == self.ENOUGH:
                break
        if not fell:
            self.skipTest(f"in {self.TRIES} tries no kill fell between the storing of {method} and the tidying of the files")
        self.assertEqual(kept, {}, f"{len(kept)} of {fell} removals that were stored and cut short left the removed text in "
                                   "the files of a store that reads as emptied, with Sill running again")

    def test_reset_everything_cut_short_leaves_no_text_in_the_files_once_sill_runs_again(self):
        self.cut_short_leaves_nothing("data.reset", {"scope": "everything", "confirm": "everything", "directory": str(self.out)})

    def test_clear_cut_short_leaves_no_text_in_the_files_once_sill_runs_again(self):
        self.cut_short_leaves_nothing("data.clear", {})

    def test_an_expiry_cut_short_leaves_no_text_in_the_files_once_sill_runs_again(self):
        self.cut_short_leaves_nothing("dev.sweep", {}, clock=h.at(2))


if __name__ == "__main__":
    unittest.main()
