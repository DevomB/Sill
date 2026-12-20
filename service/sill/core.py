"""Requests in, responses out: the contract's envelope and its methods.

This module does not know how a request arrived. Whoever calls `Service.call` has already
decided that the caller may be answered.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import traceback

from . import (
    CONTRACT, VERSION, articles, autostart, export, feedback, inference, ledger, library, models,
    pipeline, reset, retention, scheduler, seed, selections, settings, shelf,
)
from .errors import ContractError

MAX_REQUEST_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 2_000_000
SMALL_RESPONSE_BYTES = 128 * 1024
SMALL = frozenset(("shelf.get", "shelf.commit", "shelf.different", "selection.get"))

MAX_ID_CHARS = 64
MAX_ID_NUMBER = 2 ** 53

_METHOD = re.compile(r"[a-z]+\.[a-z_]+")
_ID = re.compile(r"[a-z]{1,3}_[0-9a-z]{6,40}")
# A client's name: no control character and no line break, as the schema's pattern says.
_CLIENT = re.compile(r"[^\x00-\x1f\x7f-\x9f\u2028\u2029]{1,40}")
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


def need_id(params: dict, name: str) -> str:
    value = params.get(name)
    if type(value) is not str or not _ID.fullmatch(value):
        raise ContractError("invalid_params", f"{name} is required: an id.")
    return value


def flag(params: dict, name: str) -> bool | None:
    """A parameter that is true or false, or None when it is not given."""
    if name not in params:
        return None
    if type(params[name]) is not bool:
        raise ContractError("invalid_params", f"{name} is true or false.")
    return params[name]


def choice(params: dict, name: str, allowed: tuple) -> str:
    value = params.get(name)
    if type(value) is not str or value not in allowed:
        raise ContractError("invalid_params", f"{name} is one of: {', '.join(allowed)}.")
    return value


def encode(document: dict) -> str:
    return json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Service:
    def __init__(self, store, clock, profile: str, dev: bool = False, updater=None,
                 model_probe=None):
        self.store = store
        self.clock = clock
        self.profile = profile
        self.model_probe = model_probe
        # Phase 3: `update.request` runs through `pipeline.Pipeline`. Tests inject an updater
        # (a `pipeline.Pipeline`) whose fetcher/retriever/ranker answer offline; the daemon
        # worker wires the real one (see `set_updater`).
        self.updater = updater if updater is not None else pipeline.Pipeline(store, clock, start_thread=False)
        self.methods = {
            "service.hello": self.hello,
            "settings.get": self.settings_get,
            "settings.set": self.settings_set,
            "models.check": self.models_check,
            "shelf.get": self.shelf_get,
            "shelf.commit": self.shelf_commit,
            "shelf.mark_seen": self.shelf_mark_seen,
            "shelf.different": self.shelf_different,
            "selection.get": self.selection_get,
            "article.get": self.article_get,
            "article.set": self.article_set,
            "article.reading": self.article_reading,
            "feedback.add": self.feedback_add,
            "feedback.undo": self.feedback_undo,
            "library.list": self.library_list,
            "data.clear": self.data_clear,
            "data.export": self.data_export,
            "data.reset": self.data_reset,
        }
        if dev:
            self.methods["dev.update_states"] = self.dev_update_states
            self.methods["dev.set_clock"] = self.dev_set_clock
            self.methods["dev.count_call"] = self.dev_count_call
            self.methods["dev.sweep"] = self.dev_sweep
            self.methods["dev.put_article"] = lambda params: seed.put_article(self, params)
            self.methods["dev.put_selection"] = lambda params: seed.put_selection(self, params)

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
            result, rev, event = self._run(lambda: handler(params))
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

    def _run(self, work):
        """One transaction, then whatever tidying of the files it asked for."""
        outcome = self.store.run(work)
        try:
            self.store.tidy()
        except sqlite3.Error as error:   # what was asked is stored; only the files are larger than need be
            self._log_defect(error)
        return outcome

    def set_updater(self, updater) -> None:
        """Install the update pipeline (model side or tests), or None to refuse the method."""
        self.updater = updater
        if updater is None:
            self.methods.pop("update.request", None)
        else:
            self.methods["update.request"] = self.update_request

    def update_request(self, params: dict) -> dict:
        only(params)
        result = self.updater.request()
        if not self.updater._start_thread:
            # No worker thread for this service (tests, embedded use): run the pass in place.
            self.updater.run_blocking()
        return result

    def _probe_models(self):
        """Check the configured model endpoint/key without a model call."""
        if self.model_probe is not None:
            return self.model_probe()
        return inference.Inference().check()

    def _prepare_models(self) -> None:
        """Let the pipeline prepare shown waiting rows now that new work is queued."""
        prepare = getattr(self.updater, "prepare_request", None)
        if callable(prepare):
            try:
                prepare()
            except Exception as error:
                self._log_defect(error)

    def models_check(self, params: dict) -> dict:
        only(params)
        result = models.check(self.store, self.clock, self._probe_models)
        self._prepare_models()
        return result

    def scheduler_run(self) -> tuple[str, dict | None]:
        """One scheduler tick in a transaction. Returns (action, event or None)."""
        result, _rev, event = self._run(
            lambda: scheduler.tick(self.store, self.clock, self.updater))
        if result == "started" and self.updater is not None and not self.updater._start_thread:
            # No worker thread for this service (tests, embedded use): run the pass in place.
            self.updater.run_blocking()
        return result, event

    def scheduler_tick(self) -> str:
        """One scheduler tick; the change event, if any, is raised by the daemon pump."""
        action, _event = self.scheduler_run()
        return action

    def pump(self) -> list[tuple[int, dict]]:
        """Run the update step waiting for the service thread and return pending events."""
        if self.updater is not None:
            # Serve every queued step so a worker pass keeps moving between timer ticks.
            while self.updater.run_step(0):
                pass
            return self.updater.drain_events()
        return []

    def take_events(self) -> list[dict]:
        """Events raised by background work (the update worker) since the last call."""
        return [event for _rev, event in self.pump()]

    def sweep(self) -> dict | None:
        """Remove the articles that have expired. Returns the event to raise, or None when none went."""
        return self._run(lambda: retention.sweep(self.store, self.clock))[2]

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
        if type(client) is not str or not _CLIENT.fullmatch(client) or type(contract) is not int:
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
        if after["advanced"]["call_limit"] > before["advanced"]["call_limit"]:
            self._prepare_models()
        if (after["general"]["start_at_login"] != before["general"]["start_at_login"]
                or after["interests"]["topics"] != before["interests"]["topics"]):
            # The first-launch block shows both.
            self.store.touch("shelf")
        if (self.profile == ""
                and after["general"]["start_at_login"] != before["general"]["start_at_login"]):
            # Only the installed product owns the OS autostart entry; development profiles
            # never change the live session. The setting stays saved if the OS write fails.
            try:
                if not autostart.sync(after["general"]["start_at_login"]):
                    log("autostart: login startup unchanged (service launcher absent or entry not ours)")
            except OSError as error:
                log(f"autostart: could not update login startup ({error.strerror})")
        return after

    def shelf_get(self, params: dict) -> dict:
        only(params)
        return shelf.document(self.store, self.clock, settings.read(self.store), self.updater)

    def shelf_commit(self, params: dict) -> dict:
        only(params, "selection_id", "asked")
        selection_id = need_id(params, "selection_id")
        selections.commit(self.store, selection_id, flag(params, "asked") is True, self.clock.stamp())
        self.store.touch("shelf", "status")
        return self.shelf_get({})

    def shelf_mark_seen(self, params: dict) -> dict:
        only(params, "selection_id")
        if selections.mark_seen(self.store, need_id(params, "selection_id"), self.clock.stamp()):
            self.store.touch("shelf")
        return {}

    def shelf_different(self, params: dict) -> dict:
        only(params)
        selections.different(self.store, self.clock.stamp())
        self.store.touch("shelf", "status")
        self._prepare_models()
        return self.shelf_get({})

    def selection_get(self, params: dict) -> dict:
        only(params, "id")
        document = selections.document(self.store, need_id(params, "id"))
        if document is None:
            raise ContractError("not_found", "Sill holds no such selection.")
        return document

    def article_get(self, params: dict) -> dict:
        only(params, "id")
        return articles.document(self.store, articles.need(self.store, need_id(params, "id")))

    def article_set(self, params: dict) -> dict:
        only(params, "id", "kept", "hidden")
        article_id = need_id(params, "id")
        kept, hidden = flag(params, "kept"), flag(params, "hidden")
        if kept is None and hidden is None:
            raise ContractError("invalid_params", "kept or hidden is required.")
        state, changed = articles.set_state(self.store, article_id, kept, hidden, self.clock.stamp())
        if changed:
            self.store.touch("shelf", "library", "article:" + article_id)
        return {"id": article_id, "state": state}

    def article_reading(self, params: dict) -> dict:
        only(params, "id", "opened", "reached_end")
        article_id = need_id(params, "id")
        given = [name for name in ("opened", "reached_end") if name in params]
        if not given or any(params[name] is not True for name in given):
            raise ContractError("invalid_params", "opened or reached_end is required, and each is true.")
        seen, read = articles.reading(
            self.store, article_id, "reached_end" in params, self.clock.stamp())
        if seen or read:
            self.store.touch("shelf")
        if read:
            self.store.touch("article:" + article_id)
        return {}

    def feedback_add(self, params: dict) -> dict:
        only(params, "article_id", "direction", "scope", "detail")
        article_id = need_id(params, "article_id")
        direction = choice(params, "direction", feedback.DIRECTIONS)
        scope = choice(params, "scope", feedback.SCOPES)
        detail = None
        if direction == "less" and scope == "difficulty":
            detail = choice(params, "detail", feedback.DETAILS)
        elif "detail" in params:
            raise ContractError("invalid_params", "detail goes with less and difficulty only.")
        result, added = feedback.add(self.store, article_id, direction, scope, detail, self.clock.stamp())
        if added:
            self.store.touch("settings", "shelf")
        return result

    def feedback_undo(self, params: dict) -> dict:
        only(params, "feedback_id")
        if feedback.undo(self.store, need_id(params, "feedback_id"), self.clock.stamp()):
            self.store.touch("settings", "shelf")
        return {}

    def library_list(self, params: dict) -> dict:
        only(params, "view", "query", "limit", "cursor")
        view = choice(params, "view", ("kept", "all"))
        limit = params.get("limit")
        if type(limit) is not int or not 1 <= limit <= library.MAX_LIMIT:
            raise ContractError("invalid_params", "limit is required: 1 to 100.")
        return library.listing(self.store, view, params.get("query"), limit, params.get("cursor"))

    def data_clear(self, params: dict) -> dict:
        only(params)
        removed, remaining = retention.clear(self.store)
        return {"removed": removed, "remaining": remaining}

    def data_export(self, params: dict) -> dict:
        only(params, "directory")
        return {"path": export.write(self.store, self.clock, params.get("directory"))}

    def data_reset(self, params: dict) -> dict:
        only(params, "scope", "confirm", "directory")
        scope = choice(params, "scope", ("learning", "everything"))
        if params.get("confirm") != scope:
            raise ContractError("invalid_params", "confirm repeats the scope.")
        if scope == "learning":
            if "directory" in params:
                raise ContractError("invalid_params", "directory goes with everything only.")
            reset.learning(self.store, self.clock.stamp())
            return {"export": None}
        # The export comes first. If it cannot be written, nothing is removed.
        path = export.write(self.store, self.clock, params.get("directory"))
        try:
            reset.everything(self.store, self.clock.stamp())
        except BaseException:
            try:
                os.unlink(path)     # nothing was removed, so the export is of no reset
            except OSError:
                pass
            raise
        return {"export": path}

    def dev_count_call(self, params: dict) -> dict:
        """Count one model attempt, as the updater will before it launches one."""
        only(params, "role", "input_bytes")
        role = choice(params, "role", ledger.ROLES)
        size = params.get("input_bytes", 0)
        if type(size) is not int or not 0 <= size <= ledger.MAX_INPUT_BYTES:
            raise ContractError("invalid_params", "input_bytes is a whole number, zero or more.")
        limit = settings.read(self.store)["advanced"]["call_limit"]
        if ledger.reserve(self.store, self.clock, role, "dev", size, limit) is None:
            raise ContractError("limit_reached", "Today's model calls are used.")
        self.store.touch("status")
        return {"used": ledger.used(self.store, self.clock.local_day())}

    def dev_sweep(self, params: dict) -> dict:
        only(params)
        return {"expired": retention.sweep(self.store, self.clock)}

    def dev_update_states(self, params: dict) -> dict:
        """Dev only: set the offline probe, or report the update pipeline's state."""
        only(params, "offline")
        if "offline" in params:
            if not isinstance(params["offline"], bool):
                raise ContractError("invalid_params", "offline is true or false.")
            self.updater.offline_probe.set_offline(params["offline"])
            self.store.touch("status")
        return {"offline": self.updater.offline, "updating": self.updater.running}

    def dev_set_clock(self, params: dict) -> dict:
        only(params, "now")
        if "now" not in params:
            raise ContractError("invalid_params", "now is required: a time, or null for the real clock.")
        try:
            self.clock.set(params["now"])
        except ValueError:
            raise ContractError("invalid_params", "now is a time, or null for the real clock.")
        return {}
