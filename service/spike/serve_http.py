"""Transport C: loopback HTTP, stdlib http.server, built to the brief's rules.

127.0.0.1 only, an OS-chosen port, a 0600 discovery file in the 0700 runtime
directory, a bearer token on every operation, and Host and Origin checks.
  POST /v1/call    one JSON envelope in, one out
  GET  /v1/events  server-sent events, one line per change
The token never appears in a URL or a log line.
"""
from __future__ import annotations

import hmac
import json
import os
import queue
import secrets
import signal
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import core

MAX_BODY = 64 * 1024


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: "Server"
    # Buffer each response into one segment and disable Nagle. Unbuffered, the header and
    # body go out as two small writes and every call waits about 40 ms on a delayed ACK.
    wbufsize = 64 * 1024
    disable_nagle_algorithm = True

    def log_message(self, fmt: str, *args) -> None:  # no request logging
        pass

    def _allowed(self) -> bool:
        host = self.headers.get("Host", "")
        if host != f"127.0.0.1:{self.server.server_port}":
            self._plain(421, "wrong host")
            return False
        if self.headers.get("Origin") is not None:  # no browser page is a client
            self._plain(403, "origin not allowed")
            return False
        auth = self.headers.get("Authorization", "")
        if not hmac.compare_digest(auth.encode(), b"Bearer " + self.server.token.encode()):
            self._plain(401, "unauthorized")
            return False
        return True

    def _plain(self, code: int, text: str) -> None:
        body = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if not self._allowed():
            return
        if self.path != "/v1/call":
            return self._plain(404, "not found")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._plain(411, "length required")
        if length > MAX_BODY:
            return self._plain(413, "too large")
        try:
            request = json.loads(self.rfile.read(length))
        except ValueError:
            request = None
        body = json.dumps(self.server.core.call(request), separators=(",", ":")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if not self._allowed():
            return
        if self.path != "/v1/events":
            return self._plain(404, "not found")
        q: queue.Queue = queue.Queue(maxsize=64)
        unsubscribe = self.server.core.subscribe(lambda e: q.put_nowait(e) if not q.full() else None)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(b": ready\n\n")
            self.wfile.flush()
            while not self.server.stopping.is_set():
                try:
                    event = q.get(timeout=0.5)
                except queue.Empty:
                    continue
                self.wfile.write(b"data: " + json.dumps(event, separators=(",", ":")).encode() + b"\n\n")
                self.wfile.flush()
        except (ConnectionError, OSError):
            pass
        finally:
            unsubscribe()


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, c: core.Core) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.core = c
        self.token = secrets.token_urlsafe(32)
        self.stopping = threading.Event()


def main() -> None:
    c = core.Core(core.data_dir() / "spike.sqlite3")
    server = Server(c)
    discovery = core.runtime_dir() / "connection.json"
    fd = os.open(discovery, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "host": "127.0.0.1", "port": server.server_port, "token": server.token,
                   "pid": os.getpid()}, fh)
    os.chmod(discovery, 0o600)

    def stop(*_: object) -> None:
        server.stopping.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    print(f"ready http {discovery}", flush=True)
    server.serve_forever(poll_interval=0.5)
    server.server_close()
    discovery.unlink(missing_ok=True)
    c.close()


if __name__ == "__main__":
    main()
