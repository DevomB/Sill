# Service contract

Revision r1, draft. Not agreed until Agent B acks it; the phase record in `plan/phase-1-foundation.md` names the agreed revision.

The contract is a set of JSON documents and the rules for exchanging them. The transport is a thin envelope around them, so the Rust application and a shelf written in any language run the same vectors. Requirements are in `PRODUCT_BRIEF.md` and the approved design; this file says how the service exposes them and does not restate them.

## Files

| Path | Holds |
| --- | --- |
| `schema/*.json` | JSON Schema for every document. `common.json` has the shared definitions. |
| `vectors/*.json` | Golden request and response pairs, events, offset cases and values that must be rejected. Synthetic content only. |
| `make_vectors.py` | Writes the vectors. Edit this, not the vector files. |
| `check.py` | Validates every vector against the schemas with the standard library. `python3 contract/check.py` must exit 0. |

A client is conformant when it decodes every response in `vectors/`, rejects nothing valid, and maps every span in `offsets.json` to the expected text. The service is conformant when its responses validate against the schemas and it refuses every `invalid` case.

## Envelope

Request: `{"v": 1, "id": <integer, string or null>, "method": "<area>.<name>", "params": {…}}`.

Response: `{"v": 1, "id": <same>, "ok": true, "rev": <integer>, "result": {…}}` or `{"v": 1, "id": <same>, "ok": false, "error": {"code", "message", "detail"?}}`.

Event: `{"v": 1, "event": "changed", "rev": <integer>, "topics": ["shelf" | "status" | "settings" | "library" | "article:<id>", …]}`.

- `rev` is one counter for the whole store. It rises on every stored change.
- An event carries no content. A client that receives one re-reads what it shows. Startup and reconnect are the same code path: read, then listen.
- A request is at most 64 kB. A response is at most 2 MB.
- Error codes: `unsupported_version`, `unknown_method`, `invalid_params`, `not_found`, `conflict`, `not_pending`, `limit_reached`, `offline`, `busy`, `too_large`, `internal`. `message` is for logs, not for display; the interface's wording comes from the design.

## Transport

Proposed for every shelf route still on the table: the session D-Bus.

| | |
| --- | --- |
| Bus name | `<app id>.Service`, with the profile appended for development (`…Service.DevA`) |
| Object | `/<app id as a path>/Service` |
| Interface | `<app id>.Service1` |
| Method | `Call(s request) → (s response)` |
| Signal | `Changed(t rev, s event)` |

The service checks that the caller's uid, as reported by the bus daemon, is its own, and answers nothing otherwise. The application id is a placeholder (`invalid.sill.Sill`) until the user chooses one.

The envelope does not depend on D-Bus. `service/spike` serves the same documents over a Unix socket and over loopback HTTP built to the brief's rules, and either can be added later for another desktop without changing a document.

## Units and identifiers

- **Offsets.** Every span is `[start, end)` in Unicode code points of the text exactly as delivered. The service normalizes text to NFC before it stores it. A client that indexes by UTF-16 units or UTF-8 bytes converts; `vectors/offsets.json` gives all three for each case.
- **Times** are UTC, `YYYY-MM-DDTHH:MM:SSZ`. The ledger's day is a local calendar date.
- **Ids** are opaque strings with a short prefix (`a_` article, `s_` selection, `f_` feedback). An article's id is derived from its canonical address, so it is the same on any machine.

## Methods

| Method | Params | Result | Notes |
| --- | --- | --- | --- |
| `service.hello` | `client`, `contract` | versions, profile, `rev` | First call. Refuses a client that cannot speak version 1. |
| `shelf.get` | | `shelf.json` | Everything the shelf draws: status, the shown selection, a pending one, the first-launch block, the Different selection hint. Never an article body. |
| `shelf.commit` | `selection_id` | `shelf.json` | The client shows a ready selection. Only the client knows whether the shelf is in use, so the service never swaps by itself. `not_pending` if it is not waiting. |
| `shelf.mark_seen` | `selection_id` | `{}` | Clears the new markers. |
| `shelf.different` | | `shelf.json` | Rotates to saved unread articles, or starts preparing new ones. |
| `update.request` | | `{}` | Try now. |
| `selection.get` | `id` | a selection | Selections never change once written. The reader keeps the id it was opened from and steps through that. |
| `article.get` | `id` | `article.json` | The full article. |
| `article.set` | `id`, `kept`?, `hidden`? | state, `undo` token | Keep and Hide. |
| `article.undo` | `token` | state | |
| `article.reading` | `id`, `opened`?, `reached_end`? | `{}` | Seen markers and the read-to-the-end signal. |
| `feedback.add` | `article_id`, `direction`, `scope`, `detail`? | `feedback_id`, what was noted | More and Less. `scope` is topic, subject, source or difficulty. |
| `feedback.undo` | `feedback_id` | `{}` | |
| `library.list` | `view`, `query`?, `limit`, `cursor`? | `library.json` | Kept, All saved and search. Local, no model call. |
| `settings.get` | | `settings.json` | |
| `settings.set` | `changes` | `settings.json` | All of the changes apply or none do. |
| `models.check` | | the status `models` list | Check again. Makes no model call. |
| `data.clear` | | counts | Clear in settings. |
| `data.export` | `directory` | `path` | Writes one new file; never overwrites. |
| `data.reset` | `scope`, `confirm` | `{}` | |

The spike in `service/spike` implements `service.hello`, `shelf.get`, `article.get`, an early `article.set_state` and `library.search`. Phase 2 implements this table.

## What each document guarantees

- **Source text and AI text are separate fields.** `body` is only the source's words. Everything a model wrote is inside `ai`, including the term spans, and `ai` is null unless `prepared` is `ready`. A row's `headline_rewritten` and `summary` are null in the same way. No document carries a model name outside `ai.written_by`.
- **Access is explicit.** `access` is on every row and article. A body that stops early has `access: partial`; nothing fills the gap.
- **A block is never dropped silently.** Content the extractor cannot represent becomes an `omitted` block saying what was there, so the reader can say so. Block types: `paragraph`, `quote`, `heading`, `list`, `table`, `code`, `math`, `figure`, `correction`, `omitted`. Images and other media are not stored; a `figure` carries the source's caption and alternative text.
- **Bounds are in the schema.** At most two context points, two Go deeper links, three alternatives, eight rows.
- **Status has one answer.** `status.state` is the single state the design's order selects. The flags beside it (`updating`, `offline`, `paused`, `summaries`) let a client draw the header.

## Changing the contract

A change to a schema, a method or the transport needs the other worker's acknowledgment before it lands. An additive change keeps version 1. A change that an existing client would misread raises the version, and the service answers an old client with `unsupported_version`.
