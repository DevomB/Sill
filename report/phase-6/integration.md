# Phase 6 integration evidence

Phase 6 started 2026-12-19 15:52 after the user accepted phase 5 at 15:50. Advisor: `prime`. This is the final evidence pass at code HEAD `30d3888` (report-only follow-up `f8865b7` aligns Agent B's report row IDs with [plan/ACCEPTANCE.md](../../plan/ACCEPTANCE.md)). The gate requires every row to have reproducible evidence or an explicitly identified external blocker. The advisor records evidence and does not implement fixes.

## Final gate at code HEAD `30d3888`

Run 2026-12-19 18:09–18:12 PST on a clean tree with only advisor report edits present:

| Check | Result |
| --- | --- |
| Contract | `python3 contract/make_vectors.py && python3 contract/check.py` -> 11 vector files, 158 cases, 4 small-method bounds, exit 0 |
| Service | `PYTHONPATH=service python3 -m unittest discover -s service/tests -q` -> 513 tests OK in 13.076s |
| Rust workspace | `cd app && cargo test --workspace --quiet` -> client 38 lib + 13 joint, reader 26 lib + 4 CLI, shell 12 lib, all pass |
| Nested layering | 40 pass checks + 1 observation (41 records), `shelf/out/sill-layering.json`; no JavaScript errors |
| Nested focus | 17/17 pass, `shelf/out/sill-focus.json`; reader, Library and Settings closed from keyboard return focus to `Sill shelf`; no JavaScript errors |
| Nested lifecycle | 19 pass checks + 1 observation (20 records), `shelf/out/sill-lifecycle.json`; 30 enable/disable cycles stable, lock/unlock pass, restart after shelf kill works; shell PSS change -174 kB; no JavaScript errors |
| Nested service | 55/55 pass, `shelf/out/sill-service.json`; no JavaScript errors |
| Nested memory | 1 pass check + 2 observations (3 records), `shelf/out/sill-memory.json`; product shelf PSS median 11,478 kB (n=3), extra gnome-shell PSS median 240 kB; no JavaScript errors |

Nested commands: `bash shelf/tests/run.sh sill layering` and `bash shelf/tests/run.sh sill focus lifecycle service memory`. Earlier gate runs during integration: `07aaf64` layering 40/40, focus 17/17, lifecycle 19/19, memory 1/1; `169032c` contract + service 513 OK.

## Live desktop, palette and external gates

- **User acceptance of phase 5** was already recorded at 2026-12-19 15:50; the user saw the real shelf hosted by the phase-1 spike extension on the `dev-b` bus with `/home/kryptik/.local/share/sill-dev-a` data and no live model calls.
- **Blue Hour palette selected.** After phase 5 the user said: "Maybe choose some better colors but very nice." Agent B rendered Warm Ember, Blue Hour and Orchard through the real shell and reader host. The user selected Blue Hour at 17:42: "Yes very nice. Keep it." Committed in `design/sill-design/tokens/tokens.css`, `tokens.json` and `app/shell/src/theme.rs` at `77c18f0`; shelf `app/shelf/src/ui.rs` at `169032c`; reader consumes shared tokens through `app/reader/src/tokens.rs` at `da12a6e`. Blue Hour values: Ink ground `#0d131d`, plate `#162230`, raised `#203143`, sunken `#090e15`, line `#2f4358`, line_strong `#829ab3`, text `#eef3f8`, muted `#adb8c6`, note `#86dfdb`, note_soft `#103a3a`, signal `#ff9d6a`; Paper ground `#edf2ef`, plate `#f8fbf7`, raised `#ffffff`, sunken `#e1e8e4`, line `#d3dcd6`, line_strong `#77847d`, text `#15211f`, muted `#4b5c57`, note `#075b56`, note_soft `#d2efee`, signal `#b34018`.
- **Contrast:** Blue Hour Ink worst-surface text/muted/line-strong/note = 11.14 / 6.19 / 4.57 / 8.05:1; Paper = 13.29 / 5.68 / 3.13 / 6.39:1. Candidate comparison and 18 captures are in `report/phase-6/b-desktop.md` and ignored `shelf/out/palette-app/`.
- **Reader captures (isolated harness, not live GNOME):** `bluehour-{ink,paper,paper-narrow,ink-notes-off}.png` show Ink ground `#0d131d`/note-soft `#103a3a`/plate `#162230`/text `#eef3f8`; Paper `#edf2ef`/`#d2efee`/`#f8fbf7`/`#15211f`; narrow 380x720 Paper no clipping; Notes-off Ink has only source words and the Keep wash, no AI context/note regions.
- **Live shelf restarted with Blue Hour binaries** by the coordinator during phase 6 for the user's desktop; coordinator reported D-Bus activation file for DevB and reader/Settings/Library launch. No new live model calls were made in phase 6. Live shell Eval remains unavailable (`false`), so automated desktop checks are nested GNOME only. The live session was not altered by the advisor.
- **Live-gated rows:** A03, A04 (live GNOME stacking/focus/lock), A17/A20/A37 (live model/user reading; phase-5 budget spent, no new calls without user go-ahead), A25 (live keyboard-only/accessibility-tree evidence), A26 (live product both-theme/reduced-motion evidence), and A30 live/GPU tiers and user-finalized memory tiers. A02's final live-GNOME presentation remains to be confirmed; palette choice itself is recorded.

## Agent A: service, source, model, budget, offline, concurrency

Agent A evidence and fixes: `4789ce0` (23 tests, `service/tests/test_agent_a.py`), `89850d9` (8 tests, `service/tests/test_agent_a_ext.py`), `545ec55` (prompt factual-preservation + loopback fake-API/pipeline tests), `952196b` (`report/phase-6/evidence/model.md`), `6f27cb3`/`3e90a56`/`34d2ac7` (own-memory PSS guard and pipeline checks in `service/sill/memory.py`, `limit_mb`, `SILL_MEMORY_SOFT_MB`, `Guard`, `over_limit`), `c0e30bf`/`82a83ce` (`Pipeline.stop()` + `dbus_transport.stop_updater()` before store close), `a1504a6`/`e59e0ff`/`7a75728`/`22e1531` (daemon guard wiring `memory.Guard(soft_mb=memory.limit_mb() or None)` and env override), `abe82a5`/`bc73939` final report. Full evidence: `report/phase-6/a-service.md`.

- **A06/A16 provenance and untrusted source:** script blocks never become article text, stored blocks are contract types, source instruction text stays in untrusted user data, semantic validation and sanitization tests pass in the 513-test run.
- **A07/A08/A09/A10/A19 service:** settings atomic validation/defaults/topics/areas, library keep/All saved/search, hidden-never-returns, seen/read restart persistence, zero-model Refresh with saved-unread rotation, and settings tests pass.
- **A11/A21/A29/A31/A33/A36:** scheduler fake-clock tests (one run per 4-hour slot, one catch-up after sleep, no overlap, full-interval failure wait), durable local-day ledger/limit/reset/concurrency, deterministic selection tests, Wallhop success/block-page/outage/switch, retention/kept-survives-clear, and export-no-credential/no-overwrite/reset tests pass.
- **A14/A15/A17/A18:** offline cold restart tests pass; access states full/partial/none/block-page/timeout and extraction safety pass; writer term placement/excerpt/notes-off and deterministic context validation pass; deeper links resolve to at most two real stored full articles.
- **A20 model chain and fallback:** `test_writer.FakeApiWriterTests` (loopback HTTP through real `Inference`) covers tool-free primary success with reported model, 401/402 fallback to `glyph-cluster`, one-off 500 no-fallback, missing key no-request and both-unavailable summaries off; existing chain/basis/validation tests pass; `GET /models` probe makes no model call. Live phase-5 evidence remains `beam-contributor` HTTP 200 reported `beam-contributor`; `glyph-cluster` HTTP 400. No successful live fallback is confirmed; no new live calls without user go-ahead.
- **A23/A24/A38:** source registry checks real allowed-type sources, research/opinion/company labels and honest UA; fetch bounds cover safe URLs, body cap, redirects, timeout and Sill UA; packet/export tests cover per-profile bus names, control chars and path isolation; boundary tests confirm only `inference.py` reaches model endpoint and only `dbus_transport.py` imports `gi`.
- **A30 service side:** `MemoryGuardTests`, `ShutdownLifecycleTests` (worker unwinds before store close, store reopens clean) and `DaemonGuardWiringTests` (`SILL_MEMORY_SOFT_MB` honored) pass in the 513-test run.

## Agent B: visual, reader, settings, keyboard, desktop

Commits contributing evidence: `da12a6e` (reader tokens + compact/narrow header), `dbd20c2` (reader lifecycle/focus cleanup), `e9ab5db` (embedded reader reuse after close and serial Keep guard), `77c18f0` (Blue Hour tokens/theme), `169032c` (shelf Blue Hour + disabled-lifecycle observation fix), `187cac0`/`6a18a99` (shelf log race fix and Agent B report), `07aaf64` (reader/library close routing), `b73467e` (Settings close routing), `e193280` (reader report section), `6276ab9` (Blue Hour selection/shell close evidence), `edf9eea` (shelf service fixture drift/rowTags), `f8865b7` (report row-ID alignment). Agent B report: `report/phase-6/b-desktop.md`; reader section: `report/phase-6/b-desktop.md` (Reader worker 190983).

- **Nested suite at 30d3888:** layering 40/40 + 1 observation; focus 17/17 (reader, Library and Settings close and return focus; no focus stealing, notifications or sounds); lifecycle 19/19 + 1 observation (30 enable/disable cycles constant stage actors, lock/unlock, restart after shelf kill); service 55/55 (no service, held pending/Show it, commit failure hold, service stop/restart, markup-as-text, 3/8 rows, wrong-profile refusal, More chooser/source chip/Noted, Keep/Hide/Refresh, state changes); memory 1/1 + 2 observations (shelf PSS median 11,478 kB, shell delta 240 kB). No JavaScript errors in any route.
- **Blue Hour captures and contrast:** as listed above; 18 candidate captures at 1040×760 under ignored `shelf/out/palette-app/`; final reader captures verified. Shell's candidate captures pre-date the reader token change; reader section records selected-palette recaptures.
- **Shell/reader fixes:** reader close/reopen reuse, keep-toggle stale-reply guard, focus restoration on close, Settings Esc close to page/origin, reader/library close returns to originating Library row or shelf. `cargo test -p sill-reader -p sill-shell` reader 26+4 and shell 12 pass; rustfmt clean.
- **Remaining product/harness gaps:** A05 blocking-I/O timing for native product windows not measured; A25 actual accessibility tree/keyboard-only product run not recorded (only key-map tests and labels; old phase-1 spike output is not evidence); A26 both-theme/reduced-motion product visual checks remain nested-only and only shelf has explicit reduced-motion code; A30 full service/reader/library/settings tier measurements, GPU/live tiers and repeated app open/close growth remain; palette/contrast regression test not permanent (A34/harness gap); Settings shortcut control stores a service setting but GNOME extension keybinding remains static schema default `<Super><Shift>r` (cross-component gap).

## Matrix status (final evidence pass)

IDs follow [plan/ACCEPTANCE.md](../../plan/ACCEPTANCE.md); Agent B's earlier draft table was corrected in `f8865b7`.

| ID | Advisor status | Evidence / remaining gap |
| --- | --- | --- |
| A01 | Recorded (live acceptance) | Phase-1 route comparison + user decision; user saw/accepted real shelf at 2026-12-19 15:50 (`report/phase-5/integration.md`); nested product harness passes; explicit live stacking under A03. |
| A02 | Recorded (nested/user choice) | Tokens/fonts/OFL; Blue Hour selected by user 17:42, committed `77c18f0`/`169032c`/`da12a6e`; contrast and captures recorded; live GNOME presentation confirmation remains. |
| A03 | Partial / live blocker | Nested layering 40/40 + 1 observation at `30d3888`; live GNOME stacking/primary-work-area/lock-unlock and Eval unavailable. |
| A04 | Partial / live blocker | Nested focus 17/17 and lifecycle 19/19+1 at `30d3888`; no focus stealing/notifications; live GNOME focus check outstanding. |
| A05 | Gap | No product-window blocking-I/O timing for reader/library/settings; old phase-1 spike outputs not evidence. |
| A06 | Partial | Service provenance/untrusted tests pass; reader source/AI labels and Notes-off source-only nested capture; full interactive provenance audit/live reading pending. |
| A07 | Partial | Service feedback persistence tests pass; shelf nested More chooser/source chip/Noted passes; Less/Undo UI round trip and persistence not separately verified. |
| A08 | Partial | Service hidden-never-returns/persistence tests pass; shelf Hide nested passes; Hide/Undo UI round trip pending. |
| A09 | Partial / gap | Service seen/read persistence tests pass; app grep finds no outside-tracking client; UI seen/new/read-completion marker capture pending. |
| A10 | Recorded (service + nested) | Service zero-model Refresh/unseen-first tests pass; shelf nested Refresh calls `shelf.different`; explicit unseen-first UI capture not separate. |
| A11 | Recorded (service) | Fake-clock scheduler tests: one run per 4-hour slot, one catch-up, no overlap, full-interval failure wait. |
| A12 | Partial | Service slow-writer pending/swap/no-pending tests pass; shelf nested held pending/Show it/commit failure/handoff pass; reader navigation across live swap not exercised. |
| A13 | Partial | Service status/state tests and shelf nested state changes (summaries off, preparing, limit, no new, offline, update failed, no connection, up to date) pass; full designed state/footer audit across reader/library pending. |
| A14 | Partial | Service offline cold restart tests pass; product UI cold-restart check pending. |
| A15 | Partial | Service access full/partial/none/block-page/timeout tests pass; reader provenance/access UI nested-only; full reader/UI evidence pending. |
| A16 | Partial | Service script-exclusion/untrusted/sanitization tests pass; reader Notes-off source-only capture; full row/reader rendering audit pending. |
| A17 | Partial / external blocker | Writer term/context/notes-off tests pass; reader nested Notes-off/source-only; narrow-window popover and user live-sample reading pending; phase-5 budget spent, no new live calls. |
| A18 | Partial | Service deeper-link referential-integrity tests pass; reader rendering evidence not recorded. |
| A19 | Partial | Service settings tests pass; shell settings controls and shell 12 tests/focus Settings checks pass; final per-tab persistence/palette visual evidence pending. |
| A20 | Partial / external blocker | Fake-API loopback tests cover primary success, 401/402 fallback, 500 no-fallback, missing key, both unavailable, basis/validation; live phase-5 beam 200/glyph 400; successful live fallback and explicit live chain confirmation still pending. |
| A21 | Recorded (service) | Durable ledger/limit/reset/concurrency/restart tests pass in 513-test run. |
| A22 | Partial | App source grep finds no plan-wide usage/billing claim; settings copy says Sill cannot see provider usage; final CLI/UI wording review pending. |
| A23 | Partial | Source registry real-source/label/UA tests pass; distribution inspection belongs to phase 7. |
| A24 | Recorded (service) | Safe URL/cap/redirect/timeout/control-char/private-bus/export-path tests pass. |
| A25 | Partial / live blocker | Reader key-map unit tests and labels/tooltips exist; product keyboard-only run and actual accessibility-tree evidence pending (phase-1 spike a11y is not evidence). |
| A26 | Partial / live blocker | Shell theme tests cover Ink/Paper/system; reader Blue Hour Ink/Paper/narrow/notes-off captures; shelf has reduced-motion handling; product both-theme/reduced-motion visual checks and reader/library reduced-motion behavior pending. |
| A27 | Pending (phase 7) | Clean packaging/install/removal/recovery not a phase-6 deliverable. |
| A28 | Partial | Reports, retention and diagnostics exist; phase-6 advisor ledger records commands/gaps; phase-7 final documentation/diagnostics evidence pending. |
| A29 | Recorded (service + nested) | Deterministic selection/refresh/after-look/time-away tests pass; shelf nested Refresh interaction passes. |
| A30 | Partial / live-tiers blocker | Nested memory at `30d3888`: shelf PSS median 11,478 kB (n=3), shell extra 240 kB; lifecycle 30 cycles constant actors, shell PSS -174 kB; service memory guard/shutdown/env tests pass in 513-test run; live shell/GPU and full service/reader/library/settings tiers, repeated app open/close growth, and user tier finalization pending. |
| A31 | Recorded (service) | Wallhop success, block-page-never-stored, outage and switch-off tests pass. |
| A32 | Partial | Service library Keep/All saved/search tests pass; shelf nested Keep/Library and shell captures pass; offline search/library UI full evidence pending. |
| A33 | Recorded (service) | Retention and kept-survives-clear tests pass. |
| A34 | Partial | Service slow-writer pending hold/swap/only-written and Preparing tests pass; shelf nested preparing re-read passes; actual GTK end-to-end swap/Preparing control verification pending. |
| A35 | Partial | Service unavailable-model test and reader/shelf Notes-off source-only nested captures pass; full product row/reader source-type visual audit pending. |
| A36 | Recorded (service) | Export no-credential/no-overwrite and reset tests pass. |
| A37 | Partial / external blocker | Prompt requires exact names/numbers/dates/units/quotes, attribution and uncertainty preservation; test passes; user reading of live rewritten samples pending; no new live calls. |
| A38 | Recorded (service) | Boundary tests (replaceable inference adapter, dbus_transport) and data/export stored-record tests pass in 513-test run. |

## Open concerns and gaps

1. **Live desktop rows** — A03, A04 live GNOME focus/stacking/lock, A25 keyboard/a11y, A26 both-theme/reduced motion and A02 final presentation need real-desktop/user verification; nested results are not a substitute. Live shell Eval is unavailable.
2. **Live model rows** — A17/A20/A37 remain live-gated; phase-5 two-call budget spent and no new live calls without user go-ahead.
3. **Memory tiers** — A30 has nested shelf/lifecycle figures and service guard tests, but live/GPU and full reader/library/settings/service tier measurements and user tier finalization remain.
4. **Product gaps** — A05 blocking-I/O timing, A13 full state/footer audit, A18 reader rendering, A19/A32/A34/A35 full product UI evidence remain; Settings shortcut control does not wire the GNOME extension keybinding (static `<Super><Shift>r`), and no permanent palette/contrast regression test exists.
5. **No red gate items** — contract, service, Rust workspace and all nested routes pass at code HEAD `30d3888`; remaining items are explicitly listed product gaps and external live blockers.

Gate status: **all code/test gates pass**; acceptance matrix has recorded evidence or explicit gaps/external blockers above. The user decides readiness for packaging.
