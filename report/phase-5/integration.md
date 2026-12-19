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

## Gate at clean HEAD `8390669`

- Worker slices: model `0d5d1ae` (chain switch, validated writer, availability/fallback/ledger, dbus updater; slice `9a79b67`), source `4602670` + guard `d2868de`, reader `1ccd693ff0`, shell `83d3ef3` + `2d3c0b8` + `e4afac6` + harness/test fixes `1332d54`, `8390669`, shelf `2e4d2a2`.
- `cargo test --workspace -q` (in `app`): 93 tests pass (client 38 unit + 13 joint; reader 26 unit + 4 CLI; shell 12).
- `PYTHONPATH=service python3 -m unittest discover -s service/tests -p 'test_*.py' -q`: 463 tests OK (10.083s).
- `python3 contract/check.py`: 11 vector files (158 cases) plus four largest small-method bounds, exit 0.
- Nested GNOME product suites at `8390669` (`./shelf/tests/run.sh sill layering lifecycle memory focus service`, RC=0, 125.11s): layering 40/40, lifecycle 18/18, memory 1/1, focus 14/14, service 44/44; no JavaScript errors.
- Harness/test fixes at HEAD: `1332d54` runs each requested suite in its own nested session (lifecycle teardown no longer leaks into focus/service); `8390669` excludes GNOME Shell's lazily-built overview `dash-label` actors from the lifecycle actor count after instrumentation confirmed the +4 late actors were two hidden `St.Label` `dash-label` actors and their text children, not extension/shelf state. No shelf window/process survived any of the 30 cycles, background group held only wallpapers, and the shortcut was removed.
- Memory evidence (`shelf/out/sill-memory.json`): product shelf process PSS median 12777 kB (range 12707–12842 kB, n=8); extra gnome-shell PSS median 220 kB (below the 3 MB reading noise). Measured compliance with tiers (idle 250 MB/aim 150 MB, reader/library/settings 400 MB, peak 500 MB); practical shelf process is under half the phase-1 pinned-window warm figure.
- Live model evidence: `beam-contributor` ok (1.347 s, 420 input bytes, reported `beam-contributor`); `glyph-cluster` HTTP 400 (0.908 s, 417 input bytes). No further live calls made; source guard verified.

## Open concerns

- Live shell code in the user's GNOME session requires the user's go-ahead; all integration checks use isolated/nested GNOME sessions only.
- A20 live evidence has one successful `beam-contributor` request and one `glyph-cluster` HTTP 400 error; pending user decision on a single re-run. No key material may appear in logs or commits.
- Focus check observation: closing a reader opened from the shelf returns focus to the previous ordinary window (`Aside`), not to the shelf; no focus stealing or notification observed.
- Phase-5 code is complete; awaiting user phase-5 acceptance.

## Phase 5 acceptance

On 2026-12-19 at 15:50 the user saw the live shelf in the real GNOME session and accepted phase 5: "I like it I see it. Very nice. Maybe choose some better colors but very nice. The design is good." The demonstration used the real phase-5 shelf process and service with data from `/home/kryptik/.local/share/sill-dev-a`, pinned by the already-loaded phase-1 spike extension `sill-dev-b-window`; the dev-b profile bus names `Service.DevB` / `Shelf.DevB` ran on the dev-a data dir. `Show` / `Looked` were sent manually, and no live model calls were made. The colour feedback is carried into phase 6.
