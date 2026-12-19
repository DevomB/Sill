"""Explainer indexes: fetch one verified index page and take the explainer links on it.

An explainer source is an index page (from the phase-1 evidence: `explainers.json` lists only
indexes that answered 200 with at least one explainer link). The links are ordinary pages on
the same host, under the index's own path prefix (or the path the index page itself links to);
each becomes a `kind: "primer"` article with no publication date.

The index is fetched with the bounded fetcher and robots checked like any article page (an
index is not a feed). A link that is not on the same host, or not an html page, is skipped.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

MAX_LINKS = 24
MAX_TIMES = 3

@dataclass
class IndexLink:
    url: str
    title: str = ""

class _Links:
    def __init__(self, base: str) -> None:
        import html.parser

        outer = self
        self.items: list[tuple[str, str]] = []

        class Parser(html.parser.HTMLParser):
            def __init__(self) -> None:
                super().__init__(convert_charrefs=True)
                self._href: str | None = None
                self._text: list[str] = []

            def handle_starttag(self, tag, attrs):
                if tag.lower() == "a":
                    href = dict((k.lower(), v or "") for k, v in attrs).get("href")
                    self._href = href.strip() if href else None
                    self._text = []

            def handle_data(self, data):
                if self._href is not None:
                    self._text.append(data)

            def handle_endtag(self, tag):
                if tag.lower() == "a" and self._href is not None:
                    absolute = _resolve(base, self._href)
                    if absolute:
                        outer.items.append((absolute, " ".join("".join(self._text).split())))
                    self._href = None
                    self._text = []

        self._parser = Parser()

    def feed(self, markup: str) -> None:
        try:
            self._parser.feed(markup)
        except Exception:
            pass

def _resolve(base: str, href: str) -> str | None:
    if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
        return None
    absolute = urlsplit(urljoin(base, href))
    if absolute.scheme not in ("http", "https") or not absolute.netloc:
        return None
    return absolute._replace(fragment="").geturl()

def _same_host(a: str, b: str) -> bool:
    ha = (urlsplit(a).hostname or "").lower().removeprefix("www.")
    hb = (urlsplit(b).hostname or "").lower().removeprefix("www.")
    return bool(ha) and ha == hb

def _prefix(url: str) -> str:
    """The directory the index page sits in, with a trailing slash (never the bare root)."""
    path = urlsplit(url).path or "/"
    if path.endswith("/"):
        return path
    return path + "/"

def parse_index(markup: str, index_url: str, *, max_links: int = MAX_LINKS) -> list[IndexLink]:
    """The explainer links on an index page, in page order, deduplicated by address.

    A link counts when it is on the index's host, is not the index page itself, and shares the
    index's directory prefix or the index's first path segment (an index at `/explainers` links
    to `/explainers/...`; one at `/education/resources/explainers/` links beneath it).
    """
    base = index_url.rstrip("/")
    parser = _Links(index_url)
    parser.feed(markup)
    found: list[IndexLink] = []
    seen: set[str] = set()
    for url, text in parser.items:
        if len(found) >= max_links:
            break
        if not _same_host(url, index_url):
            continue
        if url.rstrip("/") == base:
            continue
        path = urlsplit(url).path or "/"
        if not path.startswith(_prefix(index_url)):
            continue
        if path.rstrip("/") == index_url.rstrip("/"):
            continue
        if url in seen:
            continue
        seen.add(url)
        found.append(IndexLink(url=url, title=" ".join(text.split())[:300]))
    return found
