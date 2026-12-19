"""Write the golden vectors. All content is synthetic; nothing comes from a publisher or the design samples.

Usage: python3 contract/make_vectors.py   (then python3 contract/check.py)
"""
from __future__ import annotations

import copy
import functools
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
    {"model": "ci/deepseek-v4.1-flash-1214", "role": "primary", "state": "ready", "checked_at": T1},
    {"model": "ci/gemini-3.8-flash", "role": "fallback", "state": "ready", "checked_at": T1}]


def status(state_name: str = "up_to_date", **kw):
    s = {"state": state_name, "updating": False, "offline": False, "paused": False, "summaries": "on",
         "updated_at": T1, "checked_at": None, "next_update_at": T2, "failed_update_at": None, "preparing": None,
         "calls": {"day":"2026-11-15","used":5,"limit":40,"by_role":{"primary":5,"fallback":0},"recent_per_update":5},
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


FIRST_INTERESTS = ["Economics", "Finance", "AI", "Technology", "Quantitative finance"]
DIFF = {"shown": True, "enabled": True, "hint": "saved_unread", "saved_unread": 5}
ASKED = {"code": "asked_more_subject", "text": "You asked for more on Fixture subject."}


def third(**kw):
    """The row at position 2. A selection holds only articles whose full text was retrieved, and
    a_fixture0002 is the excerpt-only article, so this row is another article."""
    return row(2, article_id="a_fixture0005", **kw)


rows_ready = [
    row(0, state=state(new=True, seen=False)),
    row(1, kind="primer", why={"code": "primer", "text": "A primer. It uses arithmetic only."},
        source={"name": "Fixture Institute", "type": "primary"}),
    third(why=ASKED),
    row(3, state=state(kept=True, kept_at=T1)),
    row(4, topic="Fixture neighbour", neighbour_of="Fixture topic",
        why={"code": "neighbour", "text": "Next to Fixture topic, which you follow."},
        source={"name": "Fixture Review", "type": "research"}),
]
rows_plain = [(third if i == 2 else functools.partial(row, i))(prepared="none", headline_rewritten=None, summary=None)
              for i in range(5)]
rows_mixed = [row(0), row(1), third(prepared="waiting", headline_rewritten=None, summary=None),
              row(3, prepared="waiting", headline_rewritten=None, summary=None),
              row(4, prepared="waiting", headline_rewritten=None, summary=None)]
# The excerpt-only article: stored and listed in the Library, and in no selection.
excerpt_row = row(2, access="partial", why=ASKED)

shelf = {"exchanges": [
    {"name": "up to date", "request": req(1, "shelf.get"),
     "response": ok(1, {"status": status(), "selection": selection(rows_ready), "pending": None,
                        "first_launch": None, "different": DIFF})},
    {"name": "first launch, nothing cached", "request": req(2, "shelf.get"),
     "response": ok(2, {"status": status("first_launch", updating=True, updated_at=None, next_update_at=None,
                                         calls={"day": "2026-11-15", "used": 0, "limit": 40,
                                                "by_role": {"primary": 0, "fallback": 0}, "recent_per_update": None}),
                        "selection": None, "pending": None,
                        "first_launch": {"interests": FIRST_INTERESTS,
                                         "start_at_login": False},
                        "different": {"shown": False, "enabled": False, "hint": "none", "saved_unread": 0}}, rev=1)},
    {"name": "summaries off: only the source's words", "request": req(3, "shelf.get"),
     "response": ok(3, {"status": status("summaries_off", summaries="off", models=[
         {"model": "ci/deepseek-v4.1-flash-1214", "role": "primary", "state": "signed_out", "checked_at": T1},
         {"model": "ci/gemini-3.8-flash", "role": "fallback", "state": "missing", "checked_at": T1}]),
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
                                          calls={"day": "2026-11-15", "used": 0, "limit": 40,
                                                 "by_role": {"primary": 0, "fallback": 0}, "recent_per_update": None}),
                         "selection": None, "pending": None,
                         "first_launch": {"interests": FIRST_INTERESTS,
                                          "start_at_login": False},
                         "different": {"shown": False, "enabled": False, "hint": "none", "saved_unread": 0}}, rev=1)},
    {"name": "the user looks at the shelf: its new markers go", "request": req(13, "shelf.mark_seen", selection_id="s_fixture0001"),
     "response": ok(13, {}, rev=42)},
    {"name": "a second look changes nothing and leaves rev where it was",
     "request": req(14, "shelf.mark_seen", selection_id="s_fixture0001"), "response": ok(14, {}, rev=42)},
    {"name": "a look at a selection the service does not hold", "request": req(15, "shelf.mark_seen", selection_id="s_nosuchselection"),
     "response": err(15, "not_found", "Sill holds no such selection.")},
    {"name": "the user pressed Show it: the rows are new and count as looked at",
     "request": req(16, "shelf.commit", selection_id="s_fixture0003", asked=True),
     "response": ok(16, {"status": status(updated_at=T2, next_update_at=T3),
                         "selection": selection([row(i, article_id=f"a_fixture{i + 20:04d}", state=state(new=True))
                                                 for i in range(5)], sid="s_fixture0003", committed=T2),
                         "pending": None, "first_launch": None, "different": DIFF}, rev=61)},
    {"name": "Refresh shows saved unread articles", "request": req(17, "shelf.different"),
     "response": ok(17, {"status": status(),
                         "selection": {"id": "s_fixture0004", "origin": "different", "created_at": T2, "committed_at": T2,
                                       "rows": [row(i, article_id=f"a_fixture{i + 30:04d}", state=state(new=True))
                                                for i in range(3)]},
                         "pending": None, "first_launch": None,
                         "different": {"shown": True, "enabled": True, "hint": "saved_unread", "saved_unread": 2}}, rev=62)},
    {"name": "limit reached", "request": req(8, "shelf.get"),
     "response": ok(8, {"status": status("processing_limit", next_update_at=None,
                                         calls={"day":"2026-11-15","used":40,"limit":40,"by_role":{"primary":37,"fallback":3},"recent_per_update":5}),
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
ai = {"written_by": {"model": "ci/gemini-3.8-flash"}, "written_at": T1,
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
    {"name": "keep", "request": req(8, "article.set", id="a_fixture0000", kept=True),
     "response": ok(8, {"id": "a_fixture0000", "state": state(kept=True, kept_at=T2)}, rev=44)},
    {"name": "neither kept nor hidden", "request": req(9, "article.set", id="a_fixture0000"),
     "response": err(9, "invalid_params", "kept or hidden is required.")},
    {"name": "the reader opened the article", "request": req(10, "article.reading", id="a_fixture0000", opened=True),
     "response": ok(10, {}, rev=45)},
    {"name": "the reader reached the end", "request": req(11, "article.reading", id="a_fixture0000", reached_end=True),
     "response": ok(11, {}, rev=46)},
    {"name": "reading is only ever set", "request": req(12, "article.reading", id="a_fixture0000", opened=False),
     "response": err(12, "invalid_params", "opened or reached_end is required, and each is true.")},
    {"name": "a selection the service does not hold, or one with no row left",
     "request": req(13, "selection.get", id="s_nosuchselection"),
     "response": err(13, "not_found", "Sill holds no such selection.")},
]}

def lib_row(r: dict, **kw):
    out = {"article_id": r["article_id"], "kind": r["kind"], "topic": r["topic"], "subject": r["subject"],
           "source": r["source"], "published_at": r["published_at"], "access": r["access"], "prepared": r["prepared"],
           "headline": r["headline_rewritten"] or r["headline_original"],
           "headline_is": "rewritten" if r["headline_rewritten"] else "original",
           "kept": r["state"]["kept"], "match": None}
    out.update(kw)
    return out


def match(field: str, text: str, part: str):
    return {"field": field, "text": text, "spans": [span(text, part)]}


# News before primers, then the newest first, then by id.
LISTED = [rows_ready[0], excerpt_row, rows_ready[3], rows_ready[4], rows_ready[1]]
CURSOR = "0|2026-11-15T14:10:00Z|a_fixture0002"     # opaque to a client; the service reads its own
library = {"exchanges": [
    {"name": "kept list", "request": req(1, "library.list", view="kept", limit=50),
     "response": ok(1, {"view": "kept", "query": None, "count": 1, "next_cursor": None,
                        "rows": [lib_row(rows_ready[3])]})},
    {"name": "search matching article text after non-BMP characters", "request": req(2, "library.list", view="all", query="third quarter", limit=50),
     "response": ok(2, {"view": "all", "query": "third quarter", "count": 1, "next_cursor": None,
                        "rows": [lib_row(rows_ready[0], match=match("text", p1, "third quarter"))]})},
    {"name": "no results", "request": req(3, "library.list", view="all", query="no such phrase", limit=50),
     "response": ok(3, {"view": "all", "query": "no such phrase", "count": 0, "next_cursor": None, "rows": []})},
    {"name": "a match in the topic: the text is the topic", "request": req(4, "library.list", view="all", query="Neighbour", limit=50),
     "response": ok(4, {"view": "all", "query": "Neighbour", "count": 1, "next_cursor": None,
                        "rows": [lib_row(rows_ready[4], match=match("topic", "Fixture neighbour", "neighbour"))]})},
    {"name": "a match in the original headline of a row that shows the rewritten one",
     "request": req(5, "library.list", view="kept", query="original headline 3", limit=50),
     "response": ok(5, {"view": "kept", "query": "original headline 3", "count": 1, "next_cursor": None,
                        "rows": [lib_row(rows_ready[3], match=match("headline_original", "Fixture original headline 3",
                                                                    "original headline 3"))]})},
    {"name": "only the last word of the query may end inside a word", "request": req(6, "library.list", view="all", query="  rewritten head ", limit=1),
     "response": ok(6, {"view": "all", "query": "rewritten head", "count": 5, "next_cursor": "0|2026-11-15T14:10:00Z|a_fixture0000",
                        "rows": [lib_row(rows_ready[0], match=match("headline", "Fixture rewritten headline 0",
                                                                    "rewritten head"))]})},
    {"name": "a query with no letter or digit is no query", "request": req(7, "library.list", view="kept", query=" … ", limit=50),
     "response": ok(7, {"view": "kept", "query": None, "count": 1, "next_cursor": None,
                        "rows": [lib_row(rows_ready[3])]})},
    {"name": "the first page: count is every row, not the page", "request": req(8, "library.list", view="all", limit=2),
     "response": ok(8, {"view": "all", "query": None, "count": 5, "next_cursor": CURSOR,
                        "rows": [lib_row(r) for r in LISTED[:2]]})},
    {"name": "the page after it", "request": req(9, "library.list", view="all", limit=3, cursor=CURSOR),
     "response": ok(9, {"view": "all", "query": None, "count": 5, "next_cursor": None,
                        "rows": [lib_row(r) for r in LISTED[2:]]})},
    {"name": "a cursor the service never gave", "request": req(10, "library.list", view="all", limit=2, cursor="page 2"),
     "response": err(10, "invalid_params", "cursor is not one Sill gave.")},
]}

FEEDBACK = "f_fixture0001"


def noted(direction: str, scope: str, name, detail=None, fid=FEEDBACK):
    return {"feedback_id": fid, "direction": direction, "scope": scope, "detail": detail, "name": name}


feedback = {"exchanges": [
    {"name": "More on the topic", "request": req(1, "feedback.add", article_id="a_fixture0000", direction="more", scope="topic"),
     "response": ok(1, noted("more", "topic", "Fixture topic"))},
    {"name": "More on the subject", "request": req(2, "feedback.add", article_id="a_fixture0000", direction="more", scope="subject"),
     "response": ok(2, noted("more", "subject", "Fixture subject", fid="f_fixture0002"))},
    {"name": "Less from the source", "request": req(3, "feedback.add", article_id="a_fixture0000", direction="less", scope="source"),
     "response": ok(3, noted("less", "source", "Fixture Source", fid="f_fixture0003"))},
    {"name": "More at this difficulty: no name, no detail",
     "request": req(4, "feedback.add", article_id="a_fixture0000", direction="more", scope="difficulty"),
     "response": ok(4, noted("more", "difficulty", None, fid="f_fixture0004"))},
    {"name": "Too basic", "request": req(5, "feedback.add", article_id="a_fixture0000", direction="less", scope="difficulty",
                                         detail="too_basic"),
     "response": ok(5, noted("less", "difficulty", None, "too_basic", fid="f_fixture0005"))},
    {"name": "Too advanced", "request": req(6, "feedback.add", article_id="a_fixture0000", direction="less", scope="difficulty",
                                            detail="too_advanced"),
     "response": ok(6, noted("less", "difficulty", None, "too_advanced", fid="f_fixture0006"))},
    {"name": "More on a neighbouring topic adds it to Interests, so rev rises",
     "request": req(7, "feedback.add", article_id="a_fixture0004", direction="more", scope="topic"),
     "response": ok(7, noted("more", "topic", "Fixture neighbour", fid="f_fixture0007"), rev=42)},
    {"name": "Undo of that note takes the topic out again", "request": req(8, "feedback.undo", feedback_id="f_fixture0007"),
     "response": ok(8, {}, rev=43)},
    {"name": "a second Undo of the same note", "request": req(9, "feedback.undo", feedback_id="f_fixture0007"),
     "response": err(9, "not_found", "Sill holds no such note.")},
    {"name": "Undo of a note that added no topic leaves rev where it was",
     "request": req(10, "feedback.undo", feedback_id=FEEDBACK), "response": ok(10, {}, rev=43)},
    {"name": "Less on difficulty without saying which way",
     "request": req(11, "feedback.add", article_id="a_fixture0000", direction="less", scope="difficulty"),
     "response": err(11, "invalid_params", "detail is required: too_basic or too_advanced.")},
    {"name": "a detail where none belongs",
     "request": req(12, "feedback.add", article_id="a_fixture0000", direction="more", scope="topic", detail="too_basic"),
     "response": err(12, "invalid_params", "detail goes with less and difficulty only.")},
    {"name": "a note on an article the service does not hold",
     "request": req(13, "feedback.add", article_id="a_nosucharticle", direction="more", scope="topic"),
     "response": err(13, "not_found", "Sill holds no such article.")},
], "invalid": [
    {"name": "a note that names no direction", "schema": "methods.json#/params/feedback.add",
     "value": {"article_id": "a_fixture0000", "scope": "topic"}},
    {"name": "display wording where the detail's code belongs", "schema": "methods.json#/$defs/feedback_add_result",
     "value": noted("less", "difficulty", None, "Too basic")},
    {"name": "a note answered without the name it applies to", "schema": "methods.json#/$defs/feedback_add_result",
     "value": {"feedback_id": FEEDBACK, "direction": "more", "scope": "topic", "detail": None}},
]}

# What a new store answers: the brief's defaults. A service test holds the service to this document.
defaults = {
    "interests": {"topics": {"Economics": "normal", "Finance and markets": "normal", "AI": "more",
                             "Technology": "normal", "Quantitative finance": "more"},
                  "neighbouring": "some", "primers": "often", "show_why": True},
    "level": {"areas": {"Quantitative finance": "new", "Economics and finance": "new", "AI and technology": "confident"},
              "math": ["algebra", "statistics", "calculus", "linear_algebra"], "stretch": True, "notes": "key_terms"},
    "updates": {"interval_hours": 4, "articles": 8, "catch_up": True, "swap": "away", "paused": False},
    "general": {"shelf_edge": "right", "start_at_login": False, "shortcut": "<Super><Shift>r"},
    "advanced": {"call_limit": 40, "full_text_retrieval": True, "prefer_free": True},
    "reader": {"appearance": "system", "text_scale": 1.0, "notes_shown": True}}
changed = copy.deepcopy(defaults)
changed["general"]["shelf_edge"] = "left"
settings = {"exchanges": [
    {"name": "defaults", "request": req(1, "settings.get"), "response": ok(1, defaults, rev=0)},
    {"name": "one valid change", "request": req(2, "settings.set", changes={"general": {"shelf_edge": "left"}}),
     "response": ok(2, changed, rev=1)},
    {"name": "an invalid change applies nothing", "request": req(3, "settings.set", changes={"updates": {"articles": 9}, "general": {"shelf_edge": "right"}}),
     "response": err(3, "invalid_params", "One or more settings are not valid.", invalid=["updates.articles"])},
], "invalid": [
    {"name": "primers value outside the design's three", "schema": "settings.json",
     "value": dict(defaults, interests=dict(defaults["interests"], primers="always"))},
    {"name": "call limit above the designed range", "schema": "settings.json",
     "value": dict(defaults, advanced=dict(defaults["advanced"], call_limit=65))},
]}

# Clear, the export and the two resets. The directory is one the user chose; nothing here is read from a disk.
FOLDER = "/home/reader/Documents"
EXPORT = FOLDER + "/sill-export-" + T2.replace("-", "").replace(":", "")
EVERYTHING = {"scope": "everything", "confirm": "everything"}
NO_PLACE = "directory is a path of at most 4096 bytes with no control character."

data = {"exchanges": [
    {"name": "Clear removes the saved articles nothing holds, and says how many stay",
     "request": req(1, "data.clear"), "response": ok(1, {"removed": 12, "remaining": 5}, rev=42)},
    {"name": "a Clear with nothing to remove raises no event, so rev stays",
     "request": req(2, "data.clear"), "response": ok(2, {"removed": 0, "remaining": 5}, rev=42)},
    {"name": "an export is one new file in the directory given, and changes nothing",
     "request": req(3, "data.export", directory=FOLDER), "response": ok(3, {"path": EXPORT + ".zip"}, rev=42)},
    {"name": "a second export in the same second takes the next name",
     "request": req(4, "data.export", directory=FOLDER), "response": ok(4, {"path": EXPORT + "-2.zip"}, rev=42)},
    {"name": "Reset learning writes no export",
     "request": req(5, "data.reset", scope="learning", confirm="learning"), "response": ok(5, {"export": None}, rev=43)},
    {"name": "Reset everything writes an export, then removes all data",
     "request": req(6, "data.reset", directory=FOLDER, **EVERYTHING),
     "response": ok(6, {"export": EXPORT + "-3.zip"}, rev=44)},
    {"name": "Clear takes no parameter", "request": req(7, "data.clear", kept=True),
     "response": err(7, "invalid_params", "The method has no such parameter.")},
    {"name": "an export without a directory", "request": req(8, "data.export"),
     "response": err(8, "invalid_params", "directory is required.")},
    {"name": "a directory that is not an absolute path", "request": req(9, "data.export", directory="Documents"),
     "response": err(9, "invalid_params", "directory is an absolute path.")},
    {"name": "a directory that is not there, or is a file",
     "request": req(10, "data.export", directory="/home/reader/Nowhere"),
     "response": err(10, "invalid_params", "directory names no directory.")},
    {"name": "a directory inside Sill's own data",
     "request": req(11, "data.export", directory="/home/reader/.local/share/sill/exports"),
     "response": err(11, "invalid_params", "directory is outside Sill's own data.")},
    {"name": "a directory whose name holds a line break",
     "request": req(12, "data.export", directory=FOLDER + "/a\nb"), "response": err(12, "invalid_params", NO_PLACE)},
    {"name": "a directory the service cannot write to", "request": req(13, "data.export", directory="/usr/share"),
     "response": err(13, "invalid_params", "directory cannot be written to.")},
    {"name": "a reset that does not repeat its scope",
     "request": req(14, "data.reset", scope="everything", confirm="yes", directory=FOLDER),
     "response": err(14, "invalid_params", "confirm repeats the scope.")},
    {"name": "a reset with no confirmation", "request": req(15, "data.reset", scope="learning"),
     "response": err(15, "invalid_params", "confirm repeats the scope.")},
    {"name": "Reset learning takes no directory",
     "request": req(16, "data.reset", scope="learning", confirm="learning", directory=FOLDER),
     "response": err(16, "invalid_params", "directory goes with everything only.")},
    {"name": "Reset everything without a directory for its export", "request": req(17, "data.reset", **EVERYTHING),
     "response": err(17, "invalid_params", "directory is required.")},
    {"name": "a scope the contract does not name",
     "request": req(18, "data.reset", scope="feedback", confirm="feedback"),
     "response": err(18, "invalid_params", "scope is one of: learning, everything.")},
], "invalid": [
    {"name": "a Clear answer without both counts", "schema": "methods.json#/result/data.clear", "value": {"removed": 3}},
    {"name": "a Clear answer with a count below zero", "schema": "methods.json#/result/data.clear",
     "value": {"removed": -1, "remaining": 5}},
    {"name": "an export answer whose path is not absolute", "schema": "methods.json#/result/data.export",
     "value": {"path": "Documents/sill-export-20261115T181000Z.zip"}},
    {"name": "an export answer whose path holds a control character", "schema": "methods.json#/result/data.export",
     "value": {"path": FOLDER + "/a\u0085b/sill-export-20261115T181000Z.zip"}},
    {"name": "a reset answer that does not say whether an export was written",
     "schema": "methods.json#/result/data.reset", "value": {}},
    {"name": "a reset answer with an empty export", "schema": "methods.json#/result/data.reset", "value": {"export": ""}},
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
     "value": dict(ai, written_by={"model": "DeepSeek V4.1 Flash (ci)"})},
    {"name": "three context points", "schema": "article.json#/$defs/ai", "value": dict(ai, context=["a", "b", "c"])},
    {"name": "an id that is a fraction", "schema": "envelope.json#/$defs/id", "value": 1.5},
    {"name": "an id that is true or false", "schema": "envelope.json#/$defs/id", "value": True},
    {"name": "an id past what every client reads exactly", "schema": "envelope.json#/$defs/id", "value": 2 ** 53 + 1},
    {"name": "an id of 65 characters", "schema": "envelope.json#/$defs/id", "value": "x" * 65},
    {"name": "an id that is an object", "schema": "envelope.json#/$defs/id", "value": {"n": 1}},
    {"name": "a request with a key the contract does not name", "schema": "envelope.json#/$defs/request",
     "value": {"v": 1, "id": 1, "method": "shelf.get", "params": {}, "trace": "x"}},
    {"name": "a parameter the method does not have", "schema": "methods.json#/params/shelf.get", "value": {"full": True}},
    {"name": "three go-deeper links", "schema": "article.json",
     "value": dict(article, deeper=article["deeper"] + [{"label": "primer", "article_id": "a_fixture0009", "headline": "x"}])},
]}

NOT_JSON = err(None, "invalid_params", "The request is not JSON that Sill reads.")
errors_doc["raw"] = [
    {"name": "text that is not JSON", "text": "shelf.get", "code": "invalid_params", "response": NOT_JSON},
    {"name": "JSON that is not an object", "text": "[1, 2]", "code": "invalid_params",
     "response": err(None, "invalid_params", "A request is a JSON object.")},
    {"name": "an id the contract does not allow is not echoed",
     "text": '{"v": 1, "id": 1.5, "method": "shelf.get", "params": {}}', "code": "invalid_params",
     "response": err(None, "invalid_params", "id is null, an integer or a string of at most 64 characters.")},
    {"name": "a request over 64 kB is refused before it is read", "repeat": {"text": " ", "times": 64 * 1024 + 1},
     "code": "too_large", "response": err(None, "too_large", "A request is at most 64 kB.")},
]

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

MODELS_CHECKED = [
    {"model": "ci/deepseek-v4.1-flash-1214", "role": "primary", "state": "ready", "checked_at": T2},
    {"model": "ci/gemini-3.8-flash", "role": "fallback", "state": "signed_out", "checked_at": T2}]
pipeline = {"exchanges": [
    {"name": "Try now starts an update", "request": req(1, "update.request"), "response": ok(1, {}, rev=42)},
    {"name": "Try now while an update is already running", "request": req(2, "update.request"),
     "response": err(2, "busy", "An update is already running.")},
    {"name": "Try now while offline", "request": req(3, "update.request"),
     "response": err(3, "offline", "Sill is offline.")},
    {"name": "Try now at today's call limit", "request": req(4, "update.request"),
     "response": err(4, "limit_reached", "Today's call limit is reached.")},
    {"name": "Check again: one CLI is ready and the other is signed out",
     "request": req(5, "models.check"), "response": ok(5, {"models": MODELS_CHECKED}, rev=43)},
    {"name": "models.check takes no parameter", "request": req(6, "models.check", full=True),
     "response": err(6, "invalid_params", "The method has no such parameter.")},
], "invalid": [
    {"name": "a Try now answer with content", "schema": "methods.json#/result/update.request", "value": {"started": True}},
    {"name": "a Check again answer without its list", "schema": "methods.json#/result/models.check", "value": {}},
    {"name": "a Check again answer with one CLI", "schema": "methods.json#/result/models.check",
     "value": {"models": MODELS_CHECKED[:1]}},
    {"name": "a model with a state the contract does not name", "schema": "shelf.json#/$defs/model",
     "value": dict(MODELS_CHECKED[0], state="expired")},
]}

events = {"note": "An event holds at most 16 topics. One that holds 16 may have left articles out, and a client "
                  "reads it as naming every article.", "events": [
    {"v": 1, "event": "changed", "rev": 58, "topics": ["shelf", "status"]},
    {"v": 1, "event": "changed", "rev": 59, "topics": ["article:a_fixture0003", "shelf", "library"]},
    {"v": 1, "event": "changed", "rev": 60, "topics": ["settings"]},
    {"v": 1, "event": "changed", "rev": 61, "topics": ["settings", "shelf"]},
    # Every place taken: a Clear removed more articles than one event names, so some are left out.
    {"v": 1, "event": "changed", "rev": 62,
     "topics": ["library", "shelf"] + [f"article:a_fixture{n:04d}" for n in range(40, 54)]},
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
    # One character as a reader sees it, of several code points (UAX #29, extended clusters).
    ("a Thai consonant with the vowel sign that follows it", "\u0e01\u0e33\u0e25\u0e31\u0e07", "\u0e01\u0e33"),
    ("a Persian letter with the non-joiner after it", "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",
     "\u06cc\u200c"),
    ("a Devanagari conjunct", "\u0915\u094d\u0937\u0924\u094d\u0930\u093f\u092f", "\u0924\u094d\u0930\u093f"),
    ("a Bengali conjunct", "\u0995\u09cd\u09b7\u09ae\u09be", "\u0995\u09cd\u09b7"),
    ("an old Hangul syllable written in jamo", "\u1140\u1161\u11eb \u1140\u1161", "\u1140\u1161\u11eb"),
    ("an Arabic number sign with the digit it binds to", "No \u0600\u0661\u0662\u0663", "\u0600\u0661"),
    ("a Tamil consonant with its vowel sign", "\u0ba8\u0bbf\u0bb2\u0bae\u0bcd", "\u0ba8\u0bbf"),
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
    {"name": "a span that ends between a Thai consonant and its vowel sign",
     "text": "\u0e01\u0e33\u0e25\u0e31\u0e07", "spans": [[0, 1], [2, 4]], "keep": [[2, 4]]},
    {"name": "a span that ends before the non-joiner of a Persian letter",
     "text": "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "spans": [[0, 2], [3, 5]], "keep": [[3, 5]]},
    {"name": "a span that ends inside a Devanagari conjunct",
     "text": "\u0915\u094d\u0937\u0924\u094d\u0930\u093f\u092f", "spans": [[0, 2], [3, 7]], "keep": [[3, 7]]},
    {"name": "a span that ends inside a Bengali conjunct",
     "text": "\u0995\u09cd\u09b7\u09ae\u09be", "spans": [[0, 1], [3, 5]], "keep": [[3, 5]]},
    {"name": "a span that ends inside an old Hangul syllable written in jamo",
     "text": "\u1140\u1161\u11eb \u1140\u1161", "spans": [[0, 2], [4, 6]], "keep": [[4, 6]]},
    {"name": "a span that starts after an Arabic number sign, inside what it binds to",
     "text": "No \u0600\u0661\u0662\u0663", "spans": [[4, 5], [5, 7]], "keep": [[5, 7]]},
    {"name": "a span that ends between a Tamil consonant and its vowel sign",
     "text": "\u0ba8\u0bbf\u0bb2\u0bae\u0bcd", "spans": [[0, 1], [2, 3]], "keep": [[2, 3]]},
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
                  ("service", service), ("errors", errors_doc), ("events", events), ("offsets", offsets),
                  ("feedback", feedback), ("data", data), ("pipeline", pipeline)):
    (OUT / f"{name}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
print("wrote", len(list(OUT.glob("*.json"))), "vector files")
