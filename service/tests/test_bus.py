"""The service on a bus: starting, the first path and a filled store across a restart, what expires,
Clear, the export and both resets, the daily call count, and who is answered.

Every test here runs on a bus daemon it starts itself, with the socket in a temporary
directory. Nothing connects to the user's session bus: the test's own connection is opened by
address, and each service is started with an environment that holds that address and little
else.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import signal
import socket
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import timedelta
from pathlib import Path

from support import NOW, REPO, StoreCase, article, check, problems, selection_of

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from sill import VERSION, config, core, migrations, settings  # noqa: E402
from sill.clock import format_time, parse_time  # noqa: E402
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
              address: str | None = None, args: tuple = (), launch: tuple = ("-m", "sill"),
              **extra) -> subprocess.Popen:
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
        command = [sys.executable, *launch] + (["--dev"] if dev else []) + list(args)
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


class LiveUpdate(BusCase):
    def test_update_request_is_answered_by_the_daemon_and_offline_is_refused(self):
        # The daemon registers `update.request` and runs the pipeline on a worker thread fed by
        # the GLib pump; the offline probe refuses before any work. This test makes no network
        # request: it only asks while the probe is offline.
        self.ready(self.start(SILL_DEV_NOW=NOW))
        self.assertEqual(self.result("dev.update_states", {"offline": True})["offline"], True)
        status = self.result("shelf.get")["status"]
        self.assertTrue(status["offline"])
        refused = self.ask("update.request", {})
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["error"]["code"], "offline")
        self.assertEqual(self.result("shelf.get")["status"]["updating"], False)
        self.assertEqual(self.result("dev.update_states", {"offline": False})["offline"], False)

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
        for method in ("dev.set_clock", "dev.put_article", "dev.put_selection", "dev.count_call", "dev.sweep",
                       "dev.run_housekeeping"):
            response = self.ask(method, {"now": "2031-03-04T12:00:00Z"})
            self.assertEqual(response["error"]["code"], "unknown_method", method)
        # And the clock it was offered at its start is not used.
        self.assertNotEqual(self.result("shelf.get")["status"]["calls"]["day"][:4], "2031")

    def test_a_development_service_takes_its_clock_at_the_start_and_by_call(self):
        self.ready(self.start(SILL_DEV_NOW="2031-03-04T12:00:00Z"))
        self.assertEqual(self.result("shelf.get")["status"]["calls"]["day"], "2031-03-04")
        self.assertEqual(self.ask("dev.set_clock", {"now": "2032-07-08T12:00:00Z"})["result"], {})
        self.assertEqual(self.result("shelf.get")["status"]["calls"]["day"], "2032-07-08")


def a(n: int) -> str:
    return f"a_test{n:04d}"


def later(days: int = 0, hours: int = 0) -> str:
    """A time counted from the harness's NOW."""
    return format_time(parse_time(NOW) + timedelta(days=days, hours=hours))


S1 = "s_test000001"
# What `python3 -m sill` runs, with one number changed before it starts.
A_LOOK_EACH_SECOND = ("import sys; from sill import __main__, dbus_transport; "
                      "dbus_transport.SWEEP_SECONDS = 1; sys.exit(__main__.main(sys.argv[1:]))")


class Filled(BusCase):
    """Checkpoints C2 and C3: a development service on a fixed clock, with a client that listens."""

    def setUp(self):
        super().setUp()
        self.rev = 0        # the revision the service should be at
        self.told = []      # every signal it should have sent, in order
        self.listen()

    def serve(self, now: str = NOW, **extra) -> None:
        """Start the service at this time, and greet it: its revision is the one it stopped at."""
        self.child = self.ready(self.start(SILL_DEV_NOW=now, **extra))
        self.call("service.hello", {"client": "app", "contract": 1})

    def stop(self) -> None:
        status, logged = self.end(self.child)
        self.assertEqual(status, 0, logged)

    def call(self, method: str, params: dict | None = None, *topics: str) -> dict:
        """The result of a call that announces exactly these topics, or nothing and leaves rev alone."""
        response = self.ask(method, params)
        self.assertTrue(response["ok"], (method, response))
        schema = check.RESULT_SCHEMA.get(method)
        if schema is not None:
            self.assertEqual(check.errors(response["result"], schema), [])
            self.assertEqual(check.check_spans(response["result"]), [])
        if topics:
            self.expect(*topics)
        self.assertEqual(response["rev"], self.rev, method)
        return response["result"]

    def expect(self, *topics: str) -> None:
        """One more change is due, with a signal that names these topics."""
        self.rev += 1
        self.told.append((self.rev, {"v": 1, "event": "changed", "rev": self.rev, "topics": sorted(topics)}))

    def refused(self, method: str, params: dict | None = None) -> dict:
        response = self.ask(method, params)
        self.assertFalse(response["ok"], (method, response))
        return response["error"]

    def heard(self) -> None:
        """Every signal that was due came, in order, and no other."""
        got = [(rev, dict(event, topics=sorted(event["topics"]))) for rev, event in self.hear(len(self.told))]
        self.assertEqual(got, self.told)

    def put(self, *documents: dict) -> None:
        for document in documents:
            self.call("dev.put_article", {"document": document}, "shelf", "library", "article:" + document["id"])

    def show(self, selection_id: str, documents: list, **more) -> None:
        self.call("dev.put_selection", {"document": selection_of(selection_id, documents, **more), "as": "shown"},
                  "shelf", "status", "library")

    def listed(self, view: str = "all", query: str | None = None) -> dict:
        return self.call("library.list", {"view": view, "query": query, "limit": 50})

    def ids(self, view: str = "all") -> list:
        return sorted(row["article_id"] for row in self.listed(view)["rows"])

    def status(self) -> dict:
        return self.call("shelf.get")["status"]

    def documents(self) -> dict:
        """What a client can read, each under the call that reads it."""
        read = {"shelf": self.call("shelf.get"), "selection": self.call("selection.get", {"id": S1}),
                "settings": self.call("settings.get"), "kept": self.listed("kept"), "all": self.listed(),
                "search": self.listed(query="body text")}
        for n in range(1, 6):
            read[a(n)] = self.call("article.get", {"id": a(n)})
        return read

    def test_what_the_user_did_is_announced_and_a_restart_gives_it_back_the_same(self):
        self.serve()
        rows = [article(n) for n in (1, 2, 3)]
        self.put(*rows, article(4), article(5))
        self.show(S1, rows, new=True)
        self.call("shelf.mark_seen", {"selection_id": S1}, "shelf")
        self.call("article.set", {"id": a(1), "kept": True}, "article:" + a(1), "library", "shelf")
        self.call("article.set", {"id": a(2), "hidden": True}, "article:" + a(2), "library", "shelf")
        self.call("article.reading", {"id": a(3), "opened": True, "reached_end": True}, "article:" + a(3), "shelf")
        note = self.call("feedback.add", {"article_id": a(3), "direction": "less", "scope": "source"})
        self.call("settings.set", {"changes": {"level": {"notes": "detailed"}}}, "settings")
        before = self.documents()
        self.assertEqual([(row["article_id"], row["state"]["hidden"]) for row in before["shelf"]["selection"]["rows"]],
                         [(a(1), False), (a(2), True), (a(3), False)], "a hidden row stays while its selection is shown")
        self.assertEqual([row["article_id"] for row in before["kept"]["rows"]], [a(1)])
        self.assertEqual(sorted(row["article_id"] for row in before["all"]["rows"]), [a(1), a(3), a(4), a(5)])
        self.assertEqual(before["search"]["count"], 4)
        self.assertEqual(before["search"]["rows"][0]["match"]["field"], "text")
        self.assertEqual(before[a(3)]["state"]["read"], True)
        self.assertEqual(before["shelf"]["different"]["saved_unread"], 2)
        self.heard()

        self.stop()
        self.serve()
        self.assertEqual(self.documents(), before)
        # What was noted and what was hidden can still be undone.
        self.assertEqual(self.call("feedback.undo", {"feedback_id": note["feedback_id"]}), {})
        self.assertEqual(self.refused("feedback.undo", {"feedback_id": note["feedback_id"]})["code"], "not_found")
        self.call("article.set", {"id": a(2), "hidden": False}, "article:" + a(2), "library", "shelf")
        # Refresh shows the saved articles that were not seen.
        shelf = self.call("shelf.different", {}, "shelf", "status")
        self.assertEqual(sorted(row["article_id"] for row in shelf["selection"]["rows"]), [a(4), a(5)])
        self.heard()

    def test_what_expired_while_sill_was_not_running_is_gone_at_the_start_and_a_running_service_says_so(self):
        self.serve()
        self.put(article(1), article(2), article(3), article(4))
        self.call("article.set", {"id": a(3), "kept": True}, "article:" + a(3), "library", "shelf")
        self.show(S1, [article(4)])
        self.stop()

        self.serve(later(days=13, hours=23))            # an hour short of fourteen days: nothing is due
        self.assertEqual(self.ids(), [a(1), a(2), a(3), a(4)])
        self.assertEqual(self.call("dev.sweep"), {"expired": 0})
        # While it runs, what comes due is removed and announced.
        self.assertEqual(self.call("dev.set_clock", {"now": later(days=14)}), {})
        self.assertEqual(
            self.call("dev.sweep", None, "article:" + a(1), "article:" + a(2), "library", "shelf"), {"expired": 2})
        self.assertEqual(self.call("dev.sweep"), {"expired": 0})
        self.assertEqual(self.ids(), [a(3), a(4)])
        for n in (1, 2):
            self.assertEqual(self.refused("article.get", {"id": a(n)})["code"], "not_found")
        self.put(article(5, fetched_at=later(days=14)), article(6, fetched_at=later(days=14)))
        self.heard()
        self.stop()

        # Fourteen days on, with nothing running in between. Nobody could be told before the name was
        # taken, so the revision has moved and no signal says why: a client reads again when it appears.
        self.rev += 1
        self.serve(later(days=28))
        self.assertEqual(self.ids(), [a(3), a(4)], "the kept article and the one on the shelf stay")
        for n in (5, 6):
            self.assertEqual(self.refused("article.get", {"id": a(n)})["code"], "not_found")
        self.assertEqual(self.call("dev.sweep"), {"expired": 0})
        self.heard()
        self.stop()
        self.serve(later(days=28))                      # and a start with nothing due moves nothing
        self.heard()

    def test_a_running_service_looks_again_by_itself(self):
        """The service as it is started, but for the time between two looks: a second, not an hour."""
        self.child = self.ready(self.start(SILL_DEV_NOW=NOW, launch=("-c", A_LOOK_EACH_SECOND)))
        self.call("service.hello", {"client": "app", "contract": 1})
        self.put(article(1), article(2))
        time.sleep(1.5)                                 # a look that finds nothing due says nothing
        self.heard()
        self.assertEqual(self.call("dev.set_clock", {"now": later(days=14)}), {})
        # No call asks for it. Until the signal is heard no call is made either, since its `rev` could be either.
        self.expect("article:" + a(1), "article:" + a(2), "library", "shelf")
        self.heard()
        self.assertEqual(self.ids(), [])
        self.put(article(3))                            # and the look after that one finds this
        self.expect("article:" + a(3), "library", "shelf")
        self.heard()
        self.assertEqual(self.refused("article.get", {"id": a(3)})["code"], "not_found")
        self.stop()

    def test_clear_the_export_and_both_resets(self):
        out = self.root / "out"
        out.mkdir()
        link = self.root / "link"
        link.symlink_to(out, target_is_directory=True)
        self.serve()
        self.put(article(1), article(2), article(3), article(4))
        self.show(S1, [article(1)])
        self.call("article.set", {"id": a(2), "kept": True}, "article:" + a(2), "library", "shelf")
        self.call("article.reading", {"id": a(1), "reached_end": True}, "article:" + a(1), "shelf")
        note = self.call("feedback.add", {"article_id": a(1), "direction": "less", "scope": "source"})
        self.call("settings.set", {"changes": {"level": {"notes": "detailed"}, "advanced": {"call_limit": 12}}},
                  "settings", "status")
        self.assertEqual(self.call("dev.count_call", {"role": "primary", "input_bytes": 10}, "status"), {"used": 1})

        # The export: one new private file in the directory the link leads to, and nothing announced.
        first = Path(self.call("data.export", {"directory": str(link)})["path"])
        self.assertEqual(first, out.resolve() / "sill-export-20261115T120000Z.zip")
        self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o600)
        with zipfile.ZipFile(first) as held:
            self.assertEqual(sorted(held.namelist()), sorted([
                "manifest.json", "settings.json", "feedback.jsonl", "hidden.jsonl", "reading.jsonl", "calls.jsonl",
                "kept/" + a(2) + ".json"]))
            self.assertEqual(json.loads(held.read("settings.json")), self.call("settings.get"))
            self.assertEqual(json.loads(held.read("kept/" + a(2) + ".json")), self.call("article.get", {"id": a(2)}))
            self.assertEqual(json.loads(held.read("feedback.jsonl"))["id"], note["feedback_id"])
        written = first.read_bytes()
        second = Path(self.call("data.export", {"directory": str(out)})["path"])
        self.assertEqual(second.name, "sill-export-20261115T120000Z-2.zip")
        self.assertEqual(first.read_bytes(), written, "an export is never written over")
        for directory in (str(self.data), "out", str(out / "missing"), str(first)):
            self.assertEqual(self.refused("data.export", {"directory": directory})["code"], "invalid_params", directory)
        self.assertEqual(sorted(path.name for path in out.iterdir()), sorted([first.name, second.name]))

        # Clear: the two articles nothing holds go; the one on the shelf and the kept one stay.
        self.assertEqual(
            self.call("data.clear", {}, "article:" + a(3), "article:" + a(4), "library", "shelf"),
            {"removed": 2, "remaining": 2})
        self.assertEqual(self.call("data.clear", {}), {"removed": 0, "remaining": 2})
        self.assertEqual(self.ids(), [a(1), a(2)])

        # Reset learning: asked for by name twice, and it leaves the articles, the call count and the limit.
        for params in ({"scope": "learning"}, {"scope": "learning", "confirm": "everything"},
                       {"scope": "learning", "confirm": "learning", "directory": str(out)},
                       {"scope": "everything", "confirm": "everything"},
                       {"scope": "everything", "confirm": "everything", "directory": str(self.data)}):
            self.assertEqual(self.refused("data.reset", params)["code"], "invalid_params", params)
        self.assertEqual(
            self.call("data.reset", {"scope": "learning", "confirm": "learning"},
                      "settings", "shelf", "library", "article:" + a(1)),
            {"export": None})
        self.assertEqual(self.refused("feedback.undo", {"feedback_id": note["feedback_id"]})["code"], "not_found")
        self.assertEqual(self.call("article.get", {"id": a(1)})["state"]["read"], False)
        now = self.call("settings.get")
        self.assertEqual((now["level"], now["interests"]), (settings.defaults()["level"], settings.defaults()["interests"]))
        self.assertEqual(now["advanced"]["call_limit"], 12)
        self.assertEqual(self.status()["calls"]["used"], 1)
        self.assertEqual(self.ids(), [a(1), a(2)])

        # Reset everything: the export first, then nothing is left but the revision.
        third = Path(self.call(
            "data.reset", {"scope": "everything", "confirm": "everything", "directory": str(out)},
            "shelf", "status", "settings", "library", "article:" + a(1), "article:" + a(2))["export"])
        self.assertEqual(third.name, "sill-export-20261115T120000Z-3.zip")
        with zipfile.ZipFile(third) as held:
            self.assertIn("kept/" + a(2) + ".json", held.namelist())
        self.heard()
        for restarted in (False, True):
            if restarted:
                self.stop()
                self.serve()
            shelf = self.call("shelf.get")
            self.assertEqual((shelf["status"]["state"], shelf["selection"], shelf["status"]["calls"]["used"]),
                             ("first_launch", None, 0))
            self.assertEqual(self.call("settings.get"), settings.defaults())
            self.assertEqual(self.ids(), [])
            self.assertEqual(self.refused("article.get", {"id": a(2)})["code"], "not_found")
        self.assertEqual(sorted(path.name for path in out.iterdir()), sorted([first.name, second.name, third.name]))
        self.assertEqual(first.read_bytes(), written)
        self.heard()

    def test_model_calls_are_counted_for_the_local_day_and_the_count_is_kept(self):
        zone = {"TZ": "Pacific/Auckland"}                # thirteen hours ahead on this date
        self.serve("2026-11-15T10:30:00Z", **zone)       # half an hour before the local midnight
        held = article(1, fetched_at="2026-11-15T10:00:00Z")
        self.put(held)
        self.show(S1, [held], created_at="2026-11-15T10:00:00Z")     # before one is shown the state is first launch
        self.call("settings.set", {"changes": {"advanced": {"call_limit": 2}}}, "settings", "status")
        self.assertEqual(self.call("dev.count_call", {"role": "primary", "input_bytes": 100}, "status"), {"used": 1})
        self.assertEqual(self.call("dev.count_call", {"role": "fallback"}, "status"), {"used": 2})
        self.assertEqual(self.refused("dev.count_call", {"role": "primary"})["code"], "limit_reached")
        full = self.status()
        self.assertEqual(full["state"], "processing_limit")
        self.assertEqual({key: full["calls"][key] for key in ("day", "used", "limit", "by_role")},
                         {"day": "2026-11-15", "used": 2, "limit": 2, "by_role": {"primary": 1, "fallback": 1}})
        self.heard()
        self.stop()

        self.serve("2026-11-15T10:59:59Z", **zone)       # the same local day
        self.assertEqual(self.status(), dict(full))
        self.assertEqual(self.refused("dev.count_call", {"role": "fallback"})["code"], "limit_reached")
        self.call("settings.set", {"changes": {"advanced": {"call_limit": 3}}}, "settings", "status")
        self.assertNotEqual(self.status()["state"], "processing_limit")
        self.assertEqual(self.call("dev.count_call", {"role": "fallback"}, "status"), {"used": 3})
        self.assertEqual(self.status()["state"], "processing_limit")
        self.heard()
        self.stop()

        self.serve("2026-11-15T11:00:00Z", **zone)       # the next local day
        fresh = self.status()
        self.assertNotEqual(fresh["state"], "processing_limit")
        self.assertEqual({key: fresh["calls"][key] for key in ("day", "used", "limit", "by_role")},
                         {"day": "2026-11-16", "used": 0, "limit": 3, "by_role": {"primary": 0, "fallback": 0}})
        self.assertEqual(self.call("dev.count_call", {"role": "primary"}, "status"), {"used": 1})
        self.heard()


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
                # An answer is remembered. A question that failed is asked again on the next call.
                self.assertEqual(self.asked, [":1.9"] * (2 if isinstance(says, Exception) else 1))
                del self.service.call
        self.assertEqual(self.store.rev(), 0)
        self.assertIsNone(self.store.db.execute("select 1 from settings").fetchone())

    def test_a_question_the_daemon_failed_to_answer_refuses_that_call_only(self):
        # Found by Agent B: the failure used to be kept as a refusal for the life of the connection.
        says = [TimeoutError(), GLib.Error("no reply"), os.getuid()]
        asked = []

        def ask(sender):
            asked.append(sender)
            answer = says[min(len(asked), len(says)) - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer

        log = []
        endpoint = Endpoint(Connection(log), self.service, Gate(ask, os.getuid()))
        for _ in range(4):
            endpoint.handle(None, ":1.5", PATH, IFACE, "Call", GLib.Variant("(s)", (self.CHANGE,)), Invocation(log))
        self.assertEqual([entry[0] for entry in log], ["error", "error", "reply", "signal", "reply"])
        self.assertEqual(asked, [":1.5"] * 3, "once the daemon has answered it is not asked again")
        self.assertEqual(self.store.rev(), 1)

    def test_a_refusal_the_daemon_gave_is_kept(self):
        says = [os.getuid() + 1, os.getuid()]
        asked = []

        def ask(sender):
            asked.append(sender)
            return says[min(len(asked), len(says)) - 1]

        log = []
        endpoint = Endpoint(Connection(log), self.service, Gate(ask, os.getuid()))
        for _ in range(3):
            endpoint.handle(None, ":1.9", PATH, IFACE, "Call", Untouchable(), Invocation(log))
        self.assertEqual([entry[0] for entry in log], ["error"] * 3)
        self.assertEqual(asked, [":1.9"])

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


class TheHourlyLook(StoreCase):
    """What the timer of a running service calls: `Endpoint.sweep`, with the connection replaced."""

    dev = True

    def setUp(self):
        super().setUp()
        self.log = []
        self.endpoint = Endpoint(Connection(self.log), self.service, Gate(lambda sender: os.getuid(), os.getuid()))
        for n in (1, 2):
            self.result("dev.put_article", {"document": article(n)})

    def test_what_came_due_is_removed_and_announced_once(self):
        self.assertEqual(self.endpoint.sweep(), GLib.SOURCE_CONTINUE)
        self.assertEqual(self.log, [], "nothing is due")
        self.clock.set(later(days=14))
        before = self.store.rev()
        self.assertEqual(self.endpoint.sweep(), GLib.SOURCE_CONTINUE)
        self.assertEqual(len(self.log), 1)
        kind, destination, path, interface, name, rev, event = self.log[0]
        self.assertEqual((kind, destination, path, interface, name, rev), ("signal", None, PATH, IFACE, "Changed", before + 1))
        self.assertEqual(problems(event, "envelope.json#/$defs/event"), [])
        self.assertEqual((event["rev"], sorted(event["topics"])),
                         (before + 1, ["article:a_test0001", "article:a_test0002", "library", "shelf"]))
        self.assertEqual(self.endpoint.sweep(), GLib.SOURCE_CONTINUE)
        self.assertEqual(len(self.log), 1)
        self.assertEqual(self.store.rev(), before + 1)

    def test_a_look_that_fails_is_logged_without_its_text_and_the_timer_goes_on(self):
        def fails():
            raise sqlite3.OperationalError("disk I/O error in /home/reader/secret")

        self.service.sweep = fails
        logged = io.StringIO()
        with contextlib.redirect_stderr(logged):
            self.assertEqual(self.endpoint.sweep(), GLib.SOURCE_CONTINUE)
        self.assertEqual(self.log, [])
        self.assertIn("defect: OperationalError", logged.getvalue())
        self.assertNotIn("secret", logged.getvalue())


if __name__ == "__main__":
    unittest.main()
