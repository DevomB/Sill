"""Text rules shared by extraction, feeds and article building: NFC, no control characters.

The contract forbids control characters (Unicode category Cc) and U+2028/U+2029 in every stored
string, and requires NFC. Source text is normalized before it is measured or stored. Line breaks
are structure, not characters: blocks, list items and code lines never contain them.
"""

from __future__ import annotations

import re
import unicodedata

from .clusters import boundary

_WS = re.compile(r"[ \t\r\n\f\v]+")
_SPACE = re.compile(r" {2,}")

class ControlCharacterError(ValueError):
    """A string still holds a character the contract cannot store."""

def clean(text: str | None, *, keep_lines: bool = False) -> str:
    """NFC text with no control characters and no U+2028/U+2029.

    Ordinary whitespace (tab, newline, form feed, U+2028/U+2029) becomes a space, or a newline when
    `keep_lines`; other control characters are removed. Runs of spaces collapse.
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    out: list[str] = []
    for char in text:
        category = unicodedata.category(char)
        if char in "\u2028\u2029" or category == "Cc":
            if char in "\r\n" and keep_lines:
                out.append("\n")
            elif char in "\u2028\u2029":
                out.append(" ")
            elif char in "\t\f\v":
                out.append(" ")
            # other control characters are dropped
        else:
            out.append(char)
    joined = "".join(out)
    if keep_lines:
        return "\n".join(" ".join(part.split()) for part in joined.split("\n"))
    return " ".join(joined.split())

def clean_inline(text: str | None) -> str:
    """One line of source text: NFC, no control characters, single spaces, trimmed."""
    return clean(text, keep_lines=False)

def has_forbidden(text: str) -> bool:
    """Whether `text` holds a control character or U+2028/U+2029."""
    return any(unicodedata.category(c) == "Cc" or c in "\u2028\u2029" for c in text)

def check_clean(text: str) -> str:
    """Raise ControlCharacterError if `text` breaks the storage rule; return it otherwise."""
    if has_forbidden(text):
        raise ControlCharacterError("control character in stored text")
    if unicodedata.normalize("NFC", text) != text:
        raise ControlCharacterError("stored text is not NFC")
    return text

def clip(text: str, limit: int) -> str:
    """At most `limit` code points, cut on a grapheme boundary, without trailing space."""
    text = clean_inline(text)
    if len(text) <= limit:
        return text
    cut = limit
    while cut > 0 and not boundary(text, cut):
        cut -= 1
    return text[:cut].rstrip()

def words(text: str) -> int:
    """Words in already-clean text, by the same rule the reader/search uses."""
    count = 0
    inside = False
    for char in text:
        alnum = char.isalnum()
        if alnum and not inside:
            count += 1
        inside = alnum or inside and (unicodedata.category(char) in ("Mn", "Mc", "Me") or char in "\u200c\u200d")
        if not alnum and unicodedata.category(char) not in ("Mn", "Mc", "Me") and char not in "\u200c\u200d":
            inside = False
    return count

def plain_markup(markup: str | None) -> str:
    """Text of a short markup fragment (a feed summary) with tags removed."""
    if not markup:
        return ""
    # Feed summaries are untrusted fragments: never parse entities beyond the five XML ones here;
    # the feed parser has already decoded XML entities.
    text = re.sub(r"<[^>]{0,4000}>", " ", markup)
    replacements = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&apos;": "'"}
    for old, new in replacements.items():
        text = text.replace(old, new)
    return clean_inline(text)
