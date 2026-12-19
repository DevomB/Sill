"""robots.txt for article pages. Feeds are exempt: they are published for programs to read.

The brief says Sill respects a site's robots.txt for pages, and reads a feed even where that site's
robots.txt disallows the feed address. This module is only called for page retrieval (and provider
calls), never for feeds.

Rules follow RFC 9309 closely enough for real sites: the most specific user-agent group wins over `*`,
longest matching path wins, Allow wins ties, `*` matches any run and a trailing `$` anchors the end.
A missing rules file allows pages; a 401, 403, 429, 5xx, or a connection failure refuses, so a
site that cannot say no is not assumed to say yes.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field

from .http import FetchError, PAGE_MAX, TEXT_ACCEPT

AGENT = "sill"

@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, pattern)

def _parse(text: str) -> list[_Group]:
    groups: list[_Group] = []
    current: _Group | None = None
    saw_rule = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            if current is None or saw_rule:
                current = _Group()
                groups.append(current)
                saw_rule = False
            current.agents.append(value.lower())
        elif key in ("allow", "disallow") and current is not None:
            saw_rule = True
            if value:
                current.rules.append((key == "allow", value))
    return groups

def _pattern_to_regex(pattern: str) -> re.Pattern[str]:
    anchored = pattern.endswith("$")
    core = pattern[:-1] if anchored else pattern
    parts = core.split("*")
    body = ".*".join(re.escape(part) for part in parts)
    return re.compile("^" + body + ("$" if anchored else ""))

def _matches(pattern: str, target: str) -> bool:
    return _pattern_to_regex(pattern).match(target) is not None

def allowed_by(text: str, url: str, agent: str = AGENT) -> bool:
    """Whether a parsed robots.txt permits fetching `url` as `agent`."""
    path = urllib.parse.urlsplit(url)
    target = path.path or "/"
    if path.query:
        target += "?" + path.query
    groups = _parse(text)
    specific = [g for g in groups if any(agent in a for a in g.agents)]
    general = [g for g in groups if any(a == "*" for a in g.agents)]
    chosen = specific or general
    best: tuple[int, bool] | None = None  # (length, allow)
    for group in chosen:
        for allow, pattern in group.rules:
            if _matches(pattern, target):
                candidate = (len(pattern), allow)
                if best is None or candidate[0] > best[0] or (candidate[0] == best[0] and allow):
                    best = candidate
    return True if best is None else best[1]

class Robots:
    """Caches robots.txt per origin. `allowed(url)` answers whether a page may be fetched."""

    def __init__(self, fetcher, *, agent: str = AGENT):
        self.fetcher = fetcher
        self.agent = agent
        self._cache: dict[str, tuple[bool, str]] = {}  # origin -> (reachable, rules text)
        self.rules_seen: list[dict] = []

    def _load(self, origin: str) -> tuple[bool, str]:
        if origin in self._cache:
            return self._cache[origin]
        target = origin + "/robots.txt"
        try:
            response = self.fetcher.get(target, limit=PAGE_MAX, accept=TEXT_ACCEPT, purpose="robots")
        except FetchError as exc:
            # Cannot read the rules: do not assume permission.
            result = (False, f"error:{exc.kind}")
            self._cache[origin] = result
            self.rules_seen.append({"origin": origin, "status": None, "outcome": exc.kind, "rule": "disallow-all"})
            return result
        status = response.status
        if status == 200:
            text = response.text()
            self._cache[origin] = (True, text)
            self.rules_seen.append({"origin": origin, "status": status, "outcome": "ok"})
            return True, text
        if status in (401, 403, 429) or status >= 500:
            self._cache[origin] = (False, f"status:{status}")
            self.rules_seen.append({"origin": origin, "status": status, "outcome": "disallow-all"})
            return False, f"status:{status}"
        # 404/410 and other 4xx: no rules file, allowed.
        self._cache[origin] = (True, "")
        self.rules_seen.append({"origin": origin, "status": status, "outcome": "allowed"})
        return True, ""

    def allowed(self, url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return False
        origin = f"{parts.scheme}://{parts.netloc}"
        reachable, text = self._load(origin)
        if not reachable:
            return False
        return allowed_by(text, url, self.agent)
