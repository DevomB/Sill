"""The update pipeline: source candidates -> stored `fetched` articles -> the model ranker.

`update.request` answers at once and the work runs on a worker thread. The store is used from
one thread at a time (SQLite and `Store.run` are not safe for concurrent use), so the worker
never touches it: each step that reads or writes the store is handed back to the service
thread with `run_step` (the D-Bus main loop calls it repeatedly while an update runs, and the
worker waits for the answer). The worker holds no lock while a step runs.

One pass:
1. `ingest.Ingester.run` reads the verified feeds and fetches/extracts each new article, with
   the bounded fetcher and the replaceable full-text provider. Block pages are never stored;
   each article is stored as `fetched` and kept/hidden/read records are untouched.
2. Every external request is appended to the bounded `requests` log in the store.
3. The model-side `ranker.select` is called with the new article ids; it is the model code's
   entry point (see `Ranker`). Without one, nothing is invented and no selection is written.
4. `checked_at` and, on an early stop, `failed_update_at` are recorded in the store.

States `shelf.status` reads from here: `updating` (running), `offline` (the probe), the two
check stamps, and the state `updating`/`update_failed` derived from them.
"""

from __future__ import annotations

import json
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import articles, ingest, ledger, memory, models, ranker, selections, settings as settings_module, writer
from .errors import ContractError
from .http import Fetcher, HttpResponse

STATE_KEY = "update"
MAX_RECORDED_REQUESTS = 200
WRITE_WORKERS = 5

class _Offline(Exception):
    """The connection was found gone mid-pass."""

class _Stopped(Exception):
    """The service is stopping; the pass must unwind without touching the store."""

class _MemoryShed(Exception):
    """The service is past its soft memory threshold; the pass sheds its work."""

_DEFAULT_GUARD = object()

class OfflineProbe:
    """Whether Sill has a working connection. Injected; the default never reaches the network."""

    def __init__(self, offline: bool = False) -> None:
        self._offline = offline

    def is_offline(self) -> bool:
        return self._offline

    def set_offline(self, value: bool) -> None:
        self._offline = value

class Ranker:
    """Boundary the model side implements: pick a selection without spending a model call."""

    needs_model_calls = False

    def select(self, store, now: str, candidates: list[str], current: dict):
        return None

class LocalRanker(Ranker):
    """The production boundary: local ranking over new and saved-unread full articles."""

    needs_model_calls = True

    def select(self, store, now: str, candidates: list[str], current: dict,
               exclude: set[str] | None = None):
        ids = list(candidates)
        seen = set(ids) | set(exclude or ())
        shown_id = selections.shown(store)
        pending_id = selections.pending(store)
        rows = store.db.execute(
            "select article.id from article where seen_at is null and access = 'full'"
            " and kind in ('news', 'primer')"
            " and not exists (select 1 from hidden where hidden.article_id = article.id)"
            " and not exists (select 1 from selection_item"
            " where selection_item.article_n = article.n"
            " and selection_item.selection_id in (?, ?))",
            (shown_id, pending_id)).fetchall()
        for row in rows:
            if row["id"] not in seen:
                ids.append(row["id"])
                seen.add(row["id"])
        return ranker.choose(store, now, ids, current, exclude=exclude)

@dataclass
class UpdateOutcome:
    fetched: list[str] = field(default_factory=list)
    partial: list[str] = field(default_factory=list)
    unavailable: list[tuple[str, str]] = field(default_factory=list)
    failed: bool = False
    reason: str | None = None
    requests: list[dict] = field(default_factory=list)
    selection: str | None = None
    calls_before: int | None = None

@dataclass
class _State:
    running: bool = False
    checked_at: str | None = None
    last_report: dict | None = None

class Pipeline:
    """One per service. `request()` starts a pass; `run_step()` and `drain_events()` are called by
    the service thread (D-Bus main loop / tests)."""

    def __init__(self, store, clock, *, fetcher: Fetcher | None = None,
                 retriever=None, ranker: Ranker | None = None,
                 offline_probe: OfflineProbe | None = None, start_thread: bool = True,
                 sources=None, recorder=None, client=None, guard= _DEFAULT_GUARD,
                 ingest_budget: float | None = None, ingest_workers: int | None = None) -> None:
        self.store = store
        self.clock = clock
        self.sources = sources
        self.fetcher = fetcher or Fetcher()
        self.retriever = retriever
        self.ranker = ranker or Ranker()
        self.client = client
        if guard is _DEFAULT_GUARD:
            guard = memory.Guard(soft_mb=memory.limit_mb() or None)
        self.guard = guard
        self.offline_probe = offline_probe or OfflineProbe()
        self.recorder = recorder
        self._ingest_budget = ingest_budget
        self._ingest_workers = ingest_workers
        self._start_thread = start_thread
        self._lock = threading.Lock()
        self._state = _State()
        self._jobs: queue.Queue = queue.Queue()
        self._events: list[dict] = []
        self._worker: threading.Thread | None = None
        self.last_outcome: UpdateOutcome | None = None
        self._checking = False
        self._offline_seen = False
        self._stopped = threading.Event()
        self._preparing = False
        self._prep_pending = False
        self._prep_worker: threading.Thread | None = None

    @property
    def running(self) -> bool:
        with self._lock:
            return self._state.running

    @property
    def preparing(self) -> bool:
        with self._lock:
            return self._preparing

    @property
    def offline(self) -> bool:
        """The offline view the service publishes: the probe's, except while a running pass
        has found the connection gone or is checking it."""
        with self._lock:
            checking = self._checking
            gone = self._offline_seen
        if checking and not self._start_thread:
            return False
        if gone:
            return True
        return self.offline_probe.is_offline()

    def state(self) -> _State:
        with self._lock:
            return self._state

    # -- service thread -------------------------------------------------------------------

    def request(self) -> dict:
        """`update.request`: refuse when already running, offline, or at the call limit."""
        with self._lock:
            if self._stopped.is_set():
                raise ContractError("offline", "Sill is shutting down.")
            if self._state.running or self._preparing:
                raise ContractError("busy", "An update is already running.")
            if self.offline_probe.is_offline():
                raise ContractError("offline", "Sill is offline.")
            current = settings_module.read(self.store)
            used = ledger.used(self.store, self.clock.local_day())
            if used >= current["advanced"]["call_limit"]:
                raise ContractError("limit_reached", "Today's call limit is reached.")
            self._state.running = True
            self._checking = True
            self._offline_seen = False
        if getattr(self.store, "_topics", None) is not None:
            self.store.touch("status")
        if self._start_thread:
            self._worker = threading.Thread(target=self._work, name="sill-update", daemon=True)
            self._worker.start()
        return {}

    def run_step(self, timeout: float = 0.05) -> bool:
        """Run one store step the worker is waiting for, if any. Returns True when one ran."""
        if self._stopped.is_set():
            return False
        try:
            job = self._jobs.get(timeout=timeout)
        except queue.Empty:
            return False
        func, reply = job
        try:
            reply.put(("ok", func()))
        except BaseException as error:  # the worker decides what a failed step means
            reply.put(("error", error))
        return True

    def drain_events(self) -> list[tuple[int, dict]]:
        """(rev, event) pairs raised by steps since the last call."""
        with self._lock:
            events, self._events = self._events, []
        return events

    def join(self, timeout: float | None = 10.0) -> None:
        """Wait for the worker while serving its steps (tests without the main loop)."""
        import time
        deadline = time.monotonic() + timeout if timeout is not None else None
        while self.running and (deadline is None or time.monotonic() < deadline):
            if not self.run_step(0.01):
                time.sleep(0.005)
        worker = self._worker
        if worker is not None:
            worker.join(timeout)
            if not worker.is_alive():
                self._worker = None

    def prepare_request(self) -> bool:
        """Start preparing the shown selection's waiting rows in the background.

        Called after Refresh or models.check without blocking the D-Bus reply. One worker at a
        time; requests that arrive while it runs make it look at the shown selection again.
        """
        with self._lock:
            if self._stopped.is_set():
                return False
            if self._preparing:
                self._prep_pending = True
                return True
            if self._state.running or not self._start_thread:
                return False
            if not isinstance(self.ranker, LocalRanker) or self.client is None:
                return False
            self._preparing = True
            self._prep_pending = False
            self._prep_worker = threading.Thread(
                target=self._work_prepare, name="sill-prepare", daemon=True)
            worker = self._prep_worker
        worker.start()
        return True

    def stop(self, timeout: float | None = 10.0) -> bool:
        """Ask a running pass to unwind and join its worker before the store closes.

        Returns True when no worker thread remains. The worker wakes from any
        service-step wait within one poll interval and never touches the store
        again after the stop flag is set.
        """
        self._stopped.set()
        with self._lock:
            worker = self._worker
            prep_worker = self._prep_worker
        for thread in (worker, prep_worker):
            if thread is not None:
                thread.join(timeout)
        alive = (worker is not None and worker.is_alive()) or (
            prep_worker is not None and prep_worker.is_alive())
        with self._lock:
            if not alive:
                self._worker = None
                self._state.running = False
                self._checking = False
                self._prep_worker = None
                self._preparing = False
        return not alive

    def run_blocking(self) -> None:
        """Run the pass on this thread; each store step runs at once (single-threaded services)."""
        self._work()

    # -- worker thread --------------------------------------------------------------------

    def _queue(self, func):
        """Hand `func` to the service thread; the reply comes back as a one-item queue."""
        if self._stopped.is_set():
            raise _Stopped()
        reply: queue.Queue = queue.Queue(maxsize=1)
        self._jobs.put((func, reply))
        return reply

    def _answer(self, reply):
        while True:
            try:
                status, value = reply.get(timeout=0.05)
                break
            except queue.Empty:
                if self._stopped.is_set():
                    raise _Stopped()
        if status == "error":
            raise value
        return value

    def _call(self, func):
        """Run `func` in a store transaction on the service thread and wait for its result."""
        if self._stopped.is_set():
            raise _Stopped()
        if not self._start_thread:
            # Single-threaded service: the pass runs in place on the calling thread.
            return func()
        return self._answer(self._queue(func))

    def _step(self, func):
        """A store transaction on the service thread; its change event goes to the service."""
        return self._call(lambda: self._run_transaction(func))

    def _run_transaction(self, func):
        result, _rev, event = self.store.run(func)
        if event is not None:
            with self._lock:
                self._events.append((_rev, event))
        return result

    def _work(self) -> None:
        outcome = UpdateOutcome()
        stopped = False
        try:
            outcome = self._run_worker()
        except _Stopped:
            stopped = True
            outcome.failed, outcome.reason = True, "stopped"
        except _MemoryShed:
            outcome.failed, outcome.reason = True, "memory_shed"
        except _Offline as error:
            outcome.failed, outcome.reason = True, "offline"
            with self._lock:
                self._offline_seen = True
            outcome.requests = list(getattr(self.fetcher, "record", []))
        except Exception as error: # an update never crashes the service; status says it failed
            outcome.failed = True
            outcome.reason = outcome.reason or type(error).__name__
            outcome.requests = list(getattr(self.fetcher, "record", []))
        self.last_outcome = outcome
        if outcome.reason == "memory_shed":
            def mark_shed():
                now = self.clock.stamp()
                with self._lock:
                    self._state.checked_at = now
                    self._checking = False
                self.store.keep("checked_at", now)
                self.store.keep("failed_update_at", now)
                self.store.touch("status")
            try:
                if self._start_thread:
                    self._call(lambda: self._run_transaction(mark_shed))
                else:
                    mark_shed()
            except Exception:
                pass
        elif not stopped:
            with self._lock:
                self._state.last_report = {
                    "fetched": len(outcome.fetched), "partial": len(outcome.partial),
                    "unavailable": len(outcome.unavailable), "failed": outcome.failed,
                    "reason": outcome.reason, "selection": outcome.selection,
                }
            try:
                self._call(lambda: self._finish(outcome))
            except Exception:
                pass
        with self._lock:
            self._state.running = False
            self._checking = False

    def _finish(self, outcome: UpdateOutcome) -> None:
        """The last step: the update's end time, requests log and status change, one transaction."""
        now = self.clock.stamp()
        with self._lock:
            self._state.checked_at = now
            self._state.running = False
        def write():
            with self._lock:
                self._checking = False
            if outcome.failed:
                if outcome.reason != "offline":
                    self.store.keep("failed_update_at", now)
            else:
                self.store.keep("failed_update_at", None)
            if outcome.calls_before is not None:
                used = ledger.used(self.store, self.clock.local_day())
                self.store.keep("recent_per_update", str(max(0, used - outcome.calls_before)))
            _record_requests(self.store, outcome.requests)
            self.store.touch("status")
        self._run_transaction(write)

    def _check_memory(self) -> None:
        if self.guard is not None and self.guard.over():
            raise _MemoryShed()

    def _run_worker(self) -> UpdateOutcome:
        outcome = UpdateOutcome()
        now = self.clock.stamp()
        self._check_memory()
        if self.offline:
            outcome.failed, outcome.reason = True, "offline"
            return outcome
        def begin():
            self.store.keep("checked_at", now)
            return ledger.used(self.store, self.clock.local_day())
        outcome.calls_before = self._call(begin)
        current = self._call(lambda: settings_module.read(self.store))
        if isinstance(self.ranker, LocalRanker) and self.client is not None:
            # Old shown rows finish first; retry one-off errors from the previous pass too.
            self._check_memory()
            self._prepare_shown(now, current, include_none=True)
        ingester = ingest.Ingester(self.store, self.fetcher, self.retriever, settings=current,
                                   sources=self.sources,
                                   store_call=lambda func: self._step(func) if self._start_thread else func(),
                                   budget=self._ingest_budget, workers=self._ingest_workers)
        try:
            report = ingester.run(now)
        except ingest.Offline as error:
            raise _Offline() from error
        outcome.fetched = list(report.fetched)
        outcome.partial = list(report.partial)
        outcome.unavailable = list(report.unavailable)
        outcome.requests = list(report.requests)
        if self.recorder is not None:
            self.recorder(outcome.requests)
        if (not report.fetched and not report.partial and report.feeds_failed
                and report.requests
                and all(entry.get("outcome") == "offline" for entry in report.requests)):
            outcome.failed, outcome.reason = True, "offline"
            with self._lock:
                self._offline_seen = True
        elif report.timed_out:
            outcome.failed, outcome.reason = True, "time_budget"
        elif report.feeds_failed and not report.fetched and not report.partial:
            outcome.failed, outcome.reason = True, "sources_unavailable"
        self._check_memory()
        if not outcome.failed and (report.fetched or isinstance(self.ranker, LocalRanker)):
            self._check_memory()
            def pick():
                return self.ranker.select(self.store, now, list(report.fetched), current)
            picked = self._call(pick)
            if picked is not None:
                if picked.get("rows") is not None:
                    outcome.selection = self._offer_selection(picked, now, current)
                else:
                    outcome.selection = picked.get("id")
        if isinstance(self.ranker, LocalRanker) and self.client is not None:
            # Pending shown rows are still prepared after a source timeout: the saved shelf
            # must not stay stuck in Preparing because feeds or new items were slow.
            if not outcome.failed or outcome.reason not in ("offline", "stopped", "memory_shed"):
                self._check_memory()
                self._prepare_shown(now, current)
        return outcome

    def _store_call(self):
        return lambda func: self._step(func) if self._start_thread else func()

    def _write(self, article_id: str, now: str, current: dict) -> dict:
        limit = current["advanced"]["call_limit"]
        return writer.write_article(
            self.store, self.clock, self.client, article_id, now,
            settings_doc=current, limit=limit, store_call=self._store_call(),
            purpose="write", guard=self.guard)

    def _write_many(self, article_ids: list[str], now: str, current: dict) -> list[dict]:
        """Write independent rows concurrently; store steps still run on the service thread."""
        if not article_ids:
            return []
        if len(article_ids) == 1 or not self._start_thread:
            results = []
            for article_id in article_ids:
                self._check_memory()
                results.append(self._write(article_id, now, current))
            return results
        self._check_memory()
        results: list[dict | None] = [None] * len(article_ids)
        def run(index: int, article_id: str) -> None:
            results[index] = self._write(article_id, now, current)
        pool = ThreadPoolExecutor(max_workers=min(WRITE_WORKERS, len(article_ids)),
                                  thread_name_prefix="sill-write")
        try:
            futures = [pool.submit(run, index, article_id)
                       for index, article_id in enumerate(article_ids)]
            for future in futures:
                future.result()
        finally:
            pool.shutdown(wait=True)
        return results

    def _offer_selection(self, picked: dict, now: str, current: dict) -> str | None:
        """Write every selected row, then offer the pending selection only when all are ready."""
        if self.client is None:
            return None
        chosen = []
        selected_ids = []
        failed = 0
        limit_reached = False
        rows = [row for row in picked.get("rows", []) if row.get("access") == "full"]
        results = self._write_many([row["article_id"] for row in rows], now, current)
        for row, result in zip(rows, results):
            selected_ids.append(row["article_id"])
            if result.get("status") == "ready":
                chosen.append(row)
            else:
                failed += 1
                if result.get("status") in ("limit_reached", "too_large"):
                    limit_reached = True
        if failed and not limit_reached and isinstance(self.ranker, LocalRanker):
            excluded = set(selected_ids)
            def replace():
                return self.ranker.select(self.store, now, [], current, exclude=excluded)
            replacement = self._call(replace)
            if replacement and replacement.get("rows"):
                for row in replacement["rows"]:
                    if failed <= 0:
                        break
                    selected_ids.append(row["article_id"])
                    self._check_memory()
                    result = self._write(row["article_id"], now, current)
                    if result.get("status") == "ready":
                        chosen.append(row)
                        failed -= 1
                    elif result.get("status") in ("limit_reached", "too_large"):
                        break
        chosen.sort(key=lambda row: row.get("kind") != "primer")
        def publish():
            rows = []
            for position, row in enumerate(chosen):
                stored = articles.find(self.store, row["article_id"])
                if (stored is None or stored["prepared"] != "ready" or stored["ai"] is None
                        or stored["access"] != "full"):
                    return None
                rows.append({"position": position, "article_n": stored["n"],
                             "why_code": row["why"]["code"], "why_text": row["why"]["text"],
                             "new": 0})
            if not rows:
                return None
            selections.create(self.store, picked["id"], picked.get("origin", "scheduled"),
                              picked.get("created_at", now), rows)
            selections.keep_pending(self.store, picked["id"])
            self.store.touch("status", "shelf", "library")
            return picked["id"]
        return self._step(publish)

    def _prepare_shown(self, now: str, current: dict, *, include_none: bool = False) -> int:
        """Write unprepared rows of the selection on the shelf. Returns attempts made.

        `include_none` also retries rows that failed one-off in an earlier pass; a scheduled
        update retries those once before the new selection is built.
        """
        states = ("waiting", "none") if include_none else ("waiting",)
        def prepare_ids():
            shown_id = selections.shown(self.store)
            if shown_id is None or models.summaries(self.store) == "off":
                return []
            marks = ",".join("?" for _ in states)
            return [row["id"] for row in self.store.db.execute(
                "select article.id from selection_item"
                " join article on article.n = selection_item.article_n"
                " where selection_item.selection_id = ? and article.prepared in (" + marks + ")"
                " and article.ai is null and article.access = 'full'"
                " order by selection_item.position", (shown_id, *states)).fetchall()]
        def still_wanted(article_id: str) -> bool:
            if models.summaries(self.store) == "off":
                return False
            shown_id = selections.shown(self.store)
            if shown_id is None:
                return False
            marks = ",".join("?" for _ in states)
            row = self.store.db.execute(
                "select article.prepared from selection_item"
                " join article on article.n = selection_item.article_n"
                " where selection_item.selection_id = ? and article.id = ?"
                " and article.prepared in (" + marks + ") and article.ai is null"
                " and article.access = 'full'", (shown_id, article_id, *states)).fetchone()
            return row is not None
        def mark_none(article_id: str) -> None:
            def mark():
                changed = self.store.db.execute(
                    "update article set prepared = 'none' where id = ?"
                    " and prepared != 'ready' and ai is null", (article_id,)).rowcount > 0
                if changed and getattr(self.store, "_topics", None) is not None:
                    self.store.touch("status", "shelf", "library", "article:" + article_id)
                return changed
            self._step(mark)
        pending_ids = []
        for article_id in self._call(prepare_ids):
            self._check_memory()
            if self._call(lambda aid=article_id: still_wanted(aid)):
                pending_ids.append(article_id)
        if not pending_ids:
            return 0
        results = self._write_many(pending_ids, now, current)
        for article_id, result in zip(pending_ids, results):
            if result.get("status") == "too_large":
                mark_none(article_id)
        return len(results)

    def _work_prepare(self) -> None:
        """Worker for preparing the shown selection without running a full update."""
        try:
            while True:
                with self._lock:
                    self._prep_pending = False
                self._check_memory()
                if not self.offline:
                    current = self._call(lambda: settings_module.read(self.store))
                    def allowed():
                        return (models.summaries(self.store) != "off"
                                and ledger.used(self.store, self.clock.local_day())
                                < current["advanced"]["call_limit"])
                    if self._call(allowed):
                        self._prepare_shown(self.clock.stamp(), current, include_none=True)
                with self._lock:
                    if not self._prep_pending:
                        break
        except (_Stopped, _MemoryShed):
            pass
        except Exception:
            pass
        finally:
            with self._lock:
                self._preparing = False
                self._prep_worker = None

def _record_requests(store, entries: list[dict]) -> None:
    existing = store.note("requests")
    log = json.loads(existing) if existing else []
    log.extend(entries)
    store.keep("requests", json.dumps(log[-MAX_RECORDED_REQUESTS:], separators=(",", ":")))
    store.touch("status")
def status_fields(store, updater: Pipeline | None) -> dict:
    """The r13 status fields an update owns."""
    state = updater.state() if updater is not None else _State()
    offline = updater.offline if updater is not None else False
    return {"updating": state.running, "offline": offline,
            "checked_at": store.note("checked_at"),
            "failed_update_at": store.note("failed_update_at")}

