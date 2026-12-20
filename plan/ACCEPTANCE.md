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

| ID | Recorded | Still missing |
| --- | --- | --- |
| A01 | Phase 1, 2026-11-15. The route comparison on the brief's five criteria is in `report/phase-1/b-desktop.md` under Shelf routes, and both workers recommend the pinned GTK window. Layering, input and focus pass on both routes in a headless nested GNOME Shell 50.6: run by Agent B, rerun by Agent A at `629fea2`, and the advisor read the recorded results and screenshots, then reran the pinned-window suites at `ef6bd0d` with the same counts. The user chose the pinned GTK window on 2026-11-15, and accepted phase 1 the same day with the demonstration on the real desktop still to come. | Layering shown on the real desktop. The user runs it after the phase 2 work, so it is part of the phase 2 gate. |
| A02 | Phase 4/5: approved tokens, fonts and OFL licenses; phase-6 palette preview artifacts exist in `shelf/out/palette-*.png`; current code still uses design tokens; contrast computed in `report/phase-6/integration.md`. | Committed colour/life palette for shelf and app windows, before/after screenshots in Ink/Paper/system, and user/advisor review of any token addition. |
| A03 | Phase 6 nested layering suite: 40 checks pass, 1 observation (`shelf/out/sill-layering.json`); user saw and accepted the live shelf at 2026-12-19 15:50 (`report/phase-5/integration.md`). | Explicit live GNOME stacking/primary-work-area/lock-unlock check; live shell Eval is unavailable, so nested only so far. |
| A04 | Nested layering/focus/service/lifecycle checks show no focus stealing, notifications, sounds or badges; after `bd5d826`, independent nested focus rerun at 16:07 is 17/17 pass, with reader, Library and Settings closing back to `Sill shelf`. | Explicit live GNOME focus check. |
| A05 | No phase-6 product-window result yet; `app/spike/checks/run.sh` uses the phase-1 spike and old outputs are not product evidence. | Product reader/library/settings responsiveness during blocking I/O, with tested timing evidence. |
| A06 | Service provenance and untrusted-input tests pass in the 502-test run; product source/AI labels are present in source code. | Agent B UI interaction/provenance evidence and report. |
| A07 | Service scoped feedback/settings/library persistence tests pass in the 502-test run. | More/Less confirmation and Undo UI round trips in Agent B report. |
| A08 | `test_agent_a_ext.RefreshAndHiddenTests.test_hidden_article_never_returns_to_a_new_selection` passes; persistence tests pass. | Hide/Undo UI round trip evidence in Agent B report. |
| A09 | `test_agent_a_ext.RefreshAndHiddenTests.test_seen_and_read_state_persists_and_restart_keeps_them` passes; app source grep found no outside-tracking network client. | Final code review note and UI marker/read-completion check in Agent B report. |
| A10 | `test_agent_a_ext` Refresh test passes with zero model calls and saved-unread rotation; selection tests pass. | Shelf Refresh button/key interaction evidence in Agent B report. |
| A11 | `test_agent_a.SchedulerEvidenceTests`: 4 tests pass for 4-hour slot, one sleep catch-up, no overlap, failure waits full interval. | None at service level. |
| A12 | `test_pipeline.ModelWritingPipelineTests` slow-writer pending hold/swap and no-pending-on-failure tests pass; nested shelf service suite 44 checks pass. | Reader navigation across a live selection swap in Agent B report. |
| A13 | Service status/state tests cover honest states; product UI state audit not yet recorded. | Full designed-state/footer-order evidence in Agent B report. |
| A14 | `test_agent_a.OfflineColdRestartTests` passes with local store reopen and no network; `test_pipeline` offline tests pass. | Product UI cold-restart check in Agent B report. |
| A15 | `test_agent_a_ext` access states full/partial/none block-page/timeout pass; `test_sources`/`test_pipeline` retrieval tests pass in 502-test run. | Reader provenance/access UI evidence in Agent B report. |
| A16 | `test_agent_a_ext.test_script_is_never_extracted_as_article_text`, writer untrusted-source test and pipeline sanitization tests pass; provenance tests pass in 502-test run. | Product reader/row rendering check in Agent B report. |
| A17 | `test_writer.WriterInputTests` term placement/excerpt/notes-off tests pass; deterministic term/context validation passes. | User reading of live samples and narrow-window popover UI evidence; live budget exhausted, new calls need user go-ahead. |
| A18 | `test_agent_a_ext.DeeperLinkTests.test_deeper_links_resolve_to_stored_full_articles` passes (at most two real stored full articles). | Reader rendering check in Agent B report. |
| A19 | Service settings tests (20) pass in 502-test run; shell settings controls exist. | Product settings tabs/controls and persistence behavior in Agent B report. |
| A20 | Phase 5 live: `beam-contributor` HTTP 200/reported `beam-contributor`; `glyph-cluster` HTTP 400. Phase 6 `545ec55` loopback fake-API tests cover tool-free primary, 401/402 fallback, 500 no-fallback, missing key, both unavailable; existing chain/basis/validation tests pass. | Successful live fallback call and explicit live chain confirmation; phase-5 2-call budget spent, no new live calls without user go-ahead. |
| A21 | `test_writer` reserve-before-call/limit/reset tests, `test_agent_a` durable-budget restart test, `test_data.Ledger` and `test_bus` tests pass in 502-test run. | None at service level. |
| A22 | App source grep found no plan-wide usage or billing claim; settings copy says Sill cannot see provider usage. | Final CLI/UI invocation review and Agent B wording check. |
| A23 | `test_agent_a.SourceRegistryTests` checks real verified allowed-type sources, labels and honest UA; starter source files inspected. | Distribution inspection belongs to phase 7; source smoke check remains reportable. |
| A24 | `test_agent_a` safe URL/cap/redirect/timeout/control-char/private-bus/export-path tests pass in 502-test run. | None at service level. |
| A25 | Reader key-map unit tests and accessible labels/tooltips exist in product source (`app/reader/src`, `app/shell/src`, `app/shelf/src`); reader model tests include suppressed keys. | Product keyboard-only run and actual accessibility-tree evidence; old `app/spike/out/reader-a11y.json` is phase-1 spike data, not phase-6 product evidence. |
| A26 | Shell theme tests cover Ink/Paper tokens and system scheme; shelf has reduced-motion handling (`desktop_reduced_motion`, `enable-animations`, GTK setting); contrast computed in report. | Product both-theme and reduced-motion visual checks after colour pass; confirm reader/library reduced-motion behavior under GTK settings. |
| A27 | Phase 1-5 only; not a phase-6 deliverable. | Clean packaging/install/removal/recovery in phase 7. |
| A28 | Reports, retention and diagnostics commands exist through phase 5/6; this advisor report records reproducible commands/gaps. | Final phase-6 gate ledger and phase-7 documentation/diagnostics evidence. |
| A29 | `test_selections` (49 tests), `test_agent_a_ext` Refresh zero-call test and existing deterministic selector tests pass in 502-test run. | UI refresh/selection interaction evidence in Agent B report. |
| A30 | Phase 1 historical: summed PSS within provisional tiers, 30 enable/disable cycles constant actor counts. Phase 6 nested at 16:02 (`shelf/out/sill-memory.json`, `sill-lifecycle.json`): product shelf process PSS median 12,396 kB (n=8, 12,297-12,436), shell delta median 241 kB, 30 cycles stage actors constant 1163, shell PSS change -289 kB; lock/unlock checks pass. | Figures from live shell and GPU memory; full service/reader/library/settings tier measurements and repeated app open/close cleanup in phase 6; user finalizes tiers. |
| A31 | `test_agent_a.WallhopSwitchTests` and `test_pipeline` fallback/block-page/switch-off tests pass in 502-test run. | None at service level. |
| A32 | `test_library` (Kept/All saved/search/keep) and linked service tests pass in 502-test run. | UI Keep/Library/search/offline checks in Agent B report. |
| A33 | `test_agent_a.RetentionTests` covers kept survival and older saved expiry; keep-survives-clear passes in 502-test run. | None at service level. |
| A34 | `test_pipeline.ModelWritingPipelineTests` slow-writer pending hold/swap, only-written-selection and failed-update-no-pending tests pass; `test_agent_a.PreparingAndBudgetTests` passes. | Actual GTK controls end-to-end swap and Preparing states in Agent B report. |
| A35 | `test_pipeline` unavailable-model service test (`test_unavailable_models_show_original_headline_and_never_ai_text`) and writer unavailable tests pass. | Product GTK source-type/no-AI visual rendering check in Agent B report. |
| A36 | `test_agent_a.ExportSafeTests` export-no-credential/no-overwrite and reset tests pass in 502-test run. | None at service level. |
| A37 | `service/sill/prompts.py` SYSTEM requires exact names/numbers/dates/units/quotes, attribution and hedging preservation; `test_writer.test_prompt_requires_exact_names_numbers_attribution_and_uncertainty` passes. | User reading of live rewritten headlines/summaries; live budget spent, no new calls without user go-ahead. |
| A38 | `test_agent_a_ext.BoundaryTests` passes for replaceable inference adapter and dbus_transport boundary; data/export tests pass in 502-test run. | Final stored-record/export inspection note. |
