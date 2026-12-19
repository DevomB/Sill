# Phase 5 worker briefs

Integration owner: `prime`. Contract r14 at `5f43f4b` is frozen. All workers: edit/stage only your owned paths; take `flock .git/sill-worker.lock` around Git operations and builds; commit in small slices; report commit hashes, files, checks and blockers to `prime` (via `write agent://...` or the coordinator). Do not start live shell code in the user's GNOME session. Nested/headless GNOME only. Never log or copy the CI key; no paid Claude/Codex requests; never store block pages; only real sources; never invent bodies or links.

## shelf (191067) — shelf UI and client state

Owns: `app/shelf/src/ui.rs` (and new UI submodules only after shell adds the `mod` declaration), `app/shelf/tests/**`, `shelf/tests/service.js`. Do not edit `app/shelf/src/{main.rs,ipc.rs,log.rs}`, `extension/**`, `shelf/dev/**`, or other `shelf/tests/**` without shell's agreement (shell owns those).

Goal: finish the pinned shelf interface on the shared Rust client against `contract` r14 and the approved design (`design/sill-design/docs/2-behavior.md`, `3-handoff.md`, `plan/phase-5-gnome-shelf.md`).

Required work:
- Complete the approved shelf subject and interactions, using `ui.rs`'s existing scaffolding but fixing gaps:
  - one disclosure open at a time; opening never starts processing; quick summary layout (AI well, why line, original headline, Read/More/Less/Keep/Hide) and source/AI separation; no model names in AI wells.
  - More/Less two-click scoped chooser (`topic`, `subject`, `source`, `difficulty`; Less difficulty needs `too_basic`/`too_advanced`), confirmation line `Noted: …` with Undo via `feedback.add`/`feedback.undo`; notes state persists only as the contract allows.
  - Keep (`article.set` kept true/false), Kept tag in meta line; Hide (`article.set` hidden true) with Undo and persisted hidden state across restart; never hide-related topic penalty.
  - Library button in the shelf header and `L`, `/` opening library search focused, using `ActivateAction` (`open-library` with bool) with activation token from the click/key press as contract requires. Do not add a search field to the shelf.
  - Refresh (`shelf.different`) with enabled/hint states; readiness/disabled states; pending selection behavior: a ready selection waits while pointer, extension-confirmed focus, or open disclosure is on the shelf; `Show it` explicit commit (`shelf.commit {selection_id, asked:true}`); first draw commits pending; never swap by itself; old selection stays up during update; cache-only interactions; reconnect/service down states.
  - `shelf.mark_seen` only on a real look: pointer entry and extension-confirmed click/shortcut (`Looked`), never GTK `is-active`/default focus. Remove/avoid any GTK focus-based look. Keep `pointer_inside`/`extension_focused` semantics.
  - All shelf states without AI text: first launch block (interests/login switch; never shown again after first launch), opening lines/publishers' headlines (plain source styles), `Preparing` rows and the small "The summary is still being prepared." line only in the brief's allowed cases, summaries off status line (never notification), update failed/offline/limit/upcoming/working/updated states and one footer line at a time in design order. Row text change/crossfade only while pointer/focus elsewhere and disclosure closed; 200ms animation and no animation with reduced motion.
  - Approved key map and Tab order: Up/Down/j/k, Right/Left, Enter, +/- (More/Less), B Keep, X Hide, R Refresh, L Library, `/` search, Escape close; Library/settings tab stops, rows, summary actions, footer; visible focus rings; letters disabled while a text field (not applicable on shelf) and no shortcuts on disabled states.
  - Theme/appearance and shelf edge: Ink/Paper/system appearance and settings `general.shelf_edge` Left/Right without mirroring (top-left vs top-right, content not mirrored); unfocused colours hold; contrast and type per design tokens. Respect reduced motion setting.
  - Ensure service I/O and image/file work stay off GTK main thread; cache-only opening; no model calls from shelf.
- Add/refresh deterministic UI/client tests (`app/shelf/tests/**` or unit tests) and update `shelf/tests/service.js` for real service states/states without AI, mark_seen look semantics, feedback/Undo, Hide/Undo, one open summary, pending selection, Refresh, disabled/ready actions, reconnect, themes/reduced motion where testable. Coordinate with shell for nested-shell tests.
- Do not edit prime's contract/app manifests; request contract changes through prime.

Report first: gaps found vs current `ui.rs`, plan/files, commit hashes, checks run.

## shell (191024) — pinned GTK window and GNOME extension integration

Owns: `extension/**`, `app/shelf/src/main.rs`, `app/shelf/src/ipc.rs`, `app/shelf/src/log.rs`, `shelf/dev/**`, `shelf/tests/{run.sh,layering.js,lifecycle.js,focus.js,*.sh}` and `app/shell/**` activation/library integration. Coordinate with shelf before changing `ui.rs`; shelf owns UI/client state.

Goal: turn the existing product extension (`extension/`) and phase-3 shelf window into the full phase-5 pinned-window route, with real nested GNOME evidence.

Required work:
- Product extension (`extension/extension.js`, metadata, schema):
  - Verify window only when its process owns the shelf's D-Bus name (PID match; profile-aware bus name); never pin arbitrary app-id windows.
  - True desktop layer above wallpaper/below ordinary windows on primary work area, all workspaces, not lock screen; monitor/work-area changes reposition; no always-on-top, no focus stealing/notifications/sounds/badges; focus shortcut (`focus-shelf`, settings accelerator, default `<Super><Shift>r`) minimizes only windows covering the shelf; focus policy refuses default focus when another window is minimized; confirm looks only on pointer click or shortcut, send `Looked`/`FocusLost`.
  - Start and stop the shelf process with enable/disable (or installed activation; ensure no orphan process on disable, restart up to bound on crash; no window shown until extension answers `Show`; if extension missing/disabled the shelf must not appear as an ordinary window). Fix current `disable()` behavior that merely returns the window to `NORMAL`.
  - Repeated enable/disable removes all owned actors, timers, subscriptions, signal handlers and pending jobs; no leaks; clean crash/restart/lock/unlock handling; `metadata.json`/schema valid for GNOME 50; no live user-session loading.
- Pinned GTK window process (`app/shelf/src/main.rs`, `ipc.rs`, `log.rs`): own the D-Bus handshake (`invalid.sill.Sill.Shelf1`: `Show`, `Looked`, `FocusLost`, `Quit`), bus-name ownership/PID, hiding until `Show`, disabling extension behavior (quit/not show), Cairo renderer env, activation token handoff if needed; ensure `Quit` path quits cleanly. Add module declarations for any new shelf UI submodule shelf asks for.
- Application integration (`app/shell/**`): ensure `ActivateAction` actions `open-article`, `open-library` (true focuses search, All saved), `open-settings` exist with activation tokens; ensure shelf's `open-library` opens library, not blank reader; test with existing app shell.
- Harness/tests (`shelf/dev/**`, `shelf/tests/**`): update nested-shell harness to use product `app/shelf` binary and `extension/` (not route spikes), keep tests deterministic and private (isolated bus/dconf/data dirs, no live session). Cover layering above wallpaper/below windows, primary work area/all workspaces/overview/lock, input/focus/click/shortcut, one open summary, disabled/ready actions, reconnect, themes/reduced motion, extension enable/disable/lock/unlock/restart cleanup, no orphans; memory measurements where harness permits. Preserve phase-1 spike artifacts unless told; don't delete design materials.
- Run nested tests and report exact counts/screenshots/paths, plus any limitations. Never run `shelf/dev/live.sh install/enable` against the user's live session.

Report first: gaps found, files/plan, commit hashes, checks run.

## model (192525) — CI model chain switch

Owns: `service/sill/**` model modules (`config.py`, `inference.py`, `models.py`, `ledger.py`, `scheduler.py`, `seed.py`, `migrations.py` model parts, `core.py`, `pipeline.py`, `ranker.py`, `explainers.py`, `shelf.py` model hooks) and model tests under `service/tests/**`. Do not edit source/fetch/extraction/Wallhop modules (source owns) or prime's contract/app manifests.

Goal: implement contract r14 (`beam-contributor` primary, `glyph-cluster` fallback) over Cheaper Inference OpenAI-compatible API with the user's CI key read at runtime from `~/.config/cheaper-inference/key` (mode 600, never copied, logged, committed, or included in tests/fixtures), no Claude/Codex invocation or paid model requests.

Required work:
- Switch `service/sill/config.py` `MODELS` and `service/sill/inference.py` chain/constants to `beam-contributor` / `glyph-cluster`; remove/avoid any stale Claude/Codex identifiers in service code, prompts, fixtures, migrations/seed where applicable (keep historical migration safe). Ensure `MODELS`/`inference` order and roles match r14.
- Verify/complete the Cheaper Inference adapter path for model writing: one bounded call per article, schema-validated output, bounded input/output/runtime/attempts, fallback triggers (`missing`, `signed_out`, `plan_limit` only; one-off error/timeout/invalid output does not fallback), 40-call local-day ledger (count before launch incl. failures, input bytes tracked), cache-only at limit, summaries off when neither can write, recorded reported model in `ai.written_by`, summary basis (`full`/`excerpt`), no provider field in contract-facing objects, no model identifier in AI wells/status wording; `models.check` probes without model call and updates states/status/queue.
- Wire model enrichment into pipeline/update paths as needed so live/real article preparation uses this chain (model module only; coordinate source hooks via prime). Ensure prompts/profile follow `PRODUCT_BRIEF` limits and untrusted source text handling, no tools/hooks/MCP.
- Update model tests/fixtures (`service/tests/{test_inference.py,test_models_scheduler.py,test_pipeline.py,test_data.py,test_bus.py,support.py}` as needed) for r14 names and behavior; add tests for new chain IDs, fallback triggers, limit/ledger, written_by, summaries off, no CLI/subprocess invocation. Run `PYTHONPATH=service python3 -m unittest discover -s service/tests -p 'test_*.py'` once integrated (or scoped tests while iterating).
- Coordinate with source for the bounded live sample (one request per model) after chain/tests are green; do not run live calls yourself unless asked. Report ready signal and commit hash.

Report first: gap list/plan, then commits + check results.

## source (192431) — source refinement + bounded live sample read

Owns: `service/sill/**` source/fetch/dedup/extraction/access/Wallhop modules and source tests. Do not edit model modules, `service/sill/config.py`, `inference.py`, `models.py`, `ledger.py`, `scheduler.py`, `core.py`, `pipeline.py`, `ranker.py`, `explainers.py`, `shelf.py`, `seed.py` unless model agrees.

Goal: support phase 5 carried item and phase-3 remaining live evidence; stay within constraints.

Required work:
- Prepare the authorized bounded live sample procedure: one tiny schema-validated completion per model (`beam-contributor`, then `glyph-cluster`) via the service `Inference.ping`/`complete` with the CI key from `~/.config/cheaper-inference/key` (check file exists/mode, never print/copy key; handle missing key by reporting blocker, do not fabricate). Wait for model's ready commit/integration, then run at most 2 live requests total, record exact model/outcome/latency/bytes/reported_model (never source text/key), no prompts/source body leakage. Report evidence to prime; prime records it in `report/phase-5/**`.
- If time permits and no scope conflict, verify source-side defaults / no block-page storage on deterministic fixtures and check no stale Claude/Codex references in source modules; fix source-owned defects only. Do not make unrelated large refactors.
- Report readiness and exact commands/results.

## reader (190983) — r14 client/reader display update (standby)

Owns: `app/reader/src/model.rs`, `app/client/src/tests.rs`, `app/client/tests/joint.rs` model display/r14 vector updates only.

Required work:
- Update `model_display` for new identifiers (`beam-contributor` -> "Beam Contributor" or approved display wording; `glyph-cluster` -> "Glyph Cluster"; unknown models remain readable per prior rule, no identifier shown when design forbids it). Update reader tests and client/joint tests whose fixtures/assertions still use old `ci/deepseek-v4.1-flash-1214` / `ci/gemini-3.8-flash` names to r14 vectors, without changing decoder semantics. Run `cargo test -p sill-client` and `cargo test -p sill-reader --lib model::tests` (flock). If design wording is unclear, use display names "Beam Contributor" / "Glyph Cluster" and note it to prime; do not block other work.

Report first: what you change and commit/checks.
