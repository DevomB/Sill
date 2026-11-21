"""The development methods that fill a store. Only a service started with `--dev` has them.

They exist so that tests on either side of the contract can put a store into a known state without
a source or a model. They go through the same transaction and raise the same events as any write.
What they are given is checked against the contract's own schemas, read from the repository.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from . import articles, config, selections
from .errors import ContractError

_CHECKER = None
PLACES = ("shown", "pending", "past")
HOWS = ("given", "fetched")


def _checker():
    global _CHECKER
    if _CHECKER is None:
        path = Path(__file__).resolve().parents[2] / "contract" / "check.py"
        spec = importlib.util.spec_from_file_location("sill_contract_check", path)
        if spec is None or not path.is_file():
            raise ContractError("internal", "The contract is not beside this service, so nothing can be checked.")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _CHECKER = module
    return _CHECKER


def _checked(params: dict, ref: str) -> dict:
    document = params.get("document")
    check = _checker()
    # The schema first, then the rules no schema states: no control character, spans, terms, tables.
    problems = check.errors(document, {"$ref": ref}, "document") or check.check_spans(document)
    if problems:
        raise ContractError(
            "invalid_params", "document does not fit the contract.",
            {"invalid": [problem[:200] for problem in problems[:5]]})
    return document


def put_article(service, params: dict) -> dict:
    """`dev.put_article {"document": <an article document>, "as"?: "given" | "fetched"}`: store it,
    replacing one with the same id.

    As `given`, which is what a call without `as` means, the document's state is taken as it stands,
    except `new`, which only a selection can say. As `fetched` the document's state is not read: the
    article is stored the way a fetch stores one, so what the user did with it stays as it was.
    """
    from .core import choice, only
    only(params, "document", "as")
    how = choice(params, "as", HOWS) if "as" in params else "given"
    document = _checked(params, "article.json")
    articles.put(
        service.store, document, service.clock.stamp(),
        state=document["state"] if how == "given" else None)
    service.store.touch("shelf", "library", "article:" + document["id"])
    return {}


def _stub(row: dict, created_at: str) -> dict:
    """An article with no text of its own, from what a selection's row says about it."""
    ready = row["prepared"] == "ready"
    if ready != (row["headline_rewritten"] is not None) or ready != (row["summary"] is not None):
        raise ContractError(
            "invalid_params", "A row carries a rewritten headline and a summary exactly when it is ready.")
    provider, model, _role = config.MODELS[0]
    return {
        "id": row["article_id"], "kind": row["kind"], "topic": row["topic"], "subject": row["subject"],
        "neighbour_of": row["neighbour_of"], "source": row["source"],
        "url": "https://example.invalid/" + row["article_id"],
        "published_at": row["published_at"], "fetched_at": created_at,
        "read_minutes": row["read_minutes"], "headline_original": row["headline_original"],
        "opening_lines": row["opening_lines"], "access": row["access"],
        "body": [], "alternatives": [], "deeper": [],
        "prepared": row["prepared"],
        "ai": None if not ready else {
            "written_by": {"provider": provider, "model": model}, "written_at": created_at,
            "headline_rewritten": row["headline_rewritten"], "summary": row["summary"],
            "summary_basis": "full" if row["access"] == "full" else "excerpt",
            "context": [], "notes": [], "terms": [],
        },
        "why": row["why"], "state": row["state"],
    }


def put_selection(service, params: dict) -> dict:
    """`dev.put_selection {"document": <a selection>, "as": "shown" | "pending" | "past"}`.

    The selection keeps its id, origin, times, positions and why-lines. A row whose article is stored
    takes everything else from that article; a row whose article is not stored makes one from the row.
    As "shown" it takes the shelf and its rows keep the `new` they were given. As "pending" it waits,
    in place of any selection already waiting. As "past" it is one that was shown before.
    A selection already held under the same id is replaced.
    """
    from .core import only
    only(params, "document", "as")
    place = params.get("as")
    if place not in PLACES:
        raise ContractError("invalid_params", "as is shown, pending or past.")
    document = _checked(params, "shelf.json#/$defs/selection")
    rows = document["rows"]
    positions = [row["position"] for row in rows]
    if positions != sorted(set(positions)) or len({row["article_id"] for row in rows}) != len(rows):
        raise ContractError("invalid_params", "Rows stand in order of position and name an article once.")
    if place == "pending" and document["committed_at"] is not None:
        raise ContractError("invalid_params", "A selection that waits has not been shown.")
    store, now = service.store, service.clock.stamp()
    for row in rows:
        held = articles.find(store, row["article_id"])
        if (row["access"] if held is None else held["access"]) != "full":
            raise ContractError(
                "invalid_params", "A selection holds only articles whose full text was retrieved.")
    selections.drop(store, document["id"])
    items = []
    for row in rows:
        held = articles.find(store, row["article_id"])
        if held is None:
            n = articles.put(store, _stub(row, document["created_at"]), now, state=row["state"])
            store.touch("article:" + row["article_id"])
        else:
            n = held["n"]
        items.append({
            "position": row["position"], "article_n": n, "why_code": row["why"]["code"],
            "why_text": row["why"]["text"], "new": place == "shown" and row["state"]["new"]})
    selections.create(store, document["id"], document["origin"], document["created_at"], items)
    if place == "pending":
        waiting = selections.pending(store)
        if waiting is not None:
            selections.drop(store, waiting)
        store.keep("pending", document["id"])
    else:
        selections.show(store, document["id"], document["committed_at"] or now, on_shelf=place == "shown")
    store.touch("shelf", "status", "library")
    return {}
