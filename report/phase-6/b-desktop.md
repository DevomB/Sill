# Phase 6 — Agent B desktop lead report (in progress)

Status as of 2026-12-19 17:27 UTC: slice 1 landed at `187cac01895baa304b6f3a55e72286fa94b27a45`. Palette captures are complete for shell/library/settings; reader token wiring and recapture are pending reader. Live GNOME rows have not been run. This report is committed separately after the code commit.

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

2. **Reader palette token gap (open, reader).**
   - During nested captures the reader pane kept fixed old grounds (`#121418` / `#f4efe6`) while shell, Library and Settings reflected candidate palettes.
   - Observed locations: `app/reader/src/view.rs` hardcoded reader palettes (around lines 1904–1924 at time of report).
   - Agreed with coordinator 144660: do not mirror the palette in shell only; reader owns the shared token/current-palette fix. Reader 190983 reports replacing the hardcoded palette hex and will ping for recapture. Reader reader-area palette screenshots are therefore pending.

3. **Lifecycle observation failure (open, shelf lifecycle owner).**
   - `shelf/out/sill-lifecycle.json` currently has one false entry: observation `with the extension disabled the product shelf is not a running application` (`pass: false`, detail `null`). The other 19 checks pass, including enable/disable, lock/unlock, crash restart and desktop-layer/focus assertions.
   - Not fixed in this slice; reported so the final gate does not treat the lifecycle artifact as fully green.

4. **Reader WIP compile break (transient).**
   - Reader WIP briefly broke the shared build (missing term API and duplicate `title` field in `app/reader/src/view.rs`); reader repaired it before capture runs. No shell/extension change was needed.

## Colour pass — candidates captured, user pick pending

Three palettes were rendered through the real shell and reader host using temporary `app/shell/src/theme.rs` values, with the temporary theme file restored afterwards (original sha256 `d641622ae6317a54a21fb217996eb6503881042b0043672e294ce99089185223`; `git diff app/shell/src/theme.rs` clean). No palette choice or token change is committed; `theme.rs` remains on the current palette until the user picks.

- Candidate source values:

| Palette | Ground ink / paper | Text mk / pp | Muted mk / pp | Line strong mk / pp | Note mk / pp | Signal mk / pp |
| --- | --- | --- | --- | --- | --- | --- |
| Warm Ember | `#17120e` / `#f5ebdb` | `#f3ede3` / `#241a12` | `#bbae9d` / `#5f4f3d` | `#9a8c7c` / `#8d7a60` | `#8be0c9` / `#095d50` | `#ff9d6c` / `#b24118` |
| Blue Hour | `#0d131d` / `#edf2ef` | `#eef3f8` / `#15211f` | `#adb8c6` / `#4b5c57` | `#829ab3` / `#77847d` | `#86dfdb` / `#075b56` | `#ff9d6a` / `#b34018` |
| Orchard | `#101811` / `#f1f0df` | `#eff3ea` / `#182115` | `#b0bda9` / `#4f5e48` | `#82a08b` / `#7c8368` | `#90e0b4` / `#085d48` | `#ff976a` / `#b14119` |

- Derived shell paper sunken/shadow values were checked; Orchard paper needed a lighter sunken surface to keep muted text legible on fields. Proposed Orchard paper sunken `#eae9d8`: muted 5.66, line_strong 3.23, text 13.53, note 6.42. Original `#e6e5d0` failed muted on sunken (5.45 < 5.6).
- Contrast results (WCAG ratio, minimum text/muted on the worst surface checked): Warm ink text 11.8 / muted 6.32 / line_strong 4.28 / note 8.9; Warm paper text 12.47 / muted 5.75 / line_strong 3.02 / note 5.7; Blue ink 11.14 / 6.19 / 4.57 / 8.05; Blue paper 13.29 / 5.68 / 3.13 / 6.39; Orchard ink 11.02 / 6.31 / 4.48 / 7.97; Orchard paper with adjusted sunken 13.53 / 5.66 / 3.23 / 6.42. Signal/on ratios were checked for each pair (roughly 5.7–9.3).
- Captures: 6 palettes/schemes × 3 views = 18 PNGs under ignored `shelf/out/palette-app/`:
  - `warm-ember-{ink,paper}-{01-reader-opened,03-library,04-settings}.png`
  - `blue-hour-{ink,paper}-{01-reader-opened,03-library,04-settings}.png`
  - `orchard-{ink,paper}-{01-reader-opened,03-library,04-settings}.png`
- All were captured at 1920×1200 and cropped to the application window bounds `(440, 236, 1480, 996)` = 1040×760. Ground checks: Warm Ink `(23,18,14)`, Warm Paper `(245,235,219)`, Blue Ink `(13,19,29)`, Blue Paper `(237,242,239)`, Orchard Ink `(16,24,17)`, Orchard Paper `(241,240,223)`.
- Reader-area screenshots currently show the old reader ground, so they are **not** valid evidence of the unified palette until reader's shared-token fix lands and the six reader captures are repeated. Shell/library/settings captures demonstrate candidate surfaces, controls, focus and contrast.
- These PNGs are ignored build/output artifacts, not committed; they can be regenerated with the nested focus harness (`bash shelf/tests/run.sh sill focus`) and temporary candidate theme values.
- User choice of palette is pending; no visual colours changed in committed shell code.

## Acceptance matrix — Agent B rows/evidence so far

Full rows are in `plan/ACCEPTANCE.md`; this table records only evidence gathered for this report and honest gaps. Rows owned/certified by reader, service or advisor are not claimed here.

| Row | Area | Evidence gathered so far | Gaps / status |
| --- | --- | --- | --- |
| A01 | Extension installs/loads and works | Nested layering 41/41 pass; product shelf + extension harness used; focus/service suites run against product binaries. | Live GNOME install row pending; lifecycle disabled-observation failure open. Partial. |
| A02 | Live GNOME scale/font/save/restore | None. | Pending live GNOME measurement; scale 100/125/150, two fonts, restore after hard kill. Not tested. |
| A03 | Stacking | Nested layering 41/41 checks pass. | Live shell stacking pending. Partial. |
| A04 | Pointer/keyboard focus | Nested focus suite 17/17 after race fix. | Live shell focus/row-return pending. Partial. |
| A05 | Extended scale/fit | None. | Pending live GNOME 125/150% + scale change; no-owned live change possible here. |
| A06 | Palette/theme correctness | Candidate palette captures and contrast checks above; settings Ink/Paper controls wired in shell. | Reader shared-token wiring + recapture pending; user palette pick pending; no final-theme visual proof yet. Partial. |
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
| A32 | Product harness and nested suites | `shelf/tests/run.sh` drives product `app/shelf` + `extension/`; layering 41/41, service 44/44, focus 17/17, memory 3/3. | Current lifecycle observation false; rerun all suites clean at final HEAD; live row pending. Partial. |
| A34 | Permanent tests for fixes | Shell 12 tests; focus suite 17; log race fix has no dedicated new unit test but focus suite repeatedly exercises it. | Add/confirm permanent regression coverage for palette/contrast/state transitions where applicable; palette capture method is temporary and not a committed test. Gap. |
| A35 | Launch without extra env | Nested runs launch without extra env via harness; shell tests 12 pass. | Live GNOME launch row pending. Partial. |

Rows not directly evidenced here (for example privacy/read/marks/service-only rows owned by reader/service) are listed in their reports; this report makes no claim on them.

## Open defects and concerns

- **Lifecycle artifact not green:** the disabled-extension observation in `shelf/out/sill-lifecycle.json` is false (see above); shelf lifecycle owner needs to fix/re-run so the artifact is green.
- **Reader token recapture pending:** all six reader screenshots use the old reader ground; do not treat them as final palette evidence. Reader will ping when shared-token fix is ready. Then recapture reader for Warm/Blue/Orchard in Ink/Paper and replace the reader files in `shelf/out/palette-app/` (ignored).
- **User pick pending:** no candidate palette is committed or selected.
- **Live GNOME rows pending:** A02, A05, A25, A26 and live versions of A01/A03/A04/A13/A14/A15/A16/A17/A18/A19/A30/A32/A35 require a real GNOME session/coordinated user run; this worker did not load or alter the user's live session.
- **Full nested suite re-run pending after final HEAD:** post-fix I ran focus twice and shell tests; I have not re-run layering/lifecycle/service/memory since `187cac0` and since reader/shelf WIP changed files. Final clean-HEAD gate needs all suites at their final commit.
- **Other workers' WIP:** at report time `app/reader/src/{prose.rs,view.rs}` and `app/shelf/src/ui.rs` were modified and uncommitted by their owners. They are deliberately not staged in this slice. `.sill-cohort/` is untracked scratch state, not app content.
- **Process cleanup:** stopped idle eval worker PID 302693 (`__omp_worker_js_eval_process`) at 17:24 at coordinator request; it was owned by this shell process and had no active test command attached.

## Artifacts and reproduction

- Code commit: `187cac01895baa304b6f3a55e72286fa94b27a45` — `app/shelf/src/log.rs`, `shelf/dev/prelude.js`.
- Report path: `report/phase-6/b-desktop.md` (this file).
- Palette captures: ignored `shelf/out/palette-app/` — 18 PNGs, 1040×760 as described above.
- Current suite outputs: `shelf/out/sill-{layering,service,focus,memory,lifecycle}.json` and `shelf/out/sill-focus-*.png` (nested harness artifacts, not committed).
- Focus verification after fix: `bash shelf/tests/run.sh sill focus` → 17/17 PASS twice; `cargo test -p sill-shell --quiet` → 12 passed.
- Baseline integration reference: `report/phase-6/integration.md`; Agent A service evidence: `report/phase-6/a-service.md`.
