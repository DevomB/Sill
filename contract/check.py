"""Validate every golden vector against the contract schemas. Standard library only.

Usage: python3 contract/check.py
The validator covers the JSON Schema keywords the contract uses and nothing more:
type, enum, const, properties, required, additionalProperties, items, minItems,
maxItems, maxLength, minimum, maximum, pattern, anyOf, oneOf and local or
cross-file $ref.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMAS = {p.name: json.loads(p.read_text()) for p in sorted((HERE / "schema").glob("*.json"))}
PARAMS_SCHEMA = SCHEMAS["methods.json"]["params"]   # method -> schema of the params object
RESULT_SCHEMA = SCHEMAS["methods.json"]["result"]   # method -> schema of the result object
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
SMALL = {"shelf.get", "shelf.commit", "shelf.different", "selection.get"}   # what an in-shell client reads
SMALL_BYTES = 128 * 1024                                                    # the most one of those answers holds
REQUEST_BYTES = 64 * 1024                                                   # the most a request holds
WIDE = "\U00020000"         # a letter of four bytes in UTF-8, the most one code point takes


def _beside(name: str):
    """A module that stands beside this file. This file is loaded by path, so its neighbour is too."""
    spec = importlib.util.spec_from_file_location("sill_contract_" + name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


clusters = _beside("clusters")


def splits_cluster(text: str, i: int) -> bool:
    """True when offset i falls inside a grapheme cluster: UAX #29, extended clusters (clusters.py)."""
    return clusters.splits(text, i)


def span_problems(text, spans, what: str) -> list[str]:
    """Spans are in range, on cluster boundaries, sorted and not overlapping."""
    out, last = [], 0
    if not isinstance(text, str):
        return [f"{what}: no text to index"]
    for s, e in spans:
        if not 0 <= s < e <= len(text):
            out.append(f"{what}: span {[s, e]} is out of range")
        elif splits_cluster(text, s) or splits_cluster(text, e):
            out.append(f"{what}: span {[s, e]} splits a grapheme cluster")
        elif s < last:
            out.append(f"{what}: span {[s, e]} is out of order or overlaps")
        last = max(last, e)
    return out


def kept_spans(text: str, spans) -> list:
    """What a client keeps of a span list it cannot trust: each span in the order given, unless it is
    empty, out of range, splits a cluster, or starts before the end of a span already kept."""
    kept, last = [], 0
    for s, e in spans:
        if 0 <= s < e <= len(text) and s >= last and not splits_cluster(text, s) and not splits_cluster(text, e):
            kept.append([s, e])
            last = e
    return kept


def control_chars(node, path: str = "$") -> list[str]:
    """No string carries a control character, so a client never guesses what a newline means."""
    if isinstance(node, str):
        bad = [c for c in node if unicodedata.category(c) == "Cc" or c in "\u2028\u2029"]
        return [f"{path}: control character U+{ord(bad[0]):04X}"] if bad else []
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in control_chars(v, f"{path}.{k}")]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in control_chars(v, f"{path}[{i}]")]
    return []


def resolve(ref: str) -> dict:
    name, _, pointer = ref.partition("#")
    node = SCHEMAS[name]
    for part in [p for p in pointer.split("/") if p]:
        node = node[part]
    return node


def is_type(value, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, TYPES[name])


def matches(pattern: str, value: str) -> bool:
    """A schema pattern is an ECMAScript one: `$` is the end of the string.

    Python's `$` also matches before a final line break, which would pass "shelf.get\\n".
    """
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        pattern = pattern[:-1] + "\\Z"
    return re.search(pattern, value) is not None


def same(value, wanted) -> bool:
    """Whether a value is the one a schema names. `true` is not 1, and 1.0 is not 1."""
    return type(value) is type(wanted) and value == wanted


def errors(value, schema: dict, path: str = "$") -> list[str]:
    if "$ref" in schema:
        return errors(value, resolve(schema["$ref"]), path)
    out: list[str] = []
    if "const" in schema and not same(value, schema["const"]):
        out.append(f"{path}: expected {schema['const']!r}")
    if "enum" in schema and not any(same(value, one) for one in schema["enum"]):
        out.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(is_type(value, n) for n in names):
            return out + [f"{path}: expected {' or '.join(names)}, got {type(value).__name__}"]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            passing = [s for s in schema[key] if not errors(value, s, path)]
            if not passing or (key == "oneOf" and len(passing) != 1):
                out.append(f"{path}: matches {len(passing)} of {key}")
    if isinstance(value, str):
        if len(value) > schema.get("maxLength", len(value)):
            out.append(f"{path}: longer than {schema['maxLength']}")
        if "pattern" in schema and not matches(schema["pattern"], value):
            out.append(f"{path}: does not match {schema['pattern']}")
    if is_type(value, "number"):
        if value < schema.get("minimum", value) or value > schema.get("maximum", value):
            out.append(f"{path}: out of range")
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            out.append(f"{path}: wrong number of items")
        if "items" in schema:
            for i, item in enumerate(value):
                out += errors(item, schema["items"], f"{path}[{i}]")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                out.append(f"{path}: missing {key}")
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                out += errors(item, props[key], f"{path}.{key}")
            elif extra is False:
                out.append(f"{path}: unexpected {key}")
            elif isinstance(extra, dict):
                out += errors(item, extra, f"{path}.{key}")
    return out


AS_GIVEN = {"url", "href", "path", "export", "directory"}     # addresses and paths are never normalized


def not_nfc(node, path: str = "$") -> list[str]:
    """Text an answer carries is in NFC, the form an article's text is stored in."""
    if isinstance(node, str):
        return [] if unicodedata.is_normalized("NFC", node) else [f"{path}: not in NFC"]
    if isinstance(node, dict):
        return [p for k, v in node.items() if k not in AS_GIVEN for p in not_nfc(v, f"{path}.{k}")]
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in not_nfc(v, f"{path}[{i}]")]
    return []


def check_exchange(ex: dict) -> list[str]:
    out = errors(ex["request"], {"$ref": "envelope.json#/$defs/request"}, "request")
    out += errors(ex["response"], {"$ref": "envelope.json#/$defs/response"}, "response")
    resp = ex["response"]
    refused_as_invalid = not resp.get("ok") and resp.get("error", {}).get("code") == "invalid_params"
    if ex["request"].get("method") in PARAMS_SCHEMA:
        wrong = errors(ex["request"].get("params", {}), PARAMS_SCHEMA[ex["request"]["method"]], "params")
        if wrong and not refused_as_invalid:
            out += wrong
    if resp.get("id") != ex["request"].get("id"):
        out.append("the response does not carry the request's id")
    out += not_nfc(resp, "response")
    if resp.get("ok") and ex["request"].get("method") in RESULT_SCHEMA:
        out += errors(resp["result"], RESULT_SCHEMA[ex["request"]["method"]], "result")
        out += check_spans(resp["result"])
        size = len(json.dumps(resp, ensure_ascii=False, separators=(",", ":")).encode())
        limit = SMALL_BYTES if ex["request"]["method"] in SMALL else 2_000_000
        if size > limit:
            out.append(f"response is {size} bytes, over the {limit} bound")
    return out


def check_raw(case: dict) -> list[str]:
    """Text sent in place of a request. It must not be one, and its answer is a refusal with `id: null`."""
    out = errors(case["response"], {"$ref": "envelope.json#/$defs/response"}, "response")
    resp = case["response"]
    if resp.get("ok") is not False or resp.get("id") is not None:
        out.append("the answer to text that is not a request is a refusal with id null")
    elif resp["error"]["code"] != case["code"]:
        out.append(f"answers {resp['error']['code']}, expected {case['code']}")
    text = case["text"] if "text" in case else case["repeat"]["text"] * case["repeat"]["times"]
    size = len(text.encode())
    if case["code"] == "too_large":
        if size <= REQUEST_BYTES:
            out.append(f"the text is {size} bytes, which is not over the bound")
        return out
    try:
        value = json.loads(text)
    except ValueError:
        return out
    if isinstance(value, dict) and not errors(value, {"$ref": "envelope.json#/$defs/request"}):
        out.append("the text is a well-formed request")
    return out


def check_spans(result: dict) -> list[str]:
    """The rules a schema cannot state: spans, term placement, rectangular tables, same-type marks."""
    out = control_chars(result)
    body = result.get("body")
    if isinstance(body, list):
        for n, block in enumerate(body):
            texts = [block] if block.get("type") in ("paragraph", "quote") else block.get("items", []) \
                if block.get("type") == "list" else []
            for holder in texts:
                by_type: dict[str, list] = {}
                for m in holder.get("marks", []):
                    by_type.setdefault(m["type"], []).append(m["span"])
                    if m["type"] == "omitted" and holder["text"][m["span"][0]:m["span"][1]] != "\ufffc":
                        out.append(f"block {n}: an omitted mark must cover exactly one U+FFFC")
                for kind, spans in by_type.items():
                    out += span_problems(holder["text"], sorted(spans), f"block {n} {kind} marks")
            if block.get("type") == "table" and len({len(r) for r in block["rows"]}) > 1:
                out.append(f"block {n}: table rows differ in length")
        if result.get("ai"):
            keys = {note["key"] for note in result["ai"]["notes"]}
            per_block: dict[int, list] = {}
            for term in result["ai"]["terms"]:
                block = body[term["block"]] if term["block"] < len(body) else {}
                if block.get("type") not in ("paragraph", "quote"):
                    out.append(f"term {term['key']}: block {term['block']} is not a paragraph or quote")
                    continue
                if term["key"] not in keys:
                    out.append(f"term {term['key']}: no note with that key")
                per_block.setdefault(term["block"], []).append(term["span"])
            for n, spans in per_block.items():
                out += span_problems(body[n]["text"], spans, f"terms in block {n}")
    rows = result.get("rows")
    for row in rows if isinstance(rows, list) else []:
        m = row.get("match") if isinstance(row, dict) else None
        if m:
            out += span_problems(m["text"], m["spans"], "match")
    return out


def size(value) -> int:
    """The bytes of a value as the service writes it."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def largest(schema: dict, loose: list[str], path: str = "$"):
    """A value of at least as many bytes as any that fits a schema; it need not fit itself. `loose` takes
    each part the schema does not bound. A number with no bound counts as the longest 64-bit integer."""
    if "$ref" in schema:
        return largest(resolve(schema["$ref"]), loose, path)
    if "const" in schema:
        return schema["const"]
    choices = [largest(s, loose, path) for s in schema.get("anyOf", schema.get("oneOf", []))] or schema.get("enum")
    if choices:
        return max(choices, key=size)
    kinds = schema.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    if "object" in kinds or "properties" in schema:
        if schema.get("additionalProperties") is not False:
            loose.append(f"{path}: any key")
        return {key: largest(part, loose, f"{path}.{key}") for key, part in schema.get("properties", {}).items()}
    if "array" in kinds:
        if "maxItems" not in schema:
            loose.append(f"{path}: any number of items")
        return [largest(schema.get("items", {}), loose, path + "[]")] * schema.get("maxItems", 1)
    if "string" in kinds:
        if "maxLength" not in schema:
            loose.append(f"{path}: a string of any length")
        return WIDE * schema.get("maxLength", 0)
    if "integer" in kinds or "number" in kinds:
        return max(schema.get("minimum", -2 ** 63), schema.get("maximum", -2 ** 63), key=size)
    if not kinds:
        loose.append(f"{path}: any value")
    return False if "boolean" in kinds else None


def check_bounds() -> list[str]:
    """The schemas keep each small answer within its bound, whatever the script it is written in."""
    out: list[str] = []
    for method in sorted(SMALL):
        loose: list[str] = []
        answer = {"v": 1, "id": largest(resolve("envelope.json#/$defs/id"), loose, "id"), "ok": True,
                  "rev": -2 ** 63, "result": largest(RESULT_SCHEMA[method], loose, "result")}
        if size(answer) > SMALL_BYTES:
            out.append(f"{method}: the schema allows an answer of {size(answer)} bytes, over {SMALL_BYTES}")
        out += [f"{method}: the schema allows {part}" for part in loose]
    return out


def main() -> int:
    failed = 0
    for path in sorted((HERE / "vectors").glob("*.json")):
        doc = json.loads(path.read_text())
        problems: list[str] = []
        for ex in doc.get("exchanges", []):
            problems += [f"{ex['name']}: {p}" for p in check_exchange(ex)]
        for ev in doc.get("events", []):
            problems += errors(ev, {"$ref": "envelope.json#/$defs/event"}, "event")
        for case in doc.get("offsets", []):
            s, e = case["span"]
            if case["text"][s:e] != case["expect"]:      # Python strings index by code point
                problems.append(f"offsets: {case['name']} selects {case['text'][s:e]!r}")
            if len(case["text"]) != case["code_points"]:
                problems.append(f"offsets: {case['name']} length is {len(case['text'])}")
            problems += span_problems(case["text"], [case["span"]], f"offsets: {case['name']}")
        for case in doc.get("bad_spans", []):
            if not span_problems(case["text"], case["spans"], case["name"]):
                problems.append(f"bad span {case['name']} was accepted")
            if kept_spans(case["text"], case["spans"]) != case["keep"]:
                problems.append(f"bad span {case['name']}: keeps {kept_spans(case['text'], case['spans'])}")
        for bad in doc.get("invalid", []):
            if not errors(bad["value"], {"$ref": bad["schema"]}):
                problems.append(f"invalid case {bad['name']} was accepted")
        for case in doc.get("raw", []):     # text that is not a request, and the answer it gets
            problems += [f"{case['name']}: {p}" for p in check_raw(case)]
        n = sum(len(doc.get(k, [])) for k in ("exchanges", "events", "offsets", "invalid", "bad_spans", "raw"))
        print(f"{'FAIL' if problems else 'ok  '} {path.name} ({n} cases)")
        for p in problems[:12]:
            print("     ", p)
        failed += bool(problems)
    problems = check_bounds()
    print(f"{'FAIL' if problems else 'ok  '} the largest answer of each small method ({len(SMALL)} methods)")
    for p in problems[:12]:
        print("     ", p)
    failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
