# Phase 4: integration report

Integration owner: `prime`. Baseline `3e88406` (phase 3 closed green).
This report records the contract, worker commits, gate checks, defects and
remaining items. The phase record lives at the end of
`plan/phase-4-reader-settings.md`; worker briefs in `report/phase-4/briefs.md`.

## Contract

- **Revision r13** unchanged at phase-4 start.
- Baseline check: `python3 contract/check.py` — 11 vector files pass, 4 small-method
  bounds, exit 0.
- Baseline workspace: `cargo check --manifest-path app/Cargo.toml` — exit 0.

## Coordination

- 2026-12-19 09:41 — recorded phase-4 authorization, cohort session IDs and
  owned paths in `plan/phase-4-reader-settings.md`; wrote worker briefs
  (`ffe4273`).
- `model` check-in: scheduler / `models.check` / ledger / status integration was
  not committed at `3e88406` (`service/sill/scheduler.py` absent; `core.py` does
  not register `models.check`; `shelf.status()` still phase-2 placeholders).
  Reader is not blocked; shell Advanced/Models is partially blocked. Assigned to
  `model` as a phase-4 service task with `models.check` + truthful status first.

## Baseline gate at `ffe4273` (2026-12-19 09:46)

- Service suite: `Ran 429 tests in 9.926s — OK` (429 pass, 0 fail).
- Contract check: 11 vector files (158 cases) + 4 small-method bounds — exit 0.
- Workspace `cargo check`: exit 0, no warnings.
- Check-ins: awaiting first reports from `reader`, `shell`, `model`, `source`, `shelf`.

## Reader phase-4 review (2026-12-19 10:13)

Commits reviewed: `b99c977` (standalone CLI parsing), `f8f740e` (keyboard action checks).

- `b99c977`: adds `app/reader/src/cli.rs` parsing `<article-id> [profile]` before GTK startup, rejecting malformed values with exit 2; builds `adw::Application` with `NON_UNIQUE`; adds subprocess tests in `app/reader/tests/cli.rs`. `cargo test -p sill-reader`: 25 unit + 3 CLI tests pass.
- `f8f740e`: adds `ReaderKeyAction` + `key_action`/`key_action_for_article` helpers in `app/reader/src/model.rs`; view key handler routes through them; N ignored without AI text, B/O ignored without article; tests cover j/k/n/b/o/slash/Escape/Ctrl+plus/minus and AI boundaries.
- **Defect found on display verification:** a valid launch `./app/target/debug/sill-reader a_fixture0000 dev-a` still exits immediately with `GLib-GIO-CRITICAL: This application can not open files.` Root cause: `app/reader/src/main.rs:59` calls `app.run()`, which in gio-rs forwards the process argv (article id, profile) to `g_application_run`; GIO treats positional args as file operands and refuses. Fix belongs to reader: call `app.run_with_args(&["sill-reader"])` (args already parsed) or equivalent with only argv[0]. No-args and malformed-id CLI paths correctly exit 2 before GTK.
- Verified on isolated private session bus + isolated headless mutter (`--headless --wayland-display=wayland-headless`) with `dev.put_article` fixture; no user GNOME session touched. Display window could not appear because of the CLI defect above; reader display verification remains blocked on reader fix.


## Reader re-verification at `e7c853e` (2026-12-19 10:18)

- `e7c853e`: `app/reader/src/main.rs` now calls `app.run_with_args(&["sill-reader"])`; `app/reader/tests/cli.rs` adds a documented-launch regression test. `cargo test -p sill-reader`: 25 unit + 4 integration tests pass.
- On the isolated private bus + headless mutter, the previous `This application can not open files.` error is gone; no-args and malformed-id paths still exit 2.
- **New defect on display launch:** `sill-reader a_fixture0000 dev-a` exits in 0.14s with rc 0 and:
  `Gtk-CRITICAL: New application windows must be added after the GApplication::startup signal has been emitted.`
- Root cause: in `app/reader/src/main.rs` `connect_activate`, `glib::spawn_future_local` awaits `bus::connect(...).await` before building/showing the `ApplicationWindow`. With `NON_UNIQUE`, the activate signal returns while no window exists, the GApplication use count drops to zero and it unregisters; the delayed window creation is then rejected and the process exits. A minimal Adw application that creates the window synchronously during activate works; scheduling window creation via idle reproduces the same critical.
- Fix belongs to reader: call `app.hold()` before spawning the async task and `app.release()` after the window is presented (and on connect failure), or construct/present the window synchronously during activate and load data asynchronously.
- Display verification still blocked on reader; one additional Adwaita warning noted: `AdwBreakpointBin ... does not have a minimum size`.

## Reader display verification at `1af0087` (2026-12-19 10:22)

- `1af0087`: `app/reader/src/main.rs` adds `let hold = app.hold();` in `connect_activate` and drops it after `window.present()` or on connect failure; `app/reader/src/view.rs` adds `root.set_size_request(360, 400);` to `BreakpointBin`.
- `cd app && cargo build -p sill-reader && cargo test -p sill-reader`: 25 unit + 4 integration tests pass.
- Isolated private bus + headless mutter (same harness as above, fixture `a_fixture0000`): reader stayed alive past 3 seconds; no `Gtk-CRITICAL`/`Adwaita-WARNING` (no "can not open files", no startup signal critical, no BreakpointBin warning).
- Wayland protocol showed the reader toplevel: `xdg_surface#69` -> `xdg_toplevel#70`, `set_title("Sill")`, `set_app_id("org.sill.Reader.Dev")`, `xdg_dialog_v1#72`, configure `1200x860`, `set_window_geometry(25, 25, 1200, 860)`, `set_min_size(360, 400)`, 3 surface commits. Process then killed manually.
- **Reader display verification passes.** Remaining phase-4 items are shell/settings/library work and the final integration gate.

## Phase-4 gate at `c4197df` (2026-12-19 11:20)

Clean-HEAD snapshot (`git archive HEAD` extracted to a temp dir, so in-progress uncommitted worker files are excluded):

- Service suite: `Ran 429 tests in 10.340s — OK` (429 pass, 0 fail).
- Contract check: 11 vector files (158 cases) + 4 small-method bounds — exit 0.
- Workspace `cargo check --manifest-path app/Cargo.toml`: exit 0, no warnings (23.61s).

Commits covered: `1af0087` reader, `0fb5e32` report, `b5d8f36` shell palette/type/library states, `c4197df` model-decision record.

Working-tree caveat at the same time: `service/sill/models.py` and `service/sill/scheduler.py` are untracked and `service/sill/selections.py` / `service/sill/shelf.py` are modified by the model worker. Running the suite against the working tree (not HEAD) produced 2–3 transient failures:
- `test_core.Envelope.test_a_method_the_service_does_not_have`: `models.check` is no longer unknown once the uncommitted `models.py` exposes it.
- `test_pipeline.PipelineBehaviourTests.test_sources_unavailable_is_a_failed_update`: status `first_launch` instead of `update_failed`.
- `test_selections.Refresh.test_it_does_not_move_the_time_of_the_last_update`: `updated_at` changed from `2026-11-15T08:00:00Z` to `2026-11-15T12:00:00Z`.

These belong to the uncommitted model work, not HEAD; rerun the gate after model commits.

## Final phase-4 gate at `c68cf8f` (2026-12-19 11:55)

Clean working tree (only harness `.sill-cohort/` untracked).

- Service suite: `Ran 441 tests in 10.023s — OK` (441 pass, 0 fail).
- Contract check: 11 vector files (158 cases) + 4 small-method bounds — exit 0.
- Workspace `cargo check --manifest-path app/Cargo.toml`: exit 0, no warnings.
- Covered: reader `b99c977`, `f8f740e`, `e7c853e`, `1af0087`; shell `b5d8f36`; model `c68cf8f` (models.check, scheduler, truthful r13 status); reports `416ff84`, `d87ad1e`, `053ef28`, `0fb5e32`, `86fcaa4`.

Phase 4 code and gate complete. Remaining phase-4 items are user-side live checks (shell/settings/library on real desktop; live model sample read if authorized) and final user acceptance.
## r13 client decode defect fixed in `4070675859` (2026-12-19 12:04)

Shell's isolated Broadway harness found `article.get` refused with `missing field provider`. `app/client/src/doc.rs` still carried r12 WrittenBy/Model provider fields and `calls.by_provider`. Fixed to r13: `WrittenBy` and `Model` carry only `model`, `Calls` reads `by_role` (`ByRole { primary, fallback }`), and `ModelsCheck` reads `models.check`. Updated client vectors/joint tests and the reader test fixture; added explicit decode tests against the r13 `article.json` and `shelf.json` vectors.

Checks after the fix: `cargo test -p sill-client` — 38 lib + 13 joint OK; `cargo test -p sill-reader --lib model::tests` — 18 OK; `cargo check --workspace` — clean. Shell reran the isolated Broadway integrated check at `4070675859` and reported PASS: `open-article s_fixture0001 a_fixture0000` rendered the reader page (50 glyph images, 0 overflow inside 1024x760), no page errors, no `article.get failed` / `missing field provider` in app.log, only the GTK grid height measurement warning during scroll. Harness processes and browser tab were cleaned up; no live GNOME session was touched and `app/shell/**` is unchanged.

Phase 4 was complete at code HEAD `4070675859` pending the user's final acceptance; the subsequent live-desktop review fixes are recorded below.

## Live desktop review fixes (2026-12-19 12:55)

User live-desktop review found duplicate window-close controls, missing IBM Plex/Newsreader fonts, reader header contents differing from `Reader-ink.png`, a broken appearance popover, and a blank reader on plain launch. Assigned to SHELL (`app/shell/**`) and READER (`app/reader/**`, `app/assets/fonts/**`); PRIME integrated.

- **Titlebar ownership.** SHELL owns the single window close X in the application titlebar (`app/shell/src/window.rs`). Library and Settings page headers no longer carry close buttons; ReaderPage embeds via `ReaderPage::embedded()` with libadwaita title-button suppression and its own close hidden, while standalone `sill-reader` keeps its controls. Reader header now shows source name, previous/next, Notes, Keep, appearance, Original.
- **Fonts.** Reader bundles IBM Plex Sans (Regular/Medium/SemiBold), IBM Plex Mono (Regular/Medium) and Newsreader (variable + italic variable) under `app/assets/fonts/` with SIL OFL texts; `app/reader/src/fonts.rs` registers them with Pango per process (no system/user GNOME font installation). `app/reader/Cargo.toml` adds pango; lockfile edge committed as `e2d8938`.
- **Appearance and no-article launch.** Reader appearance uses a plain labeled button + attached popover with Follow system / Ink / Paper swatches, applying theme and persisting (`settings.get` verified). Plain launch opens Library on Kept instead of the blank reader; ReaderPage no-article status is no longer a blank page.
- **Settings layout.** Settings card/tabs are centered at the 720px clamp with auto height and single window chrome; no page close button.
- **Commits:** READER `87c4e38a11` (`reader: embed page header, bundle fonts and fix standalone lifetime`); SHELL `43780c263f` (`Shell: single chrome, live theme sync and card layout`); `e2d8938` lockfile edge.

Gate at clean HEAD `e2d8938`:
- Service suite: `Ran 441 tests in 10.414s — OK` (441 pass, 0 fail).
- Contract check: 11 vector files (158 cases) + 4 small-method bounds — exit 0.
- `cargo check --workspace`: exit 0, no warnings.
- `cargo test -p sill-client -p sill-reader -p sill-shell`: client 38 lib + 13 joint OK; reader 26 lib + 4 CLI OK; shell 12 OK.
- Isolated Broadway visual check (private D-Bus + dev-a service + `gtk4-broadwayd`, no live GNOME): plain launch rendered Library on Kept with one window X and no page close; open-article rendered the prepared reader with source title, Notes/Keep/Ink/Original controls, notes and bundled serif/sans faces; appearance popover opened and selecting Ink applied to titlebar/reader and persisted in service settings; Settings rendered centered 720px card with five tabs and one X. Harness processes and browser tab cleaned up.

Open concern: GTK emits a non-fatal `GtkGrid` height-measurement warning while scrolling the reader; no content overflow or missing controls observed.
