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
| A01 | Extension installs/loads and works | Nested layering 41/41 pass; product shelf + extension harness used; focus/service suites run against product binaries; disabled-lifecycle observation fixed in shelf `169032c`. | Live GNOME install row pending; final nested lifecycle rerun pending prime. Partial. |
| A02 | Live GNOME scale/font/save/restore | None. | Pending live GNOME measurement; scale 100/125/150, two fonts, restore after hard kill. Not tested. |
| A03 | Stacking | Nested layering 41/41 checks pass. | Live shell stacking pending. Partial. |
| A04 | Pointer/keyboard focus | Nested focus suite 17/17 after race fix; shell reader/library close returns to the originating Library row or closes to shelf (`07aaf64`), and Settings Esc closes back to its page/origin. | Live shell focus/row-return pending; product reader close-from-Library not yet exercised by nested focus. Partial. |
| A05 | Extended scale/fit | None. | Pending live GNOME 125/150% + scale change; no-owned live change possible here. |
| A06 | Palette/theme correctness | Blue Hour selected and committed (`77c18f0`), shell/shelf Blue Hour applied, reader shared-token recapture verified (`e193280`); candidate contrast checks above. | Live GNOME palette row pending. Partial. |
| A07 | Error/empty/offline states | Existing shell/library/settings states; nested suites cover no-service/missing settings cases. | No phase-6 dedicated capture of every historical state (no choices, expired/offline, unavailable, failure). Partial. |
| A08 | Settings state and controls | Five tabs and controls wired to `settings.get/set`; shell unit tests 12 passed; focus suite exercises Settings tab state layout. | Need fresh per-tab state/control evidence after final palette/token wiring. Partial. |
| A09 | Theme switching (Ink/Paper) | Settings/theme code and prior nested flows; candidate captures prove shell/library/settings palettes render. | Re-run explicit settings-driven switch in final theme after user pick. Partial. |
| A10 | Refresh path | Nested service suite 44/44 passes (no-service, Show, commit, stop/restart, selection/markup/commit failure/wrong profile). | Refresh-specific path and paused/idle status indicators not separately proven; no live refresh row. Partial. |
| A12 | Reader scroll position after refresh | Reader/service suites exist; service suite 44/44. | Agent B must verify ≤100px scroll preservation/return-to-top with actual reader after refresh; not yet done. Pending. |
| A13 | Offline cached reading/search | No phase-6 evidence yet. | Pending library/reader offline flow, including search and honest unavailable states. |
| A14 | Keyboard shortcuts/settings | Shell gestures/callbacks present; focus suite 17/17; shell unit tests pass. | Full row-by-row shortcut map (show/hide, library, search, settings, close, focus return) still needs acceptance evidence. Partial. |
| A15 | Filter removal/add state | Filter/remove/add controls exist in Library/settings UI and build cleanly. | Need explicit state-transition test evidence (add/remove filter, removed chip, restored rows/focus). Partial. |
| A16 | Control types/names/focus visible | GTK controls with labels and focusable widgets exist; focus suite passes nested pointer/keyboard checks. | Live accessibility tree (AT-SPI names/roles) not gathered. Partial. |
| A17 | No colour-only signals | Palette/contrast pass and control styling; candidate screenshots inspected. | Need explicit non-colour signal audit (focus rings, selected/seen/offline markers) across Library/settings/reader. Partial. |
| A18 | Text zoom/overflow | Shell settings layout previously verified at 720px; palette screenshots 1040×760. | Need final theme 1.5× text/zoom overflow captures for every tab/panel (and reader). Pending. |
| A19 | Typography/control layout at 1040×760 | 18 captures at 1040×760; settings card/panel layout verified earlier; shell tests 12 pass. | Recapture reader pane with shared tokens; audit final theme control geometry. Partial. |
| A25 | Real GNOME scale + AT-SPI | None. | Pending live desktop measurement; cannot touch user's live GNOME from this worker. |
| A26 | Live keyboard-only navigation | Nested focus 17/17 only. | Pending live GNOME keyboard-only row. |
| A30 | Memory guard | `shelf/out/sill-memory.json` 3/3 checks; service 463 tests recorded at baseline. | Service-side evidence in Agent A/service report; live GNOME memory guard not run here. Partial. |
| A32 | Product harness and nested suites | `shelf/tests/run.sh` drives product `app/shelf` + `extension/`; layering 41/41, service 44/44, focus 17/17, memory 3/3; disabled-lifecycle observation fixed at `169032c`. | Rerun all suites clean at final HEAD (prime); live row pending. Partial. |
| A34 | Permanent tests for fixes | Shell 12 tests; focus suite 17; log race fix has no dedicated new unit test but focus suite repeatedly exercises it. | Add/confirm permanent regression coverage for palette/contrast/state transitions where applicable; palette capture method is temporary and not a committed test. Gap. |
| A35 | Launch without extra env | Nested runs launch without extra env via harness; shell tests 12 pass. | Live GNOME launch row pending. Partial. |

Rows not directly evidenced here (for example privacy/read/marks/service-only rows owned by reader/service) are listed in their reports; this report makes no claim on them.

## Open defects and concerns

- **Lifecycle artifact fixed, rerun pending:** the disabled-extension observation was fixed in `169032c`; final artifact must be regenerated clean at final HEAD.
- **Reader recapture complete:** Blue Hour Ink/Paper reader evidence is in the reader section below (`e193280`); the earlier candidate reader PNGs under `shelf/out/palette-app/` are pre-fix and retained only for comparison.
- **Blue Hour selected:** committed at `77c18f0`; no further candidate pick is pending.
- **Live GNOME rows pending:** A02, A05, A25, A26 and live versions of A01/A03/A04/A13/A14/A15/A16/A17/A18/A19/A30/A32/A35 require a real GNOME session/coordinated user run; this worker did not load or alter the user's live session.
- **Shortcut map gap:** the Settings `shortcut` control stores the service setting via `settings.set`, but the GNOME Shell extension keybinding is still the static schema default `<Super><Shift>r`; wiring the setting to the extension keybinding is a cross-component gap for prime.
- **Palette regression test gap:** Blue Hour is pinned in `app/shell/src/theme.rs` and `app/shell` tests check token consistency, but there is no permanent contrast/palette regression test (A34).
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
| A02 | Reader portion nested PASS; row full/live-gated | Blue Hour Ink/Paper reader captures above use shared tokens; full A02 still includes shelf/fonts/licenses and live GNOME scale evidence owned by Agent B. |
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
