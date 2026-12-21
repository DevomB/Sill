# Sill packaging and per-user installation

Sill 0.2.0 (service contract 1) is delivered as a per-user install built from
this checkout. Two modules own the pieces, and two entry-point scripts compose
them:

| Entry point | Owns |
| --- | --- |
| `packaging/install.sh` | Build/use release binaries, then install the backend and desktop pieces. |
| `packaging/uninstall.sh` | Remove installed files, activation entries and opt-in startup; preserve user data unless `--purge-data`. |
| `packaging/backend/` | Python service package, `sill-service`/`sill-backend` launchers, service D-Bus activation, opt-in login startup, diagnostics. See [backend/README.md](backend/README.md). |
| `packaging/desktop/` | Rust binaries, fonts and OFL licenses, application entry, shelf/application activation, GNOME Shell extension. See [desktop/README.md](desktop/README.md). |
| `packaging/dev-activation.sh` | Write/remove matching D-Bus activation files and a desktop entry for a development profile (`dev-*`) from checkout binaries. |
| `packaging/tests/test-clean-install.sh` | Isolated clean-install, dry-run, preserve-data and purge-data verification in a throwaway `HOME`/XDG tree. |

Installation never launches Sill, never calls `gnome-extensions` or `gsettings`,
never modifies GNOME settings or extension state, and never downloads models or
other runtime assets. Install and uninstall ask an already-running session D-Bus
bus to reload its activation configuration (`org.freedesktop.DBus.ReloadConfig`)
so the new `.service` files work immediately without a logout; no bus call is
made when no session bus is reachable or when `SILL_SKIP_DBUS_RELOAD=1`.
Nothing is enabled at login unless you pass `--start-at-login` (or run
`sill-backend autostart enable` later). The GNOME Shell extension is installed
disabled and stays disabled until you enable it.

## Requirements

- Linux with GNOME Shell 50 (the extension's `metadata.json` targets Shell 50).
- Python 3 with PyGObject (`gi`) and a working session D-Bus for running the
  service. Installation itself uses the Python standard library only.
- `glib-compile-schemas` (from GLib) to compile the extension schema.
- A Rust toolchain (`cargo`) only when installing with `--build`; otherwise the
  release binaries `app/target/release/sill` and `sill-shelf` must already exist.
- Fonts and their OFL 1.1 license texts are inside this repository under
  `app/assets/fonts/`; nothing is fetched at install time.

## Quick start

From the repository root:

```sh
# Build release binaries if needed, then install for the current user.
./packaging/install.sh --build

# Optional: also install the opt-in login startup entry now.
./packaging/install.sh --start-at-login

# Preview only; creates and changes nothing.
./packaging/install.sh --dry-run

# See what would be removed.
./packaging/uninstall.sh --dry-run

# Remove installed files; preserve ~/.local/share/sill user data.
./packaging/uninstall.sh

# Remove installed files AND the installed product's data directory.
./packaging/uninstall.sh --purge-data

# Verify the whole flow inside a disposable HOME/XDG directory.
./packaging/tests/test-clean-install.sh
```

Session D-Bus activation files are picked up immediately by the running bus
(the installer refreshes it). **Log out and log back in once** so GNOME Shell
notices the new extension directory and compiled schema, then enable the
extension explicitly:

```sh
gnome-extensions enable sill-shelf@sill.invalid
```

Start Sill from the desktop's application entry (`Sill`) or with `sill`.
The backend service, application and shelf start on demand through D-Bus
activation; they are not systemd services and installation does not start
them.

## Development profile activation

Development profiles (`dev-a`, `dev-b`, …) are selected with
`SILL_PROFILE=dev-b`; their D-Bus names carry a matching suffix
(`invalid.sill.Sill.DevB`, `invalid.sill.Sill.Shelf.DevB`,
`invalid.sill.Sill.Service.DevB`). Product installs never write those names.
To make the extension and shelf activate all three processes on demand from
checkout binaries, and give the profiled application a matching desktop entry,
generate them and refresh the session bus:

```sh
# From the repository root; defaults: app/target/debug/{sill,sill-shelf},
# ./service, python3, data $XDG_DATA_HOME/sill-<profile>.
./packaging/dev-activation.sh --profile dev-b

# If the service uses a non-default data directory (for example the live
# dev-b setup with sill-dev-a), pass it explicitly:
./packaging/dev-activation.sh --profile dev-b \
  --data-dir "$XDG_DATA_HOME/sill-dev-a"

# Remove the profile's activation files and desktop entry again:
./packaging/dev-activation.sh --profile dev-b --remove
```

For `dev-b` this writes the three service files plus
`$XDG_DATA_HOME/applications/invalid.sill.Sill.DevB.desktop` and installs the
shared Sill icon under `$XDG_DATA_HOME/icons/hicolor/` (removed when the last
Sill desktop entry is removed). The desktop entry uses the same profiled `Exec`
environment, `Name=Sill`, `Icon=invalid.sill.Sill` and
`StartupWMClass=invalid.sill.Sill.DevB`, so GNOME's running-applications UI
shows Sill's icon and name instead of the raw profiled application id. It sets
`NoDisplay=true` so development profiles stay out of the application grid.

The GNOME Shell process that hosts the extension must itself run with the same
`SILL_PROFILE` (for example a nested Shell launched with `SILL_PROFILE=dev-b`).
`dev-activation.sh` only writes/removes the three
`$XDG_DATA_HOME/dbus-1/services/*.DevX.service` files and the matching
`$XDG_DATA_HOME/applications/*.DevX.desktop` entry, then asks the session bus
to reload; it never starts a process or changes GNOME. If no session bus is
available, reload manually after the files exist:

```sh
busctl --user call org.freedesktop.DBus /org/freedesktop/DBus \
  org.freedesktop.DBus ReloadConfig
```

## Installer options

`packaging/install.sh`:

| Option | Meaning |
| --- | --- |
| `--prefix DIR` | Install prefix (default `$PREFIX`, else `$HOME/.local`). Must be an absolute path or is resolved to one. |
| `--build` | Run `cargo build --release --locked -p sill-shell -p sill-shelf -p sill-reader` in `app/` before copying. |
| `--start-at-login` | Write `$XDG_CONFIG_HOME/autostart/invalid.sill.Sill.desktop`. Off by default. |
| `--dry-run` | Print the backend and desktop plans; change nothing. |
| `-h`, `--help` | Show usage. |

`packaging/uninstall.sh`:

| Option | Meaning |
| --- | --- |
| `--prefix DIR` | Install prefix to remove (default `$PREFIX`, else `$HOME/.local`). |
| `--purge-data` | Also remove `$XDG_DATA_HOME/sill`. Without it, user data is untouched. |
| `--dry-run` | Print the removal plan; change nothing. |
| `-h`, `--help` | Show usage. |

Defaults and environment:

- `PREFIX=$HOME/.local`
- `XDG_DATA_HOME=$HOME/.local/share`
- `XDG_CONFIG_HOME=$HOME/.config`
- `SILL_BINARY_DIR` or `CARGO_TARGET_DIR` can point at an existing release
  binary directory. The default is `app/target/release`.
- `SILL_PYTHON` selects the Python interpreter used by the backend installer
  and installed launchers (default `python3`).
- The entry points accept the standard `PREFIX`, `XDG_DATA_HOME` and
  `XDG_CONFIG_HOME` variables and export the `SILL_*` equivalents expected by
  the two modules. Caller `SILL_PROFILE`, `SILL_DATA_DIR` and `SILL_DEV_NOW`
  values are cleared before install/uninstall so development profiles such as
  `dev-b` cannot leak into installed artifacts.

## Installed layout

With default `PREFIX=$HOME/.local` and `XDG_DATA_HOME=$HOME/.local/share`:

- `$PREFIX/bin/sill`, `sill-shelf`, optional `sill-reader` — Rust desktop
  binaries. `sill` opens the reader/library and is the application entry point;
  `sill-shelf` serves the shelf panel.
- `$PREFIX/bin/sill-service` — runs the installed Python service with the
  installed `PYTHONPATH` and the empty (product) profile.
- `$PREFIX/bin/sill-backend` — service CLI for version, diagnostics and
  autostart (`sill-backend autostart enable|disable|status`).
- `$PREFIX/lib/sill/service/sill/` — installed Python service package.
- `$PREFIX/lib/sill/install.py`, `install.json`,
  `sill-service.desktop.in` — backend install marker and template.
- `$PREFIX/assets/fonts/` — the seven IBM Plex / Newsreader TTF files and
  `IBM-Plex-OFL.txt`, `Newsreader-OFL.txt`. The reader finds these by walking
  ancestors of its executable, so they must stay under the install prefix.
- `$XDG_DATA_HOME/fonts/sill/` — the same fonts and licenses for fontconfig
  family lookups (the desktop module refreshes the user cache when `fc-cache`
  is available).
- `$XDG_DATA_HOME/applications/invalid.sill.Sill.desktop` — application entry, with `Icon=invalid.sill.Sill`.
- `$XDG_DATA_HOME/icons/hicolor/scalable/apps/invalid.sill.Sill.svg` and `$XDG_DATA_HOME/icons/hicolor/<size>x<size>/apps/invalid.sill.Sill.png` — scalable application icon and PNG fallbacks.
- `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.Service.service` — service
  activation (`$PREFIX/bin/sill-service`).
- `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.service` — application
  activation (`$PREFIX/bin/sill --gapplication-service`).
- `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.Shelf.service` — shelf
  activation (`$PREFIX/bin/sill-shelf`).
- `$XDG_DATA_HOME/gnome-shell/extensions/sill-shelf@sill.invalid/` —
  `extension.js`, `metadata.json`, schema XML and a freshly compiled
  `schemas/gschemas.compiled` (installed disabled).
- `$XDG_DATA_HOME/sill-desktop/install-manifest.txt` — exact desktop files
  installed, used by uninstall.
- `$XDG_CONFIG_HOME/autostart/invalid.sill.Sill.desktop` — only when login
  startup was opted into.
- `$XDG_DATA_HOME/sill/` — user data owned by the running service, created on
  first use. Installation does not create or modify it; uninstall preserves it
  unless `--purge-data` is passed. Development profile data
  (`$XDG_DATA_HOME/sill-dev-a`, `sill-dev-b`, …) is never touched.

No installed artifact embeds a user's home path, `/home/kryptik`, or a
development profile name. All generated paths derive from `PREFIX`, `HOME`,
`XDG_DATA_HOME` and `XDG_CONFIG_HOME`.

## Verification and tests

Run the coordinator clean-install check (uses a disposable `HOME`, XDG dirs and
cleared session variables; never touches the live session or real user data):

```sh
./packaging/tests/test-clean-install.sh
```

It builds release binaries once, then checks: dry-run creates nothing; all
installed artifacts exist; text artifacts contain no machine-specific or dev
profile values; a pre-existing data sentinel and its directory mode survive
install and default uninstall; `--dry-run` uninstall changes nothing; a
reinstall with `--start-at-login` creates the autostart file; and
`uninstall --purge-data` removes installed files, the autostart file, the
manifest directory and only the product data directory.

Module-level checks:

```sh
PYTHONPATH=service python3 -m unittest discover -s packaging/tests -p 'test_backend_packaging.py' -v
./packaging/tests/test-desktop-install.sh
./packaging/tests/test-dev-activation.sh
```

All packaging tests isolate `HOME`/XDG directories and stub any session bus
call, so they never touch the live session.

If another build/test is running in this checkout, serialize Python suite runs
with `flock .git/sill-worker.lock`.

## Recoverability

- Every file installed by the desktop module is recorded in
  `$XDG_DATA_HOME/sill-desktop/install-manifest.txt`; uninstall removes only
  manifest-listed files and only `rmdir`s directories it owns when empty. The
  backend uses install-time markers and only removes files carrying its marker.
  An unrelated extension directory without `.installed-by-sill-desktop` is
  refused rather than overwritten.
- If installation stops partway (for example a missing release binary or
  `glib-compile-schemas`), rerun `./packaging/install.sh` after fixing the
  cause, or run `./packaging/uninstall.sh` to remove the partial install.
  User data is not touched either way.
- To recover user data: it remains in `$XDG_DATA_HOME/sill` across uninstall.
  Back it up before using `--purge-data`; there is no built-in undelete.
- `--purge-data` refuses a symlinked `$XDG_DATA_HOME/sill` and never removes
  `sill-*` development profile directories.
- Uninstall leaves unrelated files in XDG directories untouched; if a
  non-empty extension or font directory remains because it contains files the
  installer did not write, remove those files manually after inspecting them.

## Known limitations

- Per-user installation only; no system-wide install, package-manager
  integration, `.deb`/`.rpm`/Flatpak artifact or automatic updates are provided.
- The install/uninstall entry points run from this checkout. The backend's
  `install.py` is copied into the prefix, but the desktop module's uninstall
  needs the checkout's `packaging/desktop/uninstall.sh` and templates.
- The GNOME Shell extension targets Shell 50 and is installed disabled; the
  user must log out/in and enable it explicitly. Enabling it automatically
  would alter the live session, which packaging deliberately avoids.
- Runtime prerequisites (PyGObject/`gi`, session D-Bus, GNOME Shell 50,
  fontconfig/`fc-cache`) are not bundled. `--build` needs a working Rust
  toolchain and GTK4/libadwaita build dependencies.
- Login startup only starts the backend service; it does not launch the reader
  window or enable the shelf extension, and it is off unless opted into.
- No model or runtime assets are downloaded by design; Sill remains offline
  with respect to packaging.
- Session D-Bus activation is refreshed automatically only when the session
  bus is reachable and supports `ReloadConfig` (session `busctl`/`dbus-send`).
  GNOME Shell still needs a logout/login to discover a newly installed
  extension and schema. Development profiles are wired with
  `packaging/dev-activation.sh` (profiled activation files and a `NoDisplay`
  desktop entry) rather than the product installer.
- The clean-install test verifies files and environment isolation, not a live
  GNOME Shell session; live-session behavior is covered by the phase 5/6
  harnesses under `shelf/tests/`.

## Release notes — Sill 0.2.0 (service contract 1)

- Added a single per-user entry point, `packaging/install.sh`, composing the
  backend service and desktop modules, with optional `--build`,
  `--start-at-login`, `--prefix` and `--dry-run`.
- Added reversible removal with `packaging/uninstall.sh`; user data under
  `$XDG_DATA_HOME/sill` is preserved by default and removed only with explicit
  `--purge-data`.
- Installs the Python service package, `sill-service`/`sill-backend` launchers,
  Rust binaries (`sill`, `sill-shelf`, optional `sill-reader`), application
  entry, three D-Bus activation files, the GNOME Shell shelf extension with a
  freshly compiled schema, and the seven bundled IBM Plex / Newsreader fonts
  with their OFL 1.1 license texts.
- Installation never launches Sill, enables the extension, touches the live
  GNOME session, or enables login startup unless explicitly requested.
- All installed paths derive from XDG base directories and the install prefix;
  installed artifacts contain no hardcoded user or development-profile paths.
- Added isolated clean-install verification and documentation for
  requirements, commands, recoverability and known limitations.
