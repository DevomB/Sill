"""Shared by the service's tests: the contract's schemas, a store in a temporary directory."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "service"))

from sill.clock import Clock  # noqa: E402
from sill.core import Service  # noqa: E402
from sill.store import Store  # noqa: E402

NOW = "2026-11-15T12:00:00Z"

_spec = importlib.util.spec_from_file_location("contract_check", REPO / "contract" / "check.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


def problems(value, ref: str) -> list[str]:
    """What the contract's own checker finds wrong with `value` under the schema at `ref`."""
    return check.errors(value, {"$ref": ref})


def vectors(name: str) -> dict:
    return json.loads((REPO / "contract" / "vectors" / f"{name}.json").read_text())


def exchange(name: str, title: str) -> dict:
    """The exchange called `title` in the vector file `name`."""
    found = [ex for ex in vectors(name)["exchanges"] if ex["name"] == title]
    assert len(found) == 1, (name, title)
    return found[0]


def fixture_article() -> dict:
    """The contract's prepared article, with every block type: `a_fixture0000`."""
    return exchange("article", "prepared article with every block type, written by the fallback")["response"]["result"]


def fixture_partial() -> dict:
    """The contract's excerpt-only article with no AI text: `a_fixture0002`."""
    return exchange("article", "excerpt-only article with no AI text")["response"]["result"]


def fixture_selection() -> dict:
    """The contract's selection of five rows, `s_fixture0001`. Row 0 is new and has not been seen."""
    return exchange("article", "the selection the reader was opened from")["response"]["result"]


def article(n: int, **changes) -> dict:
    """A small prepared article `a_test<n>`, published n hours before noon on the test day."""
    document = {
        "id": f"a_test{n:04d}", "kind": "news", "topic": "Test topic", "subject": "Test subject",
        "neighbour_of": None, "source": {"name": "Test Source", "type": "news"},
        "url": f"https://example.invalid/{n}", "published_at": f"2026-11-15T{11 - n % 12:02d}:00:00Z",
        "fetched_at": NOW, "read_minutes": 3, "headline_original": f"Original headline {n}",
        "opening_lines": f"Opening lines {n}.", "access": "full",
        "body": [{"type": "paragraph", "text": f"Body text of article {n}."}],
        "alternatives": [], "deeper": [], "prepared": "ready",
        "ai": {"written_by": {"provider": "claude", "model": "sonnet"}, "written_at": NOW,
               "headline_rewritten": f"Rewritten headline {n}", "summary": f"Summary of article {n}.",
               "summary_basis": "full", "context": [], "notes": [], "terms": []},
        "why": {"code": "follows_topic", "text": "You follow Test topic."},
        "state": {"new": False, "seen": False, "read": False, "kept": False, "kept_at": None, "hidden": False},
    }
    state = changes.pop("state", {})
    document.update(changes)
    document["state"] = dict(document["state"], **state)
    return document


def row_of(document: dict, position: int, new: bool = False) -> dict:
    """The row a selection would carry for an article document."""
    ai = document["ai"] if document["prepared"] == "ready" else None
    return {
        "position": position, "article_id": document["id"], "kind": document["kind"],
        "topic": document["topic"], "subject": document["subject"], "neighbour_of": document["neighbour_of"],
        "source": document["source"], "published_at": document["published_at"],
        "read_minutes": document["read_minutes"], "access": document["access"],
        "prepared": document["prepared"], "headline_original": document["headline_original"],
        "headline_rewritten": None if ai is None else ai["headline_rewritten"],
        "summary": None if ai is None else ai["summary"], "opening_lines": document["opening_lines"],
        "why": document["why"], "state": dict(document["state"], new=new),
    }


def selection_of(selection_id: str, documents: list, new: bool = False, origin: str = "scheduled",
                 created_at: str = NOW, committed_at: str | None = None) -> dict:
    return {"id": selection_id, "origin": origin, "created_at": created_at, "committed_at": committed_at,
            "rows": [row_of(document, position, new) for position, document in enumerate(documents)]}


class StoreCase(unittest.TestCase):
    """A fresh store and a service on it, with a fixed clock."""

    dev = False

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)
        self.clock = Clock(NOW)
        self.store = None
        self.open()

    def open(self):
        if self.store is not None:
            self.store.close()
        self.store = Store(self.directory, self.clock.stamp())
        self.addCleanup(self.store.close)
        self.service = Service(self.store, self.clock, "dev-a", dev=self.dev)
        self.events = []

    def send(self, text: str) -> dict:
        """One raw request. Checks that whatever comes back is a response the contract allows."""
        answer, event = self.service.call(text)
        response = json.loads(answer)
        self.assertEqual(problems(response, "envelope.json#/$defs/response"), [])
        if event is not None:
            self.assertEqual(problems(event, "envelope.json#/$defs/event"), [])
            self.assertTrue(response["ok"], "an event after a refusal")
            self.assertEqual(event["rev"], response["rev"])
            self.events.append(event)
        return response

    def ask(self, method: str, params: dict | None = None, rid=1) -> dict:
        request = {"v": 1, "id": rid, "method": method}
        if params is not None:
            request["params"] = params
        response = self.send(json.dumps(request))
        self.assertEqual(response["id"], rid)
        return response

    def result(self, method: str, params: dict | None = None) -> dict:
        response = self.ask(method, params)
        self.assertTrue(response["ok"], response)
        schema = check.RESULT_SCHEMA.get(method)
        if schema is not None:
            self.assertEqual(check.errors(response["result"], schema), [])
            self.assertEqual(check.check_spans(response["result"]), [])
        return response["result"]

    def changed(self, method: str, params: dict | None, *topics: str) -> dict:
        """The result of a call that must raise one event with exactly these topics and move rev by one."""
        before = self.store.rev()
        seen = len(self.events)
        result = self.result(method, params)
        self.assertEqual(len(self.events), seen + 1, f"{method} raised no event")
        self.assertEqual(sorted(self.events[-1]["topics"]), sorted(topics))
        self.assertEqual(self.store.rev(), before + 1)
        return result

    def quiet(self, method: str, params: dict | None = None) -> dict:
        """The result of a call that must raise nothing and leave rev where it was."""
        before = self.store.rev()
        seen = len(self.events)
        result = self.result(method, params)
        self.assertEqual(len(self.events), seen, f"{method} raised {self.events[seen:]}")
        self.assertEqual(self.store.rev(), before)
        return result

    def put(self, *documents: dict) -> None:
        """Store articles through the development method."""
        for document in documents:
            self.result("dev.put_article", {"document": document})

    def place(self, selection: dict, place: str = "shown") -> None:
        """Store a selection through the development method: shown, pending or past."""
        self.result("dev.put_selection", {"document": selection, "as": place})

    def shelf(self) -> dict:
        return self.quiet("shelf.get", {})

    def rows(self) -> dict:
        """The shown selection's rows by article id."""
        return {row["article_id"]: row for row in self.shelf()["selection"]["rows"]}

    def state(self, article_id: str) -> dict:
        return self.quiet("article.get", {"id": article_id})["state"]

    def refusal(self, method: str, params: dict | None = None) -> dict:
        """The error of a refused call. Checks that the refusal stored nothing."""
        before = self.store.rev()
        seen = len(self.events)
        response = self.ask(method, params)
        self.assertFalse(response["ok"], response)
        self.assertEqual(self.store.rev(), before)
        self.assertEqual(len(self.events), seen)
        return response["error"]
