"""Source-paragraph extraction: HTML to contract blocks, with no invented text.

The extractor walks a page's HTML and keeps source paragraphs and their structure: headings, lists,
block quotes, tables (as far as the contract's rectangular rule allows), preformatted code, math and
figures as real source content, and placeholders for content that cannot be represented. Inline
marks (em, strong, code, sup, sub, link) become spans in code points, always on grapheme boundaries.
All text is NFC; control characters are removed; line breaks become block boundaries.

Page furniture is skipped: scripts, styles, navigation, headers, footers, asides, forms, buttons,
hidden elements and share/related widgets. When the page has an `<article>` (or a semantic `main`)
with real paragraph text, only that region is read; otherwise the body is read with furniture
skipped.

A page can be a block page: a challenge or "access denied" interstitial rather than article text.
`is_block_page` recognizes the common shapes and such a page is never accepted as article text.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .clusters import boundary
from .textnorm import clean, clean_inline, words

MAX_BLOCKS = 2000
MAX_TEXT = 20_000
MAX_HEADING = 400
MAX_LIST_ITEMS = 200
MAX_LIST_TEXT = 4000
MAX_TABLE_ROWS = 200
MAX_TABLE_CELLS = 20
MAX_TABLE_CELL = 400
MAX_CODE_LINES = 2000
MAX_CODE_LINE = 2000
MAX_MATH = 4000
MAX_CAPTION = 1000

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
        "source", "track", "wbr"}
SKIP = {"script", "style", "noscript", "template", "nav", "header", "footer", "aside", "form",
        "button", "select", "textarea", "menu", "dialog"}
SECTION = {"article", "main"}
BLOCK = {"address", "article", "aside", "blockquote", "details", "div", "dl", "fieldset", "figcaption",
         "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hgroup", "hr",
         "li", "main", "nav", "ol", "p", "pre", "section", "table", "ul"}
INLINE_MARKS = {"em": "em", "i": "em", "strong": "strong", "b": "strong", "code": "code",
                "kbd": "code", "samp": "code", "tt": "code", "sup": "sup", "sub": "sub"}
PASS_INLINE = {"span", "small", "mark", "u", "abbr", "cite", "q", "time", "label", "p", "bdi", "bdo", "wbr"}
# Class and id tokens that mark page furniture when they appear as a whole token with an optional
# content- word. A bare "share" or "cookie" theme class is too common to skip a whole subtree.
BOILERPLATE = re.compile(
    r"(?:^|\s)(?:[a-z-]*(?:share|sharing|social|related|newsletter|subscribe|signup|advert|advertisement|"
    r"cookie|consent|breadcrumb|sidebar|comments|comment-list|author-bio|skip-link|"
    r"site-header|site-footer|site-nav|nav-share|promo-box|share-tools|related-posts|newsletter-signup))"
    r"[\w-]*(?=\s|$)", re.I)
BOILERPLATE_ROLE = {"navigation", "banner", "contentinfo", "complementary", "search", "dialog",
                    "menu", "menubar", "toolbar"}

BLOCK_PAGE_PATTERNS = [
    re.compile(r"attention required!?\s*\|\s*cloudflare", re.I),
    re.compile(r"just a moment\.\.\.", re.I),
    re.compile(r"checking if the site connection is secure", re.I),
    re.compile(r"verify (?:that )?you are (?:a )?human|are you a robot|human verification", re.I),
    re.compile(r"access to this page has been denied", re.I),
    re.compile(r"you have been blocked|you are (?:currently )?blocked|access denied", re.I),
    re.compile(r"enable javascript and cookies to continue", re.I),
    re.compile(r"please enable cookies", re.I),
    re.compile(r"request unsuccessful\.\s*incapsula", re.I),
    re.compile(r"cf-challenge|challenge-platform|cf_chl_|cf-turnstile|g-recaptcha|h-captcha", re.I),
    re.compile(r"unusual traffic from your computer", re.I),
    re.compile(r"this content is (?:not available|unavailable) in your (?:region|country)", re.I),
    re.compile(r"<title>\s*(?:403 forbidden|access denied|just a moment|attention required)", re.I),
]
BLOCK_STATUS = {401, 402, 403, 407, 429, 451, 503}

def is_block_page(status: int | None, html_text: str, *, title: str = "") -> bool:
    """Whether a response is a block/interstitial page rather than article text."""
    haystack = (title or "") + "\n" + (html_text or "")
    if len(haystack) > 300_000:
        head = haystack[:250_000]
        haystack = head + "\n" + haystack[-50_000:]
    for pattern in BLOCK_PAGE_PATTERNS:
        if pattern.search(haystack):
            return True
    return status in BLOCK_STATUS

@dataclass
class RawNode:
    tag: str
    attrs: dict[str, str]
    children: list = field(default_factory=list)
    parent: "RawNode | None" = None
    index: int = 0

class _Tree(HTMLParser):
    """A tolerant HTML tree. Text keeps its characters; entities are decoded once."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = RawNode("#root", {})
        self.stack: list[RawNode] = [self.root]
        self.title_parts: list[str] = []
        self._in_title = False
        self._counter = 0

    def _node(self, tag: str, attrs) -> RawNode:
        attributes = {}
        for key, value in attrs:
            key = str(key).lower()
            if key not in attributes:
                attributes[key] = value if value is not None else ""
        self._counter += 1
        parent = self.stack[-1]
        node = RawNode(tag, attributes, [], parent, self._counter)
        parent.children.append(node)
        return node

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        node = self._node(tag, attrs)
        if tag == "title":
            self._in_title = True
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        node = self._node(tag, attrs)
        if tag == "title":
            self._in_title = False

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
        if tag in VOID:
            return
        for pos in range(len(self.stack) - 1, 0, -1):
            if self.stack[pos].tag == tag:
                del self.stack[pos:]
                break

    def handle_data(self, data):
        if self._in_title:
            self.title_parts.append(data)
            return
        if self.stack[-1].tag == "#root":
            return
        self.stack[-1].children.append(data)

def _parse_html(markup: str) -> tuple[RawNode, str]:
    tree = _Tree()
    try:
        tree.feed(markup)
        tree.close()
    except Exception:
        pass
    return tree.root, clean_inline("".join(tree.title_parts))

def _iter(node: RawNode):
    """Document-order walk of element descendants."""
    stack = [iter(node.children)]
    while stack:
        try:
            child = next(stack[-1])
        except StopIteration:
            stack.pop()
            continue
        if isinstance(child, RawNode):
            yield child
            stack.append(iter(child.children))


def _is_boilerplate(node: RawNode) -> bool:
    if node.attrs.get("role", "").lower() in BOILERPLATE_ROLE:
        return True
    text = node.attrs.get("class", "") + " " + node.attrs.get("id", "")
    return bool(text.strip() and BOILERPLATE.search(text))

def _hidden(node: RawNode) -> bool:
    if "hidden" in node.attrs or node.attrs.get("aria-hidden", "").lower() == "true":
        return True
    style = node.attrs.get("style", "").replace(" ", "").lower()
    return "display:none" in style or "visibility:hidden" in style

def _skipped(node: RawNode) -> bool:
    """Node whose subtree is not article content."""
    return node.tag in SKIP or _hidden(node) or _is_boilerplate(node)

def _visible_len(node: RawNode) -> int:
    """Rough count of visible characters under `node`, skipping furniture."""
    total = 0
    stack: list = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            total += len(item.strip())
        elif isinstance(item, RawNode):
            if item.tag in SKIP or _hidden(item) or _is_boilerplate(item):
                continue
            stack.extend(item.children)
    return total

def _select_region(root: RawNode) -> RawNode:
    """The content region: the article/main with the most visible text, else body, else root."""
    best: RawNode | None = None
    best_score = 0
    for node in _iter(root):
        if node.tag not in SECTION or _hidden(node) or _is_boilerplate(node):
            continue
        score = _visible_len(node)
        if score > best_score:
            best, best_score = node, score
    if best is not None and best_score >= 200:
        return best
    for node in _iter(root):
        if node.tag == "body":
            return node
    return root

def _raw_text(node: RawNode) -> str:
    parts: list[str] = []
    stack: list = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, RawNode):
            stack.extend(reversed(item.children))
    return "".join(parts)

def _visible_text(node: RawNode, *, keep_lines: bool = False) -> str:
    parts: list[str] = []
    stack: list = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, RawNode):
            if item.tag in ("script", "style", "noscript", "template"):
                continue
            if item.tag == "br":
                parts.append("\n" if keep_lines else " ")
            elif item.tag in BLOCK:
                parts.append("\n" if keep_lines else " ")
                stack.extend(reversed(item.children))
                parts.append("\n" if keep_lines else " ")
            else:
                stack.extend(reversed(item.children))
    return "".join(parts)

def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = limit
    while cut > 0 and not boundary(text, cut):
        cut -= 1
    return text[:cut].rstrip()

def _nfc_offsets(text: str) -> tuple[str, list[int]]:
    """NFC-normalize `text`; `start[i]` is the offset in the result where original index i begins."""
    if unicodedata.is_normalized("NFC", text):
        return text, list(range(len(text) + 1))
    chars: list[str] = []
    start = [0] * (len(text) + 1)
    i = 0
    n = len(text)
    while i < n:
        j = i + 1
        while j < n and unicodedata.combining(text[j]):
            j += 1
        for k in range(i, j):
            start[k] = len(chars)
        chars.extend(unicodedata.normalize("NFC", text[i:j]))
        i = j
    start[n] = len(chars)
    return "".join(chars), start

SUPSTAR = "\u02a4"  # the indirect leader: "verification<U+02A4>3 accounts"

class _Para:
    """One block of inline content being collected: raw characters plus mark ranges in raw offsets."""

    def __init__(self) -> None:
        self.chars: list[str] = []
        self.marks: list[tuple[str, dict, int, int]] = []  # (kind, extra, raw_start, raw_end)

    @property
    def raw_len(self) -> int:
        return len(self.chars)

    def space(self) -> None:
        if self.chars and self.chars[-1] not in (" ", "\n", "\u00a0"):
            self.chars.append(" ")

    def newline(self) -> None:
        if self.chars and self.chars[-1] not in (" ", "\n"):
            self.chars.append(" ")

    def add(self, text: str) -> None:
        for char in text:
            category = unicodedata.category(char)
            if char == "\u00a0" or char == SUPSTAR:
                # NBSP and U+02A4 are one space run in the output; the fold sees them as spaces.
                self.chars.append(" ")
            elif char in "\r\n\t\f\v" or char in "\u2028\u2029":
                self.space()
            elif category == "Cc":
                continue
            elif category == "So" and char in "\u2713\u2714\u2717\u2718\u2705\u274c\u2611\u2612":
                continue
            else:
                self.chars.append(char)

    def placeholder(self, what: str) -> None:
        at = len(self.chars)
        self.chars.append("\ufffc")
        self.marks.append(("omitted", {"what": what}, at, at + 1))

    def finish(self) -> tuple[str, list[dict]]:
        # U+02A4 is a space run that cannot fold with its neighbours.
        raw = "".join(self.chars).replace(SUPSTAR, " ")
        text, offsets = _nfc_offsets(raw)
        # Collapse whitespace, tracking the mapping from old offsets to new offsets.
        out: list[str] = []
        mapping = [0] * (len(text) + 1)
        previous_space = True  # trims leading space
        for i, char in enumerate(text):
            mapping[i] = len(out)
            if char == " ":
                if previous_space:
                    continue
                out.append(" ")
                previous_space = True
            else:
                out.append(char)
                previous_space = False
        mapping[len(text)] = len(out)
        if out and out[-1] == " ":
            out.pop()
            mapping[len(text)] = len(out)
        final = "".join(out)
        marks: list[dict] = []
        for kind, extra, raw_start, raw_end in self.marks:
            s = mapping[offsets[min(raw_start, len(raw))]]
            e = mapping[offsets[min(raw_end, len(raw))]]
            if kind == "omitted":
                found = final.find("\ufffc", s, max(s, e) + 1)
                if found < 0:
                    continue
                s, e = found, found + 1
            if e <= s:
                continue
            mark = {"type": kind, **extra, "span": [s, e]}
            marks.append(mark)
        marks = _clean_marks(final, marks)
        return final, marks

def _clean_marks(text: str, marks: list[dict]) -> list[dict]:
    """Marks within range, on cluster boundaries, same-type marks not overlapping, sorted."""
    marks = sorted(marks, key=lambda m: (m["span"][0], -m["span"][1], m["type"]))
    kept_by_type: dict[str, list[tuple[int, int]]] = {}
    out: list[dict] = []
    for mark in marks:
        s, e = mark["span"]
        if not (0 <= s < e <= len(text)):
            continue
        while s < e and not boundary(text, s):
            s += 1
        while e > s and not boundary(text, e):
            e -= 1
        if e <= s:
            continue
        kind = mark["type"]
        if any(not (e <= a or s >= b) for a, b in kept_by_type.get(kind, [])):
            continue
        kept_by_type.setdefault(kind, []).append((s, e))
        new_mark = dict(mark)
        new_mark["span"] = [s, e]
        out.append(new_mark)
    out.sort(key=lambda m: (m["span"][0], m["span"][1], m["type"]))
    return out

class _Extractor:
    def __init__(self, base: str = "") -> None:
        self.blocks: list[dict] = []
        self.omitted = {"math": False, "media": False, "table": False, "other": False}
        self.base = base

    def _absolute(self, href: str) -> str | None:
        href = (href or "").strip()
        if not href or len(href) > 2000:
            return None
        if re.match(r"^https?://", href, re.I):
            return href
        if href.startswith("//"):
            return "https:" + href
        if href.startswith("/") and self.base:
            from urllib.parse import urlsplit
            parts = urlsplit(self.base)
            if parts.scheme in ("http", "https") and parts.netloc:
                return f"{parts.scheme}://{parts.netloc}{href}"
        return None

    def emit(self, block: dict) -> None:
        if len(self.blocks) < MAX_BLOCKS:
            self.blocks.append(block)

    def _note_omitted(self, what: str) -> None:
        self.omitted[what] = True

    # --- inline content -------------------------------------------------
    def inline(self, children: list, para: _Para) -> None:
        """Append inline content of `children` to `para`."""
        for child in children:
            if isinstance(child, str):
                para.add(child)
                continue
            tag = child.tag
            if _hidden(child) and tag not in ("svg", "canvas"):
                continue
            if _is_boilerplate(child):
                continue
            if tag in ("script", "style", "noscript", "template", "nav", "footer", "aside", "form",
                       "button", "select", "textarea", "menu", "dialog"):
                continue
            if tag in ("img", "picture"):
                alt = clean_inline(child.attrs.get("alt", ""))
                if alt:
                    para.add(alt)
                continue
            if tag == "br":
                para.space()
                continue
            if tag in ("svg", "canvas", "math"):
                para.placeholder("math" if tag == "math" else "media")
                self._note_omitted("math" if tag == "math" else "media")
                continue
            if tag in ("video", "audio", "iframe", "object", "embed"):
                self._note_omitted("media" if tag in ("video", "audio") else "other")
                continue
            if tag in INLINE_MARKS:
                start = para.raw_len
                self.inline(child.children, para)
                end = para.raw_len
                kinds = INLINE_MARKS[tag]
                if end > start:
                    para.marks.append((kinds, {}, start, end))
                continue
            if tag == "a":
                start = para.raw_len
                self.inline(child.children, para)
                end = para.raw_len
                href = self._absolute(child.attrs.get("href", ""))
                if end > start and href:
                    para.marks.append(("link", {"href": href}, start, end))
                continue
            self.inline(child.children, para)

    def emit_para(self, para: _Para, kind: str = "paragraph") -> None:
        text, marks = para.finish()
        if not text:
            return
        if len(text) > MAX_TEXT:
            text = _clip(text, MAX_TEXT)
            marks = [m for m in marks if m["span"][1] <= len(text)]
        block: dict = {"type": kind, "text": text}
        if marks:
            block["marks"] = marks
        self.emit(block)

    # --- blocks ---------------------------------------------------------
    def block(self, node: RawNode) -> None:
        if _skipped(node):
            if node.tag in ("svg", "canvas"):
                self._note_omitted("media")
            return
        tag = node.tag
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = min(3, max(1, int(tag[1])))
            para = _Para()
            self.inline(node.children, para)
            text, _ = para.finish()
            text = clean_inline(text)
            if text:
                self.emit({"type": "heading", "level": level, "text": _clip(text, MAX_HEADING)})
            return
        if tag == "p":
            para = _Para()
            self.inline(node.children, para)
            self.emit_para(para)
            return
        if tag == "blockquote":
            self.blockquote(node)
            return
        if tag in ("ul", "ol"):
            self.list_block(node, items=None)
            return
        if tag == "pre":
            self.code_block(node)
            return
        if tag == "table":
            self.table_block(node)
            return
        if tag in ("figure", "figcaption"):
            self.figure_block(node)
            return
        if tag == "math":
            source, notation, display = _math_source(node)
            display = bool(node.attrs.get("display")) or node.attrs.get("displaymode") == "block"
            if source:
                self.emit({"type": "math", "notation": notation, "source": _clip(source, MAX_MATH),
                           "display": display})
            else:
                self._note_omitted("math")
            return
        if tag in ("svg", "canvas"):
            self._note_omitted("media")
            return
        if tag in ("video", "audio", "iframe", "object", "embed"):
            self._note_omitted("other")
            return
        if tag in ("hr", "details"):
            return
        if tag == "dl":
            for child in node.children:
                if isinstance(child, RawNode) and child.tag in ("dt", "dd") and not _skipped(child):
                    para = _Para()
                    self.inline(child.children, para)
                    self.emit_para(para)
            return
        self.flow(node)

    def flow(self, node: RawNode) -> None:
        """Read a container: consecutive inline content becomes paragraphs, blocks stand alone."""
        pending = _Para()

        def flush() -> None:
            nonlocal pending
            self.emit_para(pending)
            pending = _Para()

        for child in node.children:
            if isinstance(child, str):
                pending.add(child)
                continue
            tag = child.tag
            if tag in BLOCK or tag in BLOCK_PAGE_BLOCKLIKE:
                flush()
                self.block(child)
            elif tag == "br":
                pending.space()
            else:
                wrapper = RawNode("span", child.attrs, [child], node)
                self.inline(wrapper.children, pending)
        flush()

    def blockquote(self, node: RawNode) -> None:
        has_blocks = any(isinstance(c, RawNode) and (c.tag in BLOCK or c.tag in BLOCK_PAGE_BLOCKLIKE) for c in node.children)
        if not has_blocks:
            para = _Para()
            self.inline(node.children, para)
            self.emit_para(para, kind="quote")
            return
        pending = _Para()

        def flush() -> None:
            nonlocal pending
            self.emit_para(pending, kind="quote")
            pending = _Para()

        for child in node.children:
            if isinstance(child, str):
                pending.add(child)
                continue
            if child.tag in BLOCK or child.tag in BLOCK_PAGE_BLOCKLIKE:
                flush()
                if child.tag == "p":
                    para = _Para()
                    self.inline(child.children, para)
                    self.emit_para(para, kind="quote")
                elif not _skipped(child):
                    # nested block: emit its own blocks (quotes/paragraphs alike)
                    before = len(self.blocks)
                    self.block(child)
                    for index in range(before, len(self.blocks)):
                        if self.blocks[index]["type"] == "paragraph":
                            self.blocks[index]["type"] = "quote"
            else:
                self.inline(RawNode("span", {}, [child], node).children, pending)
        flush()

    def list_block(self, node: RawNode, items: list[dict] | None, level: int = 0) -> None:
        own = items is None
        if own:
            items = []
        for child in node.children:
            if not isinstance(child, RawNode) or _skipped(child):
                continue
            if child.tag in ("ul", "ol"):
                self.list_block(child, items, min(3, level + 1))
                continue
            if child.tag != "li":
                continue
            if len(items) >= MAX_LIST_ITEMS:
                continue
            para = _Para()
            nested: list[RawNode] = []
            for piece in child.children:
                if isinstance(piece, RawNode) and piece.tag in ("ul", "ol"):
                    nested.append(piece)
                elif isinstance(piece, RawNode) and piece.tag in BLOCK:
                    if not _skipped(piece):
                        para.space()
                        self.inline(piece.children, para)
                        para.space()
                elif isinstance(piece, RawNode):
                    self.inline(RawNode("span", {}, [piece], child).children, para)
                else:
                    para.add(piece)
            text, marks = para.finish()
            if text:
                clipped = _clip(text, MAX_LIST_TEXT)
                item: dict = {"text": clipped, "level": level}
                if marks and len(clipped) == len(text):
                    item["marks"] = marks
                items.append(item)
            for nested_list in nested:
                self.list_block(nested_list, items, min(3, level + 1))
        if own and items:
            self.emit({"type": "list", "ordered": node.tag == "ol", "items": items})

    def code_block(self, node: RawNode) -> None:
        raw = _raw_text(node).replace("\u00a0", " ")
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
        lines = [clean_inline(line) for line in raw.split("\n")]
        # Leading indentation is not kept: spaces collapse in stored lines, as everywhere else.
        lines = [line[:MAX_CODE_LINE] for line in lines[:MAX_CODE_LINES]]
        while lines and not lines[0]:
            lines.pop(0)
        while lines and not lines[-1]:
            lines.pop()
        if not lines:
            return
        language = ""
        for child in _iter(node):
            if child.tag == "code":
                for cls in child.attrs.get("class", "").split():
                    if cls.startswith(("language-", "lang-")):
                        language = re.sub(r"[^A-Za-z0-9+#._-]", "", cls.split("-", 1)[1])[:30]
                        break
                if language:
                    break
        block: dict = {"type": "code", "lines": lines}
        if language:
            block["language"] = language
        self.emit(block)

    def table_block(self, node: RawNode) -> None:
        rows: list[list[str]] = []
        header_rows = 0
        truncated = False
        caption: str | None = None
        for child in node.children:
            if isinstance(child, RawNode) and child.tag == "caption":
                caption = _clip(clean_inline(_visible_text(child)), 400)
        for row in _iter(node):
            if row.tag != "tr" or _hidden(row):
                continue
            if any(ancestor.tag == "table" and ancestor is not node for ancestor in _ancestors(row, node)):
                continue
            cells = [c for c in row.children if isinstance(c, RawNode) and c.tag in ("td", "th")]
            if not cells:
                continue
            if len(rows) >= MAX_TABLE_ROWS:
                truncated = True
                break
            values = []
            for cell in cells:
                if len(values) >= MAX_TABLE_CELLS:
                    truncated = True
                    break
                text = clean_inline(_visible_text(cell))
                values.append(_clip(text, MAX_TABLE_CELL))
            rows.append(values)
            if row.parent is not None and row.parent.tag == "thead":
                header_rows += 1
        if not rows:
            self.emit({"type": "omitted", "what": "table"})
            self._note_omitted("table")
            return
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        block: dict = {"type": "table", "header_rows": min(3, header_rows), "rows": rows,
                       "truncated": truncated}
        if caption:
            block["caption"] = caption
        self.emit(block)

    def figure_block(self, node: RawNode) -> None:
        caption: str | None = None
        alt = ""
        media = "image"
        for child in _iter(node):
            if child.tag == "figcaption" and caption is None:
                caption = _clip(clean_inline(_visible_text(child)), MAX_CAPTION)
            if child.tag == "img":
                if not alt:
                    alt = child.attrs.get("alt", "")
            if child.tag == "audio":
                media = "audio"
            elif child.tag == "video":
                media = "video"
            elif child.tag in ("iframe", "embed", "object"):
                media = "embed"
            elif child.tag == "canvas":
                media = "chart"
            elif child.tag == "svg" and media == "image":
                media = "embed"
        if node.tag == "figcaption" and caption is None:
            caption = _clip(clean_inline(_visible_text(node)), MAX_CAPTION)
        alt_text = _clip(clean_inline(alt), MAX_CAPTION) if alt else None
        if caption is None and alt_text is None:
            self._note_omitted("media")
            return
        self.emit({"type": "figure", "media": media, "caption": caption, "alt": alt_text})

BLOCK_PAGE_BLOCKLIKE = {"math", "svg", "canvas", "video", "audio", "iframe", "object", "embed", "br", "hr"}

def _ancestors(node: RawNode, stop: RawNode):
    current = node.parent
    while current is not None and current is not stop:
        yield current
        current = current.parent

def _math_source(node: RawNode) -> tuple[str, str, bool]:
    display_attr = bool(node.attrs.get("display")) or node.attrs.get("displaymode") == "block"
    tex = None
    for child in _iter(node):
        if child.tag == "annotation":
            encoding = child.attrs.get("encoding", "").lower()
            if "tex" in encoding:
                tex = _raw_text(child)
                break
    if tex and tex.strip():
        return clean(tex), "tex", display_attr
    inner = _serialize_children(node)
    if inner.strip():
        return clean(inner), "mathml", display_attr
    return "", "mathml", display_attr

def _serialize_children(node: RawNode) -> str:
    parts = []
    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
        else:
            attrs = "".join(f' {k}="{v}"' for k, v in sorted(child.attrs.items()))
            parts.append(f"<{child.tag}{attrs}>{_serialize_children(child)}</{child.tag}>")
    return "".join(parts)

def _ld_free(data) -> bool | None:
    items = data if isinstance(data, list) else [data]
    for item in items:
        if not isinstance(item, dict):
            continue
        value = item.get("isAccessibleForFree")
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ("true", "false"):
            return value.lower() == "true"
        graph = item.get("@graph")
        if isinstance(graph, list):
            found = _ld_free(graph)
            if found is not None:
                return found
    return None

def _first_h1(root: RawNode) -> str:
    region = _select_region(root)
    for node in _iter(region):
        if node.tag == "h1" and not _hidden(node) and not _skipped(node):
            text = clean_inline(_visible_text(node))
            if text:
                return text
    return ""

def _declared_free(root: RawNode) -> bool | None:
    for node in _iter(root):
        if node.tag == "script" and node.attrs.get("type", "").lower() == "application/ld+json":
            raw = _raw_text(node).strip()
            if not raw or len(raw) > 500_000:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            found = _ld_free(data)
            if found is not None:
                return found
    return None

def _meta(root: RawNode, name: str) -> str | None:
    for node in _iter(root):
        if node.tag == "meta":
            key = (node.attrs.get("name") or node.attrs.get("property") or "").lower()
            if key == name:
                content = clean_inline(node.attrs.get("content", ""))
                if content:
                    return content
    return None

def extract(markup: str, *, url: str | None = None, title: str | None = None, feed_title: str | None = None,
            hint: str = "") -> dict:
    """Extract article content from HTML.

    Returns a dict: `blocks` (contract blocks), `title`, `page_title`, `declared_free` (from JSON-LD,
    or None), `summary_hint` (meta description), `word_count`, and `omitted` flags.
    """
    if not isinstance(markup, str):
        markup = ""
    if len(markup) > 3_000_000:
        markup = markup[:3_000_000]
    root, page_title = _parse_html(markup)
    # A feed's headline is the source's own title for the item. A page's first heading wins over
    # the page title; the browser title as last resort. `hint` is the browser title when known.
    headline_source = title if title is not None else feed_title if feed_title else ""
    if not headline_source:
        h1 = _first_h1(root)
        headline_source = h1 or (hint or "") or page_title
    declared_free = _declared_free(root)
    summary_hint = _meta(root, "description")
    region = _select_region(root)
    extractor = _Extractor(url or "")
    try:
        extractor.block(region)
    except RecursionError:
        extractor.omitted["other"] = True
    blocks = extractor.blocks[:MAX_BLOCKS]
    word_count = sum(words(_block_text(block)) for block in blocks
                     if block["type"] not in ("omitted", "figure"))
    return {
        "blocks": blocks,
        "title": clean_inline(headline_source)[:300],
        "page_title": page_title,
        "declared_free": declared_free,
        "summary_hint": summary_hint,
        "word_count": word_count,
        "omitted": extractor.omitted,
    }

def _block_text(block: dict) -> str:
    kind = block["type"]
    if kind in ("paragraph", "quote", "heading", "correction"):
        return block["text"]
    if kind == "list":
        return " ".join(item["text"] for item in block["items"])
    if kind == "table":
        return " ".join(" ".join(row) for row in block["rows"])
    if kind == "code":
        return " ".join(block["lines"])
    if kind == "math":
        return block["source"]
    if kind == "figure":
        return " ".join(x for x in (block.get("caption"), block.get("alt")) if x)
    return ""

def block_text(block: dict) -> str:
    """The readable text of a block, for word counts and similarity."""
    return _block_text(block)

def plain_text(blocks: list[dict]) -> str:
    """All readable text of a list of blocks, one block per line."""
    return "\n".join(t for t in (_block_text(b) for b in blocks) if t)
