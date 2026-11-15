"""Write the golden vectors. All content is synthetic; nothing comes from a publisher or the design samples.

Usage: python3 contract/make_vectors.py   (then python3 contract/check.py)
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "vectors"
T1, T2, T3 = "2026-11-15T14:10:00Z", "2026-11-15T18:10:00Z", "2026-11-15T22:10:00Z"


def span(text: str, part: str) -> list[int]:
    s = text.index(part)          # str indexes by code point, which is the contract's unit
    return [s, s + len(part)]


def state(**kw):
    base = {"new": False, "seen": True, "read": False, "kept": False, "kept_at": None, "hidden": False}
    base.update(kw)
    return base


def row(pos: int, **kw):
    r = {"position": pos, "article_id": f"a_fixture{pos:04d}", "kind": "news", "topic": "Fixture topic",
         "subject": "Fixture subject", "neighbour_of": None,
         "source": {"name": "Fixture Source", "type": "news"}, "published_at": T1, "read_minutes": 6,
         "access": "full", "prepared": "ready", "headline_original": f"Fixture original headline {pos}",
         "headline_rewritten": f"Fixture rewritten headline {pos}", "summary": f"Fixture summary {pos}.",
         "opening_lines": f"Fixture opening lines {pos}.",
         "why": {"code": "follows_topic", "text": "You follow Fixture topic."}, "state": state()}
    r.update(kw)
    return r


MODELS_OK = [
    {"provider": "claude", "model": "sonnet", "role": "primary", "state": "ready", "checked_at": T1},
    {"provider": "codex", "model": "gpt-6.1-terra", "role": "fallback", "state": "ready", "checked_at": T1}]


def status(state_name: str = "up_to_date", **kw):
    s = {"state": state_name, "updating": False, "offline": False, "paused": False, "summaries": "on",
         "updated_at": T1, "checked_at": None, "next_update_at": T2, "failed_update_at": None, "preparing": None,
         "calls": {"day": "2026-11-15", "used": 5, "limit": 16, "by_provider": {"claude": 5, "codex": 0},
                   "recent_per_update": 5},
         "models": copy.deepcopy(MODELS_OK)}
    s.update(kw)
    return s


def selection(rows, sid="s_fixture0001", origin="scheduled", committed=T1):
    return {"id": sid, "origin": origin, "created_at": T1, "committed_at": committed, "rows": rows}


def ok(rid, result, rev=41):
    return {"v": 1, "id": rid, "ok": True, "rev": rev, "result": result}


def req(rid, method, **params):
    return {"v": 1, "id": rid, "method": method, "params": params}


def err(rid, code, message, **detail):
    e = {"code": code, "message": message}
    if detail:
        e["detail"] = detail
    return {"v": 1, "id": rid, "ok": False, "error": e}


DIFF = {"shown": True, "enabled": True, "hint": "saved_unread", "saved_unread": 5}
rows_ready = [
    row(0, state=state(new=True, seen=False)),
    row(1, kind="primer", why={"code": "primer", "text": "A primer. It uses arithmetic only."},
        source={"name": "Fixture Institute", "type": "primary"}),
    row(2, access="partial", why={"code": "asked_more_subject", "text": "You asked for more on Fixture subject."}),
    row(3, state=state(kept=True, kept_at=T1)),
    row(4, topic="Fixture neighbour", neighbour_of="Fixture topic",
        why={"code": "neighbour", "text": "Next to Fixture topic, which you follow."},
        source={"name": "Fixture Review", "type": "research"}),
]
rows_plain = [row(i, prepared="none", headline_rewritten=None, summary=None) for i in range(5)]
rows_mixed = [row(0), row(1), row(2, prepared="waiting", headline_rewritten=None, summary=None),
              row(3, prepared="waiting", headline_rewritten=None, summary=None),
              row(4, prepared="waiting", headline_rewritten=None, summary=None, opening_lines=None, access="none")]

shelf = {"exchanges": [
    {"name": "up to date", "request": req(1, "shelf.get"),
     "response": ok(1, {"status": status(), "selection": selection(rows_ready), "pending": None,
                        "first_launch": None, "different": DIFF})},
    {"name": "first launch, nothing cached", "request": req(2, "shelf.get"),
     "response": ok(2, {"status": status("first_launch", updating=True, updated_at=None, next_update_at=None,
                                         calls={"day": "2026-11-15", "used": 0, "limit": 16,
                                                "by_provider": {"claude": 0, "codex": 0}, "recent_per_update": None}),
                        "selection": None, "pending": None,
                        "first_launch": {"interests": ["Macro", "Finance", "Quant finance", "AI", "Technology"],
                                         "start_at_login": False},
                        "different": {"shown": False, "enabled": False, "hint": "none", "saved_unread": 0}}, rev=1)},
    {"name": "summaries off: only the source's words", "request": req(3, "shelf.get"),
     "response": ok(3, {"status": status("summaries_off", summaries="off", models=[
         {"provider": "claude", "model": "sonnet", "role": "primary", "state": "signed_out", "checked_at": T1},
         {"provider": "codex", "model": "gpt-6.1-terra", "role": "fallback", "state": "missing", "checked_at": T1}]),
         "selection": selection(rows_plain), "pending": None, "first_launch": None, "different": DIFF})},
    {"name": "some rows still preparing", "request": req(4, "shelf.get"),
     "response": ok(4, {"status": status("preparing", preparing={"ready": 2, "total": 5}),
                        "selection": selection(rows_mixed, origin="different"), "pending": None, "first_launch": None,
                        "different": {"shown": True, "enabled": False, "hint": "wait_for_preparing", "saved_unread": 0}})},
    {"name": "a written selection is waiting to be committed", "request": req(5, "shelf.get"),
     "response": ok(5, {"status": status("new_selection_ready"), "selection": selection(rows_ready),
                        "pending": {"selection_id": "s_fixture0002", "ready_at": T2}, "first_launch": None,
                        "different": DIFF}, rev=57)},
    {"name": "the client commits it", "request": req(6, "shelf.commit", selection_id="s_fixture0002"),
     "response": ok(6, {"status": status(updated_at=T2, next_update_at=T3),
                        "selection": selection([row(i, article_id=f"a_fixture{i + 10:04d}", state=state(new=True, seen=False))
                                                for i in range(5)], sid="s_fixture0002", committed=T2),
                        "pending": None, "first_launch": None, "different": DIFF}, rev=58)},
    {"name": "committing a selection that is not pending", "request": req(7, "shelf.commit", selection_id="s_fixture0002"),
     "response": err(7, "not_pending", "That selection is not waiting to be shown.")},
    {"name": "no new articles", "request": req(9, "shelf.get"),
     "response": ok(9, {"status": status("no_new_articles", checked_at=T2, next_update_at=T3),
                        "selection": selection(rows_ready), "pending": None, "first_launch": None, "different": DIFF})},
    {"name": "offline", "request": req(10, "shelf.get"),
     "response": ok(10, {"status": status("offline", offline=True, next_update_at=None),
                         "selection": selection(rows_ready), "pending": None, "first_launch": None, "different": DIFF})},
    {"name": "the update did not finish", "request": req(11, "shelf.get"),
     "response": ok(11, {"status": status("update_failed", failed_update_at=T2, next_update_at=T3),
                         "selection": selection(rows_ready), "pending": None, "first_launch": None, "different": DIFF})},
    {"name": "first launch with no connection", "request": req(12, "shelf.get"),
     "response": ok(12, {"status": status("first_launch_offline", offline=True, updated_at=None, next_update_at=None,
                                          calls={"day": "2026-11-15", "used": 0, "limit": 16,
                                                 "by_provider": {"claude": 0, "codex": 0}, "recent_per_update": None}),
                         "selection": None, "pending": None,
                         "first_launch": {"interests": ["Macro", "Finance", "Quant finance", "AI", "Technology"],
                                          "start_at_login": False},
                         "different": {"shown": False, "enabled": False, "hint": "none", "saved_unread": 0}}, rev=1)},
    {"name": "limit reached", "request": req(8, "shelf.get"),
     "response": ok(8, {"status": status("processing_limit", next_update_at=None,
                                         calls={"day": "2026-11-15", "used": 16, "limit": 16,
                                                "by_provider": {"claude": 13, "codex": 3}, "recent_per_update": 5}),
                        "selection": selection(rows_ready), "pending": None, "first_launch": None, "different": DIFF})},
]}

p0 = "The committee held its rate at 4.25%, a change of 25 basis points from June."
p1 = "Growth in the 𝛼 series slowed, and the naïve forecast missed by 0.3 σ 📉 in the third quarter."
p2 = "The estimate \ufffc was revised, according to the source."
body = [
    {"type": "heading", "level": 2, "text": "Fixture section"},
    {"type": "paragraph", "text": p0, "marks": [{"type": "em", "span": span(p0, "from June")},
                                                {"type": "link", "span": span(p0, "committee"), "href": "https://example.org/committee"}]},
    {"type": "paragraph", "text": p1},
    {"type": "paragraph", "text": p2, "marks": [{"type": "omitted", "what": "math", "span": span(p2, "\ufffc")}]},
    {"type": "quote", "text": "A fixture quotation from the source."},
    {"type": "list", "ordered": False, "items": [{"text": "First fixture point.", "level": 0},
                                                 {"text": "A nested fixture point.", "level": 1},
                                                 {"text": "Second fixture point.", "level": 0}]},
    {"type": "table", "caption": "Fixture table", "header_rows": 1, "truncated": False,
     "rows": [["Quarter", "Rate"], ["Q2", "4.50%"], ["Q3", "4.25%"]]},
    {"type": "math", "notation": "tex", "source": "r_t = r_{t-1} + \\epsilon_t", "display": True},
    {"type": "code", "lines": ["for row in rows:", "    print(row)"], "language": "python"},
    {"type": "figure", "media": "chart", "caption": "Fixture chart caption from the source.", "alt": None},
    {"type": "omitted", "what": "interactive"},
    {"type": "correction", "text": "Fixture correction: an earlier version gave the wrong quarter.", "dated": T2},
]
ai = {"written_by": {"provider": "codex", "model": "gpt-6.1-terra"}, "written_at": T1,
      "headline_rewritten": "Fixture rewritten headline 0", "summary": "Fixture summary 0.", "summary_basis": "full",
      "context": ["Fixture context point one.", "Fixture context point two."],
      "notes": [{"key": "basis-point", "term": "Basis point", "text": "One hundredth of a percentage point."},
                {"key": "sigma", "term": "σ (sigma)", "text": "A standard deviation."}],
      "terms": [{"key": "basis-point", "block": 1, "span": span(p0, "rate")},
                {"key": "basis-point", "block": 1, "span": span(p0, "basis points")},
                {"key": "sigma", "block": 2, "span": span(p1, "σ")}]}
article = {"id": "a_fixture0000", "kind": "news", "topic": "Fixture topic", "subject": "Fixture subject",
           "neighbour_of": None, "source": {"name": "Fixture Source", "type": "news"},
           "url": "https://example.org/fixture-0", "published_at": T1, "fetched_at": T1, "read_minutes": 6,
           "headline_original": "Fixture original headline 0", "opening_lines": "Fixture opening lines 0.",
           "access": "full", "body": body, "alternatives": [],
           "deeper": [{"label": "primer", "article_id": "a_fixture0001", "headline": "Fixture primer headline"},
                      {"label": "harder", "article_id": "a_fixture0004", "headline": "Fixture harder headline"}],
           "prepared": "ready", "ai": ai, "why": {"code": "follows_topic", "text": "You follow Fixture topic."},
           "state": state()}
partial = copy.deepcopy(article)
partial.update({"id": "a_fixture0002", "access": "partial", "prepared": "none", "ai": None, "deeper": [],
                "body": [{"type": "paragraph", "text": "Only the first fixture paragraph was retrieved."}],
                "alternatives": [{"source": "Fixture Wire", "headline": "Fixture coverage of the same story",
                                  "url": "https://example.org/fixture-coverage", "access": "full",
                                  "article_id": "a_fixture0007"}]})
articles = {"exchanges": [
    {"name": "prepared article with every block type, written by the fallback", "request": req(1, "article.get", id="a_fixture0000"),
     "response": ok(1, article)},
    {"name": "excerpt-only article with no AI text", "request": req(2, "article.get", id="a_fixture0002"),
     "response": ok(2, partial)},
    {"name": "unknown article", "request": req(3, "article.get", id="a_nosucharticle"),
     "response": err(3, "not_found", "No such article.")},
    {"name": "the selection the reader was opened from", "request": req(4, "selection.get", id="s_fixture0001"),
     "response": ok(4, selection(rows_ready))},
    {"name": "an article in an open reader's selection has expired; the reader steps past it",
     "request": req(5, "article.get", id="a_fixture0004"), "response": err(5, "not_found", "No such article.")},
    {"name": "hide", "request": req(6, "article.set", id="a_fixture0000", hidden=True),
     "response": ok(6, {"id": "a_fixture0000", "state": state(hidden=True)}, rev=42)},
    {"name": "undo is the same call with the previous value", "request": req(7, "article.set", id="a_fixture0000", hidden=False),
     "response": ok(7, {"id": "a_fixture0000", "state": state()}, rev=43)},
]}

snippet = "…the naïve forecast missed by 0.3 σ 📉 in the third quarter."
library = {"exchanges": [
    {"name": "kept list", "request": req(1, "library.list", view="kept", limit=50),
     "response": ok(1, {"view": "kept", "query": None, "count": 1, "next_cursor": None, "rows": [
         {"article_id": "a_fixture0003", "kind": "news", "topic": "Fixture topic", "subject": "Fixture subject",
          "source": {"name": "Fixture Source", "type": "news"}, "published_at": T1, "access": "full",
          "prepared": "ready", "headline": "Fixture rewritten headline 3", "headline_is": "rewritten",
          "kept": True, "match": None}]})},
    {"name": "search matching article text after non-BMP characters", "request": req(2, "library.list", view="all", query="third quarter", limit=50),
     "response": ok(2, {"view": "all", "query": "third quarter", "count": 1, "next_cursor": None, "rows": [
         {"article_id": "a_fixture0000", "kind": "news", "topic": "Fixture topic", "subject": "Fixture subject",
          "source": {"name": "Fixture Source", "type": "news"}, "published_at": T1, "access": "full",
          "prepared": "ready", "headline": "Fixture rewritten headline 0", "headline_is": "rewritten",
          "kept": False, "match": {"field": "text", "text": snippet, "spans": [span(snippet, "third quarter")]}}]})},
    {"name": "no results", "request": req(3, "library.list", view="all", query="no such phrase", limit=50),
     "response": ok(3, {"view": "all", "query": "no such phrase", "count": 0, "next_cursor": None, "rows": []})},
]}

defaults = {
    "interests": {"topics": {"Macro": "normal", "Finance": "normal", "Quant finance": "normal", "AI": "normal",
                             "Technology": "normal"},
                  "neighbouring": "some", "primers": "often", "show_why": True},
    "level": {"areas": {"Macro": "new", "Finance": "new", "Quant finance": "new", "AI": "comfortable",
                        "Technology": "comfortable"},
              "math": ["algebra", "statistics"], "stretch": True, "notes": "key_terms"},
    "updates": {"interval_hours": 4, "articles": 5, "catch_up": True, "swap": "away", "paused": False},
    "general": {"shelf_edge": "right", "start_at_login": False, "shortcut": "<Super><Shift>r"},
    "advanced": {"call_limit": 16, "full_text_retrieval": True, "prefer_free": True},
    "reader": {"appearance": "system", "text_scale": 1.0, "notes_shown": True}}
changed = copy.deepcopy(defaults)
changed["general"]["shelf_edge"] = "left"
settings = {"exchanges": [
    {"name": "defaults", "request": req(1, "settings.get"), "response": ok(1, defaults, rev=1)},
    {"name": "one valid change", "request": req(2, "settings.set", changes={"general": {"shelf_edge": "left"}}),
     "response": ok(2, changed, rev=2)},
    {"name": "an invalid change applies nothing", "request": req(3, "settings.set", changes={"updates": {"articles": 9}, "general": {"shelf_edge": "right"}}),
     "response": err(3, "invalid_params", "One or more settings are not valid.", invalid=["updates.articles"])},
], "invalid": [
    {"name": "primers value outside the design's three", "schema": "settings.json",
     "value": dict(defaults, interests=dict(defaults["interests"], primers="always"))},
    {"name": "call limit above the designed range", "schema": "settings.json",
     "value": dict(defaults, advanced=dict(defaults["advanced"], call_limit=65))},
]}

errors_doc = {"exchanges": [
    {"name": "unknown method", "request": req(1, "shelf.explode"), "response": err(1, "unknown_method", "No method named 'shelf.explode'.")},
    {"name": "missing parameter", "request": req(2, "article.get"), "response": err(2, "invalid_params", "id is required.")},
    {"name": "model work refused at the daily limit", "request": req(3, "shelf.different"),
     "response": err(3, "limit_reached", "Today's limit is reached and no saved unread articles remain.")},
], "invalid": [
    {"name": "request with another contract version", "schema": "envelope.json#/$defs/request",
     "value": {"v": 2, "id": 1, "method": "shelf.get", "params": {}}},
    {"name": "response with both result and error", "schema": "envelope.json#/$defs/response",
     "value": {"v": 1, "id": 1, "ok": True, "rev": 3, "result": {}, "error": {"code": "internal", "message": "x"}}},
    {"name": "model named inside a row", "schema": "shelf.json#/$defs/row", "value": dict(row(0), written_by="sonnet")},
    {"name": "display wording where a source type code belongs", "schema": "common.json#/$defs/source",
     "value": {"name": "Fixture Source", "type": "Primary source"}},
    {"name": "display wording where the reported model identifier belongs", "schema": "article.json#/$defs/ai",
     "value": dict(ai, written_by={"provider": "codex", "model": "GPT-6.1 Terra via Codex"})},
    {"name": "three context points", "schema": "article.json#/$defs/ai", "value": dict(ai, context=["a", "b", "c"])},
    {"name": "three go-deeper links", "schema": "article.json",
     "value": dict(article, deeper=article["deeper"] + [{"label": "primer", "article_id": "a_fixture0009", "headline": "x"}])},
]}

HELLO = {"contract": 1, "service": "0.0.0-fixture", "profile": "dev-a"}
service = {"exchanges": [
    {"name": "a client's first call", "request": req(1, "service.hello", client="shelf", contract=1),
     "response": ok(1, HELLO)},
    {"name": "a client that speaks only a later version is refused",
     "request": req(2, "service.hello", client="shelf", contract=2),
     "response": err(2, "unsupported_version", "This service speaks contract version 1.", speaks=[1])},
    {"name": "a client that does not name itself", "request": req(3, "service.hello", contract=1),
     "response": err(3, "invalid_params", "client and contract are required.")},
], "invalid": [
    {"name": "hello answered for a version the client did not ask for", "schema": "envelope.json#/$defs/hello",
     "value": dict(HELLO, contract=2)},
    {"name": "hello without the profile", "schema": "envelope.json#/$defs/hello",
     "value": {"contract": 1, "service": "0.0.0-fixture"}},
]}

events = {"events": [
    {"v": 1, "event": "changed", "rev": 58, "topics": ["shelf", "status"]},
    {"v": 1, "event": "changed", "rev": 59, "topics": ["article:a_fixture0003", "shelf", "library"]},
    {"v": 1, "event": "changed", "rev": 60, "topics": ["settings"]},
], "invalid": [
    {"name": "event carrying article text", "schema": "envelope.json#/$defs/event",
     "value": {"v": 1, "event": "changed", "rev": 61, "topics": ["shelf"], "summary": "text"}},
]}

offset_cases = [
    ("ascii", "A basis point is small.", "basis point"),
    ("precomposed accent", "The naïve forecast missed.", "forecast"),
    ("greek letter", "It missed by 0.3 σ overall.", "σ"),
    ("after one astral symbol", "The 𝛼 series slowed sharply.", "series"),
    ("after an emoji", "Rates fell 📉 in the third quarter.", "third quarter"),
    ("the astral symbol itself", "The 𝛼 series slowed.", "𝛼"),
    ("after a flag pair", "The 🇪🇺 area grew slowly.", "area"),
    ("cjk", "日本銀行は金利を据え置いた。", "金利"),
    ("after a mark NFC cannot compose", "The q\u0303 factor rose again.", "factor"),
    ("the uncomposed pair itself", "The q\u0303 factor rose.", "q\u0303"),
    ("after a joined emoji sequence", "A \U0001f469\u200d\U0001f4bb analyst wrote the note.", "analyst"),
]
bad_spans = [
    {"name": "ends between a letter and its combining mark", "text": "The q\u0303 factor rose.", "spans": [[4, 5]], "keep": []},
    {"name": "starts inside a joined emoji sequence", "text": "A \U0001f469\u200d\U0001f4bb analyst.", "spans": [[3, 5]],
     "keep": []},
    {"name": "splits a flag pair", "text": "The \U0001f1ea\U0001f1fa area grew.", "spans": [[4, 5]], "keep": []},
    {"name": "overlapping", "text": "A basis point is small.", "spans": [[2, 7], [5, 13]], "keep": [[2, 7]]},
    {"name": "out of order", "text": "A basis point is small.", "spans": [[8, 13], [2, 7]], "keep": [[8, 13]]},
    {"name": "past the end", "text": "A basis point.", "spans": [[8, 40]], "keep": []},
    {"name": "empty", "text": "A basis point.", "spans": [[2, 2], [8, 13]], "keep": [[8, 13]]},
    {"name": "a dropped span does not block the next one", "text": "A basis point is small.",
     "spans": [[2, 7], [5, 13], [8, 13]], "keep": [[2, 7], [8, 13]]},
    {"name": "touching spans are both kept, and the one that overlaps them is dropped",
     "text": "A basis point is small.", "spans": [[2, 7], [7, 13], [12, 16]], "keep": [[2, 7], [7, 13]]},
]
offsets = {"note": "Spans are half-open [start, end) and count Unicode code points (scalar values) of the text as "
                   "delivered, which the service normalizes to NFC. utf16_units and utf8_bytes are there so a client "
                   "can check its own conversion. Under bad_spans, a client reads the spans in the order given and "
                   "keeps exactly those listed in keep: a span is dropped when it is empty, out of range, splits "
                   "a grapheme cluster, or starts before the end of a span already kept. A kept span is never "
                   "moved.",
           "bad_spans": bad_spans,
           "offsets": [{"name": n, "text": t, "span": span(t, part), "expect": part, "code_points": len(t),
                        "utf16_units": len(t.encode("utf-16-le")) // 2, "utf8_bytes": len(t.encode("utf-8")),
                        "utf16_span": [len(t[:t.index(part)].encode("utf-16-le")) // 2,
                                       len(t[:t.index(part) + len(part)].encode("utf-16-le")) // 2],
                        "utf8_span": [len(t[:t.index(part)].encode("utf-8")),
                                      len(t[:t.index(part) + len(part)].encode("utf-8"))]}
                       for n, t, part in offset_cases]}

OUT.mkdir(exist_ok=True)
for name, doc in (("shelf", shelf), ("article", articles), ("library", library), ("settings", settings),
                  ("service", service), ("errors", errors_doc), ("events", events), ("offsets", offsets)):
    (OUT / f"{name}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
print("wrote", len(list(OUT.glob("*.json"))), "vector files")
