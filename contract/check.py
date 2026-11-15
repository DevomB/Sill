"""Validate every golden vector against the contract schemas. Standard library only.

Usage: python3 contract/check.py
The validator covers the JSON Schema keywords the contract uses and nothing more:
type, enum, const, properties, required, additionalProperties, items, minItems,
maxItems, maxLength, minimum, maximum, pattern, anyOf, oneOf and local or
cross-file $ref.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMAS = {p.name: json.loads(p.read_text()) for p in sorted((HERE / "schema").glob("*.json"))}
RESULT_SCHEMA = {  # method -> schema of the result object
    "shelf.get": {"$ref": "shelf.json"}, "shelf.commit": {"$ref": "shelf.json"}, "shelf.different": {"$ref": "shelf.json"},
    "article.get": {"$ref": "article.json"}, "library.list": {"$ref": "library.json"},
    "settings.get": {"$ref": "settings.json"}, "settings.set": {"$ref": "settings.json"},
    "selection.get": {"$ref": "shelf.json#/$defs/selection"},
}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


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


def errors(value, schema: dict, path: str = "$") -> list[str]:
    if "$ref" in schema:
        return errors(value, resolve(schema["$ref"]), path)
    out: list[str] = []
    if "const" in schema and value != schema["const"]:
        out.append(f"{path}: expected {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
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
        if "pattern" in schema and not re.search(schema["pattern"], value):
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


def check_exchange(ex: dict) -> list[str]:
    out = errors(ex["request"], {"$ref": "envelope.json#/$defs/request"}, "request")
    out += errors(ex["response"], {"$ref": "envelope.json#/$defs/response"}, "response")
    resp = ex["response"]
    if resp.get("ok") and ex["request"].get("method") in RESULT_SCHEMA:
        out += errors(resp["result"], RESULT_SCHEMA[ex["request"]["method"]], "result")
        out += check_spans(resp["result"])
    return out


def check_spans(result: dict) -> list[str]:
    """Every span must lie inside its text, counted in Unicode code points."""
    out = []
    body = result.get("body")
    if isinstance(body, list) and result.get("ai"):
        for term in result["ai"]["terms"]:
            block = body[term["block"]] if term["block"] < len(body) else None
            text = (block or {}).get("text")
            s, e = term["span"]
            if not isinstance(text, str) or not 0 <= s < e <= len(text):
                out.append(f"term {term['key']}: span {term['span']} is outside block {term['block']}")
            if term["key"] not in {n["key"] for n in result["ai"]["notes"]}:
                out.append(f"term {term['key']}: no note with that key")
    for row in result.get("rows", []) if isinstance(result.get("rows"), list) else []:
        m = row.get("match") if isinstance(row, dict) else None
        if m:
            for s, e in m["spans"]:
                if not 0 <= s < e <= len(m["text"]):
                    out.append(f"match span {[s, e]} is outside its text")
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
        for bad in doc.get("invalid", []):
            if not errors(bad["value"], {"$ref": bad["schema"]}):
                problems.append(f"invalid case {bad['name']} was accepted")
        n = len(doc.get("exchanges", [])) + len(doc.get("events", [])) + len(doc.get("offsets", [])) + len(doc.get("invalid", []))
        print(f"{'FAIL' if problems else 'ok  '} {path.name} ({n} cases)")
        for p in problems[:12]:
            print("     ", p)
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
