"""Bounded HTTP retrieval for feeds, robots.txt, article pages and full-text providers.

Every request says honestly what Sill is. It is not a browser: the User-Agent names Sill and the
desktop news reader. Only http and https are fetched, redirects stop after five hops, the body is
capped before and after decompression, and every request is recorded with its outcome.

No network happens at import time. Tests inject a transport; production passes the default one.
"""

from __future__ import annotations

import gzip
import re
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone

USER_AGENT = "Sill/0.1 (desktop news reader)"
FEED_MAX = 4_000_000
PAGE_MAX = 3_000_000
TIMEOUT = 20
MAX_REDIRECTS = 5
MAX_URL = 2000

FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
PAGE_ACCEPT = "text/html, application/xhtml+xml;q=0.9, text/plain;q=0.7, */*;q=0.5"
TEXT_ACCEPT = "text/plain, text/html;q=0.8, */*;q=0.5"

class FetchError(Exception):
    """A request that could not produce a bounded response. `kind` is a stable short name."""

    def __init__(self, kind: str, message: str, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status

    def __str__(self) -> str:
        return f"{self.kind}: {self.message}"

@dataclass(frozen=True)
class HttpResponse:
    status: int
    url: str
    headers: dict[str, str]
    body: bytes

    @property
    def size(self) -> int:
        return len(self.body)

    def text(self) -> str:
        content_type = self.headers.get("content-type", "")
        charset = "utf-8"
        match = re.search(r"charset\s*=\s*['\"]?([A-Za-z0-9._-]+)", content_type, re.I)
        if match:
            charset = match.group(1)
        try:
            return self.body.decode(charset, "replace")
        except LookupError:
            return self.body.decode("utf-8", "replace")

class _TooManyRedirects(Exception):
    pass

class _Redirect(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def __init__(self, on_hop=None):
        self.on_hop = on_hop

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        if urllib.parse.urlsplit(target).scheme not in ("http", "https"):
            raise FetchError("bad_url", "redirect left http and https")
        if self.on_hop is not None:
            self.on_hop(target)
        return super().redirect_request(req, fp, code, msg, headers, target)

    def http_error_302(self, req, fp, code, msg, headers):
        try:
            return super().http_error_302(req, fp, code, msg, headers)
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                raise FetchError("too_many_redirects", "redirect limit reached") from None
            raise

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302

def _read_bounded(stream, limit: int) -> bytes:
    chunks = []
    held = 0
    while True:
        piece = stream.read(min(65536, limit + 1 - held))
        if not piece:
            break
        chunks.append(piece)
        held += len(piece)
        if held > limit:
            raise FetchError("too_large", f"response is larger than {limit} bytes")
    return b"".join(chunks)

def urllib_transport(url: str, headers: dict[str, str], timeout: float, limit: int, on_hop=None):
    """Standard-library GET. Returns (status, final_url, headers, body). Raises like a transport."""
    request = urllib.request.Request(url, headers=headers, method="GET")
    opener = urllib.request.build_opener(_Redirect(on_hop))
    try:
        with opener.open(request, timeout=timeout) as response:
            body = _read_bounded(response, limit)
            status = getattr(response, "status", None) or response.getcode()
            return status, response.geturl(), dict(response.headers.items()), body
    except urllib.error.HTTPError as exc:
        try:
            body = _read_bounded(exc, limit)
        except FetchError:
            body = b""
        return exc.code, getattr(exc, "url", url), dict(exc.headers.items()), body

def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def _decompress(body: bytes, encoding: str, limit: int) -> bytes:
    encoding = (encoding or "").strip().lower()
    if not encoding or encoding == "identity":
        return body
    if encoding == "gzip":
        machine = zlib.decompressobj(16 + zlib.MAX_WBITS)
    elif encoding == "deflate":
        machine = zlib.decompressobj()
    else:
        raise FetchError("unsupported_encoding", f"content-encoding {encoding!r}")
    try:
        out = machine.decompress(body, limit + 1)
    except zlib.error as exc:
        raise FetchError("malformed_response", f"cannot decompress: {exc}") from None
    if len(out) > limit:
        raise FetchError("too_large", f"decompressed body is larger than {limit} bytes")
    return out

def valid_url(url: str) -> bool:
    if not isinstance(url, str) or not url or len(url) > MAX_URL:
        return False
    if any(c.isspace() or ord(c) < 32 for c in url):
        return False
    parts = urllib.parse.urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname)

class Fetcher:
    """One bounded fetcher. `transport` is injected in tests; `record` keeps every request made."""

    def __init__(self, transport=None, *, timeout: float = TIMEOUT, user_agent: str = USER_AGENT,
                 clock=_stamp):
        self.transport = transport or urllib_transport
        self.timeout = timeout
        self.user_agent = user_agent
        self.clock = clock
        self.record: list[dict] = []
        self._record_lock = threading.Lock()
        self.recorder = None # optional callable(dict), called for every request

    def _log(self, entry: dict) -> None:
        with self._record_lock:
            self.record.append(entry)
        if self.recorder is not None:
            self.recorder(entry)

    def requests(self) -> list[dict]:
        """A consistent snapshot of every request made so far (thread-safe)."""
        with self._record_lock:
            return list(self.record)

    def get(self, url: str, *, limit: int = PAGE_MAX, accept: str = PAGE_ACCEPT,
            purpose: str = "page", timeout: float | None = None) -> HttpResponse:
        """GET `url` with the given cap. Returns any HTTP status; transport failures raise FetchError."""
        if not valid_url(url):
            raise FetchError("bad_url", "not an http or https address")
        clean = urllib.parse.urldefrag(url)[0]
        headers = {
            "User-Agent": self.user_agent,
            "Accept": accept,
            "Accept-Encoding": "gzip, deflate",
        }
        stamp = self.clock()
        entry = {"at": stamp, "purpose": purpose, "method": "GET", "url": clean,
                 "status": None, "bytes": 0, "outcome": "error", "final_url": None}
        hops = 0

        def on_hop(target: str) -> None:
            nonlocal hops
            hops += 1

        try:
            result = self.transport(clean, headers, self.timeout if timeout is None else timeout, limit, on_hop)
            status, final_url, raw_headers, body = result
            headers_lower = {str(k).lower(): str(v) for k, v in dict(raw_headers).items()}
            if len(body) > limit:
                raise FetchError("too_large", f"response is larger than {limit} bytes")
            body = _decompress(body, headers_lower.get("content-encoding", ""), limit)
            final_url = final_url or clean
            if not valid_url(final_url):
                raise FetchError("bad_url", "response ended at a non-http address")
            entry.update(status=int(status), bytes=len(body), outcome="ok", final_url=final_url)
            return HttpResponse(status=int(status), url=final_url,
                                headers=headers_lower, body=body)
        except FetchError as exc:
            entry["outcome"] = exc.kind
            raise
        except (TimeoutError, socket.timeout):
            entry["outcome"] = "timeout"
            raise FetchError("timeout", "the request timed out") from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, (TimeoutError, socket.timeout)):
                entry["outcome"] = "timeout"
                raise FetchError("timeout", "the request timed out") from None
            entry["outcome"] = "offline"
            raise FetchError("offline", "the host could not be reached") from None
        except (ConnectionError, OSError) as exc:
            entry["outcome"] = "offline"
            raise FetchError("offline", f"the host could not be reached: {exc.__class__.__name__}") from None
        except Exception as exc:
            if isinstance(exc, FetchError):
                entry["outcome"] = exc.kind
                raise
            entry["outcome"] = "malformed_response"
            raise FetchError("malformed_response", exc.__class__.__name__) from None
        finally:
            self._log(entry)
