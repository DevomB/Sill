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

    def refusal(self, method: str, params: dict | None = None) -> dict:
        """The error of a refused call. Checks that the refusal stored nothing."""
        before = self.store.rev()
        seen = len(self.events)
        response = self.ask(method, params)
        self.assertFalse(response["ok"], response)
        self.assertEqual(self.store.rev(), before)
        self.assertEqual(len(self.events), seen)
        return response["error"]
