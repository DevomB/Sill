"""A stand-in service that answers from the contract's golden vectors.

It lets a client be exercised over the real transport against documents that
are conformant by construction, before the real service exists:

  python3 serve_dbus.py --replay

service.hello answers for this process's own profile. shelf.get answers with
the shelf vector named by the current state. A test
switches state with the spike-only method spike.state {"name": "<vector name>"},
which also emits a change event, so every designed shelf state can be driven
from outside. shelf.commit moves from the pending vector to the committed one.
article.set applies kept and hidden to an in-memory copy and emits an event.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Callable

from core import profile

VECTORS = Path(__file__).resolve().parents[2] / "contract" / "vectors"
PENDING = "a written selection is waiting to be committed"
COMMITTED = "the client commits it"


class Replay:
    def __init__(self) -> None:
        self.exchanges = [ex for name in ("shelf", "article", "library", "settings", "service", "feedback", "errors")
                          for ex in json.loads((VECTORS / f"{name}.json").read_text())["exchanges"]]
        self.shelf = {ex["name"]: ex["response"]["result"] for ex in self.exchanges
                      if ex["request"]["method"] in ("shelf.get", "shelf.commit") and ex["response"]["ok"]}
        self.state = "up to date"
        self.rev = 100
        self.overrides: dict[str, dict] = {}
        self._listeners: list[Callable[[dict[str, Any]], None]] = []

    def subscribe(self, fn: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        self._listeners.append(fn)
        return lambda: self._listeners.remove(fn) if fn in self._listeners else None

    def _changed(self, topics: list[str]) -> None:
        self.rev += 1
        for fn in list(self._listeners):
            fn({"v": 1, "event": "changed", "rev": self.rev, "topics": topics})

    def _ok(self, rid: Any, result: dict) -> dict:
        return {"v": 1, "id": rid, "ok": True, "rev": self.rev, "result": result}

    def _err(self, rid: Any, code: str, message: str, **detail: Any) -> dict:
        error = {"code": code, "message": message, **({"detail": detail} if detail else {})}
        return {"v": 1, "id": rid, "ok": False, "error": error}

    def _shelf(self) -> dict:
        doc = copy.deepcopy(self.shelf[self.state])
        for row in (doc["selection"] or {}).get("rows", []):
            row["state"].update(self.overrides.get(row["article_id"], {}))
        return doc

    def call(self, request: Any) -> dict:
        if not isinstance(request, dict) or request.get("v") != 1:
            return self._err(None, "unsupported_version", "This service speaks contract version 1.", speaks=[1])
        rid, method, params = request.get("id"), request.get("method"), request.get("params", {})
        if method == "service.hello":
            client, version = params.get("client"), params.get("contract")
            if not (isinstance(client, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,39}", client)
                    and isinstance(version, int) and not isinstance(version, bool)):
                return self._err(rid, "invalid_params", "client and contract are required.")
            if version != 1:
                return self._err(rid, "unsupported_version", "This service speaks contract version 1.", speaks=[1])
            return self._ok(rid, {"contract": 1, "service": "0.0.0-replay", "profile": profile()})
        if method == "spike.state":
            if params.get("name") not in self.shelf:
                return self._err(rid, "not_found", "Known states: " + "; ".join(sorted(self.shelf)))
            self.state = params["name"]
            self.overrides.clear()
            self._changed(["shelf", "status"])
            return self._ok(rid, {"name": self.state})
        if method == "shelf.get":
            return self._ok(rid, self._shelf())
        if method == "shelf.commit":
            if self.state != PENDING or params.get("selection_id") != self.shelf[PENDING]["pending"]["selection_id"]:
                return self._err(rid, "not_pending", "That selection is not waiting to be shown.")
            self.state = COMMITTED
            self._changed(["shelf", "status"])
            return self._ok(rid, self._shelf())
        if method == "article.set":
            change = {k: params[k] for k in ("kept", "hidden") if isinstance(params.get(k), bool)}
            if not change or not isinstance(params.get("id"), str):
                return self._err(rid, "invalid_params", "id and kept or hidden are required.")
            state = self.overrides.setdefault(params["id"], {})
            state.update(change)
            if "kept" in change:
                state["kept_at"] = "2026-11-15T18:10:00Z" if change["kept"] else None
            self._changed([f"article:{params['id']}", "shelf", "library"])
            base = {"new": False, "seen": True, "read": False, "kept": False, "kept_at": None, "hidden": False}
            return self._ok(rid, {"id": params["id"], "state": {**base, **state}})
        if method == "shelf.different":
            self.overrides.clear()
        for ex in self.exchanges:                      # everything else: the vector with the same request
            if ex["request"]["method"] == method and ex["request"].get("params", {}) == params:
                resp = copy.deepcopy(ex["response"])
                resp["id"] = rid
                if resp["ok"]:
                    resp["rev"] = self.rev
                return resp
        known = method in {ex["request"]["method"] for ex in self.exchanges}
        return self._err(rid, "not_found" if known else "unknown_method",
                         "No vector has those parameters." if known else f"No method named {method!r}.")

    def close(self) -> None:
        pass
