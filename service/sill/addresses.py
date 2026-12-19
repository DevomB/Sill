"""Canonical addresses and article ids.

An article's id is derived from its canonical address, so the same article has the same id on any
machine (contract/README.md). The canonical address:

- keeps only http and https, drops credentials, the fragment, and the default port (80, 443);
- lowercases scheme and host, strips a leading `www.`, and drops a trailing dot;
- removes trailing dots from the path, collapses repeated slashes, resolves dot segments;
- removes one trailing slash except on the root path;
- removes tracking query parameters (utm_*, fbclid, gclid, ...), keeps the rest in a stable order,
  and drops the query when nothing remains;
- keeps percent-escapes as they are, except that unreserved characters are decoded.

The id is `a_` plus the first 40 characters of the base32 SHA-256 of the canonical address in lower
case (32 characters would also fit; 40 is used because the contract allows up to 40).
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING = {
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "mc_cid", "mc_eid", "igshid",
    "yclid", "_hsenc", "_hsmi", "hsctatracking", "mkt_tok", "vero_id", "oly_enc_id", "oly_anon_id",
    "spm", "ref", "ref_src", "ref_url", "cmpid", "smid", "smtyp", "sr_share", "ocid", "at_medium",
    "at_campaign", "at_custom1", "at_custom2", "at_custom3", "at_custom4", "xtor", "cid", "ncid",
    "srcref", "partner", "share", "via", "ito", "guccounter", "guce_referrer",
    "guce_referrer_sig", "s_cid", "pk_campaign", "pk_source", "pk_medium", "__twitter_impression",
}
TRACKING_PREFIXES = ("utm_", "at_custom", "pk_", "mc_", "hsa_", "ga_")

_UNRESERVED = re.compile(r"%([0-9A-Fa-f]{2})")
_SAFE_UNRESERVED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_DEFAULT_PORTS = {"http": "80", "https": "443"}

class AddressError(ValueError):
    """Not an address Sill will fetch or identify."""

def _decode_unreserved(match: re.Match) -> str:
    char = chr(int(match.group(1), 16))
    return char if char in _SAFE_UNRESERVED else match.group(0)

def _dot_segments(path: str) -> str:
    parts: list[str] = []
    for segment in path.split("/"):
        if segment == ".":
            continue
        if segment == "..":
            if parts:
                parts.pop()
            continue
        parts.append(segment)
    trailing = path.endswith(("/.", "/.."))
    joined = "/".join(parts)
    if trailing and not joined.endswith("/"):
        joined += "/"
    return joined

def _host(host: str) -> str:
    host = host.lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host

def canonical(url: str) -> str:
    """The canonical address for `url`; raises AddressError if it is not an http(s) address."""
    if not isinstance(url, str) or not url.strip() or len(url) > 4000:
        raise AddressError("empty or oversized address")
    url = url.strip()
    try:
        parts = urlsplit(url)
    except ValueError as error:
        raise AddressError("unparseable address") from error
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS:
        raise AddressError("only http and https addresses")
    host = parts.hostname
    if not host:
        raise AddressError("address has no host")
    if any(ch.isspace() or ord(ch) < 32 for ch in host):
        raise AddressError("host holds whitespace or control characters")
    host = _host(host)
    try:
        ascii_host = host.encode("idna").decode("ascii") if not host.isascii() else host
    except UnicodeError as error:
        raise AddressError("bad host name") from error
    port = parts.port if parts.port is not None else None
    netloc = f"[{ascii_host}]" if ":" in ascii_host else ascii_host
    if port is not None and str(port) != _DEFAULT_PORTS[scheme]:
        netloc += f":{port}"
    path = _UNRESERVED.sub(_decode_unreserved, parts.path or "/")
    path = re.sub(r"/{2,}", "/", path)
    path = _dot_segments(path)
    if not path.startswith("/"):
        path = "/" + path
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(key, value) for key, value in pairs
            if key.lower() not in TRACKING and not key.lower().startswith(TRACKING_PREFIXES)]
    kept.sort(key=lambda pair: (pair[0], pair[1]))
    query = urlencode(kept, doseq=True, safe=":/,@!$'()*+;")
    return urlunsplit((scheme, netloc, path, query, ""))

def article_id(url: str) -> str:
    """The article id for an address: `a_` plus 40 lowercase base32 characters."""
    address = canonical(url)
    digest = hashlib.sha256(address.encode("utf-8")).digest()
    import base64
    token = base64.b32encode(digest).decode("ascii").lower().rstrip("=")
    return "a_" + token[:40]

def same(a: str, b: str) -> bool:
    """Whether two addresses are the same article by canonical address."""
    try:
        return canonical(a) == canonical(b)
    except AddressError:
        return False
