# Phase 7 Agent B — Desktop, extension, assets, and docs

## Commits

- `fd57012` — Add desktop packaging module, user guide, and install test.
- `report/phase-7/b-desktop.md` — this report (committed separately).

No live GNOME session, `dev-b` service, `~/.local/share/sill-dev-a`, or running service was touched. No changes were made outside the owned paths; other agents' work in the shared worktree was left uncommitted/untouched.

## Files

Owned additions:

- `packaging/desktop/install.sh` — desktop install module. Reads `SILL_*`/XDG env vars or flags (`--prefix`, `--bin-dir`, `--xdg-data-home`, `--repo-root`, `--release-dir`, `--dry-run`, `--no-fontconfig`). Copies required `sill`/`sill-shelf` and optional `sill-reader` to `$BINDIR`, fonts to `$PREFIX/assets/fonts` and `$XDG_DATA_HOME/fonts/sill`, renders desktop/D-Bus activation entries from templates, stages the extension with `glib-compile-schemas --strict`, writes an install manifest, and runs `fc-cache` when available. Never launches Sill, writes dconf/autostart, enables the extension, or touches `$XDG_DATA_HOME/sill`.
- `packaging/desktop/uninstall.sh` — manifest-driven removal with path validation under owned directories; removes only manifest-listed files and empty owned dirs; preserves user data and unrelated files; supports `--dry-run`; accepts coordinator's `SILL_PURGE_DATA` but does not purge data.
- `packaging/desktop/sill.desktop.in` — application entry template (`@EXEC@`/`@TRYEXEC@` substituted at install time; installed as `invalid.sill.Sill.desktop`).
- `packaging/desktop/invalid.sill.Sill.service.in` — application D-Bus activation (`--gapplication-service`).
- `packaging/desktop/invalid.sill.Sill.Shelf.service.in` — shelf D-Bus activation (`sill-shelf`).
- `packaging/desktop/README.md` — module interface, environment/flag contract, installed layout, safety behavior.
- `packaging/docs/desktop-user-guide.md` — user-facing install/run/update/remove, opt-in extension enablement, login-startup note, font licensing, known limitations.
- `packaging/tests/test-desktop-install.sh` — throwaway `HOME`/`XDG_*` install/verify/uninstall test.

## Design notes

- **Fonts:** `app/reader/src/fonts.rs` loads fonts from an ancestor `assets/fonts` directory relative to the executable (or `$PREFIX/assets/fonts` when the binary is in `$PREFIX/bin`), so the installer places fonts there. The shelf/shell use family names (`IBM Plex Sans`, `IBM Plex Mono`, `Newsreader`) resolved through fontconfig, so fonts are also copied to `$XDG_DATA_HOME/fonts/sill/` and `fc-cache` is run when available. No system directories are modified.
- **Font licensing:** The seven font files are copied with unmodified `IBM-Plex-OFL.txt` and `Newsreader-OFL.txt` (OFL 1.1) in both font destinations; the user guide documents the licenses and reserved-name notices.
- **Extension:** Installed to `$XDG_DATA_HOME/gnome-shell/extensions/sill-shelf@sill.invalid` with a freshly compiled `schemas/gschemas.compiled` generated from the repo XML. Never enabled by the installer; enablement is documented as an explicit user step. The extension's own `extension.js` resolves the profile from `SILL_PROFILE` with no dev-b literal, and the installed files contain no machine-specific paths.
- **Service boundary:** `invalid.sill.Sill.Service.service`, service startup/login opt-in, and `--purge-data` remain owned by the backend/coordinator packaging; the desktop module does not install or edit them.

## Checks

- `bash packaging/tests/test-desktop-install.sh` — **31 passed, 0 failed** (~2.15s):
  - install dry-run makes no changes and prints planned actions;
  - release binaries installed executable and byte-identical; optional `sill-reader` installed;
  - desktop entry installed under `invalid.sill.Sill.desktop`, `Exec`/`TryExec` use absolute prefix path, `desktop-file-validate` passes;
  - both D-Bus activation files installed with expected names/execs;
  - extension + schema XML + freshly compiled `gschemas.compiled` installed; `gsettings --schemadir ... list-keys` valid and includes `focus-shelf`;
  - all seven fonts and both OFL texts installed in `$PREFIX/assets/fonts` and `$XDG_DATA_HOME/fonts/sill`; license files match source;
  - manifest written; no dconf/autostart entries created;
  - installed desktop/extension files and templates contain no `/home/kryptik`, `dev-a`/`dev-b`, or `sill-dev-` strings;
  - user data `$XDG_DATA_HOME/sill/state.json` hash unchanged by install and uninstall;
  - uninstall dry-run makes no changes; real uninstall removes only installed binaries/entries/extension/fonts/licenses/manifest and empty owned dirs, preserves user data and unrelated files in shared XDG directories; repeated uninstall is idempotent.
- `bash -n packaging/desktop/install.sh packaging/desktop/uninstall.sh packaging/tests/test-desktop-install.sh` — syntax OK.
- `cd app && cargo test --workspace --quiet` — **93 passed (11 suites, 6.76s)**.
- `cd app && cargo build --release` — **Finished release profile** (release binaries present at `app/target/release/{sill,sill-shelf,sill-reader}`).

## Limitations

- The GNOME Shell extension's focus shortcut is a static schema default (`<Super><Shift>r`); Sill's Settings shortcut control does not update the GNOME keybinding.
- The extension is disabled by default and is not enabled by the installer; live GNOME Shell presentation/stacking/focus checks remain user-gated and were not run (per task rules, no live-session commands).
- Newly installed D-Bus activation files may require a logout/login before an already-running session bus and GNOME Shell see them; documented in the user guide.
- No RPM/Flatpak package-manager integration; installation is the script-based XDG/PREFIX user install.
- Product identifiers remain the placeholders `invalid.sill.Sill`, `invalid.sill.Sill.Service`, and `sill-shelf@sill.invalid`.
- `sill-reader` is optional/diagnostic and installed only when present in the release directory.
