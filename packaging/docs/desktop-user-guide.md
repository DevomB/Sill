# Sill desktop user guide

Sill is a personal GNOME reading tool. This guide covers installing, running, updating and removing the desktop pieces: the `sill` application, the pinned shelf process, the GNOME Shell extension, and the bundled fonts. The service packaging and opt-in login startup are documented with the top-level packaging files (`packaging/README.md`).

## Requirements

- Fedora 44 with GNOME Shell 50 on Wayland is the tested target.
- Build the Rust workspace first: `cd app && cargo build --release`. It produces `app/target/release/sill`, `sill-shelf`, and `sill-reader`.
- `glib-compile-schemas` is needed to compile the extension schema. `desktop-file-validate` and `fc-cache` are optional helpers.
- The Python service and its D-Bus activation are installed by the backend packaging; see `packaging/README.md`.

## Install

From the repository root, install everything (desktop plus service) with the top-level installer, or install only the desktop pieces with the module:

```sh
# Everything, with the coordinator's top-level installer:
bash packaging/install.sh

# Or only the desktop module (defaults: PREFIX=$HOME/.local,
# XDG_DATA_HOME=$HOME/.local/share):
bash packaging/desktop/install.sh

# Preview without changing anything:
bash packaging/desktop/install.sh --dry-run

# Other prefixes / XDG directories:
PREFIX="$HOME/.local" XDG_DATA_HOME="$HOME/.local/share" bash packaging/desktop/install.sh
```

Installation copies files only and refreshes the session D-Bus activation configuration (when a session bus is running) so the new service files take effect immediately. It does **not** launch Sill, enable the GNOME Shell extension, write autostart entries, or change GNOME settings.

Installed paths:

| Path | Contents |
| --- | --- |
| `$PREFIX/bin/` | `sill`, `sill-shelf`, optional `sill-reader` |
| `$PREFIX/assets/fonts/` | IBM Plex / Newsreader fonts and their OFL 1.1 license texts |
| `$XDG_DATA_HOME/fonts/sill/` | Same fonts and licenses for fontconfig family lookups |
| `$XDG_DATA_HOME/applications/invalid.sill.Sill.desktop` | Application entry for Sill |
| `$XDG_DATA_HOME/icons/hicolor/` | Scalable Sill application icon and PNG fallbacks |
| `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.service` | Session-bus activation for the application |
| `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.Shelf.service` | Session-bus activation for the shelf |
| `$XDG_DATA_HOME/gnome-shell/extensions/sill-shelf@sill.invalid/` | GNOME Shell extension and compiled schema |
| `$XDG_DATA_HOME/sill-desktop/install-manifest.txt` | List of installed files for safe removal |

## Run

- Launch the application from the desktop's application grid (**Sill**) or by running `$PREFIX/bin/sill`. It opens the Library/reader/settings window.
- The shelf is a separate GTK process started on demand over D-Bus and pinned below normal windows by the extension. Enable the extension (below) to use it; it is intentionally **not** enabled by default.
- `sill-reader` (when built) is a standalone diagnostic/debugging window for a single article: `sill-reader <article-id>`.
- `SILL_PROFILE` selects a development profile and data directory (`$XDG_DATA_HOME/sill-<profile>`). Leave it unset for normal use.
- After installing or updating the extension for the first time, log out and back in so GNOME Shell scans the extension directory and compiled schema. D-Bus activation files are refreshed in the running session bus by the installer and work without a logout.

## Development profile (dev-b and similar)

For a development profile, the shelf, application and service use profiled bus
names (`invalid.sill.Sill.DevB`, `invalid.sill.Sill.Shelf.DevB`,
`invalid.sill.Sill.Service.DevB`). Write matching activation files and a
desktop entry for the checkout binaries so the extension can start them on
demand without a manually hidden shelf/service process, and GNOME can identify
the application window:

```sh
./packaging/dev-activation.sh --profile dev-b

# Match a custom service data directory (default is sill-<profile>):
./packaging/dev-activation.sh --profile dev-b \
  --data-dir "$XDG_DATA_HOME/sill-dev-a"

# Remove the three dev activation files and desktop entry again:
./packaging/dev-activation.sh --profile dev-b --remove
```

The helper writes `$XDG_DATA_HOME/dbus-1/services/*.DevB.service`,
`$XDG_DATA_HOME/applications/invalid.sill.Sill.DevB.desktop`, and the shared
Sill icon under `$XDG_DATA_HOME/icons/hicolor/`, validates the profile name
and executable paths, and calls `ReloadConfig` on the session bus.
The desktop entry uses the profiled `Exec` environment, `Name=Sill`,
`Icon=invalid.sill.Sill`, `StartupWMClass=invalid.sill.Sill.DevB` and
`NoDisplay=true`, so GNOME's
running-applications UI shows Sill instead of the raw profiled application id
without adding the profile to the application grid. It never starts Sill or
modifies GNOME. The GNOME Shell session hosting the extension must run with the
same `SILL_PROFILE=dev-b` so it calls the profiled bus names.

## Enable the GNOME Shell extension (opt-in)

The installer never enables the extension. When you want the shelf:

```sh
gnome-extensions enable sill-shelf@sill.invalid
```

or use the GNOME Extensions application. The extension asks the shelf process to start and pins its window; disabling it stops the shelf it started. To turn it off:

```sh
gnome-extensions disable sill-shelf@sill.invalid
```

The extension's focus shortcut is a static schema default, `<Super><Shift>r`, toggled in the GNOME extension settings. It is not wired to Sill's own Settings shortcut control yet (see Known limitations).

## Login startup (opt-in)

Installation does not enable login startup. If you want Sill's background service to start when you log in, opt in explicitly with the backend/top-level installer option (`packaging/install.sh --start-at-login`; see `packaging/README.md` for the backend details). The desktop module never writes `~/.config/autostart` entries and the installer never starts Sill during installation.

## Update

1. Update the source and rebuild: `cd app && cargo build --release`.
2. Re-run the installer (`bash packaging/install.sh` or `bash packaging/desktop/install.sh`). Installed binaries, extension files, fonts, licenses, and activation files are replaced atomically where applicable.
3. User data under `$XDG_DATA_HOME/sill` (settings, kept articles, reading state, call ledger) is preserved across updates and reinstalls. GNOME settings (including whether the extension is enabled) are not changed.

## Remove

1. If the extension is enabled, disable it first: `gnome-extensions disable sill-shelf@sill.invalid`.
2. Run the top-level uninstaller (`bash packaging/uninstall.sh`) or the desktop module only:

```sh
bash packaging/desktop/uninstall.sh
# preview:
bash packaging/desktop/uninstall.sh --dry-run
```

The module removes only files listed in its manifest and empty directories it owns. It does not remove `$XDG_DATA_HOME/sill`; user data stays unless the top-level uninstaller is explicitly asked to purge data (`--purge-data`). Unrelated files in shared XDG directories are left alone. Log out and back in (or remove the extension id from GNOME's enabled list if it lingers) so the shell forgets the removed extension.

## Fonts and licensing

Sill bundles two typefaces under the SIL Open Font License 1.1:

- **IBM Plex Sans / IBM Plex Mono** — copyright © 2017 IBM Corp., reserved font name "Plex"; license text `IBM-Plex-OFL.txt`.
- **Newsreader** — copyright 2020 The Newsreader Project Authors; license text `Newsreader-OFL.txt`.

The fonts are installed as application assets in `$PREFIX/assets/fonts/` (the reader registers them directly with Pango's font map) and copied to `$XDG_DATA_HOME/fonts/sill/` so fontconfig family-name lookups used by the shelf and shell resolve them without a system-wide font installation. Both OFL texts are installed alongside the fonts and remain unmodified. No fonts are installed into system directories.

## Known limitations

- The extension's focus shortcut is a static schema default (`<Super><Shift>r`); Sill's Settings shortcut control does not yet update the GNOME keybinding.
- Live GNOME presentation/stacking/focus checks remain user-gated and are not part of this installer; the installer never modifies the live session.
- The extension is not enabled automatically. After installing or updating, the GNOME Shell extension directory and compiled schema still require a logout/login so the shell scans them; session D-Bus activation files are refreshed immediately by the installer.
- Development profiles are not installed by the product installer (which strips `SILL_PROFILE`); use `packaging/dev-activation.sh` to make their profiled activation names work and give them a matching desktop entry.
- There is no distribution package manager integration (no RPM/Flatpak); install/remove is the script-based user install described here.
- `sill-reader` is a diagnostic front end and is optional if it was not built.
- Product identifiers remain the placeholders `invalid.sill.Sill` / `invalid.sill.Sill.Service` and `sill-shelf@sill.invalid` until changed by the owner.
- The user data export/reset commands are service commands with no UI in this release (`packaging/README.md` and service docs cover them).
