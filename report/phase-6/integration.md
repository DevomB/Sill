# Phase 6 integration evidence

Phase 6 started 2026-12-19 15:52 after the user accepted phase 5 at 15:50. Advisor: `prime`. This is the first evidence pass; worker reports and fixes are still arriving. The gate requires every row of [plan/ACCEPTANCE.md](../../plan/ACCEPTANCE.md) to have reproducible evidence or an explicitly identified external blocker.

## Baseline and current checks

- Clean-tree baseline at `817afce` (recorded before worker edits): service suite 463 tests OK, `python3 contract/check.py` 158 cases + 4 bounds exit 0, `cargo check --workspace` clean.
- Current service check at `545ec55` with `545ec55`/`89850d9`/`4789ce0` committed: `flock .git/sill-worker.lock env PYTHONPATH=service python3 -m unittest discover -s service/tests -q` -> `Ran 502 tests in 11.094s`, `OK`. `python3 contract/check.py` -> all 11 vector files OK, largest answer of each small method OK. HEAD `952196b` adds only `report/phase-6/evidence/model.md`.
- No live model calls were made in phase 6. The live session was probed read-only: dev-b service pid 1263607 (`SILL_DATA_DIR=/home/kryptik/.local/share/sill-dev-a`), real shelf pid 1263803 on `Service.DevB` / `Shelf.DevB`, extension `sill-dev-b-window@sill.invalid` enabled. The live shell's Eval is unavailable (`false`), so automated desktop checks use isolated nested GNOME; the user's live desktop was not changed.

## Agent A: service, source, model, budget, offline, concurrency

Commits contributing evidence: `4789ce0` (23 tests in `service/tests/test_agent_a.py`), `89850d9` (8 tests in `service/tests/test_agent_a_ext.py`), `545ec55` (prompt factual-preservation and fake-API/pipeline tests, 231 lines), `952196b` (`report/phase-6/evidence/model.md`).

- **A06/A16 provenance and untrusted source:** `test_agent_a_ext.ExtractionSafetyTests.test_script_is_never_extracted_as_article_text` checks script blocks never become article text and stored blocks are contract types; `test_writer.WriterInputTests.test_source_instruction_text_stays_in_untrusted_user_data`, `test_writer` semantic validation, and `test_sources`/`test_pipeline` sanitization/provenance tests pass in the 502-test run.
- **A07/A19 settings and persistence:** `test_settings` (atomic validation/defaults/topics/areas) and `test_library` pass in the 502-test run. UI round trips remain Agent B.
- **A08/A09/A10 hidden/seen/refresh:** `test_agent_a_ext.RefreshAndHiddenTests` passes: Refresh has zero ledger/model call and picks saved unread; hidden article stays out of new selections and `library.list`; seen/read state survives a store restart and clears `new`.
- **A11 scheduler:** `test_agent_a.SchedulerEvidenceTests` passes: one run per 4-hour slot, at most one catch-up after sleep, no overlap, failure waits a full interval (no retry storm).
- **A14 offline cold restart:** `test_agent_a.OfflineColdRestartTests` passes: selection, summaries and text survive reopen with no network; `test_pipeline` offline refusal/status tests pass. UI cold-restart check remains Agent B.
- **A15/A31 retrieval and Wallhop:** `test_agent_a_ext.ExtractionSafetyTests.test_access_states_are_honest_for_full_partial_and_none` covers full/partial/block-page/timeout access; `test_agent_a.WallhopSwitchTests` covers provider success storing real text, block page never stored, switch-off no call; `test_pipeline` fallback/block/outage tests pass.
- **A17/A18 context, terms, deeper links:** `test_writer.WriterInputTests` covers term placement validation, excerpt/full basis and notes-off dropping notes/terms; `test_agent_a_ext.DeeperLinkTests.test_deeper_links_resolve_to_stored_full_articles` checks at most two real stored full articles. User reading of live samples and narrow-window UI remain open.
- **A20 model chain and fallback:** `test_writer.FakeApiWriterTests` (loopback HTTP through real `Inference`) passes primary tool-free success with reported model recorded, 401/402 fallback to `glyph-cluster`, one-off 500 no-fallback, missing key no-request and both-unavailable summaries off; existing chain tests cover missing/signed-out/plan-limit, error/timeout/invalid no-fallback, validation, basis and key absence; `test_inference` GET /models probe makes no model call. Live evidence from phase 5 remains: `beam-contributor` HTTP 200 reported `beam-contributor`; `glyph-cluster` HTTP 400. No successful live fallback call is confirmed; phase-5 budget is spent and further live calls need user go-ahead.
- **A21/A29/A33/A34/A35/A36:** durable local-day ledger and limit tests pass (`test_agent_a.PreparingAndBudgetTests`, `WriterLimitTests`, `test_data.Ledger`); selector tests pass (`test_selections`, `test_agent_a` refresh test); retention/keep-survives-clear passes (`test_agent_a.RetentionTests`); slow-writer pending hold/swap and failed-update-no-pending tests pass (`test_pipeline.ModelWritingPipelineTests`); both-unavailable pipeline shows original headline/no AI and keeps publisher text; export/reset tests pass (`ExportSafeTests`). GTK controls/visual checks for swap, unavailable and states remain Agent B.
- **A23/A24 sources and security:** `test_agent_a.SourceRegistryTests` checks only real allowed-type sources, research/opinion/company labels, and honest UA; `FetchBoundsTests` covers safe http(s) URLs without credentials/control chars, body cap, redirect limit, timeout reporting and Sill UA; `PacketTests` covers per-profile bus name, control chars and export path isolation. All pass in the 502-test run.
- **A37 factual prompt:** `prompts.py` now requires exact names, numbers, dates, units and quotations; attribution; and preserving uncertainty/hedging (`may`, `could`, `reportedly`, `alleged`) without overstating headlines. `test_prompt_requires_exact_names_numbers_attribution_and_uncertainty` passes. Live-sample reading by the user is not done and is not claimed.
- **A38 boundaries:** `test_agent_a_ext.BoundaryTests` passes: no module except `inference.py` reaches the model endpoint; no module except `dbus_transport.py` imports `gi`.

The service work leaves **no confirmed service-test failure** at `545ec55`; the open Agent A cells are live model evidence (A20/A37) and UI-owned rendering/controls.

## Agent B: visual, reader, settings, keyboard, desktop

The nested suite is being run by Agent B; `app/shelf/src/ui.rs` had uncommitted colour/life work at 16:03, so the following numbers are from the current nested run (16:00–16:02) and must be rerun after the colour commit:

- `shelf/out/sill-layering.json`: 40 checks pass, 1 observation; covers above wallpaper/below ordinary windows, hit testing, click/keyboard/shortcut focus, no focus stealing or taskbar entry, all workspaces, overview/fullscreen cover, wallpaper change.
- `shelf/out/sill-service.json`: 44 checks pass; covers no-service state, service changes, pointer-held pending, Show/commit, reader token, service stop/restart/stall timeout, markup-as-text, 3/8 rows, commit failure hold, wrong-profile refusal. (`shelf/out/sill-service.json` is now non-empty; the earlier zeroed files were from an aborted run and are not evidence.)
- `shelf/out/sill-lifecycle.json`: 18 checks pass, 2 observations; 30 enable/disable cycles kept stage actors constant at 1163, no product shelf process/window survived cycles, shortcut removed/restored, lock disables and unlock restores desktop shelf/shortcut, crash isolation; gnome-shell PSS change over 30 cycles was -289 kB. (`sill-lifecycle.json` now non-empty.)
- `shelf/out/sill-focus.json`: **17 checks pass, 0 fail** after commit `bd5d826` (`Extension: return shelf focus after a Sill window closes`). Independent advisor rerun at 16:07 (`./shelf/tests/run.sh sill focus`, 19.8s) confirms reader, Library and Settings opened from the shelf all return focus to `Sill shelf` on close; no attention requests or notifications. The earlier 16:00 observation had focus landing on `Aside`; that defect is fixed in the nested run. Live GNOME confirmation remains outstanding.
- `shelf/out/sill-memory.json`: 1 check pass, 2 observations. Product shelf process PSS median 12,396 kB (n=8, range 12,297–12,436 kB); extra gnome-shell PSS median 241 kB (n=8, range -4,810..986 kB, below noise). This run has no service connection; service/reader/library/settings tier measurements and repeated app open/close growth remain to be measured.
- `app/shelf/src/ui.rs`, `app/shell/src/theme.rs` and `app/reader/src/view.rs` still use the approved design token palettes at the time of inspection; contrast for token pairs was computed (Ink text 11.5–15.6:1 across grounds; Paper text 13.7–17.2:1; muted/notes/signals all above 4.3:1). Palette preview artifacts exist in `shelf/out/palette-*-*.png` and `sill-palette-open.png`, but **no palette/token change is committed yet**; any token addition needs advisor/user review.
- Product tests currently in source: 76 Rust test declarations across `app/reader`, `app/shell`, `app/shelf`, `app/client`; reader model has the full key-map test including suppressed keys, shell theme has Ink/Paper token-match and system-scheme tests, shelf has reduced-motion handling. Product a11y tree evidence is not yet available (the old `app/spike/out/reader-a11y.json` is from the phase-1 spike and is not phase-6 product evidence).

## Matrix status (first pass)

| ID | Advisor status | Evidence / remaining gap |
| --- | --- | --- |
| A01 | Recorded (live acceptance) | Phase-1 comparison + user decision; live shelf shown to user at 15:50 and accepted (phase-5 report). Explicit live stacking check still covered in A03. |
| A02 | Partial | Approved tokens/fonts/licenses from phase 4/5; colour/life pass previews exist but no committed palette or final screenshots. |
| A03 | Partial | Nested layering 40 checks pass; explicit live GNOME stacking/lock check outstanding; live Eval unavailable. |
| A04 | Recorded (nested) / live gap | Nested focus 17/17 pass after `bd5d826`, including reader/Library/Settings close returning focus to the shelf; no focus stealing, notifications or sounds. Live GNOME check outstanding. |
| A06 | Partial | Service provenance/sanitization tests pass; shelf/reader provenance UI evidence pending Agent B report. |
| A07 | Partial | Service persistence/scoping tests pass; More/Less/Undo UI round trips pending Agent B. |
| A08 | Partial | Hidden/never-return and persistence test passes; Hide/Undo UI pending Agent B. |
| A09 | Partial | Seen/read restart test passes; no outside-tracking code review not yet recorded (no external HTTP/analytics found in app source grep). |
| A10 | Partial | Service zero-model Refresh and unseen-first test passes; shelf Refresh UI/key pending Agent B. |
| A11 | Recorded (service) | Fake-clock scheduler tests pass (4 tests). |
| A12 | Partial | Service pipeline slow-writer/pending tests pass; shelf end-to-end pending/commit checks pass nested; reader navigation across swap pending Agent B. |
| A13 | Pending | Designed state/footer UI checks pending Agent B report. |
| A14 | Partial | Service offline restart test passes; UI cold-restart check pending Agent B. |
| A15 | Partial | Access state/extraction/retrieval tests pass; reader provenance UI pending Agent B. |
| A16 | Partial | Script exclusion, untrusted input, sanitization tests pass; UI rendering pending Agent B. |
| A17 | Partial / blocked | Service term/context tests pass; user reading of live samples is not done (live-call go-ahead needed for new samples). |
| A18 | Partial | Deeper-link referential-integrity test passes; reader rendering pending Agent B. |
| A19 | Partial | Service settings tests pass; UI tabs/controls pending Agent B. |
| A20 | Partial / external blocker | Fake-API loopback tests for both chain models and triggers pass; live `beam-contributor` ok, `glyph-cluster` HTTP 400; successful live fallback not confirmed (no new live calls without user go-ahead). |
| A21 | Recorded (service) | Durable ledger/limit/reset/concurrency tests pass in 502-test run. |
| A22 | Partial | No plan-wide usage claim found in app grep; settings copy explicitly says Sill cannot see provider usage; final CLI/UI review pending. |
| A23 | Partial | Source registry real-source/labels/UA tests pass; distribution inspection belongs to phase 7. |
| A24 | Recorded (service) | Safe URL/cap/timeout/control-char/private-bus/export-path tests pass. |
| A25 | Pending / gap | Reader key-map tests and source labels exist; product keyboard-only/a11y tree evidence not yet recorded; old spike a11y is sparse. |
| A26 | Partial | Theme token/system tests and shelf reduced-motion handling exist; both-theme/reduced-motion nested screenshots pending colour pass; only shelf has explicit reduced-motion code (GTK apps rely on GTK setting). |
| A27 | Pending (phase 7) | Packaging/install/removal not a phase-6 deliverable. |
| A28 | Partial | Retention/diagnostics/report commands existing; final honest ledger and phase-7 docs pending. |
| A29 | Recorded (service) | Deterministic selection/refresh/after-look/time-away tests pass in 502-test run. |
| A30 | Partial | Nested product shelf PSS median 12,396 kB, shell delta 241 kB, 30 cycles constant actors/-289 kB; service/reader/library/settings tiers and repeated app open/close growth not yet measured. |
| A31 | Recorded (service) | Wallhop success/block-page/outage/switch tests pass. |
| A32 | Partial | Library/Kept/search service tests pass; UI checks pending Agent B. |
| A33 | Recorded (service) | Retention + kept-survives-clear tests pass. |
| A34 | Partial | Slow-writer pending hold/swap service tests pass; actual GTK controls pending Agent B. |
| A35 | Partial | Unavailable-model service test passes; GTK styling/no-AI rendering pending Agent B. |
| A36 | Recorded (service) | Export no-credential/no-overwrite and reset tests pass. |
| A37 | Partial / external blocker | Prompt/hedge fixture test passes; user reading of live rewritten samples not done; no new live calls authorized. |
| A38 | Recorded (service) | Inference adapter and dbus_transport boundary tests pass; stored-record inspection covered by data/export tests. |

## Open concerns and gaps

1. **Focus return from reader to shelf** — resolved in nested run by `bd5d826`; independent advisor rerun 17/17 pass at 16:07. Reader-side path is covered by the close-reader case; live confirmation remains under concern 2.
2. **Colour/life pass** — palette previews exist, but no committed palette/token change or before/after evidence yet; review token additions with user/advisor before ship. The user's "Maybe choose some better colors" applies to shelf and app windows.
3. **Live desktop** — nested GNOME results are not a substitute for live GNOME checks (A02/A03/A04/A25/A26); live shell Eval is disabled and no live session changes were made. Coordinator/user must arrange any live verification.
4. **Live model evidence** — phase-5 live sample only confirmed `beam-contributor`; `glyph-cluster` returned HTTP 400, and A17/A37 user reading of live samples remains open. No further live calls without explicit user go-ahead.
5. **Product desktop gaps** — A05 product-window responsiveness during I/O and A25 product accessibility tree/keyboard-only checks need phase-6 product evidence (existing phase-1 spike checks are not sufficient). Re-run full `./shelf/tests/run.sh sill layering focus lifecycle service memory` after Agent B commits and at the final clean gate.
6. **Memory tiers** — shelf process measured; full service/reader/library/settings memory and repeated open/close cleanup evidence still needed for A30.

Gate status: **not yet met** — Agent B commits/report and the remaining live/UI/colour evidence are pending. This ledger will be updated after cross-review and the final clean-HEAD gate.
