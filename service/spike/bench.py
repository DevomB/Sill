"""Compare the three transport spikes on memory, latency, push and cleanup.

Usage: python3 bench.py <data-root> [dbus|uds|http ...]
Each server runs as its own process under profile dev-a with its database
under <data-root>, so nothing touches a real Sill directory.
"""
from __future__ import annotations

import http.client
import json
import os
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import core
import mem

HERE = Path(__file__).resolve().parent
ENV = dict(os.environ, SILL_PROFILE="dev-a", PYTHONDONTWRITEBYTECODE="1")


def start(kind: str, data_root: Path) -> subprocess.Popen:
    env = dict(ENV, SILL_DATA_DIR=str(data_root / kind))
    proc = subprocess.Popen([sys.executable, str(HERE / f"serve_{kind}.py")], env=env,
                            stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline()
    if not line.startswith("ready"):
        raise RuntimeError(f"{kind} did not start: {line!r}")
    return proc


def stop(proc: subprocess.Popen) -> int:
    proc.send_signal(signal.SIGTERM)
    code = proc.wait(timeout=10)
    proc.stdout.close()
    return code


class DBusClient:
    def __init__(self) -> None:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        import serve_dbus
        self.Gio, self.GLib, self.sd = Gio, GLib, serve_dbus
        self.conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.events: list[float] = []
        self.sub = self.conn.signal_subscribe(core.bus_name(), serve_dbus.IFACE, "Changed", serve_dbus.PATH,
                                              None, Gio.DBusSignalFlags.NONE, self._on_signal)
        self.ctx = GLib.MainContext.default()

    def _on_signal(self, *args) -> None:
        self.events.append(time.perf_counter())

    def call(self, request: dict) -> dict:
        reply = self.conn.call_sync(core.bus_name(), self.sd.PATH, self.sd.IFACE, "Call",
                                    self.GLib.Variant("(s)", (json.dumps(request),)),
                                    self.GLib.VariantType("(s)"), self.Gio.DBusCallFlags.NONE, 5000, None)
        return json.loads(reply.unpack()[0])

    def wait_event(self, timeout: float = 2.0) -> float | None:
        end = time.perf_counter() + timeout
        while not self.events and time.perf_counter() < end:
            self.ctx.iteration(False)
        return self.events.pop(0) if self.events else None

    def close(self) -> None:
        self.conn.signal_unsubscribe(self.sub)


class UdsClient:
    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(str(core.runtime_dir() / "service.sock"))
        self.file = self.sock.makefile("rwb")
        self.pending_events: list[float] = []

    def call(self, request: dict) -> dict:
        self.file.write(json.dumps(request).encode() + b"\n")
        self.file.flush()
        while True:
            msg = json.loads(self.file.readline())
            if "event" in msg:
                self.pending_events.append(time.perf_counter())
                continue
            return msg

    def wait_event(self, timeout: float = 2.0) -> float | None:
        if self.pending_events:
            return self.pending_events.pop(0)
        self.sock.settimeout(timeout)
        try:
            line = self.file.readline()
        except OSError:
            return None
        finally:
            self.sock.settimeout(None)
        return time.perf_counter() if line else None

    def close(self) -> None:
        self.file.close()
        self.sock.close()


class HttpClient:
    def __init__(self) -> None:
        d = json.loads((core.runtime_dir() / "connection.json").read_text())
        self.port, self.token = d["port"], d["token"]
        self.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.event_at: list[float] = []
        # No timeout: the event stream is idle between changes.
        self.ev = http.client.HTTPConnection("127.0.0.1", self.port)
        self.ev.request("GET", "/v1/events", headers={"Authorization": f"Bearer {self.token}"})
        self.ev_resp = self.ev.getresponse()
        self.ev_resp.fp.readline(), self.ev_resp.fp.readline()  # ": ready" and the blank line
        threading.Thread(target=self._read_events, daemon=True).start()

    def _read_events(self) -> None:
        try:
            while True:
                line = self.ev_resp.fp.readline()
                if not line:
                    return
                if line.startswith(b"data:"):
                    self.event_at.append(time.perf_counter())
        except (OSError, ValueError):
            pass

    def raw(self, body: bytes, headers: dict) -> int:
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("POST", "/v1/call", body=body, headers=headers)
        status = c.getresponse().status
        c.close()
        return status

    def call(self, request: dict) -> dict:
        self.conn.request("POST", "/v1/call", body=json.dumps(request),
                          headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        return json.loads(self.conn.getresponse().read())

    def wait_event(self, timeout: float = 2.0) -> float | None:
        end = time.perf_counter() + timeout
        while not self.event_at and time.perf_counter() < end:
            time.sleep(0.0002)
        return self.event_at.pop(0) if self.event_at else None

    def close(self) -> None:
        self.conn.close()
        self.ev.close()


CLIENTS = {"dbus": DBusClient, "uds": UdsClient, "http": HttpClient}


def timed(client, request: dict, n: int) -> tuple[float, float, int]:
    times, size = [], 0
    for i in range(n):
        request["id"] = i
        t0 = time.perf_counter()
        resp = client.call(request)
        times.append((time.perf_counter() - t0) * 1000)
        if not resp.get("ok"):
            raise RuntimeError(resp)
        size = len(json.dumps(resp))
    times.sort()
    return statistics.median(times), times[int(len(times) * 0.95)], size


def leftovers(kind: str) -> list[str]:
    out = []
    rd = core.runtime_dir()
    for name in ("service.sock", "connection.json"):
        if (rd / name).exists():
            out.append(name)
    if kind == "dbus":
        r = subprocess.run(["busctl", "--user", "status", core.bus_name()], capture_output=True)
        if r.returncode == 0:
            out.append("bus name still owned")
    return out


def run(kind: str, data_root: Path) -> None:
    print(f"== {kind}")
    t0 = time.perf_counter()
    proc = start(kind, data_root)
    print(f"start to ready: {(time.perf_counter() - t0) * 1000:.0f} ms (first run includes building the fixture)")
    try:
        measure(kind, proc)
    finally:
        code = stop(proc)
    print(f"SIGTERM exit code {code}; leftovers: {leftovers(kind) or 'none'}")
    cycles, t2 = 20, time.perf_counter()
    shelf = {"v": 1, "method": "shelf.get", "params": {}}
    for _ in range(cycles):
        p = start(kind, data_root)
        try:
            c = CLIENTS[kind]()
            c.call(dict(shelf, id=0))
            c.close()
        finally:
            if stop(p) != 0:
                raise RuntimeError("unclean exit in lifecycle loop")
    print(f"{cycles} start/call/stop cycles: {(time.perf_counter() - t2) / cycles * 1000:.0f} ms each; "
          f"leftovers: {leftovers(kind) or 'none'}")


def measure(kind: str, proc: subprocess.Popen) -> None:
    time.sleep(1.0)
    print("idle           ", mem.fmt(mem.rollup(proc.pid)))
    client = CLIENTS[kind]()
    shelf = {"v": 1, "method": "shelf.get", "params": {}}
    art = {"v": 1, "method": "article.get", "params": {"id": "fx00042"}}
    find = {"v": 1, "method": "library.search", "params": {"query": "rate decision"}}
    for label, req, n in (("shelf.get", shelf, 500), ("article.get", art, 300), ("library.search", find, 100)):
        med, p95, size = timed(client, req, n)
        print(f"{label:15s} median {med:.3f} ms  p95 {p95:.3f} ms  response {size / 1000:.1f} kB")
    lat = []
    for i in range(30):
        t1 = time.perf_counter()
        client.call({"v": 1, "id": i, "method": "article.set_state", "params": {"id": "fx00001", "kept": i % 2 == 0}})
        got = client.wait_event()
        if got is None:
            raise RuntimeError("no change event arrived")
        lat.append((got - t1) * 1000)
    print(f"write + event   median {statistics.median(lat):.3f} ms  max {max(lat):.3f} ms")
    bad = client.call({"v": 2, "id": 1, "method": "shelf.get"})
    unknown = client.call({"v": 1, "id": 1, "method": "nope"})
    print("errors          ", bad["error"]["code"], unknown["error"]["code"])
    if kind == "http":
        ok = {"Authorization": f"Bearer {client.token}"}
        body = json.dumps(shelf).encode()
        print("http negatives   no token", client.raw(body, {}),
              "| wrong token", client.raw(body, {"Authorization": "Bearer nope"}),
              "| wrong Host", client.raw(body, dict(ok, Host="evil.example:80")),
              "| Origin set", client.raw(body, dict(ok, Origin="http://evil.example")),
              "| oversized", client.raw(b"x" * 70000, ok))
    print("after load     ", mem.fmt(mem.rollup(proc.pid)))
    for _ in range(4):
        timed(client, shelf, 2500)
        timed(client, art, 1000)
    print("after 14k more ", mem.fmt(mem.rollup(proc.pid)))
    client.close()


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for kind in sys.argv[2:] or ["dbus", "uds", "http"]:
        run(kind, root)
