"""Writing one article's AI text with the configured model chain.

Every attempt is counted in the call ledger before it is launched. Only missing keys, signed-out
keys and plan limits move to the next model; an HTTP error, timeout or invalid output does not.
Output is schema-validated by the inference client and then accepted against the article's stored
blocks, spans and notes. Written model identity comes only from the response's reported model.
"""

from __future__ import annotations

import json
import re

from . import articles, clusters, config, inference, ledger, memory, models, prompts, settings, textnorm

_KEY = re.compile(r"^[a-z0-9-]{1,40}$")

def _touch(store, *topics: str) -> None:
    """Record change topics when used inside the store's transaction context."""
    if getattr(store, "_topics", None) is None:
        return
    store.touch(*topics)

def _model_text(value: object, limit: int) -> str:
    """Clean one model-written string; line breaks inside it become spaces."""
    if not isinstance(value, str):
        return ""
    return textnorm.clip(re.sub(r"[\r\n\t]+", " ", value), limit)
_EXCERPT_BUDGETS = (24000, 12000, 6000, 3000, 1500, 800, 400, 200)

def _view(row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "topic": row["topic"],
        "subject": row["subject"],
        "neighbour_of": row["neighbour_of"],
        "source": {"name": row["source_name"], "type": row["source_type"]},
        "url": row["url"],
        "published_at": row["published_at"],
        "read_minutes": row["read_minutes"],
        "headline_original": row["headline_original"],
        "opening_lines": row["opening_lines"],
        "access": row["access"],
        "body": json.loads(row["body"]),
    }

def _render_for(model: str, doc: dict, current: dict, client) -> dict | None:
    """Choose full text when it fits, else the largest excerpt that fits the input bound."""
    max_bytes = int(getattr(client, "max_input_bytes", inference.MAX_INPUT_BYTES))
    if doc.get("access") == "full":
        system, user, included, clipped = prompts.render(doc, current)
        size = inference.request_size(model, system, user, prompts.OUTPUT_SCHEMA)
        if size is not None and size <= max_bytes:
            return {"system": system, "user": user, "basis": "full",
                    "included": included, "clipped": clipped, "input_bytes": size}
    for budget in _EXCERPT_BUDGETS:
        system, user, included, clipped = prompts.render(doc, current, max_chars=budget)
        size = inference.request_size(model, system, user, prompts.OUTPUT_SCHEMA)
        if size is not None and size <= max_bytes:
            return {"system": system, "user": user, "basis": "excerpt",
                    "included": included, "clipped": clipped, "input_bytes": size}
    return None

def validate_output(data: object, doc: dict, basis: str, written_at: str,
                    reported_model: str, *, included: set[int] | None = None,
                    clipped: set[int] | None = None, notes_mode: str = "key_terms") -> dict | None:
    """Accept only contract-shaped AI text whose notes and spans fit the stored article."""
    if not isinstance(data, dict):
        return None
    headline = _model_text(data.get("headline_rewritten"), 200)
    summary = _model_text(data.get("summary"), 1200)
    if not headline or not summary or not isinstance(written_at, str):
        return None
    model = inference._reported_model(
        reported_model if isinstance(reported_model, str) else "", "unknown-model")
    context = []
    raw_context = data.get("context")
    if isinstance(raw_context, list):
        for item in raw_context[:2]:
            text = _model_text(item, 400)
            if text:
                context.append(text)
    notes = []
    keys: set[str] = set()
    if notes_mode != "off":
        raw_notes = data.get("notes")
        if isinstance(raw_notes, list):
            for item in raw_notes[:24]:
                if not isinstance(item, dict):
                    continue
                key = item.get("key")
                term = _model_text(item.get("term"), 80)
                text = _model_text(item.get("text"), 600)
                if (not isinstance(key, str) or not _KEY.fullmatch(key) or key in keys
                        or not term or not text):
                    continue
                keys.add(key)
                notes.append({"key": key, "term": term, "text": text})
    terms = []
    if notes_mode != "off" and keys:
        body = doc.get("body", [])
        raw_terms = data.get("terms")
        per_block: dict[int, list[tuple[int, int, str]]] = {}
        if isinstance(raw_terms, list):
            for item in raw_terms[:60]:
                if not isinstance(item, dict):
                    continue
                key = item.get("key")
                block = item.get("block")
                span = item.get("span")
                if (not isinstance(key, str) or key not in keys
                        or type(block) is not int or block < 0 or block >= len(body)):
                    continue
                if included is not None and block not in included:
                    continue
                if clipped is not None and block in clipped:
                    continue
                block_doc = body[block]
                if not isinstance(block_doc, dict) or block_doc.get("type") not in ("paragraph", "quote"):
                    continue
                text = block_doc.get("text")
                if not isinstance(text, str):
                    continue
                if (not isinstance(span, list) or len(span) != 2
                        or type(span[0]) is not int or type(span[1]) is not int):
                    continue
                start, end = span
                if not (0 <= start < end <= len(text)):
                    continue
                if clusters.splits(text, start) or clusters.splits(text, end):
                    continue
                per_block.setdefault(block, []).append((start, end, key))
        for block in sorted(per_block):
            last = 0
            for start, end, key in sorted(per_block[block]):
                if start < last:
                    continue
                terms.append({"key": key, "block": block, "span": [start, end]})
                last = end
                if len(terms) >= 60:
                    break
            if len(terms) >= 60:
                break
    return {
        "written_by": {"model": model},
        "written_at": written_at,
        "headline_rewritten": headline,
        "summary": summary,
        "summary_basis": basis,
        "context": context,
        "notes": notes,
        "terms": terms,
    }

def _begin_attempt(store, clock, client, article_id: str, model: str, role: str, now: str,
                    settings_doc: dict | None, limit: int | None, purpose: str,
                    guard: memory.Guard | None = None) -> dict:
    row = articles.find(store, article_id)
    if row is None:
        return {"status": "not_found"}
    if guard is not None and guard.over():
        return {"status": "memory_shed"}
    if row["prepared"] == "ready" and row["ai"] is not None:
        return {"status": "ready", "outcome": "ok", "skipped": True}
    current = settings_doc if settings_doc is not None else settings.read(store)
    max_calls = int(limit if limit is not None else current["advanced"]["call_limit"])
    doc = _view(row)
    built = _render_for(model, doc, current, client)
    if built is None:
        return {"status": "too_large"}
    call_id = ledger.reserve(store, clock, role, purpose, built["input_bytes"], max_calls)
    if call_id is None:
        return {"status": "limit_reached"}
    return {"status": "call", "call_id": call_id, "model": model, "role": role,
            "system": built["system"], "user": built["user"], "basis": built["basis"],
            "included": built["included"], "clipped": built["clipped"],
            "input_bytes": built["input_bytes"], "settings": current}

def _call_client(client, model: str, system: str, user: str) -> inference.Result:
    try:
        result = client.complete(model, system, user, prompts.OUTPUT_SCHEMA)
    except Exception as error: # one-off client failure: no fallback, no detail leak
        return inference.Result(inference.ERROR, model=model, detail=type(error).__name__)
    if not isinstance(result, inference.Result):
        return inference.Result(inference.ERROR, model=model, detail="the client returned no result")
    return result

def _mark_unprepared(store, row) -> bool:
    return store.db.execute(
        "update article set prepared = 'none' where n = ? and prepared != 'ready' and ai is null",
        (row["n"],)).rowcount > 0

def _finish_attempt(store, clock, article_id: str, attempt: dict, result: inference.Result,
                    now: str) -> dict:
    role = attempt["role"]
    model = attempt["model"]
    outcome = result.outcome if isinstance(result.outcome, str) else inference.ERROR
    reported = getattr(result, "reported_model", "") or getattr(result, "model", "") or model
    seconds = getattr(result, "seconds", 0.0)
    row = articles.find(store, article_id)
    doc = _view(row) if row is not None else {"body": [], "access": "excerpt"}
    current = attempt["settings"]
    final_outcome = outcome
    ai = None
    if outcome == inference.OK:
        ai = validate_output(
            result.data, doc, attempt["basis"], now, reported,
            included=attempt["included"], clipped=attempt["clipped"],
            notes_mode=current.get("level", {}).get("notes", "key_terms"))
        if ai is None:
            final_outcome = inference.INVALID
    ledger.finish(store, attempt["call_id"], final_outcome, seconds if isinstance(seconds, (int, float)) else 0.0)
    state = {
        inference.OK: models.STATE_READY,
        inference.MISSING: "missing",
        inference.SIGNED_OUT: "signed_out",
        inference.PLAN_LIMIT: "plan_limit",
    }.get(outcome)
    model_changed = False
    rows_changed: list[str] = []
    if state is not None:
        model_changed, rows_changed = models.record_state(store, role, state, now)
        if model_changed or rows_changed:
            _touch(store, "status")
        if rows_changed:
            _touch(store, "shelf", "library")
            for article_id_changed in rows_changed:
                _touch(store, "article:" + article_id_changed)
    if ai is not None and row is not None:
        store.db.execute("update article set prepared = 'ready', ai = ? where n = ?",
                         (json.dumps(ai, ensure_ascii=False, separators=(",", ":")), row["n"]))
        _touch(store, "status", "shelf", "library", "article:" + article_id)
        return {"status": "ready", "outcome": "ok", "article_id": article_id,
                "model": ai["written_by"]["model"], "basis": attempt["basis"],
                "role": role, "attempted_model": model, "input_bytes": attempt["input_bytes"]}
    if row is not None and _mark_unprepared(store, row):
        _touch(store, "status", "shelf", "library", "article:" + article_id)
    is_last = role == config.MODELS[-1][1]
    status = "fallback" if outcome in inference.FALLBACK_TRIGGERS and not is_last else "failed"
    return {"status": status, "outcome": final_outcome, "article_id": article_id,
            "attempted_model": model, "role": role, "input_bytes": attempt["input_bytes"]}

def write_article(store, clock, client, article_id: str, now: str | None = None, *,
                  settings_doc: dict | None = None, limit: int | None = None,
                  store_call=None, purpose: str = "write",
                  guard: memory.Guard | None = None) -> dict:
    """Run the bounded model chain for one stored article.

    `store_call` wraps each store transaction (the pipeline's service-thread step) while the
    model request runs outside it on the worker thread. Returns a small outcome summary; no
    key or source text is included.
    """
    timestamp = now or clock.stamp()
    def run(func):
        return store_call(func) if store_call is not None else func()
    if client is None:
        return {"status": "failed", "outcome": inference.ERROR, "article_id": article_id,
                "detail": "no model client"}
    current = settings_doc if settings_doc is not None else run(lambda: settings.read(store))
    max_calls = int(limit if limit is not None else current["advanced"]["call_limit"])
    row = run(lambda: articles.find(store, article_id))
    if row is None:
        return {"status": "not_found", "outcome": "not_found", "article_id": article_id,
                "attempts": []}
    if row["prepared"] == "ready" and row["ai"] is not None:
        return {"status": "ready", "outcome": "ok", "article_id": article_id,
                "skipped": True, "attempts": []}
    used = run(lambda: ledger.used(store, clock.local_day()))
    if used >= max_calls:
        return {"status": "limit_reached", "outcome": "limit_reached",
                "article_id": article_id, "attempts": []}
    attempts = []
    for model, role in config.MODELS:
        if guard is not None and guard.over():
            return {"status": "memory_shed", "outcome": "memory_shed",
                    "article_id": article_id, "attempts": attempts}
        started = run(lambda m=model, r=role: _begin_attempt(
            store, clock, client, article_id, m, r, timestamp, settings_doc, limit, purpose,
            guard))
        if started.get("status") == "ready":
            return {"status": "ready", "outcome": "ok", "article_id": article_id,
                    "skipped": True, "attempts": attempts}
        if started.get("status") in ("not_found", "limit_reached", "too_large", "memory_shed"):
            return {"status": started["status"], "outcome": started["status"],
                    "article_id": article_id, "attempts": attempts}
        result = _call_client(client, model, started["system"], started["user"])
        finished = run(lambda: _finish_attempt(store, clock, article_id, started, result, timestamp))
        attempts.append({"model": model, "role": role, "outcome": finished["outcome"],
                         "input_bytes": started["input_bytes"]})
        if finished["status"] == "ready":
            finished["attempts"] = attempts
            return finished
        if finished["status"] == "fallback":
            continue
        finished["attempts"] = attempts
        return finished
    return {"status": "failed", "outcome": "unavailable", "article_id": article_id,
            "attempts": attempts}
