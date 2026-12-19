"""Article retrieval: direct fetch with robots.txt, then the full-text provider when direct fails.

The order for an article address:

1. Direct: an article page is fetched only if robots.txt allows its address (feeds are for programs
   and never pass through robots.txt). A block page or an HTTP error is a direct failure; a page
   short enough or declared not free is partial access, with the paragraphs that were read.
2. Full text: when direct retrieval fails or gives only part of the article, and the source's
   settings allow it, the configured provider (Wallhop by default) is asked for the address. A
   provider answer that is a block page is rejected and never stored as article text.
3. If neither route gives the article, the result is `none` and the caller looks for readable
   coverage of the same story.

The provider is an interface (`provider.fetch(address) -> HttpResponse`), so a fake replaces
Wallhop in tests and another service can replace it later.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from . import extract
from .http import FetchError, Fetcher, HttpResponse
from .robots import Robots

WALLHOP = "https://wallhop.io/raw/{address}"

# A page with fewer words than this is not an article: a teaser, a stub, or an error page.
MIN_FULL_WORDS = 60
# Below this, a declared-free page is partial: the lead or excerpt, not the article.
SHORT_PAGE_WORDS = 120

@dataclass
class Outcome:
    access: str  # full | partial | none
    route: str  # direct | wallhop | none
    url: str
    title: str = ""
    blocks: list = field(default_factory=list)
    word_count: int = 0
    declared_free: bool | None = None
    summary_hint: str | None = None
    reason: str = ""
    attempts: list = field(default_factory=list)
    blocked: bool = False

class FullTextProvider:
    """Interface for a full-text service: given an address, return a page or raise FetchError."""

    name = "provider"

    def fetch(self, address: str, fetcher: Fetcher) -> HttpResponse:  # pragma: no cover - interface
        raise NotImplementedError

class WallhopProvider(FullTextProvider):
    name = "wallhop"
    template = WALLHOP

    def __init__(self, template: str = WALLHOP) -> None:
        self.template = template

    def address(self, address: str) -> str:
        from urllib.parse import quote
        return self.template.format(address=quote(address, safe=":/?&=#%+,;@"))

    def fetch(self, address: str, fetcher: Fetcher) -> HttpResponse:
        return fetcher.get(self.address(address), purpose="wallhop", accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.1")

def _classify(status: int, body: str, *, content_type: str = "") -> tuple[bool, str]:
    """(ok, reason) for a direct or provider page response."""
    if extract.is_block_page(status, body):
        return False, "block_page"
    if status in (401, 402, 403, 407, 429, 451, 503):
        return False, f"http_{status}"
    if status >= 400:
        return False, f"http_{status}"
    if status >= 300:
        return False, f"redirect_status_{status}"
    return True, ""

def _body_html(body: bytes, headers: dict) -> tuple[str, bool]:
    """Decode a page: HTML when it is HTML; for PDFs or other types return plain text and a flag."""
    ctype = (headers.get("content-type") or "").lower()
    if "pdf" in ctype or body[:4] == b"%PDF":
        return "", False
    for charset in ("utf-8", "latin-1"):
        try:
            return body.decode(charset), True
        except UnicodeDecodeError:
            continue
    return body.decode("utf-8", errors="replace"), True

class Retriever:
    def __init__(self, fetcher: Fetcher | None = None, robots: Robots | None = None,
                 provider: FullTextProvider | None = None, *,
                 robustness: set[str] | None = None,
                 min_words: int = MIN_FULL_WORDS, short_words: int = SHORT_PAGE_WORDS) -> None:
        self.fetcher = fetcher or Fetcher()
        self.robots = robots or Robots(self.fetcher)
        self.provider = provider if provider is not None else WallhopProvider()
        self.robustness = robustness or set()  # source ids that require the provider
        self.min_words = min_words
        self.short_words = short_words

    def fetch_article(self, address: str, *, source_id: str | None = None,
                      full_text_retrieval: bool = True, try_provider: bool = True) -> Outcome:
        """Retrieve one article, trying the provider after direct retrieval fails."""
        attempts: list[dict] = []
        direct = self._direct(address, attempts)
        if direct is not None and direct.access == "full":
            direct.attempts = attempts
            return direct
        try_wallhop = try_provider and full_text_retrieval and (
            direct is None or direct.access == "partial" or direct.blocked)
        if try_wallhop and self.provider is not None:
            provided = self._provider(address, attempts)
            if provided is not None and provided.access == "full":
                provided.attempts = attempts
                return provided
            # A blocked or failed direct route leaves the provider's readable partial page as the
            # honest result; a direct partial page stays preferred when the provider is not better.
            if provided is not None and (direct is None or direct.blocked):
                direct = provided
        if direct is not None:
            direct.attempts = attempts
            if direct.access == "none" and any(item.get("reason") == "block_page" or item.get("outcome") == "block_page" for item in attempts):
                direct.reason = "block_page"
            return direct
        reason = attempts[-1]["reason"] if attempts else "not_checked"
        # A block page on any route is the honest reason for refusing the article.
        if any(item.get("reason") == "block_page" or item.get("outcome") == "block_page" for item in attempts):
            reason = "block_page"
        return Outcome(access="none", route="none", url=address, reason=reason, attempts=attempts)


    def _direct(self, address: str, attempts: list) -> Outcome | None:
        if not self.robots.allowed(address):
            attempts.append({"route": "direct", "outcome": "disallowed", "reason": "robots"})
            return None
        try:
            response = self.fetcher.get(address, purpose="article", accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.1")
        except FetchError as error:
            attempts.append({"route": "direct", "outcome": "error", "reason": error.kind})
            return None
        html_text, is_html = _body_html(response.body, response.headers)
        ok, reason = _classify(response.status, html_text if is_html else "", content_type=response.headers.get("content-type", ""))
        if not ok:
            # A block status (403, 429, ...) is a refusal whatever the body's type.
            attempts.append({"route": "direct", "outcome": "failed", "reason": reason, "status": response.status})
            return Outcome(access="none", route="none", url=address, reason=reason,
                           blocked=reason == "block_page")
        if not is_html:
            attempts.append({"route": "direct", "outcome": "unsupported", "reason": "not_html"})
            return None
        page = extract.extract(html_text, url=response.url)
        access, why = self._quality(page)
        attempts.append({"route": "direct", "outcome": "ok" if access == "full" else "partial" if access == "partial" else "failed",
                         "reason": why or "ok", "status": response.status, "words": page["word_count"]})
        return self._outcome(page, access, "direct", response.url, why)

    def _provider(self, address: str, attempts: list) -> Outcome | None:
        provider = self.provider
        try:
            response = provider.fetch(address, self.fetcher)
        except FetchError as error:
            attempts.append({"route": getattr(provider, "name", "provider"), "outcome": "error", "reason": error.kind})
            return None
        html_text, is_html = _body_html(response.body, response.headers)
        ok, reason = _classify(response.status, html_text if is_html else "", content_type=response.headers.get("content-type", ""))
        if not ok:
            attempts.append({"route": getattr(provider, "name", "provider"), "outcome": "rejected", "reason": reason, "status": response.status})
            return None
        if not is_html:
            attempts.append({"route": getattr(provider, "name", "provider"), "outcome": "unsupported", "reason": "not_html"})
            return None
        page = extract.extract(html_text, url=response.url)
        access, why = self._quality(page)
        if access != "full":
            attempts.append({"route": getattr(provider, "name", "provider"), "outcome": "partial" if access == "partial" else "failed",
                             "reason": why, "status": response.status, "words": page["word_count"]})
            return self._outcome(page, access, getattr(provider, "name", "provider"), response.url, why)
        attempts.append({"route": getattr(provider, "name", "provider"), "outcome": "ok", "reason": "ok", "status": response.status, "words": page["word_count"]})
        return self._outcome(page, "full", getattr(provider, "name", "provider"), response.url, "")

    def _quality(self, page: dict) -> tuple[str, str]:
        word_count = page["word_count"]
        declared = page["declared_free"]
        if word_count < self.min_words:
            return "none", "too_short"
        if declared is False:
            return "partial", "declared_not_free"
        if declared is True or word_count >= self.short_words:
            return "full", ""
        return "partial", "short_page"

    def _outcome(self, page: dict, access: str, route: str, url: str, reason: str) -> Outcome:
        return Outcome(access=access, route=route, url=url, title=page["title"], blocks=page["blocks"],
                       word_count=page["word_count"], declared_free=page["declared_free"],
                       summary_hint=page["summary_hint"], reason=reason)
