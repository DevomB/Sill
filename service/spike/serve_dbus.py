"""Transport A: session D-Bus through Gio (PyGObject).

One method carries the JSON envelope and one signal announces changes:
  Call(s request_json) -> (s response_json)
  Changed(t rev, s event_json)
Validation equivalent to the loopback-HTTP rules in the brief: the caller's
uid, taken from the bus daemon and not from the message, must be this user.
"""
from __future__ import annotations

import json
import os
import signal
import sys

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLibUnix", "2.0")
from gi.repository import Gio, GLib, GLibUnix  # noqa: E402

import core  # noqa: E402

IFACE = core.APP_ID + ".Service1"
PATH = "/" + core.APP_ID.replace(".", "/") + "/Service"
XML = f"""
<node>
  <interface name="{IFACE}">
    <method name="Call">
      <arg type="s" name="request" direction="in"/>
      <arg type="s" name="response" direction="out"/>
    </method>
    <signal name="Changed">
      <arg type="t" name="rev"/>
      <arg type="s" name="event"/>
    </signal>
  </interface>
</node>
"""
MAX_REQUEST_BYTES = 64 * 1024


class DBusService:
    def __init__(self, c: core.Core) -> None:
        self.core = c
        self.loop = GLib.MainLoop()
        self.conn: Gio.DBusConnection | None = None
        self.reg_id = 0
        self._uid_cache: dict[str, int] = {}
        self.node = Gio.DBusNodeInfo.new_for_xml(XML)
        self.owner_id = Gio.bus_own_name(
            Gio.BusType.SESSION, core.bus_name(), Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
            self._on_bus, None, self._on_lost)
        self.unsubscribe = c.subscribe(self._emit)

    def _on_bus(self, conn: Gio.DBusConnection, name: str) -> None:
        self.conn = conn
        # The older register_object override leaks about 1.6 kB per call in PyGObject 3.56
        # (measured: +8 MB per 5000 calls); this entry point stays flat.
        self.reg_id = conn.register_object_with_closures2(PATH, self.node.interfaces[0], self._on_call, None, None)
        print(f"ready dbus {core.bus_name()} {PATH}", flush=True)

    def _on_lost(self, conn: Gio.DBusConnection | None, name: str) -> None:
        print("bus name lost or unavailable", file=sys.stderr, flush=True)
        self.loop.quit()

    def _sender_uid(self, sender: str) -> int:
        if sender not in self._uid_cache:
            reply = self.conn.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                "GetConnectionUnixUser", GLib.Variant("(s)", (sender,)), GLib.VariantType("(u)"),
                Gio.DBusCallFlags.NONE, 1000, None)
            if len(self._uid_cache) > 64:
                self._uid_cache.clear()
            self._uid_cache[sender] = reply.unpack()[0]
        return self._uid_cache[sender]

    def _on_call(self, conn, sender, path, iface, method, params, invocation) -> None:
        if self._sender_uid(sender) != os.getuid():
            invocation.return_dbus_error(IFACE + ".Error.Denied", "Caller is not this user.")
            return
        (raw,) = params.unpack()
        if len(raw.encode()) > MAX_REQUEST_BYTES:
            invocation.return_dbus_error(IFACE + ".Error.TooLarge", "Request is too large.")
            return
        try:
            request = json.loads(raw)
        except ValueError:
            request = None
        response = self.core.call(request)
        invocation.return_value(GLib.Variant("(s)", (json.dumps(response, separators=(",", ":")),)))

    def _emit(self, event: dict) -> None:
        if self.conn is not None:
            self.conn.emit_signal(None, PATH, IFACE, "Changed",
                                  GLib.Variant("(ts)", (event["rev"], json.dumps(event))))

    def run(self) -> None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, self._stop)
        self.loop.run()
        self.close()

    def _stop(self) -> bool:
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def close(self) -> None:
        self.unsubscribe()
        if self.conn is not None and self.reg_id:
            self.conn.unregister_object(self.reg_id)
        Gio.bus_unown_name(self.owner_id)
        if self.conn is not None:
            self.conn.flush_sync(None)
        self.core.close()


if __name__ == "__main__":
    if "--replay" in sys.argv[1:]:
        import replay
        DBusService(replay.Replay()).run()             # answers from contract/vectors, touches no data directory
    else:
        DBusService(core.Core(core.data_dir() / "spike.sqlite3")).run()
