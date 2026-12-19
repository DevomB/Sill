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

Pending worker slices.

## Open concerns

- Live shell code in the user's GNOME session requires the user's go-ahead; all integration checks use isolated/nested GNOME sessions only.
- The two authorized live model sample calls wait on model's ready signal and the CI key; no key material may appear in logs or commits.
