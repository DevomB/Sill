"""What each proposed source's robots.txt says about the feed address and about article pages.

Usage: python3 check_robots.py          (rewrites checked-robots.json)

Sill fetches two kinds of address from a source: the feed, and the article pages the feed links to.
They are often on different hosts with different rules, so each is checked against the robots.txt
of its own host. Rules are read the way RFC 9309 says: the group for this client if there is one,
otherwise the `*` group; the longest matching rule wins and Allow wins a tie; a robots.txt answered
with a 4xx status allows everything, and one that cannot be reached allows nothing.

The honest user agent from check_sources.py is used. Only facts are written: no rule text, no page
address, nothing a publisher wrote.
"""
from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import urllib.parse
from datetime import date
from pathlib import Path

import check_sources
from check_sources import FEED_MAX, fetch, parse_feed

HERE = Path(__file__).resolve().parent
TOKEN = "sill-source-check"
PAGES = 3
_cache: dict[str, tuple[int, list[tuple[bool, str]]]] = {}
_lock = threading.Lock()


def rules_for(text: str, token: str) -> list[tuple[bool, str]]:
    """The (allow, path pattern) rules of the group that applies to `token`."""
    groups: list[tuple[list[str], list[tuple[bool, str]]]] = []
    agents: list[str] = []
    rules: list[tuple[bool, str]] = []
    in_rules = False
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if in_rules:
                groups.append((agents, rules))
                agents, rules, in_rules = [], [], False
            agents.append(value.lower())
        elif key in ("allow", "disallow") and agents:
            in_rules = True
            if value:
                rules.append((key == "allow", value))
    if agents:
        groups.append((agents, rules))
    own = [r for a, rs in groups if any(x != "*" and x in token.lower() for x in a) for r in rs]
    return own if own else [r for a, rs in groups if "*" in a for r in rs]


def allowed(rules: list[tuple[bool, str]], path: str) -> bool:
    best_len, best_allow = -1, True
    for allow, pattern in rules:
        regex = "".join(".*" if c == "*" else re.escape(c) for c in pattern.rstrip("$"))
        if re.match(regex + ("$" if pattern.endswith("$") else ""), path):
            if len(pattern) > best_len or (len(pattern) == best_len and allow):
                best_len, best_allow = len(pattern), allow
    return best_allow


def robots(host_url: str) -> tuple[int, list[tuple[bool, str]]]:
    parts = urllib.parse.urlsplit(host_url)
    origin = f"{parts.scheme}://{parts.netloc}"
    with _lock:
        if origin in _cache:
            return _cache[origin]
    status, raw, _ = fetch(origin + "/robots.txt", 500_000)
    if status == 200:
        rules = rules_for(raw.decode("utf-8", "replace"), TOKEN)
    elif 400 <= status < 500:
        rules = []                                  # unavailable: no restriction
    else:
        rules = [(False, "/")]                      # unreachable: assume everything is disallowed
    with _lock:
        _cache[origin] = (status, rules)
    return status, rules


def may_fetch(url: str) -> tuple[int, bool]:
    parts = urllib.parse.urlsplit(url)
    status, rules = robots(url)
    return status, allowed(rules, (parts.path or "/") + (f"?{parts.query}" if parts.query else ""))


def check(feed: dict) -> dict:
    status, feed_ok = may_fetch(feed["feed"])
    origin = "{0.scheme}://{0.netloc}/".format(urllib.parse.urlsplit(feed["feed"]))
    out = {"id": feed["id"], "feed_host": urllib.parse.urlsplit(feed["feed"]).netloc,
           "robots_status": status, "allowed_feed": feed_ok, "allowed_root": may_fetch(origin)[1],
           "pages_host": None, "pages_robots_status": None, "pages_checked": 0, "pages_allowed": 0}
    st, raw, _ = fetch(feed["feed"], FEED_MAX)
    try:
        links = [i["link"].strip() for i in parse_feed(raw) if i.get("link")][:PAGES] if st == 200 else []
    except Exception:
        links = []
    for link in links:
        if urllib.parse.urlsplit(link).scheme not in ("http", "https"):
            continue
        page_status, page_ok = may_fetch(link)
        out["pages_host"] = urllib.parse.urlsplit(link).netloc
        out["pages_robots_status"] = page_status
        out["pages_checked"] += 1
        out["pages_allowed"] += page_ok
    return out


def main() -> None:
    proposed = json.loads((HERE / "starter-sources.json").read_text())["proposed"]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        feeds = list(pool.map(check, proposed))
    doc = {"checked_at": date.today().isoformat(), "user_agent": check_sources.USER_AGENT,
           "note": "robots.txt of each proposed feed's host, and of the host its first article links point to, "
                   "read for a client with no group of its own. pages_allowed counts the sampled article "
                   "addresses the rules allow. A link is judged on its own host; redirects are not followed.",
           "feeds": feeds}
    (HERE / "checked-robots.json").write_text(json.dumps(doc, indent=1) + "\n")
    feed_no = [f["id"] for f in feeds if not f["allowed_feed"]]
    page_no = [f["id"] for f in feeds if f["pages_checked"] and f["pages_allowed"] < f["pages_checked"]]
    unknown = [f["id"] for f in feeds if not f["pages_checked"]]
    print(f"{len(feeds)} feeds | feed address disallowed: {feed_no} | article pages disallowed: {page_no} "
          f"| no article link to check: {unknown}")


if __name__ == "__main__":
    main()
