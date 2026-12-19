# Phase 5 integration

Integration owner: prime.

## Contract r14

- Commit `5f43f4b`: Cheaper Inference chain is `beam-contributor` primary and `glyph-cluster` fallback; endpoint, key-file rule, schema shapes and fallback triggers unchanged from r13.
- `python3 contract/make_vectors.py && python3 contract/check.py`: 11 vector files pass (158 cases) plus the four largest small-method answers within bounds; exit 0.
- `grep -RniE "claude|codex|ci/deepseek|ci/gemini" contract` returns no matches.

## Assignments

- **shelf (191067):** shelf UI/client state and interaction tests in `app/shelf/src/ui.rs` and shelf tests; coordinates module declarations with shell.
- **shell (191024):** pinned GTK window lifecycle/D-Bus handshake, product extension and nested GNOME harness/tests, app-shell activation/library integration.
- **model (192525):** service model-chain switch to r14, adapter validation/fallback/ledger behavior and tests.
- **source (192431):** source checks and bounded live sample procedure (one request per model after model ready).
- **reader (190983):** r14 display names and test fixture updates.
- **prime:** contract/app manifests/plan record/report/cross-review/integration/gate.

Phase plan and briefs: `plan/phase-5-gnome-shelf.md`, `report/phase-5/briefs.md` at `a1269d4`.

## Verification log

- Contract r14: `python3 contract/make_vectors.py && python3 contract/check.py` exit 0, 11 vector files, 158 cases, 4 small-method bounds.
- Source guard (`d2868de`): `python3 -m py_compile service/spike/live_sample.py` OK; `test_sources.py` 41 tests OK; offline dry/missing-key/non-private-key paths reported by source with no request.
- Model r14 slice (`9a79b67`): focused tests reported green by model; independently inspected diff (chain identifiers, reported_model identifier guard). Full gate pending.
- Reader/client update (`1ccd693ff0`): client 38 unit + 13 joint, reader 18 model tests reported green; prime reviewed diff.

## Live sample incident (recorded candidly)

- On 2026-12-19 at 13:29:43, while source tested the missing-key path of `service/spike/live_sample.py`, a `KEY_PATH` monkeypatch did not reach the already-bound default argument of `Inference.__init__`. The script sent the two authorized phase-5 live requests to `api.cheaperinference.com` with the user's key before model's r14 ready signal and before the live-call wait was lifted.
- Recorded results only (no source text, prompt or key was logged): `beam-contributor`: outcome `ok`, latency 1.347 s, input_bytes 420, reported_model `beam-contributor`, http_status 200, detail ""; `glyph-cluster`: outcome `error`, latency 0.908 s, input_bytes 417, reported_model "", http_status 400, detail "the endpoint answered HTTP 400"; total 2.255 s.
- The 2-call phase-5 sample budget is spent. Source was told no further live calls; guard commit `d2868de` makes dry key-check the default, requires explicit `--live`, and resolves `--key-path` before `Inference` construction. Any glyph-cluster re-run requires explicit user go-ahead after checking the model identifier/endpoint behavior; no further live calls made.

## Open concerns

- Live shell code in the user's GNOME session requires the user's go-ahead; all integration checks use isolated/nested GNOME sessions only.
- A20 live evidence has one successful `beam-contributor` request and one `glyph-cluster` HTTP 400 error; pending user decision on a single re-run. No key material may appear in logs or commits.
