# Phase 6 — Agent B desktop lead report (in progress)

Status as of 2026-12-19 18:05 UTC: Blue Hour is the selected palette (`77c18f0`), reader shared-token recapture and evidence landed at `e193280`, shelf Blue Hour and disabled-lifecycle fix landed at `169032c`, and shell reader/library/settings close routing landed at `07aaf64` and `b73467e`. Slice 1 remains `187cac01895baa304b6f3a55e72286fa94b27a45`. Live GNOME rows have not been run. Final clean-HEAD nested suite rerun is pending prime.

## Scope and owners

Agent B covers the shell/desktop surface with reader and shelf: `app/shell/**`, shell activation/library integration, `extension/**`, `app/shelf/src/{main.rs,ipc.rs,log.rs}`, `shelf/dev/**`, `shelf/tests/{run.sh,layering.js,lifecycle.js,focus.js,*.sh}`. UI state in `app/shelf/src/ui.rs` belongs to shelf; reader prose/view belongs to reader. `app/reader/**` and `app/shelf/src/ui.rs` had uncommitted WIP while this report was written; no other worker's WIP was staged by this slice.

## Checks run and results

| Check | Result | Notes |
| --- | --- | --- |
| `cargo test -p sill-shell --quiet` | 12 passed, 0 failed (17:23) | After restoring `app/shell/src/theme.rs`. |
| `bash shelf/tests/run.sh sill focus` after `187cac0` | 17/17 PASS, run twice (17:23) | Product `app/shelf` + nested headless shell; no intermittent failure in either post-fix run. |
| `cargo build -p sill-shelf -p sill-shell -q` | exit 0 (17:20) | Confirms restored shell theme and shelf build together. |
| Phase 6 start baseline (recorded in `report/phase-6/integration.md`) | Service 463 OK; contract 158 cases exit 0; cargo check workspace clean at `817afce` | Baseline from coordinator integration, not re-run here. |
| Nested baseline at 16:00–16:02 (recorded in integration) | layering 40 checks, service 44, lifecycle 18 checks + 2 observations, focus 17, memory | Baseline before this slice. |
| Current `shelf/out` JSON at report time | layering 41/41 checks pass; service 44/44; focus 17/17; memory 3/3; lifecycle 19 checks + 1 failing observation | See **Open defects and concerns** for lifecycle failure. |

## Defects found and fixed

1. **Focus-suite flake (fixed, `187cac0`).**
   - Failure: intermittent `TypeError: can't access property "settings", layout is undefined` at `shelf/tests/focus.js:201` because the Settings layout was `undefined`.
   - Cause: `app/shelf/src/log.rs` wrote an event with `serde_json::to_writer(&mut *file, &event)` and then wrote/flushed the newline in separate operations. `shelf/dev/prelude.js:clientLog()` parsed the whole log and returned `[]` on any parse error, so a concurrent read landing inside that write window silently yielded an empty event list.
   - Fix: serialize into a `Vec`, append `\n`, and make one append write in `app/shelf/src/log.rs`; in `shelf/dev/prelude.js:clientLog()` skip only a partial trailing line and still throw on interior malformed lines.
   - Verification: `cargo test -p sill-shell --quiet` 12 passed; focus suite twice 17/17 after commit.
   - Commit: `187cac01895baa304b6f3a55e72286fa94b27a45` (`Shelf: make test event log reads race-safe`).

2. **Reader palette token gap (fixed, reader `da12a6e`; verified `e193280`).**
   - During nested captures the reader pane kept fixed old grounds (`#121418` / `#f4efe6`) while shell, Library and Settings reflected candidate palettes.
   - Observed locations: `app/reader/src/view.rs` hardcoded reader palettes (around lines 1904–1924 at time of report).
   - Agreed with coordinator 144660: do not mirror the palette in shell only; reader owns the shared token/current-palette fix. Reader 190983 replaced the hardcoded palette hex with shared tokens (`da12a6e`) and recaptured Blue Hour Ink/Paper after `77c18f0` (`e193280`).

3. **Lifecycle observation failure (fixed, shelf `169032c`; rerun pending prime).**
   - `shelf/out/sill-lifecycle.json` had one false entry: observation `with the extension disabled the product shelf is not a running application` (`pass: false`, detail `null`). The other 19 checks pass, including enable/disable, lock/unlock, crash restart and desktop-layer/focus assertions.
   - Fixed in `169032c`; regenerate the lifecycle artifact at final HEAD.

4. **Reader WIP compile break (transient).**
   - Reader WIP briefly broke the shared build (missing term API and duplicate `title` field in `app/reader/src/view.rs`); reader repaired it before capture runs. No shell/extension change was needed.

5. **Shell reader/Library close semantics (fixed, `07aaf64`; Settings Esc follow-up `b73467e`).**
   - Reader opened from Library previously closed the whole application; it now returns to Library with focus on the originating row. Reader opened from the shelf still closes the window so focus returns to the shelf. Library opened from reader closes back to reader; Settings closes back to its page and closes the window only when nothing is beneath it.
6. **Blue Hour palette applied (fixed, `77c18f0`).**
   - `design/sill-design/tokens/{tokens.css,tokens.json}` and `app/shell/src/theme.rs` now carry Blue Hour; shelf follows at `169032c`.

## Colour pass — Blue Hour selected and landed

Three palettes were rendered through the real shell and reader host using temporary `app/shell/src/theme.rs` values, with the temporary theme file restored afterwards (original sha256 `d641622ae6317a54a21fb217996eb6503881042b0043672e294ce99089185223`). Blue Hour was then selected and committed at `77c18f0`; `theme.rs`, `tokens.css` and `tokens.json` now carry Blue Hour.

- Candidate source values:

| Palette | Ground ink / paper | Text mk / pp | Muted mk / pp | Line strong mk / pp | Note mk / pp | Signal mk / pp |
| --- | --- | --- | --- | --- | --- | --- |
| Warm Ember | `#17120e` / `#f5ebdb` | `#f3ede3` / `#241a12` | `#bbae9d` / `#5f4f3d` | `#9a8c7c` / `#8d7a60` | `#8be0c9` / `#095d50` | `#ff9d6c` / `#b24118` |
| Blue Hour | `#0d131d` / `#edf2ef` | `#eef3f8` / `#15211f` | `#adb8c6` / `#4b5c57` | `#829ab3` / `#77847d` | `#86dfdb` / `#075b56` | `#ff9d6a` / `#b34018` |
| Orchard | `#101811` / `#f1f0df` | `#eff3ea` / `#182115` | `#b0bda9` / `#4f5e48` | `#82a08b` / `#7c8368` | `#90e0b4` / `#085d48` | `#ff976a` / `#b14119` |

- Derived shell paper sunken/shadow values were checked; Orchard paper needed a lighter sunken surface to keep muted text legible on fields. Proposed Orchard paper sunken `#eae9d8`: muted 5.66, line_strong 3.23, text 13.53, note 6.42. Original `#e6e5d0` failed muted on sunken (5.45 < 5.6).
- Contrast results (WCAG ratio, minimum text/muted on the worst surface checked): Warm ink text 11.8 / muted 6.32 / line_strong 4.28 / note 8.9; Warm paper text 12.47 / muted 5.75 / line_strong 3.02 / note 5.7; Blue ink 11.14 / 6.19 / 4.57 / 8.05; Blue paper 13.29 / 5.68 / 3.13 / 6.39; Orchard ink 11.02 / 6.31 / 4.48 / 7.97; Orchard paper with adjusted sunken 13.53 / 5.66 / 3.23 / 6.42. Signal/on ratios were checked for each pair (roughly 5.7–9.3).
- Palette choice: the user selected **Blue Hour**; `design/sill-design/tokens/tokens.css` and `tokens.json` plus `app/shell/src/theme.rs` were updated and committed at `77c18f0` (Ink ground `#0d131d`, Paper ground `#edf2ef`).
- Captures: 6 candidates/schemes × 3 views = 18 PNGs under ignored `shelf/out/palette-app/` (candidate captures retained for comparison):
  - `warm-ember-{ink,paper}-{01-reader-opened,03-library,04-settings}.png`
  - `blue-hour-{ink,paper}-{01-reader-opened,03-library,04-settings}.png`
  - `orchard-{ink,paper}-{01-reader-opened,03-library,04-settings}.png`
- All were captured at 1920×1200 and cropped to the application window bounds `(440, 236, 1480, 996)` = 1040×760. Ground checks: Warm Ink `(23,18,14)`, Warm Paper `(245,235,219)`, Blue Ink `(13,19,29)`, Blue Paper `(237,242,239)`, Orchard Ink `(16,24,17)`, Orchard Paper `(241,240,223)`.
- Reader-area screenshots in that candidate set show the old pre-`77c18f0` reader ground; use the reader Blue Hour recapture evidence below (`e193280`) for the selected palette. Shell/library/settings captures demonstrate surfaces, controls, focus and contrast.
- These PNGs are ignored build/output artifacts, not committed; they can be regenerated with the nested focus harness (`bash shelf/tests/run.sh sill focus`) and temporary candidate theme values.
- Blue Hour is committed in shell and shelf (`77c18f0`, `169032c`); reader consumes the shared tokens through `app/reader/src/tokens.rs`.

## Acceptance matrix — Agent B rows/evidence so far

Full rows are in `plan/ACCEPTANCE.md`; this table records only evidence gathered for this report and honest gaps. Rows owned/certified by reader, service or advisor are not claimed here.

| Row | Area | Evidence gathered so far | Gaps / status |
| --- | --- | --- | --- |
| A01 | Shelf route chosen by the user; Rust reader, library and settings; Python service | Nested harness drives the product `app/shelf` + `extension/`; latest recorded suite results: layering 40/40, service 55/55, focus 17/17, memory 3/3 against product binaries; disabled-lifecycle observation fixed in shelf `169032c`. | Real-desktop layering and install route pending; final clean suite rerun pending prime. Partial. |
| A02 | Approved shelf, tokens, type, Ink/Paper, edge, fonts/licenses | Blue Hour selected and committed (`77c18f0`); shell/shelf Blue Hour applied; reader shared-token recaptures verified (`e193280`); 18 candidate captures at 1040×760 and contrast calculations above. | Live GNOME presentation still to confirm; final recapture/advisor review pending. Partial/nested-only. |
| A03 | Above wallpaper, below ordinary windows, primary work area, all workspaces, not lock screen | Nested layering 40/40 checks pass. | Explicit live GNOME stacking/work-area/lock-unlock check pending. Partial. |
| A04 | No focus stealing, notifications, sounds or badges | Nested focus 17/17 after race fix; shell reader/library close returns to the originating Library row or closes to shelf (`07aaf64`), and Settings Esc closes back to its page/origin (`b73467e`); nested focus/service checks show no focus stealing. | Live GNOME focus check pending; product reader close-from-Library not yet exercised by nested focus. Partial. |
| A05 | Ordinary reader, library and settings windows, responsive during I/O | No measured blocking-I/O timing evidence for the native product windows in this report. | Pending product-window blocking-I/O timing for reader/library/settings. Gap. |
| A06 | One stored disclosure; source and AI text correctly labelled | Reader source/AI labels and source-only Notes-off capture verified (`e193280`); service provenance tests pass in the 502-test run (Agent A). | Interactive product provenance/UI evidence and live sample reading pending. Partial/nested-only. |
| A07 | Scoped More and Less, confirmation and Undo | Shelf service route 55/55 covers More-chip selection and feedback chooser/Noted confirmation. | Less/Undo round trip and product UI persistence not separately exercised here. Partial. |
| A08 | Hide and Undo without a topic penalty; hidden never return | Shelf service route includes Hide; service hidden-never-returns test passes (`test_agent_a_ext.RefreshAndHiddenTests.test_hidden_article_never_returns_to_a_new_selection`). | Hide/Undo UI round trip not separately exercised. Partial. |
| A09 | Seen and new markers, mild read-completion, no outside tracking | No fresh phase-6 UI marker/read-completion capture in this report; app source grep found no outside-tracking network client (plan record). | Shelf/library seen-marker/read-completion UI evidence pending. Gap/partial. |
| A10 | Refresh on shelf, prefers unseen saved articles, excludes recent | Shelf service route 55/55 covers Refresh/`shelf.different` and held/commit paths; zero-model-call unseen-first rotation is covered by Agent A selector tests (plan record). | Explicit Refresh button/key and unseen-first UI evidence not separately captured here. Partial. |
| A12 | Ready selection waits; only the shelf commits; reader keeps its selection | Shelf service route 55/55 covers held pending selection, Show it commit, commit-failure hold and reader handoff. | Reader navigation across a live selection swap not exercised. Partial. |
| A13 | Every designed state, one footer line in designed order | Existing shell/library/settings states; nested suites cover no-service/missing-settings; reader state code/tests. | Dedicated phase-6 capture of every designed state/footer order and reader refresh scroll preservation (≤100px/return-to-top) not run. Partial. |
| A14 | Offline cold restart keeps selection, summaries and article text | Agent A offline cold-restart service tests pass (plan record). | Product UI cold restart with no network/model CLI, including cached library/reader search, not run here. Gap. |
| A15 | Accurate retrieval states, source-access eligibility, truthful boundaries | Reader provenance/access-state logic exists and is covered by reader tests; service access-state tests pass in Agent A. | Full/partial/unavailable visual capture and live provenance run pending. Partial/code+tests. |
| A16 | No generated text in place of source; untrusted source HTML | Reader source-only Notes-off capture verified (`e193280`); service sanitization/injection tests pass (Agent A). | Live sample reading and product interaction provenance not run. Partial/nested-only. |
| A17 | Context points, term notes, narrow popovers, Notes off | Reader Notes-off capture has no AI context/note regions (`e193280`); term/context unit tests pass. | Interactive narrow term-popover check and user live sample reading not run. Partial/nested-only. |
| A18 | Go-deeper links | Deeper-link rendering logic/tests exist; service deeper-link resolution test passes (plan record). | No fresh visual capture of deeper links in this slice. Partial/code+tests. |
| A19 | Settings tabs and controls, brief defaults, persist and take effect | Five tabs/controls wired to `settings.get/set`; shell 12 unit tests pass; focus suite exercises Settings layout; topic add/remove controls exist. | Fresh per-tab state/control evidence after final Blue Hour wiring and explicit add/remove topic state-transition test (removed chip/restored rows/focus) pending. Partial. |
| A25 | Full key map, visible focus, target sizes | Shell/reader key-map tests and accessible labels exist; nested focus 17/17; palette contrast checks. | Live GNOME scale 100/125/150, two fonts, AT-SPI tree, full keyboard-only shortcut map, non-colour signal audit and final-theme 1.5× zoom/overflow captures pending. Partial. |
| A26 | System appearance, reader override, reduced motion | Blue Hour Ink/Paper reader captures and candidate shell/library/settings captures; shell theme tests cover Ink/Paper/system scheme; shelf reduced-motion code exists. | Explicit settings-driven theme switch in final theme and reduced-motion checks under live GTK settings not run. Partial. |
| A30 | Processes within memory tiers/guard; no growth or orphans | Nested `shelf/out/sill-memory.json` 3/3; shelf PSS median 12,396 kB; shell delta median 241 kB; lifecycle actor counts constant over 30 cycles (plan record). | Service-side evidence in Agent A report; live GNOME memory guard and full reader/library/settings tier measurements pending. Partial. |
| A32 | Keep toggle; Library Kept/All saved; offline local search | Shell library implements Kept/All saved/local offline search; shell 12 tests pass; reader Keep toggle serialized (`e9ab5db`) and checked state renders. | Product Library/Kept/All/search/offline UI interaction evidence and live shell/library run pending. Partial. |
| A34 | Scheduled selection swaps only once written; Preparing rows | Shelf service route 55/55 covers held pending selection/Show it/commit-failure hold and golden shelf states; Agent A slow-writer swap tests pass. | End-to-end GTK Preparing rows and scheduled-update swap not separately called out in this report. Partial. |
| A35 | Without AI text, source-only rows and reader | Reader Notes-off capture shows source text in source type styles with no AI labels/regions (`e193280`); service no-AI tests pass in Agent A. | Live reading and product row source-only evidence pending. Partial/nested-only. |

Cross-cutting verification (not acceptance rows; test tooling and launch details are reported here rather than using unrelated canonical IDs):

- The nested harness `shelf/tests/run.sh` drives the product `app/shelf` + `extension/`; recorded results are layering 40/40, service 55/55, focus 17/17, memory 3/3, with the disabled lifecycle observation fixed at `169032c`; a clean rerun on final HEAD is pending prime.
- Shell unit tests: 12 passed; `cargo fmt`/`git diff --check` clean at each slice. Palette capture is a temporary verification method; no permanent contrast/palette regression test is committed yet.
- Nested runs launch the product binaries without extra environment; live GNOME launch/install/removal remain pending under A01/A27.
- The earlier draft used draft-only IDs for A34 "permanent tests", A32 "product harness", A35 "launch without extra env", A05 "scale/fit", A06 "palette", A14 "keyboard" and others. Those labels are removed; every row above now matches `plan/ACCEPTANCE.md`.

Rows not directly evidenced here (for example privacy/read/marks/service-only rows owned by reader/service) are listed in their reports; this report makes no claim on them.

## Open defects and concerns

- **Lifecycle artifact fixed, rerun pending:** the disabled-extension observation was fixed in `169032c`; final artifact must be regenerated clean at final HEAD.
- **Reader recapture complete:** Blue Hour Ink/Paper reader evidence is in the reader section below (`e193280`); the earlier candidate reader PNGs under `shelf/out/palette-app/` are pre-fix and retained only for comparison.
- **Blue Hour selected:** committed at `77c18f0`; no further candidate pick is pending.
- **Live GNOME rows pending:** explicit live checks for A01 (route/layering), A02/A26 (palette/system appearance), A03 (stacking/work area/lock-unlock), A04 (focus), A25 (keyboard/scale/AT-SPI), A30 (memory guard) and live versions of A06–A10/A12–A19/A32/A34/A35 require a real GNOME session/coordinated user run; this worker did not load or alter the user's live session. Product-level A05 blocking-I/O timing, A14 offline cold restart and A32 Library/search offline checks also remain pending.
- **Shortcut map gap:** the Settings `shortcut` control stores the service setting via `settings.set`, but the GNOME Shell extension keybinding is still the static schema default `<Super><Shift>r`; wiring the setting to the extension keybinding is a cross-component gap for prime.
- **Palette regression test gap (cross-cutting test gap; not canonical A34):** Blue Hour is pinned in `app/shell/src/theme.rs` and `app/shell` tests check token consistency, but there is no permanent contrast/palette regression test.
- **Final nested suite rerun pending after final HEAD:** must run layering/lifecycle/service/focus/memory on final HEAD; prime owns the final gate run.
- **Other workers' WIP:** at report time `app/reader/src/{prose.rs,view.rs}` and `app/shelf/src/ui.rs` were modified and uncommitted by their owners. They are deliberately not staged in this slice. `.sill-cohort/` is untracked scratch state, not app content.
- **Process cleanup:** stopped idle eval worker PID 302693 (`__omp_worker_js_eval_process`) at 17:24 at coordinator request; it was owned by this shell process and had no active test command attached.

## Artifacts and reproduction

- Shell commits: `187cac01895baa304b6f3a55e72286fa94b27a45` (phase-5 slice: `app/shelf/src/log.rs`, `shelf/dev/prelude.js`), `77c18f0` (Blue Hour palette), `07aaf64` (reader/library close routing), and `b73467e` (Settings Esc close routing; `app/shell/src/{app,window,settings}.rs`).
- Report path: `report/phase-6/b-desktop.md` (this file).
- Palette captures: ignored `shelf/out/palette-app/` — 18 PNGs, 1040×760 as described above.
- Current suite outputs: `shelf/out/sill-{layering,service,focus,memory,lifecycle}.json` and `shelf/out/sill-focus-*.png` (nested harness artifacts, not committed).
- Focus verification after fix: `bash shelf/tests/run.sh sill focus` → 17/17 PASS twice; `cargo test -p sill-shell --quiet` → 12 passed.
- Baseline integration reference: `report/phase-6/integration.md`; Agent A service evidence: `report/phase-6/a-service.md`.

## Reader worker (190983) — Blue Hour and lifecycle evidence

Status as of 2026-12-19 17:55 UTC. Reader paths landed at `da12a6e` (shared design tokens in reader typography/palette and compact header), `dbd20c2` (lifecycle cleanup/focus hook), `e9ab5db` (reusable embedded page after close and serialized Keep toggles). Blue Hour tokens landed in `77c18f0`; reader embeds `design/sill-design/tokens/tokens.css` through `app/reader/src/tokens.rs`, so no reader-specific colour constants remain.

### Checks after last reader edit

| Check | Result |
| --- | --- |
| `cargo test -p sill-reader -p sill-shell -q` after `da12a6e` | reader 26 unit + 4 CLI pass; shell 12 pass |
| `cargo test -p sill-reader -p sill-shell -q` after `dbd20c2` and `e9ab5db` | reader 26 unit + 4 CLI pass; shell 12 pass |
| `cargo fmt --check` and `git diff --check` after `da12a6e`/`e9ab5db` | clean |
| `cargo build -p sill-reader` in isolated harness after Blue Hour `77c18f0` | exit 0 |
| Isolated reader harness capture (`/tmp/reader-phase6`, private bus/broadway :14, service dev-r6, fixture `a_fixture0000`) | Ink, Paper, narrow Paper and notes-off Ink captures below |

### Blue Hour reader captures (isolated harness, not live GNOME)

- `/tmp/reader-phase6/bluehour-ink.png` (1100×770): dominant pixels ground `#0D131D` (629,016), note-soft `#103A3A` (58,043), plate `#162230` (38,765), text `#EEF3F8`; confirms Blue Hour Ink through the reader's shared-token stylesheet.
- `/tmp/reader-phase6/bluehour-paper.png` (1100×770): ground `#EDF2EF` (483,500), note-soft `#D2EFEE` (58,034), plate `#F8FBF7` (42,457), text `#15211F`; confirms Blue Hour Paper.
- `/tmp/reader-phase6/bluehour-paper-narrow.png` (380×720): right edge is ground `#EDF2EF` at x=375 with no clipping strip; compact header layout renders at narrow width.
- `/tmp/reader-phase6/bluehour-ink-notes-off.png`: Notes off leaves only ground/plate/text plus the checked Keep wash (`#103A3A`, 878 px in the header toggle bounding box x360–391,y31–64); no AI note or context regions are rendered, so reader shows source text only.
- Harness commands: `source /tmp/reader-phase6/env && python3 /tmp/reader-phase6/call.py appearance {ink|paper}`, `call.py notes {on|off}`, `/tmp/reader-phase6/restart_reader.sh a_fixture0000`, `node /tmp/reader-phase6/shot.mjs http://127.0.0.1:18155/ <png> <w> <h>`.

### Reader-owned defects fixed

1. **Reader lifecycle cleanup and focus return (`dbd20c2`).** Reader now has idempotent `dispose()`/`shutdown()`, removes its stylesheet and display dark-mode handler, clears timers/popovers/menus and invalidates in-flight generations; `ReaderPage::focus()` restores focus into the page; shell forwards `focus()` through `ReaderHost`.
2. **Embedded reader reuse regression caught and fixed (`e9ab5db`).** `dbd20c2` made Esc close permanently set `closed`, which would disable a shell-owned page when reopened, and the header close button bypassed `close_now`. `e9ab5db` keeps permanent disposal in `shutdown()`, uses a once-per-close `closing` guard reset by `open()`, routes Esc and the close button through `close_now()`, cancels in-flight loads on Back, and serializes rapid Keep toggles so stale responses cannot roll back newer state.
3. **Reader token gap (fixed by `da12a6e`; Blue Hour verified by `77c18f0` captures above).** Reader typography/palette/term backgrounds now come from the shared design tokens; no reader-side hex palette remains.

### Reader row status (honest)

| Row | Status | Evidence / remaining gap |
| --- | --- | --- |
| A02 | Reader portion nested PASS; row full/live-gated | Blue Hour Ink/Paper reader captures above use shared tokens; full A02 still includes shelf/fonts/licenses and live GNOME palette/presentation evidence owned by Agent B (live scale/target-size evidence is A25). |
| A05 | Gap (not claimed) | Narrow 380×720 reader capture proves layout only; no blocking-I/O responsiveness timing measurement was run. |
| A06 | Partial / nested-only | Reader source/AI labels and source-only Notes-off capture verified; no live interactive provenance run. |
| A07 / A08 / A09 | Not claimed by reader | Shell/library/settings ownership; reader has no new phase-6 interaction evidence. |
| A13 | Partial / code+tests only | Reader designed states render in code and unit tests; no fresh all-state/footer-order visual run in this slice. |
| A15 | Partial / code+tests only | Provenance and full/partial/unavailable reader UI exists and is covered by reader logic tests; no new partial/unavailable visual capture in this slice. |
| A16 | Partial / nested-only | Source-only Notes-off capture and reader source/AI separation tests pass; no live sample reading run. |
| A17 | Partial / nested-only | Notes-off capture has no AI context/note regions; term-note and context tests pass; narrow term-popover click was not exercised interactively. Live sample reading was not run (budget spent). |
| A18 | Partial / code+tests only | Deeper-link rendering logic/tests exist; no fresh visual capture of deeper links in this slice. |
| A19 | Not claimed by reader | Settings tabs/controls owned by shell. |
| A25 | Partial / nested-only | Reader key-map tests, focus-visible token ring and accessible labels exist; no product keyboard-only/AT-SPI tree run. |
| A26 | Reader portion nested PASS; live/reduced-motion partial | Ink and Paper reader captures after settings switch; system-appearance code path is unit-tested; reduced motion under live GTK settings not run in reader. |
| A32 | Partial / nested-only | Keep toggle serialized (`e9ab5db`) and checked state renders; no live shell/library/search UI run. |
| A35 | Reader portion nested PASS | Notes-off capture shows only source text in source type styles with no AI note/context regions; service no-AI tests pass in Agent A report; live reading not run. |

### Open / gated

- Integrated shell open/close/focus return after `e9ab5db` is implemented in shell `07aaf64` (reader close returns to Library on the originating row or closes to shelf; Settings Esc closes back to its page/origin); product-window nested exercise remains pending.
- Live GNOME rows, live sample reading, narrow popover interaction and product AT-SPI tree were not run by this worker.
- Reader commit list: `da12a6e`, `dbd20c2`, `e9ab5db`. Blue Hour token commit: `77c18f0`.

## Shelf worker — Blue Hour recapture and service-route result

Evidence at commit `edf9eeaf4261b3c53dd9048a6fef1bd4dd8e538d` (2026-12-19), all in the isolated headless GNOME shell (`shelf/dev/nested.sh`); no live GNOME session was loaded or changed.

| Check | Result | Evidence |
| --- | --- | --- |
| `bash shelf/tests/run.sh sill service` | **55/55 PASS** | `shelf/out/sill-service.json`; fresh Blue Hour captures `shelf/out/sill-service-01-selection.png`, `-02-held.png`, `-03-stopped.png`, `-04-markup-as-text.png`, `-05-3-rows.png`, `-05-8-rows.png`, `-06-feedback.png`. Covers no-service/no-autostart, real selection and disclosure, feedback chooser and Noted confirmation, Keep/Kept, Hide, Refresh/`shelf.different`, all golden shelf states, other-client keep/unkeep, held pending selection, Show it commit, reader handoff, service stop/restart, malformed/refused documents, 3/8-row selections, commit failure hold, wrong-profile refusal. |
| `bash shelf/tests/run.sh sill focus` | **17/17 PASS** | Fresh Blue Hour captures `shelf/out/sill-focus-01-reader-opened.png`, `-03-library.png`, `-04-settings.png`. |
| `bash shelf/tests/run.sh sill layering` | **40/40 PASS** | Fresh Blue Hour captures `shelf/out/sill-01-window-over-shelf.png` through `-07-*.png`; wallpaper-below/windows-above, pointer and keyboard focus, workspaces, overview, maximized/fullscreen, wallpaper change. |
| `cargo build --manifest-path app/Cargo.toml --offline -p sill-shelf` | exit 0 | Builds the product shelf binary used by the service/focus/layering routes. |
| `python3 -m py_compile service/spike/replay.py` and `git diff --check` | exit 0 | Fixture syntax and whitespace check. |

Blue Hour palette is the committed shelf/theme palette (`169032c`, shared tokens `77c18f0`); fresh Paper captures show ground `#EDF2EF` and plate `#F8FBF7`; Ink captures show plate `#162230` composited over the harness wallpaper (for example `#182637` in the shelf region). Nested-only evidence; live GNOME rows remain gated as noted above.

Shelf fixture/test fixes at `edf9eeaf42`: `app/shelf/src/ui.rs` now includes `rowTags` in `shelf-shown`; `service/spike/replay.py` loads `feedback.json` vectors and clears `article.set` overrides on explicit `spike.state` changes and `shelf.different`; `shelf/tests/service.js` clicks a contract-covered More chip (`Fixture subject`/`Fixture topic`), asserts the `Fixture Source` chip is present without clicking it, and keeps the 55-check route green without weakening checks.
