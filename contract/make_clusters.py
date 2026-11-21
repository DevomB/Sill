#!/usr/bin/env python3
"""Write clusters.py: the grapheme cluster rule and its Unicode data, for the checker and the service.

    python3 contract/make_clusters.py PATH/unicode-segmentation-1.13.3/src/tables.rs
    python3 contract/make_clusters.py --test PATH/unicode-segmentation-1.13.3/tests/testdata/mod.rs

The data is read from the tables of the crate the Rust client is pinned to, so both sides hold the same
Unicode version and give the same answer for every text. The first form writes contract/clusters.py and
service/sill/clusters.py, one file kept twice. The second runs the written rule over Unicode's own
GraphemeBreakTest cases, which the crate carries. Standard library only; it fetches nothing.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGETS = (HERE / "clusters.py", HERE.parent / "service" / "sill" / "clusters.py")

# The crate's categories, in the order clusters.py numbers them. A code point in no range is ANY.
CATEGORIES = (
    "ANY", "CR", "LF", "CONTROL", "EXTEND", "ZWJ", "REGIONAL", "PREPEND", "SPACING", "L", "V", "T", "LV",
    "LVT", "PICTURE", "CONSONANT",
)
CRATE_NAMES = {
    "GC_Any": "ANY", "GC_CR": "CR", "GC_LF": "LF", "GC_Control": "CONTROL", "GC_Extend": "EXTEND",
    "GC_ZWJ": "ZWJ", "GC_Regional_Indicator": "REGIONAL", "GC_Prepend": "PREPEND",
    "GC_SpacingMark": "SPACING", "GC_L": "L", "GC_V": "V", "GC_T": "T", "GC_LV": "LV", "GC_LVT": "LVT",
    "GC_Extended_Pictographic": "PICTURE", "GC_InCB_Consonant": "CONSONANT",
}

RULE = '''

def category(char: str) -> int:
    """The Grapheme_Cluster_Break class of one code point, with the two classes GB9c and GB11 add."""
    at = bisect_right(_FIRST, ord(char)) - 1
    return _CLASS[at] if at >= 0 and ord(char) <= _LAST[at] else ANY


def _in(first, last, char: str) -> bool:
    at = bisect_right(first, ord(char)) - 1
    return at >= 0 and ord(char) <= last[at]


def boundary(text: str, i: int) -> bool:
    """Whether a cluster starts at position `i` of `text`. Positions count code points."""
    if i <= 0 or i >= len(text):
        return True
    before, after = category(text[i - 1]), category(text[i])
    if before == CR and after == LF:                                    # GB3
        return False
    if before in (CONTROL, CR, LF) or after in (CONTROL, CR, LF):       # GB4, GB5
        return True
    if before == L and after in (L, V, LV, LVT):                        # GB6
        return False
    if before in (LV, V) and after in (V, T):                           # GB7
        return False
    if before in (LVT, T) and after == T:                               # GB8
        return False
    if after in (EXTEND, ZWJ, SPACING) or before == PREPEND:            # GB9, GB9a, GB9b
        return False
    if after == CONSONANT:                                              # GB9c
        linkers = 0
        for j in range(i - 1, -1, -1):
            char = text[j]
            if char in _LINKERS:
                linkers += 1
            elif not _in(_EXTEND_FIRST, _EXTEND_LAST, char):
                return not (linkers and category(char) == CONSONANT)
        return True
    if before == ZWJ and after == PICTURE:                              # GB11
        for j in range(i - 2, -1, -1):
            kind = category(text[j])
            if kind != EXTEND:
                return kind != PICTURE
        return True
    if before == REGIONAL and after == REGIONAL:                        # GB12, GB13
        run = 0
        j = i - 1
        while j >= 0 and category(text[j]) == REGIONAL:
            run += 1
            j -= 1
        return run % 2 == 0
    return True                                                         # GB999


def splits(text: str, i: int) -> bool:
    """Whether position `i` falls inside what a reader sees as one character."""
    return not boundary(text, i)


def clusters(text: str) -> list[str]:
    """`text` as its clusters, in order."""
    cuts = [i for i in range(len(text) + 1) if boundary(text, i)] if text else []
    return [text[a:b] for a, b in zip(cuts, cuts[1:])]
'''


def chars(text: str) -> list[int]:
    return [int(found, 16) for found in re.findall(r"'\\u\{([0-9a-fA-F]+)\}'", text)]


def table(source: str, name: str) -> str:
    """The body of one `const NAME: &[...] = &[ ... ];` of the crate's tables."""
    found = re.search(r"const %s: [^=;]* = &\[(.*?)\];" % re.escape(name), source, re.S)
    if not found:
        raise SystemExit(f"{name} is not in the tables given.")
    return found.group(1)


def crate(tables: Path) -> str:
    """The name and version of the crate the tables belong to, from the manifest beside its sources."""
    manifest = tables.resolve().parent.parent / "Cargo.toml"
    try:
        package = manifest.read_text(encoding="utf-8").split("[package]", 1)[1]
        name = re.search(r'^name = "([^"]+)"', package, re.M).group(1)
        version = re.search(r'^version = "([^"]+)"', package, re.M).group(1)
    except (OSError, IndexError, AttributeError):
        raise SystemExit("The tables stand in no crate whose name and version can be read.")
    return f"{name} {version}"


def read(source: str) -> dict:
    version = re.search(r"pub const UNICODE_VERSION: \(u64, u64, u64\) = \((\d+), (\d+), (\d+)\);", source)
    if not version:
        raise SystemExit("The tables name no Unicode version.")
    ranges = []
    for first, last, name in re.findall(
            r"\('\\u\{([0-9a-f]+)\}',\s*'\\u\{([0-9a-f]+)\}',\s*(GC_\w+)\)", table(source, "grapheme_cat_table")):
        ranges.append((int(first, 16), int(last, 16), CATEGORIES.index(CRATE_NAMES[name])))
    extend = chars(table(source, "InCB_Extend_table"))
    linkers = re.search(r"pub fn is_incb_linker\(c: char\) -> bool \{\s*matches!\(c,(.*?)\)\s*\}", source, re.S)
    if not linkers:
        raise SystemExit("The tables hold no linker list.")
    if ranges != sorted(ranges) or any(a[1] >= b[0] for a, b in zip(ranges, ranges[1:])):
        raise SystemExit("The category ranges are not in order.")
    return {
        "unicode": ".".join(version.groups()),
        "ranges": ranges,
        "extend": list(zip(extend[0::2], extend[1::2])),
        "linkers": chars(linkers.group(1)),
    }


def wrapped(name: str, numbers, form: str = "0x%X") -> str:
    lines, line = [], "   "
    for number in numbers:
        piece = " " + form % number + ","
        if len(line) + len(piece) > 116:
            lines.append(line)
            line = "   "
        line += piece
    lines.append(line)
    return f"{name} = (\n" + "\n".join(lines) + "\n)\n"


def module(data: dict) -> str:
    ranges = data["ranges"]
    head = f'''"""Where a character as a reader sees it starts and ends.

The rule is UAX #29, extended grapheme clusters, with the data of Unicode {data["unicode"]}. The Rust client
uses the same rule through the crate named in SOURCE, and the tables here are that crate's, so the
service, the checker and the client give one answer for every text.

Written by contract/make_clusters.py. Do not edit it: contract/clusters.py and service/sill/clusters.py
are one file kept twice, and a test compares them.
"""

from bisect import bisect_right

UNICODE = "{data["unicode"]}"
SOURCE = "{data["crate"]}"

{", ".join(CATEGORIES)} = range({len(CATEGORIES)})

'''
    body = (
        wrapped("_FIRST", [first for first, _, _ in ranges])
        + wrapped("_LAST", [last for _, last, _ in ranges])
        + wrapped("_CLASS", [kind for _, _, kind in ranges], "%d")
        + "# Indic_Conjunct_Break: what may stand between two consonants of one conjunct, and what links them.\n"
        + wrapped("_EXTEND_FIRST", [first for first, _ in data["extend"]])
        + wrapped("_EXTEND_LAST", [last for _, last in data["extend"]])
        + "_LINKERS = frozenset(map(chr, (\n   "
        + "".join(" 0x%X," % number for number in data["linkers"]) + "\n)))\n"
    )
    return head + body + RULE


def load(path: Path):
    spec = importlib.util.spec_from_file_location("sill_clusters", path)
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    return made


def cases(source: str):
    """Each of the crate's break tests as (text, its extended clusters)."""
    def text_of(literal: str) -> str:
        return re.sub(r"\\u\{([0-9a-f]+)\}", lambda found: chr(int(found.group(1), 16)), literal)

    def strings(inner: str) -> list[str]:
        return [text_of(found) for found in re.findall(r'"((?:\\u\{[0-9a-f]+\})*)"', inner)]

    same = table(source, "TEST_SAME")
    for text, parts in re.findall(r'\(\s*("[^"]*"),\s*&\[([^\]]*)\]\s*\)', same):
        yield strings(text)[0], strings(parts)
    different = table(source, "TEST_DIFF")
    for text, parts, _legacy in re.findall(
            r'\(\s*("[^"]*"),\s*&\[([^\]]*)\],\s*&\[([^\]]*)\]\s*\)', different):
        yield strings(text)[0], strings(parts)


def test(path: Path) -> int:
    rule = load(TARGETS[0])
    count = failed = 0
    for text, expected in cases(path.read_text(encoding="utf-8")):
        count += 1
        if rule.clusters(text) != expected:
            failed += 1
            print("differs:", " ".join("%04X" % ord(char) for char in text))
    print(f"{count} cases of Unicode {rule.UNICODE}, {failed} differ")
    return 1 if failed or not count else 0


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] == "--test":
        return test(Path(argv[2]))
    if len(argv) != 2 or argv[1].startswith("-"):
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    data = read(Path(argv[1]).read_text(encoding="utf-8"))
    data["crate"] = crate(Path(argv[1]))
    text = module(data)
    for target in TARGETS:
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target.relative_to(HERE.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
