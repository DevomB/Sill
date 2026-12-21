# Sill desktop packaging module

This module installs Sill's desktop and GNOME Shell pieces without touching user data, the live GNOME session, or login settings. The coordinator's top-level `packaging/install.sh` and `packaging/uninstall.sh` call it; it can also be run directly.

## Entry points

| Command | Purpose |
| --- | --- |
| `packaging/desktop/install.sh` | Copy Rust binaries, fonts and OFL licenses, application entry, D-Bus activation files, and the GNOME Shell extension. |
| `packaging/desktop/uninstall.sh` | Remove only the files recorded in the install manifest and empty directories created by the install. |
| `packaging/tests/test-desktop-install.sh` | Throwaway `HOME`/`XDG_*` install, validation, and uninstall test. |

## Environment contract

The module accepts the coordinator's `SILL_*` variables and the standard XDG variables for standalone use. Command-line flags override the environment.

| Variable | Flag | Default | Meaning |
| --- | --- | --- | --- |
| `SILL_PREFIX` (or `PREFIX`) | `--prefix DIR` | `$HOME/.local` | Install prefix. Fonts go to `$PREFIX/assets/fonts` so the reader's executable-ancestor lookup finds them. |
| `SILL_BINDIR` (or `BINDIR`) | `--bin-dir DIR` | `$PREFIX/bin` | Where `sill`, `sill-shelf`, and optional `sill-reader` are copied. |
| `SILL_XDG_DATA_HOME` (or `XDG_DATA_HOME`) | `--xdg-data-home DIR` | `$HOME/.local/share` | Applications, D-Bus services, extension, user fonts, and manifest live here. |
| `SILL_REPO_ROOT` | `--repo-root DIR` | repository root | Source checkout containing `extension/` and `app/assets/fonts/`. |
| `SILL_RELEASE_DIR` (or `SILL_BINARY_DIR`) | `--release-dir DIR` | `$REPO_ROOT/app/target/release` | Built release binaries. |
| `SILL_DRY_RUN=0\|1` | `--dry-run` | `0` | Print the plan and make no changes. |
| `--no-fontconfig` | | off | Skip `fc-cache` for the user font directory. |

`SILL_LIBDIR`, `SILL_LIBEXECDIR`, `SILL_XDG_CONFIG_HOME`, `SILL_START_AT_LOGIN`, and `SILL_PURGE_DATA` are accepted from the coordinator contract but ignored here: the backend owns service startup/purge, and this module never writes autostart entries or touches `$XDG_DATA_HOME/sill`.

## Installed layout

- `$BINDIR/sill`, `$BINDIR/sill-shelf`, and `$BINDIR/sill-reader` when present in the release directory.
- `$PREFIX/assets/fonts/` — the seven IBM Plex / Newsreader TTF files and `IBM-Plex-OFL.txt`, `Newsreader-OFL.txt` (OFL 1.1).
- `$XDG_DATA_HOME/fonts/sill/` — the same font files and licenses for fontconfig family-name lookups (`fc-cache` runs when available).
- `$XDG_DATA_HOME/applications/invalid.sill.Sill.desktop` — rendered from `sill.desktop.in`; `Exec`/`TryExec` point at `$BINDIR/sill`, and `Icon=invalid.sill.Sill` refers to the installed hicolor theme icon.
- `$XDG_DATA_HOME/icons/hicolor/scalable/apps/invalid.sill.Sill.svg` and `$XDG_DATA_HOME/icons/hicolor/<size>x<size>/apps/invalid.sill.Sill.png` — the scalable Sill application icon plus PNG fallbacks (16–512 px).
- `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.service` — application activation (`$BINDIR/sill --gapplication-service`).
- `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.Shelf.service` — shelf activation (`$BINDIR/sill-shelf`).
- `$XDG_DATA_HOME/gnome-shell/extensions/sill-shelf@sill.invalid/` — `extension.js`, `metadata.json`, the schema XML, and a freshly compiled `schemas/gschemas.compiled` built from that XML with `glib-compile-schemas --strict`. The directory carries `.installed-by-sill-desktop` so the installer refuses to overwrite a directory it did not create.
- `$XDG_DATA_HOME/sill-desktop/install-manifest.txt` — sorted absolute paths of installed files. `uninstall.sh` refuses any manifest path outside the owned locations above.

The service's own D-Bus activation file (`invalid.sill.Sill.Service.service`) and service login startup belong to the backend packaging under `packaging/backend/`.

## Behavior and safety

- The extension is copied disabled. Installation never runs `gsettings`, `gnome-extensions`, or any live-session command; the user opts in separately (see [the desktop user guide](../docs/desktop-user-guide.md)). After writing the activation files it calls `org.freedesktop.DBus.ReloadConfig` once on a reachable session bus (skipped by `SILL_SKIP_DBUS_RELOAD=1` or when no bus is present) so the application and shelf activate without a logout.
- Installation never launches Sill and never creates or edits `$XDG_DATA_HOME/sill` (the service's data directory).
- Uninstall removes only manifest-listed files and `rmdir`s owned directories only when empty. A non-empty extension or font directory is left intact, and unrelated files in parent directories are preserved.
- All rendered paths come from environment variables or flags; no user- or machine-specific path is stored in the templates or extension.
- `--dry-run` prints planned files and changes nothing on both install and uninstall.
- Uninstall refreshes session D-Bus activation after removing the files so a running bus drops the removed entries; dry-run and `SILL_SKIP_DBUS_RELOAD=1` make no bus call.
