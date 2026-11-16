"""The service on a bus: starting, the first path across a restart, and who is answered.

Every test here runs on a bus daemon it starts itself, with the socket in a temporary
directory. Nothing connects to the user's session bus: the test's own connection is opened by
address, and each service is started with an environment that holds that address and little
else.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from support import NOW, REPO, StoreCase, check, problems

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from sill import VERSION, config, core, migrations, settings  # noqa: E402
from sill.dbus_transport import ACCESS_DENIED, Endpoint, Gate  # noqa: E402
from sill.store import Store  # noqa: E402

DAEMON = shutil.which("dbus-daemon")
NAME = config.bus_name("dev-a")
PATH = config.object_path()
IFACE = config.interface()
BUS = "org.freedesktop.DBus"
BUS_PATH = "/org/freedesktop/DBus"

CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={socket}</listen>
  {auth}
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""
OWN_USER_ONLY = "<auth>EXTERNAL</auth>"
ANONYMOUS_TOO = "<auth>EXTERNAL</auth><auth>ANONYMOUS</auth><allow_anonymous/>"


class PrivateBus:
    """A bus daemon of the test's own, and one connection to it."""

    def __init__(self, auth: str = OWN_USER_ONLY):
        self._tmp = tempfile.TemporaryDirectory(prefix="sill-bus-")
        root = Path(self._tmp.name)
        self.socket = root / "bus"
        (root / "bus.conf").write_text(CONFIG.format(socket=self.socket, auth=auth))
        self.daemon = subprocess.Popen(
            [DAEMON, "--config-file", str(root / "bus.conf"), "--nofork", "--print-address=1"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            env={"PATH": os.environ.get("PATH", "/usr/bin")})
        self.address = self.daemon.stdout.readline().strip()
        if not self.address:
            self.close()
            raise RuntimeError("the private bus daemon did not start")
        self.conn = Gio.DBusConnection.new_for_address_sync(
            self.address,
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        self.conn.set_exit_on_close(False)

    def owned(self, name: str) -> bool:
        return self.conn.call_sync(
            BUS, BUS_PATH, BUS, "NameHasOwner", GLib.Variant("(s)", (name,)),
            GLib.VariantType("(b)"), Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]

    def close(self) -> None:
        conn = getattr(self, "conn", None)
        if conn is not None and not conn.is_closed():
            try:
                conn.close_sync(None)
            except GLib.Error:
                pass
        if self.daemon.poll() is None:
            self.daemon.terminate()
        self.daemon.wait(10)
        self.daemon.stdout.close()
        self._tmp.cleanup()


@unittest.skipUnless(DAEMON, "dbus-daemon is not installed")
class BusCase(unittest.TestCase):
    auth = OWN_USER_ONLY

    @classmethod
    def setUpClass(cls):
        cls.bus = PrivateBus(cls.auth)
        cls.addClassCleanup(cls.bus.close)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="sill-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.data = self.root / "data"
        self.signals = []

    # Services

    def start(self, *, dev: bool = True, profile: str = "dev-a", data: Path | None = None,
              address: str | None = None, args: tuple = (), **extra) -> subprocess.Popen:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin"),
            "PYTHONPATH": str(REPO / "service"),
            "HOME": str(self.root / "home"),
            "LC_ALL": "C.UTF-8",
            "DBUS_SESSION_BUS_ADDRESS": address or self.bus.address,
            "SILL_PROFILE": profile,
            "SILL_DATA_DIR": str(data or self.data),
        }
        env.update(extra)
        command = [sys.executable, "-m", "sill"] + (["--dev"] if dev else []) + list(args)
        # A lax umask, to show that the service does not rely on the one it is given.
        child = subprocess.Popen(command, env=env, cwd=self.root, umask=0o022, text=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(self.end, child, signal.SIGKILL)
        return child

    def ready(self, child: subprocess.Popen, name: str = NAME) -> subprocess.Popen:
        deadline = time.monotonic() + 15
        while not self.bus.owned(name):
            if child.poll() is not None:
                self.fail(f"the service ended with {child.returncode}: {child.stderr.read()}")
            if time.monotonic() > deadline:
                self.fail("the service did not take its name")
            time.sleep(0.01)
        return child

    def end(self, child: subprocess.Popen, how: int | None = signal.SIGTERM) -> tuple[int, str]:
        """Stop a service, or with `how=None` wait for it to end by itself. (status, what it logged)"""
        if child.stderr.closed:
            return child.returncode, ""
        if how is not None and child.poll() is None:
            child.send_signal(how)
        try:
            _, logged = child.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            child.kill()
            _, logged = child.communicate()
            self.fail("the service did not end")
        self.assertNotIn("Traceback", logged)
        return child.returncode, logged

    # Calls

    def raw(self, text: str, name: str = NAME, path: str = PATH, iface: str = IFACE,
            method: str = "Call") -> dict:
        reply = self.bus.conn.call_sync(
            name, path, iface, method, GLib.Variant("(s)", (text,)), GLib.VariantType("(s)"),
            Gio.DBusCallFlags.NO_AUTO_START, 10000, None)
        response = json.loads(reply.unpack()[0])
        self.assertEqual(problems(response, "envelope.json#/$defs/response"), [])
        return response

    def ask(self, method: str, params: dict | None = None, **where) -> dict:
        request = {"v": 1, "id": 1, "method": method}
        if params is not None:
            request["params"] = params
        return self.raw(json.dumps(request), **where)

    def result(self, method: str, params: dict | None = None) -> dict:
        response = self.ask(method, params)
        self.assertTrue(response["ok"], response)
        schema = check.RESULT_SCHEMA.get(method)
        if schema is not None:
            self.assertEqual(check.errors(response["result"], schema), [])
        return response["result"]

    def dbus_error(self, *args, **kwargs) -> str:
        """The name of the D-Bus error a call ends in."""
        with self.assertRaises(GLib.Error) as raised:
            self.raw(*args, **kwargs)
        return Gio.DBusError.get_remote_error(raised.exception)

    def listen(self) -> None:
        def heard(_conn, sender, path, iface, name, params):
            rev, event = params.unpack()
            self.signals.append((rev, json.loads(event)))

        number = self.bus.conn.signal_subscribe(
            None, IFACE, "Changed", PATH, None, Gio.DBusSignalFlags.NONE, heard)
        self.addCleanup(self.bus.conn.signal_unsubscribe, number)

    def hear(self, count: int) -> list:
        context = GLib.MainContext.default()
        deadline = time.monotonic() + 10
        while len(self.signals) < count and time.monotonic() < deadline:
            context.iteration(False)
            time.sleep(0.005)
        for _ in range(20):                 # anything that should not have come
            context.iteration(False)
            time.sleep(0.005)
        return self.signals

    def stored_version(self, data: Path | None = None) -> int:
        db = sqlite3.connect(f"file:{(data or self.data) / 'sill.db'}?mode=ro", uri=True)
        try:
            return db.execute("pragma user_version").fetchone()[0]
        finally:
            db.close()


class FirstPath(BusCase):
    """Checkpoint C1: hello, settings.get, settings.set with its signal, shelf.get, across a restart."""

    def test_the_first_path_across_a_restart(self):
        first = self.ready(self.start())
        # The name means ready: the store is there, at the version this build writes.
        self.assertEqual(self.stored_version(), len(migrations.STEPS))
        self.listen()

        hello = self.ask("service.hello", {"client": "shelf", "contract": 1})
        self.assertEqual(hello["result"], {"contract": 1, "service": VERSION, "profile": "dev-a"})
        self.assertEqual(hello["rev"], 0)
        self.assertEqual(self.result("settings.get"), settings.defaults())
        shelf = self.result("shelf.get")
        self.assertEqual(shelf["status"]["state"], "first_launch")
        self.assertEqual(shelf["status"]["calls"]["limit"], 40)
        self.assertIsNone(shelf["selection"])
        self.assertEqual(shelf["first_launch"]["start_at_login"], False)

        changed = self.ask("settings.set", {"changes": {
            "general": {"shelf_edge": "left"}, "advanced": {"call_limit": 12}}})
        self.assertEqual(changed["rev"], 1)
        self.assertEqual(changed["result"]["general"]["shelf_edge"], "left")
        # A change that changes nothing is not announced; the next real one is.
        same = self.ask("settings.set", {"changes": {"general": {"shelf_edge": "left"}}})
        self.assertEqual(same["rev"], 1)
        self.ask("settings.set", {"changes": {"general": {"start_at_login": True}}})
        heard = self.hear(2)
        self.assertEqual(heard, [
            (1, {"v": 1, "event": "changed", "rev": 1, "topics": ["settings", "status"]}),
            (2, {"v": 1, "event": "changed", "rev": 2, "topics": ["settings", "shelf"]}),
        ])
        for _, event in heard:
            self.assertEqual(problems(event, "envelope.json#/$defs/event"), [])
        # A refused change stores nothing and is not announced.
        refused = self.ask("settings.set", {"changes": {"updates": {"articles": 99}}})
        self.assertEqual(refused["error"]["detail"], {"invalid": ["updates.articles"]})
        before = self.result("settings.get")

        status, logged = self.end(first)
        self.assertEqual(status, 0)
        self.assertIn(f"ready as {NAME} (dev)", logged)
        self.assertFalse(self.bus.owned(NAME))
        # Private to the user, though the service was started with a lax umask.
        self.assertEqual(self.data.stat().st_mode & 0o777, 0o700)
        for path in self.data.iterdir():
            self.assertEqual(path.stat().st_mode & 0o077, 0, path.name)

        self.ready(self.start())
        again = self.ask("settings.get")
        self.assertEqual(again["rev"], 2)
        self.assertEqual(again["result"], before)
        shelf = self.result("shelf.get")
        self.assertEqual(shelf["status"]["calls"]["limit"], 12)
        self.assertEqual(shelf["first_launch"]["start_at_login"], True)
        self.assertEqual(len(self.hear(2)), 2)

    def test_an_interrupt_ends_it_cleanly_too(self):
        child = self.ready(self.start())
        self.assertEqual(self.end(child, signal.SIGINT)[0], 0)
        Store(self.data, NOW).close()


class Starting(BusCase):
    def test_a_second_service_for_the_profile_is_refused_before_it_touches_a_store(self):
        self.ready(self.start())
        self.ask("settings.set", {"changes": {"general": {"shelf_edge": "left"}}})
        other = self.root / "other"
        status, logged = self.end(self.start(data=other), None)
        self.assertEqual(status, 4)
        self.assertIn("already running", logged)
        self.assertFalse(other.exists())
        status, _ = self.end(self.start(), None)
        self.assertEqual(status, 4)
        self.assertEqual(self.ask("settings.get")["rev"], 1)

    def test_another_profile_cannot_take_a_data_directory_in_use(self):
        self.ready(self.start())
        status, logged = self.end(self.start(profile="dev-b"), None)
        self.assertEqual(status, 4)
        self.assertIn("data directory", logged)
        self.assertFalse(self.bus.owned(config.bus_name("dev-b")))
        self.assertTrue(self.ask("shelf.get")["ok"])

    def test_two_profiles_run_side_by_side(self):
        self.ready(self.start())
        self.ready(self.start(profile="dev-b", data=self.root / "b"), config.bus_name("dev-b"))
        self.ask("settings.set", {"changes": {"general": {"shelf_edge": "left"}}})
        other = self.ask("settings.get", name=config.bus_name("dev-b"))
        self.assertEqual(other["rev"], 0)
        self.assertEqual(other["result"]["general"]["shelf_edge"], "right")
        hello = self.ask("service.hello", {"client": "app", "contract": 1}, name=config.bus_name("dev-b"))
        self.assertEqual(hello["result"]["profile"], "dev-b")

    def test_what_a_start_refuses(self):
        loose = self.root / "loose"
        loose.mkdir(mode=0o755)
        later = self.root / "later"
        later.mkdir(mode=0o700)
        db = sqlite3.connect(later / "sill.db")
        db.execute("pragma user_version = 99")
        db.close()
        cases = [
            ("a development service with no profile", dict(profile=""), 2),
            ("a profile that is not a name", dict(profile="Dev A"), 2),
            ("a profile with a line break", dict(profile="dev-a\n"), 2),
            ("a clock that is not a time", dict(SILL_DEV_NOW="yesterday"), 2),
            ("an argument it does not have", dict(args=("--replay",)), 2),
            ("a relative data directory", dict(data=Path("data")), 2),
            ("a data directory others can read", dict(data=loose), 2),
            ("no bus at that address", dict(address=f"unix:path={self.root}/nothing"), 3),
            ("a store from a later version", dict(data=later), 5),
        ]
        for what, how, expected in cases:
            with self.subTest(what):
                status, logged = self.end(self.start(**how), None)
                self.assertEqual(status, expected, logged)
                self.assertNotIn("ready as", logged)
                self.assertFalse(self.bus.owned(NAME))
        self.assertFalse(self.data.exists())
        self.assertEqual(self.stored_version(later), 99)
        self.assertEqual(sorted(path.name for path in loose.iterdir()), [])

    def test_the_bus_going_away_ends_the_service(self):
        bus = PrivateBus()
        self.addCleanup(bus.close)
        child = self.start(address=bus.address)
        deadline = time.monotonic() + 15
        while not bus.owned(NAME) and time.monotonic() < deadline:
            time.sleep(0.01)
        bus.daemon.kill()
        status, logged = self.end(child, None)
        self.assertEqual(status, 3)
        Store(self.data, NOW).close()           # it let go of the store


class DevelopmentMethods(BusCase):
    def test_a_service_not_started_for_development_has_none(self):
        self.ready(self.start(dev=False, SILL_DEV_NOW="2031-03-04T12:00:00Z"))
        for method in ("dev.set_clock", "dev.put_article", "dev.put_selection", "dev.run_housekeeping"):
            response = self.ask(method, {"now": "2031-03-04T12:00:00Z"})
            self.assertEqual(response["error"]["code"], "unknown_method", method)
        # And the clock it was offered at its start is not used.
        self.assertNotEqual(self.result("shelf.get")["status"]["calls"]["day"][:4], "2031")

    def test_a_development_service_takes_its_clock_at_the_start_and_by_call(self):
        self.ready(self.start(SILL_DEV_NOW="2031-03-04T12:00:00Z"))
        self.assertEqual(self.result("shelf.get")["status"]["calls"]["day"], "2031-03-04")
        self.assertEqual(self.ask("dev.set_clock", {"now": "2032-07-08T12:00:00Z"})["result"], {})
        self.assertEqual(self.result("shelf.get")["status"]["calls"]["day"], "2032-07-08")


class WhatIsAnswered(BusCase):
    def setUp(self):
        super().setUp()
        self.ready(self.start())

    def test_the_size_of_a_request(self):
        request = '{"v":1,"id":1,"method":"service.hello","params":{"client":"a","contract":1}}'
        exact = request + " " * (core.MAX_REQUEST_BYTES - len(request))
        self.assertTrue(self.raw(exact)["ok"])
        for text in (exact + " ", "x" * 5_000_000, request + " " * 20_000_000):
            response = self.raw(text)
            self.assertEqual(response["error"]["code"], "too_large")
            self.assertIsNone(response["id"])
        self.assertTrue(self.ask("shelf.get")["ok"])

    def test_text_that_is_not_a_request(self):
        for text in ("", "not json", "[]", '{"v":1,"method":"shelf.get","method":"settings.get"}', "\u0000"):
            response = self.raw(text)
            self.assertEqual(response["error"]["code"], "invalid_params")
        self.assertEqual(self.ask("settings.get")["rev"], 0)

    def test_the_bus_refuses_what_is_not_the_one_method(self):
        for where in (dict(method="Reset"), dict(method="call"), dict(iface=IFACE + "x"),
                      dict(path=PATH + "/x"), dict(path="/")):
            with self.subTest(where):
                self.assertIn(self.dbus_error('{"v":1,"method":"shelf.get"}', **where), (
                    "org.freedesktop.DBus.Error.UnknownMethod",
                    "org.freedesktop.DBus.Error.UnknownInterface",
                    "org.freedesktop.DBus.Error.UnknownObject"))
        with self.assertRaises(GLib.Error) as raised:
            self.bus.conn.call_sync(NAME, PATH, IFACE, "Call", GLib.Variant("(i)", (1,)), None,
                                    Gio.DBusCallFlags.NO_AUTO_START, 5000, None)
        self.assertEqual(Gio.DBusError.get_remote_error(raised.exception),
                         "org.freedesktop.DBus.Error.InvalidArgs")
        self.assertTrue(self.ask("shelf.get")["ok"])

    def test_many_callers_are_each_checked_and_answered(self):
        for _ in range(80):                 # more than the service remembers at once
            conn = Gio.DBusConnection.new_for_address_sync(
                self.bus.address,
                Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
                None, None)
            conn.set_exit_on_close(False)
            reply = conn.call_sync(NAME, PATH, IFACE, "Call",
                                   GLib.Variant("(s)", ('{"v":1,"method":"shelf.get"}',)),
                                   GLib.VariantType("(s)"), Gio.DBusCallFlags.NO_AUTO_START, 5000, None)
            self.assertTrue(json.loads(reply.unpack()[0])["ok"])
            conn.close_sync(None)


# A caller the daemon cannot name. GDBus always says who it is, so this connection is made by hand.

def _pad(data: bytes, to: int) -> bytes:
    return data + b"\0" * (-len(data) % to)


def _string(text: str) -> bytes:
    raw = text.encode()
    return struct.pack("<I", len(raw)) + raw + b"\0"


def _signature(text: str) -> bytes:
    return bytes([len(text)]) + text.encode() + b"\0"


def _method_call(serial: int, destination: str, path: str, interface: str, member: str,
                 argument: str | None) -> bytes:
    fields = [(1, "o", path), (2, "s", interface), (3, "s", member), (6, "s", destination)]
    body = b""
    if argument is not None:
        fields.append((8, "g", "s"))
        body = _string(argument)
    packed = b""
    for code, kind, value in fields:
        packed = _pad(packed, 8) + bytes([code]) + _signature(kind)
        packed += _signature(value) if kind == "g" else _string(value)
    head = b"l" + bytes([1, 0, 1]) + struct.pack("<III", len(body), serial, len(packed))
    return _pad(head + packed, 8) + body


class NamelessConnection:
    ERROR = 3

    def __init__(self, path: Path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(10)
        self.sock.connect(str(path))
        self.sock.sendall(b"\0AUTH ANONYMOUS " + b"sill test".hex().encode() + b"\r\n")
        self.admitted = self._line().startswith(b"OK ")
        self.serial = 0
        self.name = None
        if self.admitted:
            self.sock.sendall(b"BEGIN\r\n")
            self.name = self.call(BUS, BUS_PATH, BUS, "Hello")["body"]

    def close(self) -> None:
        self.sock.close()

    def call(self, destination: str, path: str, interface: str, member: str,
             argument: str | None = None) -> dict:
        self.serial += 1
        self.sock.sendall(_method_call(self.serial, destination, path, interface, member, argument))
        while True:
            reply = self._message()
            if reply["reply_to"] == self.serial:
                return reply

    def _line(self) -> bytes:
        line = b""
        while not line.endswith(b"\r\n"):
            line += self._exactly(1)
        return line

    def _exactly(self, count: int) -> bytes:
        data = b""
        while len(data) < count:
            more = self.sock.recv(count - len(data))
            if not more:
                raise ConnectionError("the bus closed the connection")
            data += more
        return data

    def _message(self) -> dict:
        head = self._exactly(16)
        order = "<" if head[:1] == b"l" else ">"
        body_size, _, fields_size = struct.unpack(order + "III", head[4:])
        fields = self._exactly(fields_size + (-fields_size % 8))
        body = self._exactly(body_size)
        out = {"type": head[1], "reply_to": None, "error": None, "body": None}
        signature, at = "", 0
        while at < fields_size:
            at += -at % 8
            code, size = fields[at], fields[at + 1]
            kind = fields[at + 2:at + 2 + size].decode()
            at += 3 + size
            if kind in ("s", "o"):
                at += -at % 4
                (size,) = struct.unpack_from(order + "I", fields, at)
                value = fields[at + 4:at + 4 + size].decode()
                at += 5 + size
            elif kind == "g":
                size = fields[at]
                value = fields[at + 1:at + 1 + size].decode()
                at += 2 + size
            elif kind == "u":
                at += -at % 4
                (value,) = struct.unpack_from(order + "I", fields, at)
                at += 4
            else:
                raise AssertionError(f"a header field of type {kind}")
            if code == 4:
                out["error"] = value
            elif code == 5:
                out["reply_to"] = value
            elif code == 8:
                signature = value
        if signature.startswith("s"):
            (size,) = struct.unpack_from(order + "I", body, 0)
            out["body"] = body[4:4 + size].decode()
        return out


class ACallerTheDaemonCannotName(BusCase):
    auth = ANONYMOUS_TOO

    def test_it_is_refused_before_its_request_is_read(self):
        self.ready(self.start())
        self.listen()
        caller = NamelessConnection(self.bus.socket)
        self.addCleanup(caller.close)
        if not caller.admitted:
            self.skipTest("this bus daemon admits no connection without a user")
        # The daemon has no user for this connection, which is the case under test.
        asked = caller.call(BUS, BUS_PATH, BUS, "GetConnectionUnixUser", caller.name)
        self.assertEqual(asked["type"], NamelessConnection.ERROR)
        requests = [
            '{"v":1,"id":1,"method":"settings.set","params":{"changes":{"general":{"shelf_edge":"left"}}}}',
            '{"v":1,"id":1,"method":"settings.get"}',
            '{"v":1,"id":1,"method":"dev.set_clock","params":{"now":"2031-03-04T12:00:00Z"}}',
            "not json",
            "x" * 200_000,
        ]
        for text in requests * 2:           # the second round is answered from what the gate remembers
            reply = caller.call(NAME, PATH, IFACE, "Call", text)
            self.assertEqual(reply["type"], NamelessConnection.ERROR)
            self.assertEqual(reply["error"], ACCESS_DENIED)
            self.assertNotIn("{", reply["body"] or "")
        # Nothing was read, stored or announced, and the user's own connection is still answered.
        mine = self.ask("settings.get")
        self.assertEqual(mine["rev"], 0)
        self.assertEqual(mine["result"], settings.defaults())
        self.assertNotEqual(self.result("shelf.get")["status"]["calls"]["day"][:4], "2031")
        self.assertEqual(self.hear(0), [])


# A caller who is another user. No test can become one without root, so the daemon's answer
# is put in its place and the path from the call to the reply is the real one.

class Untouchable:
    def __getattr__(self, name):
        raise AssertionError("the request was read")


class Invocation:
    def __init__(self, log: list):
        self.log = log

    def return_dbus_error(self, name, message):
        self.log.append(("error", name, message))

    def return_value(self, value):
        self.log.append(("reply", json.loads(value.unpack()[0])))


class Connection:
    def __init__(self, log: list):
        self.log = log

    def emit_signal(self, destination, path, interface, name, value):
        rev, event = value.unpack()
        self.log.append(("signal", destination, path, interface, name, rev, json.loads(event)))


class Callers(StoreCase):
    CHANGE = '{"v":1,"id":7,"method":"settings.set","params":{"changes":{"general":{"shelf_edge":"left"}}}}'

    def endpoint(self, daemon_says) -> tuple[Endpoint, list]:
        log = []
        asked = self.asked = []

        def ask(sender):
            asked.append(sender)
            if isinstance(daemon_says, Exception):
                raise daemon_says
            return daemon_says

        return Endpoint(Connection(log), self.service, Gate(ask, os.getuid())), log

    def test_the_users_own_caller_is_answered_and_the_signal_follows_the_reply(self):
        endpoint, log = self.endpoint(os.getuid())
        endpoint.handle(None, ":1.5", PATH, IFACE, "Call", GLib.Variant("(s)", (self.CHANGE,)), Invocation(log))
        self.assertEqual([entry[0] for entry in log], ["reply", "signal"])
        self.assertEqual(log[0][1]["rev"], 1)
        self.assertEqual(log[1], ("signal", None, PATH, IFACE, "Changed", 1,
                                  {"v": 1, "event": "changed", "rev": 1, "topics": ["settings"]}))

    def test_anyone_else_gets_access_denied_and_nothing_is_read_or_stored(self):
        other = os.getuid() + 1
        answers = [other, 0 if os.getuid() else 1, -1, str(os.getuid()), float(os.getuid()), True, None,
                   [os.getuid()], GLib.Error("no such name"), RuntimeError("daemon gone"), TimeoutError()]
        for says in answers:
            with self.subTest(says=says):
                endpoint, log = self.endpoint(says)
                self.service.call = Untouchable()
                for _ in range(2):
                    endpoint.handle(None, ":1.9", PATH, IFACE, "Call", Untouchable(), Invocation(log))
                self.assertEqual(log, [("error", ACCESS_DENIED, "This service answers its own user only.")] * 2)
                self.assertEqual(self.asked, [":1.9"])
                del self.service.call
        self.assertEqual(self.store.rev(), 0)
        self.assertIsNone(self.store.db.execute("select 1 from settings").fetchone())

    def test_a_call_with_no_sender_is_refused_without_asking(self):
        for sender in (None, ""):
            endpoint, log = self.endpoint(os.getuid())
            endpoint.handle(None, sender, PATH, IFACE, "Call", Untouchable(), Invocation(log))
            self.assertEqual(log[0][:2], ("error", ACCESS_DENIED))
            self.assertEqual(self.asked, [])

    def test_each_connection_is_asked_about_once_and_one_answer_is_not_anothers(self):
        log, uids = [], {":1.1": os.getuid(), ":1.2": os.getuid() + 1}
        asked = []

        def ask(sender):
            asked.append(sender)
            return uids[sender]

        endpoint = Endpoint(Connection(log), self.service, Gate(ask, os.getuid()))
        request = GLib.Variant("(s)", ('{"v":1,"id":1,"method":"shelf.get"}',))
        for sender in (":1.1", ":1.2", ":1.1", ":1.2", ":1.1"):
            endpoint.handle(None, sender, PATH, IFACE, "Call", request, Invocation(log))
        self.assertEqual([entry[0] for entry in log], ["reply", "error", "reply", "error", "reply"])
        self.assertEqual(asked, [":1.1", ":1.2"])

    def test_what_the_gate_remembers_is_bounded_and_forgetting_asks_again(self):
        asked = []

        def ask(sender):
            asked.append(sender)
            return os.getuid() + 1

        gate = Gate(ask, os.getuid())
        for number in range(500):
            self.assertFalse(gate.admits(f":1.{number}"))
        self.assertLessEqual(len(gate._known), 64)
        self.assertFalse(gate.admits(":1.0"))
        self.assertEqual(len(asked), 501)

    def test_a_request_over_the_size_is_answered_without_being_parsed(self):
        endpoint, log = self.endpoint(os.getuid())
        self.service.call = Untouchable()
        endpoint.handle(None, ":1.5", PATH, IFACE, "Call",
                        GLib.Variant("(s)", ("x" * (core.MAX_REQUEST_BYTES + 17),)), Invocation(log))
        self.assertEqual(log, [("reply", {"v": 1, "id": None, "ok": False, "error": {
            "code": "too_large", "message": "A request is at most 64 kB."}})])


if __name__ == "__main__":
    unittest.main()
