# Service contract

Revision r9: the r1 draft with the amendments from Agent B's review (r2) and the advisor's read against the brief (r3) applied, the `service.hello` documents added (r4), a vector for every status state and the rule for which untrusted spans a client keeps (r5), what a client does with a value it does not know (r6, this file only), when a new mark type is additive (r7, this file only), that a new optional field is additive (r8, this file only), which selection the size of the next one is counted from (r9, this file only), and the phase 2 start (r10): what `id` may be, which is also in `schema/envelope.json`, and in this file only what each event topic covers, that a request key the contract does not name is refused, the error a caller who is not the service's own user gets, and the order of the topics, the areas and a selection's rows. The phase record at the end of each phase file in `plan/` names the revisions agreed in that phase.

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

- `id` is null, an integer from -2^53 to 2^53, or a string of at most 64 characters. A request with any other `id` is answered `invalid_params` with `id: null`.
- A request holds `v`, `id`, `method` and `params` and nothing else, and `params` holds only what the method's row below names. Any other key is `invalid_params`.
- `rev` is one counter for the whole store. It rises on every stored change.
- An event carries no content. A client that receives one re-reads what it shows. Startup and reconnect are the same code path: read, then listen.
- A topic names the answer that changed. `status`: the `status` part of the shelf document. `shelf`: any other part of what `shelf.get` answers, a row's content and state included. `settings`: the settings document. `library`: what `library.list` answers. `article:<id>`: what `article.get` answers for that article. A shelf client re-reads on `shelf` or `status`.
- A request is at most 64 kB. A response to `shelf.get`, `shelf.commit`, `shelf.different` or `selection.get` is at most 64 kB, so a client inside GNOME Shell can refuse anything larger before parsing it. Any other response is at most 2 MB.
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

The service asks the bus daemon for the caller's uid before it reads the request. A caller that is not the service's own user, or whose user the daemon cannot state, gets the D-Bus error `org.freedesktop.DBus.Error.AccessDenied` and no response document; nothing is read, stored or announced. The application id is a placeholder (`invalid.sill.Sill`) until the user chooses one.

**Who may start the service.** Only the application the user launches, or the opt-in login unit. A shelf client calls with auto-start off (`G_DBUS_CALL_FLAGS_NO_AUTO_START`) and watches the bus name instead. An extension is enabled at login, so a shelf call that could activate the service would start Sill at login without the opt-in.

The envelope does not depend on D-Bus. `service/spike` serves the same documents over a Unix socket and over loopback HTTP built to the brief's rules, and either can be added later for another desktop without changing a document.

## Units and identifiers

- **Offsets.** Every span is `[start, end)` in Unicode code points of the text exactly as delivered. The service normalizes text to NFC before it stores it. A client that indexes by UTF-16 units or UTF-8 bytes converts; `vectors/offsets.json` gives all three for each case.
- **Spans.** A span starts and ends on a grapheme-cluster boundary (UAX #29, extended), and the service rejects model output that would split one. Spans of one kind within one block are sorted, in range and do not overlap. Marks of different types may nest. The service never sends a span that breaks these rules. A client still checks: it reads the spans in the order given and drops one that is empty, out of range, splits a cluster, or starts before the end of a span it has already kept. It never moves a span. `offsets.json` gives the spans kept for each case.
- **Text.** No string contains U+000A or any other control character, so a client never has to guess whether a newline is a break. A break is a new block, a new list item or a new code line.
- **Times** are UTC, `YYYY-MM-DDTHH:MM:SSZ`. The ledger's day is a local calendar date.
- **Ids** are opaque strings with a short prefix (`a_` article, `s_` selection, `f_` feedback). An article's id is derived from its canonical address, so it is the same on any machine.

## Methods

| Method | Params | Result | Notes | Can start a fetch or a model request |
| --- | --- | --- | --- | --- |
| `service.hello` | `client`, `contract` | `contract`, `service`, `profile` | A client's first call. `client`, a string of 1 to 40 characters, names the caller for logs and `contract` is the version it speaks. The answer lets it check the version and that it reached its own profile's service; `service` is the service's version, for logs. A version the service does not speak gets `unsupported_version` with `detail.speaks`. The service keeps no session and does not require the call. | Nothing |
| `shelf.get` | | `shelf.json` | Everything the shelf draws: status, the shown selection, a pending one, the first-launch block, the Refresh hint. Never an article body. | Nothing |
| `shelf.commit` | `selection_id`, `asked`? | `shelf.json` | The shelf shows a ready selection. Only the shelf knows whether it is in use, so only the shelf commits and the service never swaps by itself. A shelf that starts and finds one pending commits it on first draw. `asked` is true when the user pressed Show it, and only then: a selection shown because the user asked counts as looked at, and its new markers stay until the next look. `not_pending` if it is not waiting. | Nothing |
| `shelf.mark_seen` | `selection_id` | `{}` | The user looked at the shelf, as the design defines a look. Clears the new markers on the named selection, and the service notes that selection as the latest looked at: the size of the next selection, and of a Refresh, is counted from when it was chosen. The note never moves back, so a call that names an earlier selection than the latest looked at clears its markers and changes nothing else, and a repeated call changes nothing. `not_found` for an id the service does not have. The event is raised only when a marker was cleared. A client sends it for nothing but a look. | Nothing |
| `shelf.different` | | `shelf.json` | The Refresh button, which the design calls Different selection. Rotates to saved unread articles, or starts preparing new ones. The selection it shows counts as looked at, since the user asked for it. | Nothing while saved unread articles exist. Otherwise fetches, and model requests within the limit |
| `update.request` | | `{}` | Try now. | An update: fetches, and model requests within the limit |
| `selection.get` | `id` | a selection | Selections never change once written. The reader keeps the id it was opened from and steps through that. | Nothing |
| `article.get` | `id` | `article.json` | The full article. `not_found` when it has expired; a reader stepping through an old selection steps past it. | Nothing, ever |
| `article.set` | `id`, `kept`?, `hidden`? | state | Keep and Hide. Undo is the same call with the previous value, so an Undo line survives a client restart. | Nothing |
| `article.reading` | `id`, `opened`?, `reached_end`? | `{}` | Seen markers and the read-to-the-end signal. | Nothing |
| `feedback.add` | `article_id`, `direction`, `scope`, `detail`? | `feedback_id`, what was noted | More and Less. `scope` is topic, subject, source or difficulty. | Nothing; it applies from the next update |
| `feedback.undo` | `feedback_id` | `{}` | | Nothing |
| `library.list` | `view`, `query`?, `limit`, `cursor`? | `library.json` | Kept, All saved and search. Local, no model call. | Nothing |
| `settings.get` | | `settings.json` | | Nothing |
| `settings.set` | `changes` | `settings.json` | `changes` is a part of the settings document, and each setting it holds replaces the stored one. All of the changes apply or none do: a refusal is `invalid_params`, with the refused settings in `detail.invalid` as `section.key`. A topic name the document lacks is added, up to 24 topics of at most 40 characters; nothing removes a topic, and an area name it lacks is refused. The event is `settings`, with `status` when `updates.paused` or `advanced.call_limit` changed and `shelf` when `general.start_at_login` or `interests.topics` did. A call that changes nothing raises no event and leaves `rev` where it was. | Nothing by itself; the scheduler reads the new values at its next tick |
| `models.check` | | the status `models` list | Check again. Makes no model call. | Each CLI's status command. No model request |
| `data.clear` | | counts | Clear in settings. | Nothing |
| `data.export` | `directory` | `path` | Writes one new file; never overwrites. | Nothing |
| `data.reset` | `scope`, `confirm` | `{}` | | Nothing |

Phase 2 implements this table in `service/sill`, started with `PYTHONPATH=service python3 -m sill`; a method it does not have yet answers `unknown_method`. Until it has them all, `python3 service/spike/serve_dbus.py --replay` answers over the real bus from the vectors, so a client can be tested against conformant documents; its spike-only method `spike.state {name}` switches between the shelf vectors and emits a change event.

## What each document guarantees

- **Source text and AI text are separate fields.** `body` is only the source's words. Everything a model wrote is inside `ai`, including the term spans, and `ai` is null unless `prepared` is `ready`. A row's `headline_rewritten` and `summary` are null in the same way.
- **Codes, not wording.** The contract sends a code wherever the design owns the words: `why.code`, `different.hint`, `status.state`, `source.type` (`news`, `primary`, `research`, `opinion`) and the model provider. The one exception is `why.text`, which the ranker writes from its templates.
- **Models are named in two places only.** `ai.written_by` is the provider and the model identifier the CLI reported for that article, which is the brief's record of who wrote it. `status.models` is the provider and the model Sill asks each CLI for. Neither is display wording; the reader's written-by line and the settings Models row take their words from the design. No row and no AI well carries either.
- **Access is explicit.** `access` is on every row and article. A body that stops early has `access: partial`; nothing fills the gap.
- **Nothing is dropped silently.** Content the extractor cannot represent becomes an `omitted` block saying what was there. Inside a paragraph it becomes one U+FFFC with an `omitted` mark over it. Block types: `paragraph`, `quote`, `heading`, `list`, `table`, `code`, `math`, `figure`, `correction`, `omitted`.
  - A `list` item has a `level` from 0 to 3, because flattening a nested list changes its meaning.
  - A `table` is rectangular text: every row has the same number of cells and no cell spans. Any other table is an `omitted` block.
  - `code` is a list of lines.
  - `math` keeps the publisher's source, so a stored article gains rendering later without a refetch. In the first release the reader shows notation `text` as it is and treats `tex` and `mathml` as omitted.
  - Images and other media are not stored; a `figure` carries the source's caption and alternative text.
- **Term spans** point only at `paragraph` and `quote` blocks. A key may have several spans; its note is placed beside the first block it occurs in.
- **The shortcut** in settings is in GTK accelerator syntax (`<Super><Shift>r`), which is what the shell's keybinding settings take.
- **Bounds are in the schema.** At most two context points, two Go deeper links, three alternatives, eight rows.
- **Order is part of the document.** `interests.topics` and `level.areas` are written in the order the interface lists them, the topics the user added after the seeded ones, oldest first, and a client keeps the document's order. A selection's `rows` are in ascending order of `position` and no two share one; a selection that has lost a row keeps the positions of the rest.
- **Status has one answer.** `status.state` is the single state the design's order selects. The flags beside it (`updating`, `offline`, `paused`, `summaries`) let a client draw the header.

## Opening application windows

Owned by Agent B. This is between the shelf and the application and does not pass through the service.

The reader, library and settings are one single-instance, D-Bus activatable `GApplication`. The shelf opens them by calling `org.freedesktop.Application.ActivateAction` on it, with an `activation-token` in the call's platform data taken from the click or key press that asked.

| Action | Parameter | Opens |
| --- | --- | --- |
| `open-article` | `(ss)`: selection id, article id | The reader on that article, stepping through that selection |
| `open-library` | `b`: true focuses search with All saved selected | The library |
| `open-settings` | `s`: `interests`, `level`, `updates`, `general` or `advanced` | Settings on that tab |

With a token the window opens focused and on top whether or not the application was running. Without one an already open window only demands attention and GNOME posts "is ready". An in-shell shelf mints the token with `global.create_app_launch_context`; a GTK shelf takes it from `GdkAppLaunchContext`.

## Changing the contract

A change to a schema, a method or the transport needs the other worker's acknowledgment before it lands. An additive change keeps version 1. A change that an existing client would misread raises the version, and the service answers an old client with `unsupported_version`.

Four kinds of addition keep version 1, because every client handles one it does not know in a stated way:

- **An optional field.** A client reads the fields it knows and ignores any other.
- **An error code.** A client treats a code it does not know as `internal`.
- **A block type.** A client draws a block of a type it does not know as an `omitted` block.
- **A mark type.** A client drops a mark of a type it does not know and keeps the text. So a new mark type is additive only when the text means the same without it. One that changes the meaning, such as struck-through text, raises the version.

Any other new value of a coded field, such as a status state, raises the version, and a client refuses a document that carries one. The schemas list every field and value, so no vector can carry an unknown one; each client tests these cases itself.
