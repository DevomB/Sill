"""The session bus: the one module that knows the desktop.

It decides who may be answered, hands the request string to `core.Service`, and sends the
response and the change signal. It reads nothing in a request.
"""

from __future__ import annotations

import os
import signal
import sqlite3

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
gi.require_version("GLibUnix", "2.0")
from gi.repository import Gio, GLib, GLibUnix  # noqa: E402

from . import config, core  # noqa: E402
from .clock import Clock  # noqa: E402
from .errors import (  # noqa: E402
    EXIT_BUS, EXIT_OK, EXIT_RUNNING, EXIT_STORE, EXIT_USAGE, ContractError, StartupError,
)
from .store import Store  # noqa: E402

ACCESS_DENIED = "org.freedesktop.DBus.Error.AccessDenied"

# The D-Bus framing around a request string: its length, its end and the alignment.
_FRAMING_BYTES = 16
_BUS_TIMEOUT_MS = 1000
_KNOWN_CALLERS = 64
PUMP_MS = 10
SWEEP_SECONDS = 3600 # how often a running service looks for articles that have expired
SCHEDULER_MS = 60_000 # how often the service checks whether a scheduled update is due


def introspection() -> str:
    return (
        f"<node><interface name='{config.interface()}'>"
        "<method name='Call'>"
        "<arg type='s' name='request' direction='in'/>"
        "<arg type='s' name='response' direction='out'/>"
        "</method>"
        "<signal name='Changed'><arg type='t' name='rev'/><arg type='s' name='event'/></signal>"
        "</interface></node>"
    )


class Gate:
    """Answers one question: is this bus connection the user's own?

    The bus daemon says which user a connection belongs to. A caller is let in only when the
    daemon names this process's own user. An error or any other answer keeps it out.

    An answer is remembered, since a unique name is never given to a second connection. A question
    that failed is not an answer: that one call is refused and the daemon is asked again on the next.
    """

    def __init__(self, ask_daemon, own_uid: int):
        self._ask = ask_daemon      # unique name -> uid, or raises
        self._own = own_uid
        self._known: dict[str, bool] = {}

    def admits(self, sender) -> bool:
        if not sender:
            return False
        known = self._known.get(sender)
        if known is None:
            try:
                uid = self._ask(sender)
            except Exception:
                return False
            known = type(uid) is int and uid == self._own
            if len(self._known) >= _KNOWN_CALLERS:
                self._known.clear()
            self._known[sender] = known
        return known


class Endpoint:
    """The object on the bus. `handle` is the whole path from a D-Bus call to its reply."""

    def __init__(self, conn, service: core.Service, gate: Gate):
        self.conn = conn
        self.service = service
        self.gate = gate

    def handle(self, _conn, sender, _path, _iface, _method, params, invocation) -> None:
        if not self.gate.admits(sender):
            invocation.return_dbus_error(ACCESS_DENIED, "This service answers its own user only.")
            return
        if params.get_size() > core.MAX_REQUEST_BYTES + _FRAMING_BYTES:
            # Answered without copying the string out of the message.
            response, event = core.encode(core.Service._error(
                None, ContractError("too_large", "A request is at most 64 kB."))), None
        else:
            response, event = self.service.call(params.get_child_value(0).get_string())
        invocation.return_value(GLib.Variant("(s)", (response,)))
        self.announce(event)

    def announce(self, event: dict | None) -> None:
        """Raise `Changed` for an event, if there is one."""
        if event is not None:
            self.conn.emit_signal(
                None, config.object_path(), config.interface(), "Changed",
                GLib.Variant("(ts)", (event["rev"], core.encode(event))))

    def pump(self) -> bool:
        """Hand the update worker its next store step, then announce anything that changed."""
        try:
            for rev, event in self.service.pump():
                if event is not None:
                    self.conn.emit_signal(
                        None, config.object_path(), config.interface(), "Changed",
                        GLib.Variant("(ts)", (rev, core.encode(event))))
        except Exception as error: # a step defect is logged; the pump goes on
            core.Service._log_defect(error)
        return GLib.SOURCE_CONTINUE

    def sweep(self) -> bool:
        """The hourly look for articles that have expired. A failure is logged and the timer goes on."""
        try:
            self.announce(self.service.sweep())
        except Exception as error:
            core.Service._log_defect(error)
        return GLib.SOURCE_CONTINUE

    def schedule(self) -> bool:
        """Start a scheduled update when one is due. A failure is logged and the timer goes on."""
        try:
            _action, event = self.service.scheduler_run()
            self.announce(event)
        except Exception as error:
            core.Service._log_defect(error)
        return GLib.SOURCE_CONTINUE


def stop_updater(service) -> bool:
    """Ask a running update pass to unwind and join its worker; safe when none is running."""
    stop_pass = getattr(getattr(service, "updater", None), "stop", None)
    if not callable(stop_pass):
        return True
    try:
        return bool(stop_pass())
    except Exception as error:
        core.Service._log_defect(error)
        return False


def _daemon_updater(store, clock) -> "pipeline.Pipeline":
    """The live update pipeline: verified feeds, bounded fetch, bounded request log, model writing."""
    from . import inference, pipeline

    # Pipeline's default guard is a real memory.Guard built from memory.limit_mb()
    # (SILL_MEMORY_SOFT_MB override), so the live daemon samples its own PSS and sheds work.
    return pipeline.Pipeline(store, clock, ranker=pipeline.LocalRanker(),
                             client=inference.Inference(), start_thread=True)

def _daemon_call(conn, method: str, argument: str, reply: str):
    return conn.call_sync(
        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", method,
        GLib.Variant("(s)", (argument,)), GLib.VariantType(reply),
        Gio.DBusCallFlags.NONE, _BUS_TIMEOUT_MS, None).unpack()[0]


def serve(dev: bool, environ=os.environ) -> int:
    """Run the service until it is told to stop. Returns the exit status."""
    profile = config.profile(environ)
    if dev and not profile:
        raise StartupError(EXIT_USAGE, "refused: --dev needs a profile in SILL_PROFILE.")
    clock = Clock()
    if dev and environ.get("SILL_DEV_NOW"):
        try:
            clock.set(environ["SILL_DEV_NOW"])
        except ValueError:
            raise StartupError(EXIT_USAGE, "refused: SILL_DEV_NOW is not a time.")
    name = config.bus_name(profile)

    try:
        conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        raise StartupError(EXIT_BUS, "refused: no session bus.")
    conn.set_exit_on_close(False)
    try:
        if _daemon_call(conn, "NameHasOwner", name, "(b)"):
            # Before the store is touched: the running service owns it.
            raise StartupError(EXIT_RUNNING, "refused: a Sill service is already running for this profile.")
    except GLib.Error:
        raise StartupError(EXIT_BUS, "refused: the session bus did not answer.")

    directory = config.data_dir(profile, environ)
    config.prepare_data_dir(directory)
    store = Store(directory, clock.stamp())

    loop = GLib.MainLoop()
    outcome = {"status": EXIT_OK}

    def stop(status: int) -> bool:
        outcome["status"] = status
        loop.quit()
        return GLib.SOURCE_REMOVE

    service = core.Service(store, clock, profile, dev=dev)
    # The daemon runs updates on its own worker thread; the GLib pump below hands it the
    # store steps it may not run itself. Tests inject their own offline updater instead.
    service.set_updater(_daemon_updater(store, clock))
    try:
        # Before the name is asked for: no client is told of what expired while Sill was not running.
        service.sweep()
    except sqlite3.Error:
        store.close()
        raise StartupError(EXIT_STORE, "refused: the store cannot be read.")
    gate = Gate(lambda sender: _daemon_call(conn, "GetConnectionUnixUser", sender, "(u)"), os.getuid())
    endpoint = Endpoint(conn, service, gate)
    node = Gio.DBusNodeInfo.new_for_xml(introspection())
    # Not `register_object`: PyGObject 3.56 leaks about 1.6 kB on each call it delivers.
    registration = conn.register_object_with_closures2(
        config.object_path(), node.interfaces[0], endpoint.handle, None, None)

    def acquired(_conn, _name):
        core.log(f"ready as {name}" + (" (dev)" if dev else ""))

    def lost(_conn, _name):
        core.log("stopping: the bus name is held by another service or the bus is gone")
        stop(EXIT_RUNNING if not conn.is_closed() else EXIT_BUS)

    # The name is asked for only now, with the store open and migrated: a client that sees
    # the name can call at once.
    owner = Gio.bus_own_name_on_connection(
        conn, name, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, acquired, lost)
    conn.connect("closed", lambda *_: stop(EXIT_BUS))
    for number in (signal.SIGTERM, signal.SIGINT):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, number, stop, EXIT_OK)
    GLib.timeout_add_seconds(SWEEP_SECONDS, endpoint.sweep)
    GLib.timeout_add(PUMP_MS, endpoint.pump)
    GLib.timeout_add(SCHEDULER_MS, endpoint.schedule)

    try:
        loop.run()
    finally:
        # A pass may be running on the update worker thread: ask it to unwind and join it
        # before the store closes so no worker outlives its store (A30 lifecycle).
        stop_updater(service)
        if not conn.is_closed():
            conn.unregister_object(registration)
            Gio.bus_unown_name(owner)
            try:
                conn.flush_sync(None)
            except GLib.Error:
                pass
        store.close()
    return outcome["status"]
