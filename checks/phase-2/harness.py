"""A bus daemon of the check's own, the Python service on it, and raw calls held to the contract.

Shared by the checks in this directory. Nothing here reaches the user's session bus: the daemon
is started from a configuration written into a private temporary directory, connections are
opened by its address, and the service is given an environment that holds little but that
address, a profile and a data directory inside the same temporary directory.

The contract's transport names are written out here instead of imported from `service/sill`,
so that the service is held to `contract/README.md` and not to itself. Every answer is checked
with the contract's own checker, `contract/check.py`.

Needs `dbus-daemon` and `python3` with PyGObject, as the service does.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

REPO = Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location("contract_check", REPO / "contract" / "check.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

APP_ID = "invalid.sill.Sill"
OBJECT = "/invalid/sill/Sill/Service"
INTERFACE = "invalid.sill.Sill.Service1"
DAEMON = "org.freedesktop.DBus"
DAEMON_OBJECT = "/org/freedesktop/DBus"
ACCESS_DENIED = "org.freedesktop.DBus.Error.AccessDenied"

# The time the service is told it is, unless a check says otherwise.
NOW = "2026-11-20T12:00:00Z"

CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={socket}</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


def bus_name(profile: str) -> str:
    """`<app id>.Service`, and for a profile such as `qa-c`, `<app id>.Service.QaC`."""
    if not profile:
        return f"{APP_ID}.Service"
    return f"{APP_ID}.Service." + "".join(part[:1].upper() + part[1:] for part in profile.split("-"))


def no_network_prefix() -> list[str] | None:
    """A command prefix that runs a program as the same user with no network at all, or None.

    A new network namespace holds one loopback interface that is down. The bus socket is a file,
    so the service still reaches the check's own bus.
    """
    unshare = shutil.which("unshare")
    if unshare is None:
        return None
    prefix = [unshare, "--user", f"--map-user={os.getuid()}", f"--map-group={os.getgid()}", "--net", "--"]
    probe = ("import os, socket, sys\n"
             "try:\n"
             "    socket.create_connection(('192.0.2.1', 80), timeout=1)\n"
             "except OSError:\n"
             "    sys.exit(0 if os.getuid() == int(sys.argv[1]) else 3)\n"
             "sys.exit(4)\n")
    try:
        done = subprocess.run(prefix + [sys.executable, "-c", probe, str(os.getuid())],
                              capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return prefix if done.returncode == 0 else None


class Scratch:
    """A directory of the check's own, mode 0700, removed at the end."""

    def __init__(self):
        self.path = Path(tempfile.mkdtemp(prefix="sill-qa-"))

    def close(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)


class Bus:
    """A bus daemon that admits this user only."""

    def __init__(self, scratch: Scratch):
        self.socket = scratch.path / "bus"
        conf = scratch.path / "bus.conf"
        conf.write_text(CONFIG.format(socket=self.socket))
        self.daemon = subprocess.Popen(
            ["dbus-daemon", "--config-file", str(conf), "--nofork", "--print-address=1"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=scratch.path,
            env={"PATH": os.environ.get("PATH", "/usr/bin"), "LC_ALL": "C.UTF-8"})
        self.address = self.daemon.stdout.readline().decode().strip()
        if not self.address:
            raise RuntimeError("the check's own bus daemon did not start")
        user_bus = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
        assert str(self.socket) in self.address and self.address != user_bus, "not the check's own bus"

    def connect(self) -> Gio.DBusConnection:
        conn = Gio.DBusConnection.new_for_address_sync(
            self.address,
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        conn.set_exit_on_close(False)
        return conn

    def close(self) -> None:
        self.daemon.terminate()
        try:
            self.daemon.wait(5)
        except subprocess.TimeoutExpired:
            self.daemon.kill()
            self.daemon.wait()
        self.daemon.stdout.close()


class Refused(AssertionError):
    """A call that should have given a result gave an error."""


class Session:
    """One caller on the check's bus: raw request texts out, checked answers back, events heard."""

    def __init__(self, bus: Bus, profile: str):
        self.conn = bus.connect()
        self.name = bus_name(profile)
        self.events: list[dict] = []
        self.next_id = 1
        self._subscription = self.conn.signal_subscribe(
            None, INTERFACE, "Changed", OBJECT, None, Gio.DBusSignalFlags.NONE, self._heard)

    def _heard(self, _conn, _sender, _path, _iface, _name, params) -> None:
        rev, text = params.unpack()
        event = json.loads(text)
        problems = check.errors(event, {"$ref": "envelope.json#/$defs/event"})
        assert not problems, problems
        assert event["rev"] == rev, (rev, event)
        self.events.append(event)

    def close(self) -> None:
        if not self.conn.is_closed():  # it is closed already when the check ended the bus under it
            self.conn.signal_unsubscribe(self._subscription)
            self.conn.close_sync(None)

    def owned(self) -> bool:
        reply = self.conn.call_sync(DAEMON, DAEMON_OBJECT, DAEMON, "NameHasOwner",
                                    GLib.Variant("(s)", (self.name,)), GLib.VariantType("(b)"),
                                    Gio.DBusCallFlags.NONE, 5000, None)
        return reply.unpack()[0]

    def text(self, request: str, timeout_ms: int = 10000) -> str:
        """One request text to the one method. A D-Bus error is raised as GLib.Error."""
        reply = self.conn.call_sync(self.name, OBJECT, INTERFACE, "Call", GLib.Variant("(s)", (request,)),
                                    GLib.VariantType("(s)"), Gio.DBusCallFlags.NO_AUTO_START, timeout_ms, None)
        return reply.unpack()[0]

    def raw(self, request: str) -> dict:
        """The response to a request text, checked to be a response the contract allows."""
        answer = self.text(request)
        response = json.loads(answer)
        problems = check.errors(response, {"$ref": "envelope.json#/$defs/response"})
        assert not problems, (request[:200], problems)
        response["_bytes"] = len(answer.encode())
        return response

    def ask(self, method: str, params: dict | None = None) -> dict:
        rid, self.next_id = self.next_id, self.next_id + 1
        request = {"v": 1, "id": rid, "method": method}
        if params is not None:
            request["params"] = params
        response = self.raw(json.dumps(request, ensure_ascii=False))
        assert response["id"] == rid, response
        return response

    def result(self, method: str, params: dict | None = None) -> dict:
        """The result of a call that must succeed, checked against the method's result schema."""
        response = self.ask(method, params)
        if not response["ok"]:
            raise Refused(f"{method} {params}: {response['error']}")
        problems = result_problems(method, response)
        assert not problems, (method, params, problems)
        return response["result"]

    def error(self, method: str, params: dict | None = None) -> dict:
        """The error of a call that must be refused."""
        response = self.ask(method, params)
        assert not response["ok"], (method, params, "was answered")
        return response["error"]

    def rev(self) -> int:
        return self.ask("settings.get")["rev"]

    def hear(self, settle: float = 0.15) -> list[dict]:
        """Every event heard so far, after letting any that is on its way arrive."""
        context = GLib.MainContext.default()
        deadline = time.monotonic() + settle
        while time.monotonic() < deadline:
            context.iteration(False)
            time.sleep(0.005)
        return self.events

    def heard_since(self, mark: int) -> list[list[str]]:
        return [sorted(event["topics"]) for event in self.hear()[mark:]]


def result_problems(method: str, response: dict) -> list[str]:
    """What the contract's checker finds wrong with a successful answer to `method`."""
    schema = check.RESULT_SCHEMA.get(method)
    if schema is None:
        return []
    problems = check.errors(response["result"], schema) + check.check_spans(response["result"])
    limit = check.SMALL_BYTES if method in check.SMALL else 2_000_000
    if response.get("_bytes", 0) > limit:
        problems.append(f"{response['_bytes']} bytes, over the bound of {limit}")
    return problems


class Service:
    """The service as a process: `python3 -m sill` from `service/`, on the check's bus."""

    def __init__(self, bus: Bus, scratch: Scratch, profile: str = "qa-c", data: Path | None = None):
        self.bus, self.profile = bus, profile
        self.data = data or scratch.path / "data"
        self.home = scratch.path / "home"
        self.home.mkdir(exist_ok=True)
        self.child: subprocess.Popen | None = None
        self.logs: list[str] = []
        self._log = scratch.path / f"service-{profile}.log"

    def start(self, dev: bool = True, now: str | None = None, no_network: list[str] | None = None,
              wait: bool = True, tz: str = "UTC", umask: int | None = None,
              code: Path | None = None) -> subprocess.Popen:
        """Starts it. `now` fixes its clock (dev only), `tz` is the time zone its local day is counted in,
        `umask` is the file mode mask it is started under, `code` is another `service/` to run it from."""
        assert self.child is None, "already running"
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin"), "PYTHONPATH": str(code or REPO / "service"),
            "PYTHONDONTWRITEBYTECODE": "1", "HOME": str(self.home), "LC_ALL": "C.UTF-8", "TZ": tz,
            "DBUS_SESSION_BUS_ADDRESS": self.bus.address,
            "SILL_PROFILE": self.profile, "SILL_DATA_DIR": str(self.data),
        }
        if now is not None:
            env["SILL_DEV_NOW"] = now
        command = (no_network or []) + [sys.executable, "-m", "sill"] + (["--dev"] if dev else [])
        with open(self._log, "wb") as log:
            self.child = subprocess.Popen(command, env=env, cwd=self.home, stdout=log, stderr=subprocess.STDOUT,
                                          umask=-1 if umask is None else umask)
        if wait:
            self.wait_ready()
        return self.child

    def wait_ready(self, seconds: float = 20) -> None:
        conn = self.bus.connect()
        try:
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                if self.child.poll() is not None:
                    raise RuntimeError(f"the service ended with {self.child.returncode}: {self._read_log()}")
                reply = conn.call_sync(DAEMON, DAEMON_OBJECT, DAEMON, "NameHasOwner",
                                       GLib.Variant("(s)", (bus_name(self.profile),)),
                                       GLib.VariantType("(b)"), Gio.DBusCallFlags.NONE, 5000, None)
                if reply.unpack()[0]:
                    return
                time.sleep(0.02)
            raise RuntimeError("the service did not take its name")
        finally:
            conn.close_sync(None)

    def _read_log(self) -> str:
        return self._log.read_text(errors="replace") if self._log.exists() else ""

    def stop(self, how: int = signal.SIGTERM) -> tuple[int, str]:
        """Ends the service and gives its exit status and what it logged."""
        assert self.child is not None, "not running"
        self.child.send_signal(how)
        try:
            status = self.child.wait(15)
        except subprocess.TimeoutExpired:
            self.child.kill()
            status = self.child.wait()
        log = self._read_log()
        self.logs.append(log)
        self.child = None
        return status, log

    def close(self) -> None:
        if self.child is not None:
            self.stop(signal.SIGKILL)


class World:
    """A scratch directory, a bus, one service and one caller: what most checks need."""

    def __init__(self, profile: str = "qa-c", **start):
        self.scratch = Scratch()
        try:
            self.bus = Bus(self.scratch)
        except Exception:
            self.scratch.close()
            raise
        self.service = Service(self.bus, self.scratch, profile)
        self.profile = profile
        self.session: Session | None = None
        self.start(**start)

    def start(self, **start) -> Session:
        self.service.start(**start)
        if self.session is None:
            self.session = Session(self.bus, self.profile)
        return self.session

    def restart(self, how: int = signal.SIGTERM, **start) -> tuple[int, str]:
        ended = self.service.stop(how)
        self.start(**start)
        return ended

    def close(self) -> None:
        """Ends each part even when an earlier one fails, so that no process or directory is left."""
        try:
            if self.session is not None:
                self.session.close()
        finally:
            try:
                self.service.close()
            finally:
                try:
                    self.bus.close()
                finally:
                    self.scratch.close()


PROBE_DIR = Path(__file__).resolve().parent / "probe"
PROBE = PROBE_DIR / "target" / "debug" / "sill-qa-probe"


_built = False


def build_probe() -> Path:
    """Builds the Rust probe from the crates already fetched, once in a run, so that it is never a
    client older than the one in app/client. Run under the workers' lock."""
    global _built
    if not _built:
        cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
        done = subprocess.run([cargo, "build", "--offline", "--quiet"], cwd=PROBE_DIR, capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError("the Rust probe did not build:\n" + done.stderr[-4000:])
        _built = True
    return PROBE


class Probe:
    """The shared Rust client as a process on the check's bus: one command in, one answer out."""

    def __init__(self, bus: Bus, profile: str, caller: str = "app"):
        build_probe()
        self.child = subprocess.Popen(
            [str(PROBE), bus.address, profile, caller], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
            env={"PATH": os.environ.get("PATH", "/usr/bin"), "LC_ALL": "C.UTF-8"})
        self.heard: list = []

    def do(self, command: str, **fields) -> dict:
        """What the typed client read for one command. Events heard meanwhile are kept in `heard`."""
        self.child.stdin.write(json.dumps(dict(fields, do=command), ensure_ascii=False) + "\n")
        self.child.stdin.flush()
        line = self.child.stdout.readline()
        if not line:
            raise RuntimeError(f"the probe ended with {self.child.wait()}: {self.child.stderr.read()}")
        answer = json.loads(line)
        self.heard.extend(answer.pop("heard"))
        assert answer.get("error", {}).get("code") != "probe", (command, fields, answer)
        return answer

    def seen(self, command: str, **fields) -> dict:
        """The document the client read from a call that must succeed."""
        answer = self.do(command, **fields)
        if not answer["ok"]:
            raise Refused(f"the client was refused {command} {fields}: {answer['error']}")
        return answer["seen"]

    def hear(self, ms: int = 150) -> list:
        self.do("wait", ms=ms)
        return self.heard

    def close(self) -> None:
        self.child.stdin.close()
        try:
            self.child.wait(5)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()
        self.child.stdout.close()
        self.child.stderr.close()


def public(seen):
    """What the client read with the probe's own `_` keys taken out, to hold against a raw answer."""
    if isinstance(seen, dict):
        return {key: public(value) for key, value in seen.items() if not key.startswith("_")}
    if isinstance(seen, list):
        return [public(value) for value in seen]
    return seen


class Case(unittest.TestCase):
    """A check with a running service, a raw caller and the typed Rust client, on one bus of its own."""

    maxDiff = None
    START: dict = {}

    @classmethod
    def setUpClass(cls):
        build_probe()

    def setUp(self):
        self.world = World(**dict({"now": NOW}, **self.START))
        self.addCleanup(self.world.close)
        self.raw = self.world.session
        self.client = self.probe()

    def probe(self, profile: str | None = None, caller: str = "app") -> Probe:
        probe = Probe(self.world.bus, profile or self.world.profile, caller)
        self.addCleanup(probe.close)
        return probe

    def put(self, *documents: dict) -> None:
        for document in documents:
            self.raw.result("dev.put_article", {"document": document})

    def show(self, selection_id: str, documents: list, place: str = "shown", **more) -> None:
        self.raw.result("dev.put_selection", {"document": selection_of(selection_id, documents, **more), "as": place})


    def folder(self, name: str) -> Path:
        """A new directory of the check's own, outside the service's data."""
        path = self.world.scratch.path / name
        path.mkdir()
        return path

    def exports(self) -> list[str]:
        """Every export file anywhere in the check's scratch directory."""
        return sorted(str(path) for path in self.world.scratch.path.rglob("sill-export*"))

    def stored(self) -> tuple:
        """What a caller can read of the store, to hold a later reading against."""
        return (self.raw.rev(), self.raw.result("shelf.get"), self.raw.result("settings.get"),
                self.raw.result("library.list", {"view": "all", "limit": 100}),
                self.raw.result("library.list", {"view": "kept", "limit": 100}))


# Times, files and exports.

TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
EXPORT_NAME = re.compile(r"sill-export-\d{8}T\d{6}Z(-[1-9]\d*)?\.zip")


def at(days: float = 0, seconds: int = 0, base: str = NOW) -> str:
    """The contract's time text for a moment so long after `base` (before it, when negative)."""
    moment = datetime.strptime(base, "%Y-%m-%dT%H:%M:%SZ") + timedelta(days=days, seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def mode(path) -> int:
    return os.lstat(path).st_mode & 0o7777


def traces(directory: Path, phrases: list[str]) -> list[str]:
    """Where the files under `directory` still hold any of the phrases.

    A phrase is looked for as UTF-8 and UTF-16, as written and in lower case, and each of its
    words as the tail of the hexadecimal key the search index stores for a word (the index
    shares the head of a key with its neighbour, so only the tail is sure to stand whole).
    """
    forms: dict[bytes, str] = {}
    for phrase in phrases:
        for text in (phrase, phrase.casefold()):
            forms[text.encode()] = f"{phrase!r} as UTF-8"
            forms[text.encode("utf-16-le")] = f"{phrase!r} as UTF-16"
        for word in re.findall(r"\w+", phrase.casefold()):
            key = word.encode().hex()
            if len(key) >= 16:
                forms[key[6:].encode()] = f"the index key of {word!r}"
                forms[key[6:].upper().encode()] = f"the index key of {word!r}"
    found = []
    for path in sorted(Path(directory).rglob("*")):
        if path.is_file():
            content = path.read_bytes()
            found += [f"{path.name}: {what}" for form, what in forms.items() if form in content]
    return sorted(set(found))


def read_export(path) -> dict:
    """An export file as its members: the four documents, the four lists, and the kept articles by id."""
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None, "the export is damaged"
        names = archive.namelist()
        assert len(names) == len(set(names)), names
        members = {name: archive.read(name) for name in names}
        modes = {info.filename: (info.external_attr >> 16) & 0o7777 for info in archive.infolist()}

    def lines(name: str) -> list:
        return [json.loads(line) for line in members[name].decode().splitlines()]

    return {
        "names": sorted(names), "modes": modes, "bytes": members,
        "manifest": json.loads(members["manifest.json"]), "settings": json.loads(members["settings.json"]),
        "feedback": lines("feedback.jsonl"), "hidden": lines("hidden.jsonl"),
        "reading": lines("reading.jsonl"), "calls": lines("calls.jsonl"),
        "kept": {name[len("kept/"):-len(".json")]: json.loads(content)
                 for name, content in members.items() if name.startswith("kept/")},
    }


# Documents for the development methods, shaped as contract/schema/article.json and shelf.json.

def article(n: int, **changes) -> dict:
    """A small prepared news article `a_qa<n>`, published n hours before noon on the check's day."""
    document = {
        "id": f"a_qa{n:06d}", "kind": "news", "topic": "Markets", "subject": "Bond yields",
        "neighbour_of": None, "source": {"name": "Example Wire", "type": "news"},
        "url": f"https://example.invalid/qa/{n}", "published_at": f"2026-11-20T{11 - n % 12:02d}:00:00Z",
        "fetched_at": NOW, "read_minutes": 3, "headline_original": f"Original headline {n}",
        "opening_lines": f"Opening lines {n}.", "access": "full",
        "body": [{"type": "paragraph", "text": f"Body text of article {n}."}],
        "alternatives": [], "deeper": [], "prepared": "ready",
        "ai": {"written_by": {"provider": "claude", "model": "sonnet"}, "written_at": NOW,
               "headline_rewritten": f"Rewritten headline {n}", "summary": f"Summary of article {n}.",
               "summary_basis": "full", "context": [], "notes": [], "terms": []},
        "why": {"code": "follows_topic", "text": "You follow Markets."},
        "state": {"new": False, "seen": False, "read": False, "kept": False, "kept_at": None, "hidden": False},
    }
    state = changes.pop("state", {})
    document.update(changes)
    document["state"] = dict(document["state"], **state)
    return document


def row_of(document: dict, position: int, new: bool = False) -> dict:
    """The row a selection carries for an article document."""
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
