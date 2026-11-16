"""How often Wallhop returns more of a metered article than a plain request does. Phase 1 only.

Usage: python3 check_wallhop.py           (lists the addresses it would send, and sends nothing)
       python3 check_wallhop.py --send    (sends each one Wallhop's robots.txt allows, and
                                           rewrites checked-wallhop.json)
       python3 check_wallhop.py --send --despite-robots
                                          (sends them whatever robots.txt says; for the user to run)

Wallhop is a third-party service at wallhop.io. Each address given to it leaves this machine, so
the user allowed "a handful" for this measurement: one article from each of the four sources whose
pages returned only an excerpt to a plain request, and never more than MAX_ADDRESSES in a run.

For each address: a plain GET, then one GET of https://wallhop.io/raw/<address>. Both use the
honest user agent from check_sources.py. Only facts are written: sizes, counts and times. The
addresses are printed, for the phase record, and are not written to the file. No article text is
kept.

Wallhop's robots.txt disallows these addresses to an automated client, so --send alone stops at
each one and sends nothing, which is what the run of 2026-11-15 did. The user was told, and
decided that day that Sill uses Wallhop as the brief says all the same (the phase record has the
words). --despite-robots sends on that decision and writes what robots.txt said beside each
result. Agent A's session was refused permission to run that form and did not look for another
way, so it has been run by nobody. It is the user's to run.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
from datetime import date
from pathlib import Path

import check_sources
from check_robots import may_fetch
from check_sources import FEED_MAX, PAGE_MAX, _Paragraphs, fetch, page_facts, parse_feed, words

HERE = Path(__file__).resolve().parent
SERVICE = "https://wallhop.io/raw/"
SOURCES = ("marketwatch-top", "nyt-economy", "fortune", "project-syndicate")
MAX_ADDRESSES = 5
FULL_WORDS = 250          # the same line check_sources.py draws for a full text


def paragraphs(raw: bytes) -> list[str]:
    p = _Paragraphs()
    try:
        p.feed(raw.decode("utf-8", "replace"))
    except Exception:
        pass
    return p.article if words(" ".join(p.article)) >= 120 else p.all


def newest_address(feed_url: str) -> str | None:
    """The first article link in the feed, without its query string or fragment."""
    status, raw, _ = fetch(feed_url, FEED_MAX)
    if status != 200:
        return None
    for item in parse_feed(raw):
        link = (item.get("link") or "").strip()
        parts = urllib.parse.urlsplit(link)
        if parts.scheme in ("http", "https") and parts.netloc:
            return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    return None


def measure(source: str, address: str, despite_robots: bool = False) -> dict:
    status, raw, _ = fetch(address, PAGE_MAX)
    direct = {"status": status, **page_facts(raw)} if status == 200 else {"status": status, "words": 0, "paragraphs": 0}
    excerpt = paragraphs(raw)[:3] if status == 200 else []
    out = {"id": source, "direct": direct}
    target = SERVICE + address
    robots_status, allowed = may_fetch(target)
    hop: dict = {"robots_status": robots_status, "robots_allows": allowed}
    out["wallhop"] = hop
    if not allowed and not despite_robots:
        out["result"] = "not sent: Wallhop's robots.txt disallows it"
        return out
    hop["sent_despite_robots"] = not allowed
    t0 = time.monotonic()
    status, raw, _ = fetch(target, PAGE_MAX)
    hop.update({"status": status, "seconds": round(time.monotonic() - t0, 1), "bytes": len(raw)})
    if status != 200:
        out["result"] = "refused or failed"
        return out
    facts = page_facts(raw)
    text = " ".join(paragraphs(raw))
    hop.update({"words": facts["words"], "paragraphs": facts["paragraphs"],
                # the same article, not a block page: a paragraph of the plain excerpt is in it
                "has_a_paragraph_of_the_excerpt": any(p in text for p in excerpt) if excerpt else None})
    more = facts["words"] - direct["words"]
    if facts["words"] >= FULL_WORDS and more >= max(100, direct["words"] // 2):
        out["result"] = "more text than the plain request"
    elif facts["words"] >= direct["words"] * 0.9:
        out["result"] = "the same text as the plain request"
    else:
        out["result"] = "less text than the plain request"
    return out


def main() -> int:
    args = sys.argv[1:]
    if args not in ([], ["--send"], ["--send", "--despite-robots"]):
        print(__doc__)
        return 2
    send, despite_robots = "--send" in args, "--despite-robots" in args
    feeds = {f["id"]: f["url"] for f in json.loads((HERE / "candidates.json").read_text())["feeds"]}
    addresses = [(s, newest_address(feeds[s])) for s in SOURCES]
    addresses = [(s, a) for s, a in addresses if a][:MAX_ADDRESSES]
    for source, address in addresses:
        print(f"{'send' if send else 'would send'}  {source:18} {address}")
    if not send:
        return 0
    check_sources.TIMEOUT = 45          # Wallhop fetches the page itself before it answers
    rows = []
    for source, address in addresses:
        rows.append(measure(source, address, despite_robots))
        time.sleep(2)                   # one at a time, unhurried
    doc = {"checked_at": date.today().isoformat(), "user_agent": check_sources.USER_AGENT,
           "service": SERVICE + "<address>", "addresses_sent": sum("status" in r["wallhop"] for r in rows),
           "note": "One article from each source whose pages gave a plain request only an excerpt. words and "
                   "paragraphs are counted the way check_sources.py counts them. No address is written here; "
                   "the phase record says what was sent.",
           "articles": rows}
    (HERE / "checked-wallhop.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(doc, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
