"""Check candidate feeds and how much article text direct retrieval returns.

Usage: python3 check_sources.py [--pages N] [--only id,id] [--out checked.json]

For each feed in candidates.json: one bounded GET of the feed, then one
bounded GET of up to N of its newest article pages. Only facts are written
(counts, dates, status); no publisher text is stored or printed. Standard
library only. The extractor is deliberately crude: it answers "is the full
text there for a plain GET", not "is this the final extraction".
"""
from __future__ import annotations

import argparse
import concurrent.futures
import email.utils
import gzip
import html
import html.parser
import json
import os
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import mem  # noqa: E402

USER_AGENT = "sill-source-check/0.1 (desktop feed reader)"
FEED_MAX = 4_000_000
PAGE_MAX = 3_000_000
TIMEOUT = 20
NS = {"atom": "http://www.w3.org/2005/Atom", "content": "http://purl.org/rss/1.0/modules/content/",
      "dc": "http://purl.org/dc/elements/1.1/", "rss1": "http://purl.org/rss/1.0/"}
WORD = re.compile(r"\w+(?:['’-]\w+)*")
TAG = re.compile(r"<[^>]+>")


def fetch(url: str, limit: int) -> tuple[int, bytes, str]:
    """Bounded GET. Returns (status, body, final_url); status 0 means a transport error."""
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        return 0, b"", url
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate",
        "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/html;q=0.8, */*;q=0.5"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read(limit + 1)
            if len(raw) > limit:
                return 413, b"", resp.geturl()
            enc = (resp.headers.get("Content-Encoding") or "").lower()
            if enc == "gzip":
                raw = gzip.decompress(raw)
            elif enc == "deflate":
                raw = zlib.decompress(raw)
            return resp.status, raw[: limit * 8], resp.geturl()
    except urllib.error.HTTPError as exc:
        return exc.code, b"", url
    except Exception:
        return 0, b"", url


def words(text: str) -> int:
    return len(WORD.findall(text))


def plain(markup: str | None) -> str:
    return html.unescape(TAG.sub(" ", markup or ""))


def parse_date(text: str | None) -> datetime | None:
    if not text:
        return None
    text = text.strip()
    try:
        d = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def parse_feed(raw: bytes) -> list[dict]:
    """Items of an RSS 2.0, RSS 1.0 or Atom document. DTDs are refused, not expanded."""
    head = raw[:2000].lower()
    if b"<!doctype" in head and b"<!entity" in raw[:20000].lower():
        raise ValueError("feed declares entities")
    root = ET.fromstring(raw)
    items = root.findall(".//item") or root.findall(".//rss1:item", NS)
    out = []
    if items:
        for it in items:
            def text(tag: str) -> str | None:
                el = it.find(tag, NS)
                return el.text if el is not None else None
            out.append({
                "title": text("title") or text("rss1:title"), "link": text("link") or text("rss1:link"),
                "date": parse_date(text("pubDate") or text("dc:date")),
                "categories": len(it.findall("category")) + len(it.findall("dc:subject", NS)),
                "summary_words": words(plain(text("description") or text("rss1:description"))),
                "content_words": words(plain(text("content:encoded")))})
        return out
    for en in root.findall(".//atom:entry", NS):
        link = None
        for ln in en.findall("atom:link", NS):
            if ln.get("rel") in (None, "alternate"):
                link = ln.get("href")
                break
        def atext(tag: str) -> str | None:
            el = en.find(tag, NS)
            return "".join(el.itertext()) if el is not None else None
        out.append({
            "title": atext("atom:title"), "link": link,
            "date": parse_date(atext("atom:published") or atext("atom:updated")),
            "categories": len(en.findall("atom:category", NS)),
            "summary_words": words(plain(atext("atom:summary"))),
            "content_words": words(plain(atext("atom:content")))})
    return out


class _Paragraphs(html.parser.HTMLParser):
    """Collect <p> text, inside <article> when the page has one, skipping page furniture."""
    SKIP = {"script", "style", "nav", "footer", "aside", "form", "figure", "noscript", "header", "button"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.in_article = 0
        self.in_p = False
        self.buf: list[str] = []
        self.all: list[str] = []
        self.article: list[str] = []
        self.ld: list[str] = []
        self.in_ld = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self.in_ld = True
            self.ld.append("")
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "article":
            self.in_article += 1
        elif tag == "p" and not self.skip:
            self.in_p = True
            self.buf = []

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_ld = False
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "article" and self.in_article:
            self.in_article -= 1
        elif tag == "p" and self.in_p:
            self.in_p = False
            text = " ".join("".join(self.buf).split())
            if words(text) >= 8:
                self.all.append(text)
                if self.in_article:
                    self.article.append(text)

    def handle_data(self, data):
        if self.in_ld:
            self.ld[-1] += data
        elif self.in_p and not self.skip:
            self.buf.append(data)


def _ld_values(node, key: str):
    if isinstance(node, dict):
        if key in node:
            yield node[key]
        for v in node.values():
            yield from _ld_values(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from _ld_values(v, key)


def page_facts(raw: bytes) -> dict:
    """Word count of the article text a plain GET returned, and any paywall declaration."""
    text = raw.decode("utf-8", "replace")
    p = _Paragraphs()
    try:
        p.feed(text)
    except Exception:
        pass
    ld_words, declared_free = 0, None
    for blob in p.ld:
        try:
            data = json.loads(blob)
        except ValueError:
            continue
        for body in _ld_values(data, "articleBody"):
            if isinstance(body, str):
                ld_words = max(ld_words, words(body))
        for free in _ld_values(data, "isAccessibleForFree"):
            declared_free = str(free).lower() not in ("false", "0")
    para = p.article if words(" ".join(p.article)) >= 120 else p.all
    return {"words": max(ld_words, words(" ".join(para))), "paragraphs": len(para),
            "declared_free": declared_free}


def classify(page_words: int, declared_free: bool | None, summary_words: int) -> str:
    if page_words >= 250 and declared_free is not False:
        return "full"
    if page_words >= max(40, summary_words + 20):
        return "partial"
    return "none"


def check(feed: dict, pages: int) -> dict:
    t0 = time.monotonic()
    status, raw, _ = fetch(feed["url"], FEED_MAX)
    fact = {"id": feed["id"], "name": feed["name"], "kind": feed["kind"], "areas": feed["areas"],
            "url": feed["url"], "feed_status": status, "feed_bytes": len(raw)}
    if status != 200 or not raw:
        fact["result"] = "feed unavailable"
        return fact
    try:
        items = parse_feed(raw)
    except Exception as exc:
        fact["result"] = f"feed not parseable ({type(exc).__name__})"
        return fact
    if not items:
        fact["result"] = "feed has no items"
        return fact
    now = datetime.now(timezone.utc)
    dates = sorted((i["date"] for i in items if i["date"]), reverse=True)
    week = [d for d in dates if (now - d).total_seconds() < 7 * 86400]
    fact.update({
        "items": len(items), "dated_items": len(dates),
        "newest_age_hours": round((now - dates[0]).total_seconds() / 3600, 1) if dates else None,
        "items_last_7_days": len(week),
        "items_with_categories": sum(1 for i in items if i["categories"]),
        "median_summary_words": int(statistics.median(i["summary_words"] for i in items)),
        "median_feed_content_words": int(statistics.median(i["content_words"] for i in items)),
        "pages": []})
    for item in [i for i in items if i["link"]][:pages]:
        st, body, final = fetch(item["link"].strip(), PAGE_MAX)
        pf = page_facts(body) if st == 200 else {"words": 0, "paragraphs": 0, "declared_free": None}
        pf["status"] = st
        pf["is_pdf"] = body[:5] == b"%PDF-" or final.lower().endswith(".pdf")
        pf["access"] = classify(pf["words"], pf["declared_free"], item["summary_words"])
        fact["pages"].append(pf)
    got = [p["access"] for p in fact["pages"]]
    fact["direct_access"] = ("full" if got and all(a == "full" for a in got)
                             else "none" if all(a == "none" for a in got) else "mixed")
    fact["result"] = "ok"
    fact["seconds"] = round(time.monotonic() - t0, 1)
    return fact


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--only", default="")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default=str(HERE / "checked.json"))
    ap.add_argument("--candidates", default=str(HERE / "candidates.json"))
    ap.add_argument("--user-agent", default=USER_AGENT)
    args = ap.parse_args()
    globals()["USER_AGENT"] = args.user_agent
    feeds = json.loads(Path(args.candidates).read_text())["feeds"]
    if args.only:
        wanted = set(args.only.split(","))
        feeds = [f for f in feeds if f["id"] in wanted]

    peak = {"pss": 0.0, "samples": 0}
    done = threading.Event()

    def sample() -> None:
        while not done.wait(0.05):
            peak["pss"] = max(peak["pss"], mem.rollup()["Pss"])
            peak["samples"] += 1

    threading.Thread(target=sample, daemon=True).start()
    t0 = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        facts = list(pool.map(lambda f: check(f, args.pages), feeds))
    done.set()
    elapsed = time.monotonic() - t0

    print(f"{'id':22s} {'kind':8s} {'feed':>4s} {'items':>5s} {'7d':>4s} {'age h':>7s} {'cat':>4s} "
          f"{'sum w':>5s} {'feed w':>6s}  pages (words/access)")
    for f in facts:
        if f["result"] != "ok":
            print(f"{f['id']:22s} {f['kind']:8s} {f['feed_status']:>4d}  {f['result']}")
            continue
        pages = " ".join(f"{p['words']}/{p['access']}" + ("/pdf" if p["is_pdf"] else "")
                         + ("" if p["status"] == 200 else f"[{p['status']}]") for p in f["pages"])
        age = "" if f["newest_age_hours"] is None else f"{f['newest_age_hours']:.0f}"
        print(f"{f['id']:22s} {f['kind']:8s} {f['feed_status']:>4d} {f['items']:>5d} {f['items_last_7_days']:>4d} "
              f"{age:>7s} {f['items_with_categories']:>4d} {f['median_summary_words']:>5d} "
              f"{f['median_feed_content_words']:>6d}  {pages}")
    ok = [f for f in facts if f["result"] == "ok"]
    pages = [p for f in ok for p in f["pages"]]
    hwm = next(int(l.split()[1]) * 1024 / 1e6 for l in open("/proc/self/status") if l.startswith("VmHWM"))
    summary = {
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "user_agent": USER_AGENT, "feeds_checked": len(facts), "feeds_ok": len(ok),
        "pages_fetched": len(pages), "pages_full": sum(p["access"] == "full" for p in pages),
        "pages_partial": sum(p["access"] == "partial" for p in pages),
        "pages_none": sum(p["access"] == "none" for p in pages),
        "elapsed_seconds": round(elapsed, 1), "workers": args.workers,
        "memory": {"peak_pss_mb_sampled_every_50ms": round(peak["pss"], 1), "samples": peak["samples"],
                   "vmhwm_rss_mb": round(hwm, 1), "cgroup_memory_peak_mb": mem.cgroup_peak()}}
    print(json.dumps(summary, indent=1))
    Path(args.out).write_text(json.dumps({"summary": summary, "feeds": facts}, indent=1) + "\n")


if __name__ == "__main__":
    main()
