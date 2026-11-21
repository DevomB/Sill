"""Words: the one place that says what the library's search compares.

A word is a run of letters and digits, with any combining marks and joiners that follow one. Two words
are the same when they fold to the same text, so case is ignored and nothing else is. A query matches where its words
stand next to each other and in order; the match starts at the start of a word, and only the query's last
word may end inside one.

A match never starts or ends inside a character as a reader sees it (clusters.py). Where the edge of
a word or of the matched part would, the match grows to the edge of that character.

The search index stores a key for each word, never the word, so that SQLite's idea of a word can never
differ from this file's. Positions are Unicode code points, as the contract's spans are.
"""

from __future__ import annotations

import unicodedata

from .clusters import splits

MAX_SPANS = 8          # what a match may carry
SNIPPET = 400          # the longest text a match may carry, in code points
LEAD = 80              # how much of a long text is kept before the first match

_MARKS = ("Mn", "Mc", "Me")
_JOINERS = "\u200c\u200d"
_GAP = "x"             # never a key: it keeps a phrase from running across two pieces of text


def fold(word: str) -> str:
    return unicodedata.normalize("NFC", word.casefold())


def spans_of_words(text: str) -> list[tuple[int, int]]:
    """Where each word of `text` starts and ends."""
    found = []
    start = None
    for i, char in enumerate(text):
        inside = char.isalnum() or (
            start is not None and (unicodedata.category(char) in _MARKS or char in _JOINERS)
        )
        if inside and start is None:
            start = i
        elif not inside and start is not None:
            found.append((start, i))
            start = None
    if start is not None:
        found.append((start, len(text)))
    return found


def folded(text: str) -> list[str]:
    return [fold(text[a:b]) for a, b in spans_of_words(text)]


def query(text: str) -> list[str]:
    """The folded words of a query. Empty when it has no letter or digit."""
    return folded(text)


def _key(word: str) -> str:
    return word.encode("utf-8").hex()


def keys(pieces) -> str:
    """What the index stores for some pieces of text: a key for each word, a gap between pieces."""
    return f" {_GAP} ".join(" ".join(_key(word) for word in folded(piece)) for piece in pieces)


def phrase(wanted: list[str]) -> str:
    """The index's own query for these folded words: a phrase whose last word may be the start of one."""
    return '"' + " ".join(_key(word) for word in wanted) + '" *'


def _end_inside(text: str, start: int, end: int, wanted: str) -> int:
    """Where the part of the word at [start, end) that `wanted` matched ends."""
    # Folding never makes a text shorter than a third of itself or longer than three times itself,
    # so the part is found within a few characters of the wanted length, however long the word is.
    for stop in range(start + 1, min(end, start + 3 * len(wanted) + 1)):
        if fold(text[start:stop]).startswith(wanted):
            end = stop
            break
    while splits(text, end):
        end += 1
    return end


def find(text: str, wanted: list[str], most: int = MAX_SPANS) -> list[tuple[int, int]]:
    """Where `wanted` matches in `text`: at most `most` places, in order, none overlapping."""
    if not wanted:
        return []
    places = spans_of_words(text)
    have = [fold(text[a:b]) for a, b in places]
    count = len(wanted)
    found = []
    i = 0
    while i + count <= len(have) and len(found) < most:
        last = i + count - 1
        if have[i:last] == wanted[:-1] and have[last].startswith(wanted[-1]):
            start = places[i][0]
            end = _end_inside(text, places[last][0], places[last][1], wanted[-1])
            while splits(text, start):      # a joiner or a sign that binds to the word stands before it
                start -= 1
            if not found or start >= found[-1][1]:
                found.append((start, end))
            i += count
        else:
            i += 1
    return found


def snippet(text: str, wanted: list[str]) -> tuple[str, list[tuple[int, int]]] | None:
    """The part of `text` to show for a match and where the matches fall in it, or None without a match.

    A text of at most SNIPPET code points is shown whole. A longer one is cut to a run of whole words
    that starts a little before the first match.
    """
    first = find(text, wanted, most=1)
    if not first:
        return None
    if len(text) <= SNIPPET:
        return text, find(text, wanted)
    start, _ = first[0]
    places = spans_of_words(text)
    begin = start
    for a, _b in places:
        if start - LEAD <= a <= start and not splits(text, a):
            begin = a
            break
    stop = begin
    for _a, b in places:
        if begin < b <= begin + SNIPPET and not splits(text, b):
            stop = b
    if stop == begin:
        # One word longer than a snippet: cut it where a character ends.
        stop = begin + SNIPPET
        while stop > begin and splits(text, stop):
            stop -= 1
        if stop == begin:
            # One character longer than a snippet. Nothing shorter than a part of it can be shown.
            stop = begin + SNIPPET
    spans = []
    for a, b in find(text[begin:], wanted):
        if a >= stop - begin:
            break
        spans.append((a, min(b, stop - begin)))
    if not spans:
        # The first match starts past the cut: only when a word or a gap is longer than a snippet.
        return snippet(text[start:], wanted) if start > begin else None
    return text[begin:stop], spans
