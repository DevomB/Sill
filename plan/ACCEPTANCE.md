# Acceptance matrix

What must be shown before Sill is called done. The requirements themselves are in `PRODUCT_BRIEF.md` and the approved design; this table names the evidence and does not repeat their values. Workers gather it phase by phase, the advisor records it and the gaps under "Evidence recorded", and the user decides completion. A row with nothing recorded is pending.

| ID | Requirement | Phase | Evidence |
| --- | --- | --- | --- |
| A01 | Shelf route chosen by the user from the phase-1 comparison; Rust reader, library and settings; Python service | 1/2 | Written comparison, the user's decision, and layering shown on the real desktop |
| A02 | Approved shelf, tokens, type, Ink and Paper, left or right edge without mirroring, fonts and licenses | 4/5 | Visual comparison and packaged-asset review |
| A03 | Above the wallpaper, below ordinary windows, primary monitor work area, all workspaces, not on the lock screen | 5 | Live GNOME stacking check, not only mock screenshots; lock and unlock check |
| A04 | No focus stealing, notifications, sounds or badges, in every state | 5 | Lifecycle and live interaction checks |
| A05 | Ordinary reader, library and settings windows, responsive during I/O | 4 | Blocking-I/O checks on the native application |
| A06 | One stored disclosure at a time; source and AI text correctly labeled | 4/5 | Interaction and provenance checks |
| A07 | Scoped More and Less, confirmation and Undo | 2/4/5 | Persistence and UI round trips |
| A08 | Hide and Undo without a topic penalty; hidden articles never return | 2/3/5 | Selector and interaction tests |
| A09 | Seen and new markers, and the mild read-completion signal; nothing outside Sill tracked | 2/4/5 | Persisted state tests; code review for outside tracking |
| A10 | Refresh is on the shelf, prefers unseen saved articles and excludes recent ones | 3/5 | Zero-model-call rotation tests; shelf button and key check |
| A11 | Scheduled updates, one catch-up after sleep, no overlaps or retry storms | 3 | Fake-clock and concurrency tests |
| A12 | A ready selection waits while the pointer, focus or an open disclosure is on the shelf; only the shelf commits it; the reader keeps the selection it was opened from | 3/5 | End-to-end pending and commit tests; reader navigation across a swap |
| A13 | Every designed state, one footer line at a time in the designed order | 3/4/5 | Honest-state and preserved-reading tests |
| A14 | Offline cold restart keeps the selection, summaries and article text | 2/6 | Restart test with no network and no model CLI |
| A15 | Accurate retrieval states and the brief's source-access eligibility rule; real alternatives and truthful source boundaries | 3/4 | Extraction and selector checks, including full-text retrieval failure; reader provenance checks |
| A16 | No generated text in place of source text; no executable source HTML; source text treated as untrusted; no unprocessed headline labeled AI | 3/4 | Provenance, sanitization and injection tests |
| A17 | At most two context points, correct term notes that assume no mathematics beyond the brief's level, narrow-window popovers, Notes off | 3/4 | Input/output and UI checks, and the user's reading of live samples |
| A18 | At most two Go deeper links, each to a real available article | 3/4 | Referential-integrity and rendering tests |
| A19 | The designed settings tabs and controls with the brief's defaults; changes persist and take effect | 2/3/4 | Atomic validation and real behavior tests |
| A20 | The brief's model chain and fallback triggers; summaries off when neither model can write; validated output from bounded tool-free jobs; the writing model and the summary's basis recorded, the model shown once and never in an AI well; credentials never copied | 3/4 | Fake-API tests for both models and each trigger, plus one bounded live request per model with the CI key |
| A21 | Durable local-day call count across the chain, failures counted, limit enforced | 3 | Transactional, concurrency and reset tests |
| A22 | No plan-wide usage claims and no billing changes | 3/4 | UI and CLI-invocation review |
| A23 | Real default sources of the allowed types only; research and opinion, and a company's own posts, labelled; no design sample stories; every request says honestly what Sill is | 3/7 | Source smoke tests, a check of the requests Sill sends, and distribution inspection |
| A24 | Private service interface, safe URLs, source size and time bounds, path isolation | 2/3/6 | Negative security and contract tests |
| A25 | The full designed key map, visible focus, target sizes | 4/5 | Keyboard-only and accessibility checks |
| A26 | System appearance, reader override and reduced motion | 4/5 | Both-theme and reduced-motion checks |
| A27 | Reversible install, opt-in login startup and removal that preserve user data; no user- or machine-specific paths | 7 | Clean install, removal and recovery test |
| A28 | Documentation, diagnostics, retention and honest verification status | 6/7 | Reproducible commands and an evidence ledger |
| A29 | The brief's selection size and composition, from rules and explicit feedback with no model call | 3 | Deterministic selector tests on fixtures, including the size after a look, after time away and for a Refresh |
| A30 | Sill's own processes within the finalized memory tiers; the service sheds work at its own threshold and no unit carries a hard limit; model CLIs reported separately; no growth or orphans over repeated lifecycle runs | 1/5/6 | Peak measurements by one stated method on a named setup; a test of the service's guard; repeated open/close and enable/disable runs |
| A31 | Wallhop tried automatically after direct retrieval fails; no block page stored as article text; the switch turns it off | 3 | Fake-provider tests for success, block page and outage; switch check |
| A32 | Keep toggle in the summary, reader and library; Library with Kept and All saved; local search offline with no model call | 2/4/5 | Persistence and UI checks against the design; offline search test |
| A33 | The brief's retention rules; kept articles survive Clear | 2/3 | Fake-clock retention tests |
| A34 | A scheduled selection swaps in only once written; Preparing rows only in the brief's three cases | 3/5 | End-to-end update tests with a slow fake CLI |
| A35 | Without AI text, rows and reader show only the source's words in the source type styles, with nothing labeled AI | 4/5 | Rendering checks with both CLIs unavailable |
| A36 | Reset learning, reset everything and export as the brief defines them; an export holds no credential and never overwrites a file | 2/6 | Round trips on a filled store, and inspection of an export |
| A37 | Rewritten headlines stay factual and keep the original's attribution and uncertainty | 3 | Hedge and names-and-numbers checks on fixtures, and the user's reading of live samples |
| A38 | Room left for open-sourcing: generation behind a replaceable adapter, desktop-specific code behind one boundary, stable ids and timestamps in stored state | 2/6 | Review of the two boundaries; inspection of stored records and an export |

A requirement not tested on the real desktop or with a real model stays unverified. Do not mark it done because the code compiles.

Review update, 2026-11-20: the user revised selection access and retention in the brief. Workers must reconcile the active phase-2 defaults, storage and contract checks with that revision, and test selection eligibility in phase 3. Earlier evidence remains historical and does not verify the revised requirements. This update changes planning references only; no worker implementation was edited or exercised.

## Evidence recorded

Final phase-6 advisor evidence pass at code HEAD `30d3888` (report-only alignment `f8865b7`; details and commands in `report/phase-6/integration.md`). Gate run 2026-12-19 18:09–18:12 PST: contract 158 cases + 4 bounds exit 0; service 513 tests OK (13.076s); Rust workspace client 38 lib + 13 joint, reader 26 lib + 4 CLI, shell 12 lib all pass; nested routes layering 40 checks + 1 note, focus 17/17, lifecycle 19 checks + 1 note (30 cycles, shell PSS -174 kB), service 55/55, memory 1 check + 2 notes (product shelf PSS median 11,478 kB n=3, shell extra 240 kB); no JavaScript errors. Blue Hour selected by the user 17:42 ("Yes very nice. Keep it.") and committed `77c18f0`/`169032c`/`da12a6e`. No live model calls in phase 6.

| ID | Recorded | Still missing |
| --- | --- | --- |
| A01 | Phase-1 route comparison and user decision; user saw and accepted the real shelf at 2026-12-19 15:50 (`report/phase-5/integration.md`); phase-6 nested product harness passes; no AI text required to understand/appreciate. | Explicit live GNOME stacking check is tracked under A03. |
| A02 | Approved tokens, fonts and OFL licenses; phase-6 Blue Hour palette selected by the user 17:42 and committed in `design/sill-design/tokens/tokens.css`, `tokens.json`, `app/shell/src/theme.rs` (`77c18f0`), shelf `app/shelf/src/ui.rs` (`169032c`), reader shared tokens (`da12a6e`); Blue Hour Ink/Paper contrast and 18 candidate captures + reader recaptures recorded in `report/phase-6/integration.md` and `report/phase-6/b-desktop.md`. | Final live-GNOME presentation confirmation; palette choice itself is recorded. |
| A03 | Phase-6 nested layering at `30d3888`: 40 pass checks + 1 observation (`shelf/out/sill-layering.json`); user saw the live shelf at 15:50. | Explicit live GNOME stacking/primary-work-area/lock-unlock; live shell Eval unavailable, so nested only. |
| A04 | Nested focus at `30d3888`: 17/17 pass (`shelf/out/sill-focus.json`), reader/Library/Settings close back to `Sill shelf`; nested lifecycle 19 checks + 1 note; service 55/55; no focus stealing, notifications, sounds or badges; shell fixes `07aaf64`, `b73467e`, reader `e9ab5db`/`dbd20c2`. | Explicit live GNOME focus check. |
| A05 | No product-window blocking-I/O timing in phase 6; old spike outputs are not product evidence. | Product reader/library/settings responsiveness during blocking I/O with tested timing. |
| A06 | Service provenance/untrusted-input tests pass in 513-test run; reader source/AI labels and Notes-off source-only nested capture; shelf service route validates trust states. | Full interactive product provenance audit and live sample reading. |
| A07 | Service scoped feedback/settings persistence tests pass in 513-test run; shelf nested service 55/55 covers More chooser/source chip/Noted confirmation. | Less/Undo UI round trip and persistence not separately verified. |
| A08 | `test_agent_a_ext.RefreshAndHiddenTests.test_hidden_article_never_returns_to_a_new_selection` and persistence tests pass; shelf nested Hide passes (`service 55/55`). | Hide/Undo UI round trip not separately verified. |
| A09 | `test_agent_a_ext.RefreshAndHiddenTests.test_seen_and_read_state_persists_and_restart_keeps_them` passes; app source grep finds no outside-tracking network client. | UI seen/new/read-completion marker evidence pending. |
| A10 | `test_agent_a_ext` Refresh test passes with zero model calls and saved-unread rotation; shelf nested Refresh calls `shelf.different` (`service 55/55`). | Explicit unseen-first UI capture not separately recorded. |
| A11 | `test_agent_a.SchedulerEvidenceTests`: 4 tests pass for 4-hour slot, one sleep catch-up, no overlap, failure waits full interval. | None at service level. |
| A12 | `test_pipeline.ModelWritingPipelineTests` slow-writer pending hold/swap/no-pending tests pass; shelf nested `service 55/55` covers held pending/Show it/commit failure hold/handoff. | Reader navigation across a live selection swap not exercised. |
| A13 | Service status/state tests and shelf nested state changes (summaries off, preparing, limit, no new, offline, update failed, no connection, up to date) pass in 55/55; nested focus/lifecycle/service/memory states pass. | Full designed state/footer-order audit across reader/library pending. |
| A14 | `test_agent_a.OfflineColdRestartTests` and `test_pipeline` offline tests pass; service restart/offline state covered in 55/55. | Product UI cold-restart check pending. |
| A15 | `test_agent_a_ext` access states full/partial/none/block-page/timeout and retrieval tests pass in 513-test run; reader provenance/access UI nested-only. | Full reader provenance/access UI evidence pending. |
| A16 | `test_agent_a_ext.test_script_is_never_extracted_as_article_text`, writer untrusted-source and sanitization tests pass; reader Notes-off source-only nested capture; shelf service route checks source trust. | Full product row/reader rendering audit pending. |
| A17 | `test_writer.WriterInputTests` term placement/excerpt/notes-off and deterministic term/context validation pass; reader nested Notes-off/source-only capture. | User reading of live samples and narrow-window popover UI; phase-5 budget spent, new calls need user go-ahead. |
| A18 | `test_agent_a_ext.DeeperLinkTests.test_deeper_links_resolve_to_stored_full_articles` passes (at most two real stored full articles). | Reader rendering check pending. |
| A19 | Service settings tests (20) pass in 513-test run; shell settings controls and shell 12 lib tests/focus Settings checks pass. | Final per-tab persistence/palette visual evidence pending. |
| A20 | Phase 5 live: `beam-contributor` HTTP 200/reported `beam-contributor`; `glyph-cluster` HTTP 400. Phase 6 loopback fake-API tests (`545ec55`) cover tool-free primary success, 401/402 fallback, 500 no-fallback, missing key, both unavailable; chain/basis/validation tests pass; `GET /models` probe makes no model call. | Successful live fallback call and explicit live chain confirmation; no new live calls without user go-ahead. |
| A21 | `test_writer` reserve-before-call/limit/reset, `test_agent_a` durable-budget restart, `test_data.Ledger` and `test_bus` tests pass in 513-test run. | None at service level. |
| A22 | App source grep finds no plan-wide usage or billing claim; settings copy says Sill cannot see provider usage. | Final CLI/UI wording review pending. |
| A23 | `test_agent_a.SourceRegistryTests` checks real verified allowed-type sources, labels and honest UA; starter source files inspected. | Distribution inspection belongs to phase 7; source smoke check remains reportable. |
| A24 | `test_agent_a` safe URL/cap/redirect/timeout/control-char/private-bus/export-path tests pass in 513-test run. | None at service level. |
| A25 | Reader key-map unit tests and accessible labels/tooltips exist in product source; reader model tests include suppressed keys; Blue Hour keyboard/close focus checks nested 17/17. | Product keyboard-only run and actual accessibility-tree evidence; old `app/spike/out/reader-a11y.json` is phase-1 spike data, not product evidence. |
| A26 | Shell theme tests cover Ink/Paper tokens/system scheme; reader Blue Hour Ink/Paper/narrow/notes-off captures verified; shelf has explicit reduced-motion handling (`desktop_reduced_motion`, `enable-animations`, GTK setting). | Live product both-theme and reduced-motion visual checks after colour pass; confirm reader/library reduced-motion behavior under GTK settings. |
| A27 | Phase 1–5 only; not a phase-6 deliverable. | Clean packaging/install/removal/recovery in phase 7. |
| A28 | Reports, retention and diagnostics exist through phase 5/6; `report/phase-6/integration.md` records reproducible commands and gaps. | Final phase-6 documentation/diagnostics ledger review and phase-7 evidence. |
| A29 | `test_selections` (49 tests), `test_agent_a_ext` Refresh zero-call and deterministic selector tests pass in 513-test run; shelf nested Refresh interaction passes. | None for service/nested selector; optional live UI refresh capture. |
| A30 | Nested memory at `30d3888`: product shelf PSS median 11,478 kB (n=3), extra shell 240 kB; lifecycle 30 cycles constant actors 1163, shell PSS -174 kB; lock/unlock pass; service memory guard/shutdown/env-override tests pass in 513-test run. | Live shell/GPU memory; full service/reader/library/settings tier measurements; repeated app open/close growth; user finalizes tiers. |
| A31 | `test_agent_a.WallhopSwitchTests` and `test_pipeline` fallback/block-page/switch-off tests pass in 513-test run. | None at service level. |
| A32 | `test_library` (Kept/All saved/search/keep) and linked service tests pass in 513-test run; shelf nested Keep/Library and shell captures pass. | Offline search/library UI full evidence pending. |
| A33 | `test_agent_a.RetentionTests` kept survival/older saved expiry and keep-survives-clear pass in 513-test run. | None at service level. |
| A34 | `test_pipeline.ModelWritingPipelineTests` slow-writer pending hold/swap/only-written/failed-update-no-pending and `test_agent_a.PreparingAndBudgetTests` pass; shelf nested `preparing` re-read passes; no permanent palette/contrast regression test. | Actual GTK end-to-end swap/Preparing control verification; add palette/contrast regression test. |
| A35 | `test_pipeline` unavailable-model service test and writer unavailable tests pass in 513-test run; reader/shelf Notes-off source-only nested captures; shelf service route checks summaries off. | Full product row/reader source-type visual audit pending. |
| A36 | `test_agent_a.ExportSafeTests` export-no-credential/no-overwrite and reset tests pass in 513-test run. | None at service level. |
| A37 | `service/sill/prompts.py` SYSTEM requires exact names/numbers/dates/units/quotes, attribution and hedging preservation; `test_writer.test_prompt_requires_exact_names_numbers_attribution_and_uncertainty` passes. | User reading of live rewritten summaries; phase-5 budget spent, no new calls without user go-ahead. |
| A38 | `test_agent_a_ext.BoundaryTests` passes for replaceable inference adapter and dbus_transport boundary; data/export stored-record tests pass in 513-test run; phase-6 report records the stored-record/export note and remaining product gaps. | Phase-7 packaging/distribution review remains. |
