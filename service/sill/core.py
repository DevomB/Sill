"""Requests in, responses out: the contract's envelope and its methods.

This module does not know how a request arrived. Whoever calls `Service.call` has already
decided that the caller may be answered.
"""

from __future__ import annotations

import json
import re
import sys
import traceback

from . import CONTRACT, VERSION, settings, shelf
from .errors import ContractError

MAX_REQUEST_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 2_000_000
SMALL_RESPONSE_BYTES = 64 * 1024
SMALL = frozenset(("shelf.get", "shelf.commit", "shelf.different", "selection.get"))

MAX_ID_CHARS = 64
MAX_ID_NUMBER = 2 ** 53

_METHOD = re.compile(r"[a-z]+\.[a-z_]+")
_ENVELOPE = frozenset(("v", "id", "method", "params"))


def log(line: str) -> None:
    """One line on standard error. Never pass it anything a request carried."""
    print("sill: " + line, file=sys.stderr, flush=True)


def _refuse_constant(name):
    raise ValueError(name)


def _unique(pairs):
    made = {}
    for key, value in pairs:
        if key in made:
            raise ValueError("a key is given twice")
        made[key] = value
    return made


def parse(text: str):
    """The JSON a request holds. Refuses what two readers could read differently."""
    try:
        value = json.loads(text, parse_constant=_refuse_constant, object_pairs_hook=_unique)
        # Refuses a number too large to be one, and half of a surrogate pair.
        json.dumps(value, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise ContractError("invalid_params", "The request is not JSON that Sill reads.")
    return value


def only(params: dict, *names: str) -> None:
    """Refuse a parameter the method does not have."""
    if any(name not in names for name in params):
        raise ContractError("invalid_params", "The method has no such parameter.")


def encode(document: dict) -> str:
    return json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Service:
    def __init__(self, store, clock, profile: str, dev: bool = False):
        self.store = store
        self.clock = clock
        self.profile = profile
        self.methods = {
            "service.hello": self.hello,
            "settings.get": self.settings_get,
            "settings.set": self.settings_set,
            "shelf.get": self.shelf_get,
        }
        if dev:
            self.methods["dev.set_clock"] = self.dev_set_clock

    def call(self, text: str) -> tuple[str, dict | None]:
        """Answer one request. Returns the response and the event to raise after it, if any."""
        rid = None
        try:
            if len(text) > MAX_REQUEST_BYTES or len(text.encode("utf-8", "replace")) > MAX_REQUEST_BYTES:
                raise ContractError("too_large", "A request is at most 64 kB.")
            request = parse(text)
            if type(request) is not dict:
                raise ContractError("invalid_params", "A request is a JSON object.")
            rid = self._id(request)
            method, params = self._envelope(request)
            handler = self.methods.get(method)
            if handler is None:
                raise ContractError("unknown_method", f"No method named '{method}'.")
            result, rev, event = self.store.run(lambda: handler(params))
        except ContractError as refusal:
            return encode(self._error(rid, refusal)), None
        except Exception as error:   # a defect in Sill, never the caller's doing
            self._log_defect(error)
            return encode(self._error(rid, ContractError("internal", "Sill could not answer."))), None
        response = encode({"v": 1, "id": rid, "ok": True, "rev": rev, "result": result})
        limit = SMALL_RESPONSE_BYTES if method in SMALL else MAX_RESPONSE_BYTES
        if len(response.encode("utf-8")) > limit:
            # What the call changed is stored, so its event still goes out.
            log(f"defect: the answer to {method} is over its size limit")
            refusal = ContractError("too_large", "The answer is over the size the contract allows.")
            response = encode(self._error(rid, refusal))
        return response, event

    @staticmethod
    def _id(request: dict):
        rid = request.get("id")
        if rid is None:
            return None
        if type(rid) is str and len(rid) <= MAX_ID_CHARS:
            return rid
        if type(rid) is int and abs(rid) <= MAX_ID_NUMBER:
            return rid
        raise ContractError(
            "invalid_params", "id is null, an integer or a string of at most 64 characters.")

    @staticmethod
    def _envelope(request: dict) -> tuple[str, dict]:
        if not _ENVELOPE.issuperset(request):
            raise ContractError("invalid_params", "A request holds v, id, method and params only.")
        version = request.get("v")
        if type(version) is not int or version != CONTRACT:
            raise ContractError(
                "unsupported_version", f"This service speaks contract version {CONTRACT}.",
                {"speaks": [CONTRACT]})
        method = request.get("method")
        if type(method) is not str or len(method) > 64 or not _METHOD.fullmatch(method):
            raise ContractError("invalid_params", "method is required.")
        params = request.get("params", {})
        if type(params) is not dict:
            raise ContractError("invalid_params", "params is an object.")
        return method, params

    @staticmethod
    def _error(rid, refusal: ContractError) -> dict:
        error = {"code": refusal.code, "message": refusal.message}
        if refusal.detail is not None:
            error["detail"] = refusal.detail
        return {"v": 1, "id": rid, "ok": False, "error": error}

    @staticmethod
    def _log_defect(error: Exception) -> None:
        # The kind of error and where it was raised. Not its text, which may quote what was sent.
        frames = traceback.extract_tb(error.__traceback__)
        where = " < ".join(f"{frame.name}:{frame.lineno}" for frame in reversed(frames[-4:]))
        log(f"defect: {type(error).__name__} at {where}")

    # The methods. Each runs inside one transaction and returns its result.

    def hello(self, params: dict) -> dict:
        only(params, "client", "contract")
        client, contract = params.get("client"), params.get("contract")
        if type(client) is not str or not 1 <= len(client) <= 40 or type(contract) is not int:
            raise ContractError("invalid_params", "client and contract are required.")
        if contract != CONTRACT:
            raise ContractError(
                "unsupported_version", f"This service speaks contract version {CONTRACT}.",
                {"speaks": [CONTRACT]})
        return {"contract": CONTRACT, "service": VERSION, "profile": self.profile}

    def settings_get(self, params: dict) -> dict:
        only(params)
        return settings.read(self.store)

    def settings_set(self, params: dict) -> dict:
        only(params, "changes")
        before = settings.read(self.store)
        after = settings.changed(before, params.get("changes"))
        if after == before:
            return before
        settings.write(self.store, after, self.clock.stamp())
        self.store.touch("settings")
        if (after["updates"]["paused"] != before["updates"]["paused"]
                or after["advanced"]["call_limit"] != before["advanced"]["call_limit"]):
            self.store.touch("status")
        if (after["general"]["start_at_login"] != before["general"]["start_at_login"]
                or after["interests"]["topics"] != before["interests"]["topics"]):
            # The first-launch block shows both.
            self.store.touch("shelf")
        return after

    def shelf_get(self, params: dict) -> dict:
        only(params)
        return shelf.document(self.store, self.clock, settings.read(self.store))

    def dev_set_clock(self, params: dict) -> dict:
        only(params, "now")
        if "now" not in params:
            raise ContractError("invalid_params", "now is required: a time, or null for the real clock.")
        try:
            self.clock.set(params["now"])
        except ValueError:
            raise ContractError("invalid_params", "now is a time, or null for the real clock.")
        return {}
