# Phase 7 — Packaging and delivery integration

Date: 2026-12-20. Scope: per-user packaging of Sill 0.2.0 (contract 1) for GNOME Shell 50 on
Linux, installable into XDG base directories with no machine-specific paths and with
reversible removal that preserves `~/.local/share/sill` unless `--purge-data` is explicit.

## Ownership and module boundary

| Area | Owner | Files | Commit |
| --- | --- | --- | --- |
| Entry points, runbook, verification | PackCoordinator | `packaging/install.sh`, `packaging/uninstall.sh`, `packaging/common/lib.sh`, `packaging/README.md`, `packaging/tests/test-clean-install.sh`, top-level `README.md` packaging section | `feb8e72` |
| Backend module | PackBackendA | `packaging/backend/**`, `packaging/tests/test_backend_packaging.py`, `service/sill/autostart.py`, `service/sill/core.py` | `ef04ca6` |
| Desktop module | PackDesktopB | `packaging/desktop/**`, `packaging/docs/desktop-user-guide.md`, `packaging/tests/test-desktop-install.sh`, `report/phase-7/b-desktop.md` | `fd57012`, `065276c` |

The coordinator did not edit `packaging/backend/**` or `packaging/desktop/**`. The two
modules expose narrow command-line interfaces that the entry points compose:

- Backend: `python3 <repo>/packaging/backend/install.py install|uninstall|autostart|diagnostics|version`
  with `--prefix`, `--bindir`, `--libdir`, `--xdg-data-home`, `--xdg-config-home`,
  `--dry-run`, `--start-at-login`, `--purge-data`. It owns the Python service package,
  `sill-backend` wrapper, service D-Bus activation, opt-in autostart entry and user data.
- Desktop: `bash <repo>/packaging/desktop/install.sh` and `uninstall.sh` with `--prefix`,
  `--bin-dir`, `--xdg-data-home`, `--dry-run` (install also takes `--repo-root` and
  `--release-dir`). It owns release binaries (`sill`, `sill-shelf`, optional `sill-reader`),
  fonts plus OFL licenses, desktop entry, shelf D-Bus activation, GNOME Shell extension and
  its install manifest.

Backend commit: `ef04ca6`.

## Composition contract (`packaging/install.sh`, `packaging/uninstall.sh`)

1. Resolve options and roots (`packaging/common/lib.sh`). Defaults are
   `PREFIX=$HOME/.local`, `BINDIR=$PREFIX/bin`, `LIBDIR=$PREFIX/lib`,
   `LIBEXECDIR=$PREFIX/libexec/sill`, `XDG_DATA_HOME=$HOME/.local/share`,
   `XDG_CONFIG_HOME=$HOME/.config`. Relative paths are resolved against the invocation
   directory; `HOME` must be non-empty and absolute. Both canonical `SILL_*` and conventional
   `PREFIX`/`BINDIR`/`LIBDIR`/`XDG_*` variables are exported to modules.
2. Unset stale dev selectors (`SILL_PROFILE`, `SILL_DATA_DIR`, `SILL_DEV_NOW`) so a caller's
   environment cannot steer the installed product into a dev profile or data directory.
3. If `--build` is given, run `cargo build --release --locked -p sill-shell -p sill-shelf
   -p sill-reader` from the repository root, with `--remap-path-prefix` for the checkout,
   Cargo home and rustup home so compile-time paths are `/build/sill`, `/build/cargo` and
   `/build/rustup` in the resulting binaries. Existing `RUSTFLAGS` are preserved. Without
   `--build`, release binaries must already exist in `app/target/release` (or
   `--release-dir`); in `--dry-run` the entry point skips the release-binary check and
  forwards dry-run plans to the modules.
4. Call backend `install.py` with explicit path/dry-run/startup flags, then desktop
   `install.sh`. Backend runs first so the service and wrapper exist before desktop assets
   are validated. Default installs do not launch Sill and do not create an autostart entry;
   only `--start-at-login` forwards `--start-at-login` to the backend.
5. Print the installed prefix, data/config roots, whether login startup was enabled, the
   explicit extension-enable instruction, and the exact removal command. The installer never
   runs `gnome-extensions enable`, `systemctl --user`, or a Sill client.
6. Uninstall runs desktop removal first, then backend removal, both with explicit paths and
   `--dry-run` or `--purge-data` as requested. Backend removal deletes only package-owned
   files and leaves `$XDG_DATA_HOME/sill` intact unless `--purge-data`; it also leaves
   `sill-dev-*` profiles and unmanaged autostart entries alone. The script reports whether
   product data was preserved or purged (and warns if purge was refused, for example on a
   non-removable target).

Installed layout (defaults):

```
~/.local/bin/{sill,sill-shelf,sill-reader?,sill-service,sill-backend}
~/.local/lib/sill/{install.py,install.json,service/sill/...}
~/.local/assets/fonts/                  fonts + IBM-Plex-OFL.txt + Newsreader-OFL.txt
~/.local/share/fonts/sill/              fontconfig-visible copies + licenses
~/.local/share/applications/invalid.sill.Sill.desktop
~/.local/share/dbus-1/services/invalid.sill.Sill.service
~/.local/share/dbus-1/services/invalid.sill.Sill.Service.service
~/.local/share/dbus-1/services/invalid.sill.Sill.Shelf.service
~/.local/share/gnome-shell/extensions/sill-shelf@sill.invalid/
~/.local/share/sill-desktop/install-manifest.txt
~/.config/autostart/invalid.sill.Sill.desktop   only with --start-at-login
~/.local/share/sill/                            product data; created by service/user, never removed by default
```
The backend module's README is authoritative for backend package internals.

## Test isolation and verification

`packaging/tests/test-clean-install.sh` runs the real entry points against a fresh
`mktemp -d` tree. It sets `HOME` to the temp root, clears `XDG_*`, `PREFIX`, `BINDIR`,
`LIBDIR` and `SILL_*` product selectors, removes session variables
(`DBUS_SESSION_BUS_ADDRESS`, `WAYLAND_DISPLAY`, `DISPLAY`, `GNOME_DESKTOP_SESSION_ID`), and
sets `XDG_RUNTIME_DIR` to a private 0700 directory. It keeps the caller's `CARGO_HOME` and
`RUSTUP_HOME` (when set) so `--build` can use local caches; compile-time path remapping keeps
the binary independent of those locations. It pre-creates a user-data sentinel under the
temp `XDG_DATA_HOME/sill` and a `sill-dev-a` sentinel to prove preservation.

Reproduce from the repository root:

```sh
# Coordinator clean install/removal suite (throwaway HOME/XDG, 53 assertions)
./packaging/tests/test-clean-install.sh

# Backend module suite (5 tests, private bus, throwaway HOME/XDG)
PYTHONPATH=service python3 -m unittest discover -s packaging/tests -p 'test_backend_packaging.py' -v

# Desktop module suite
./packaging/tests/test-desktop-install.sh

# Syntax and help smoke checks
bash -n packaging/install.sh packaging/uninstall.sh packaging/common/lib.sh \
  packaging/tests/test-clean-install.sh
./packaging/install.sh --help
./packaging/uninstall.sh --help
```

Coordinator results observed on this checkout (2026-12-20):

- `./packaging/tests/test-clean-install.sh` with `--build`: **PASS: 53 clean-install
  assertions**. Full release rebuild took ~38 s on the first run (Rust dependency graph);
  a cached rerun after remap paths stabilized took ~2.6 s and also passed 53 assertions.
- Clean-install suite covers: dry run creates nothing; default install with stray
  `SILL_PROFILE=dev-b`; all backend/desktop artifacts; `sill-backend` reports
  `sill 0.2.0 (contract 1)` with autostart disabled by default; installed text and binary
  artifacts contain no `/home/kryptik` or dev-profile strings; uninstall dry-run changes
  nothing; default uninstall preserves user data and data-directory mode; `sill-dev-a`
  survives; `--start-at-login` enables autostart and uninstall removes only the managed
  entry; `--purge-data` removes only product `sill` data; uninstall then reinstall restores
  all package-owned artifacts. Custom `--prefix`/XDG paths are covered by the backend and
  desktop module tests, and dry-run with `--prefix` is exercised by the clean-install test.
- Backend packaging suite: **Ran 5 tests in 1.430s — OK** (rerun after backend commit
  `ef04ca6`).
- Desktop packaging suite: **PASS: 31 assertions** (see `report/phase-7/b-desktop.md` for
  module-level detail).
- `bash -n` on all coordinator shell files and `--help` on both entry points exit 0.
- No live GNOME session, dev-b service, user `~/.local/share/sill-dev-a`, or real
  `~/.config/autostart` was touched by these checks.

## Acceptance mapping

- **A27 — reversible install, opt-in login startup, data preservation, no
  machine-specific paths:** satisfied for the coordinator composition by
  `packaging/install.sh` / `packaging/uninstall.sh` plus the 53-assertion isolated
  install/removal test. Defaults use XDG roots and `PREFIX`; login startup is opt-in;
  data contains a sentinel that survives default uninstall; `--purge-data` is explicit;
  installed text and executable artifacts are scanned for checkout/user/home paths and
  dev-profile names. Full recovery path is uninstall followed by reinstall (data remains).
- **A28 — documentation, diagnostics, retention and honest verification status:**
  `packaging/README.md` documents exact commands, layout, flags, environment overrides,
  recoverability, known limitations and 0.2.0 release notes; `sill-backend diagnostics`
  (backend module) reports version/contract/profile/data/log/autostart state; this report
  records commands, observed results and remaining gaps. Retention/reset/export behavior is
  owned by the service and documented in backend README; packaging never deletes data by
  default.
- **A38 — open-source room / packaging review:** packaging keeps backend and desktop behind
  explicit CLI boundaries, ships third-party font licenses (IBM Plex and Newsreader OFL)
  and does not bundle models or runtime downloads. Packaging changes no stored-state
  schema, IDs, timestamps, or adapter/transport boundaries reviewed in phase 6; the
  installed service remains the same product service with the same data directory
  semantics. Remaining distribution work (system-wide packaging, Flatpak/RPM, store
  submission) is listed under limitations, not silently claimed.

## Recoverability

- Uninstall then reinstall with the same options restores all package-owned files; user
  data and dev profiles survive default uninstall. Re-running install is idempotent
  according to module contracts.
- If an unmanaged file occupies a managed autostart path, backend install refuses before
  overwriting it (verified by backend tests); remove or move that file yourself.
- `--dry-run` on install and uninstall prints planned actions and changes nothing; use it
  first on an unfamiliar system.
- To enable login startup later without reinstalling: `sill-backend autostart enable`
  (or re-run install with `--start-at-login`); disable with
  `sill-backend autostart disable`. Check state with `sill-backend autostart status`.
- If a binary was built with `--build`, rebuild with the same entry point after source
  changes; stale binaries are overwritten in place.

## Known limitations and gaps

- Per-user installation only; no system-wide `/usr` package, RPM/Flatpak/AppImage, signing,
  or unprivileged multi-user install script (the modules can accept a custom `--prefix`,
  but system packaging is future work).
- The GNOME Shell extension is installed disabled and is not enabled or reloaded by the
  installer; the user must log out/in (or reload the Shell on a non-Wayland setup) and run
  `gnome-extensions enable sill-shelf@sill.invalid`. Live GNOME Shell verification remains
  user-gated and was not performed here.
- D-Bus activation files are installed under XDG data; an existing desktop session may not
  notice new activation files until next login. The D-Bus session bus is not reloaded by
  the installer.
- No runtime/model downloads: fonts, extension, binaries and service are local only; the
  service's model/runtime assets remain user-supplied as designed.
- Uninstall removes package-owned files, but an already-running `sill` service process is
  not forcibly killed by the coordinator entry point (the backend module owns service
  lifecycle); stop it before removal if it is running.
- `--build` requires a local Rust toolchain with the workspace dependencies available; it
  builds `sill-shell`, `sill-shelf` and `sill-reader` (`sill-reader` is optional at install
  time). Builds are not reproducible bit-for-bit across machines, though they no longer
  embed checkout/home paths.
- Full workspace/service test suites (contract check, 513 service tests, Rust workspace)
  were not re-run by this coordinator in this pass; module tests and isolated packaging
  tests were run. The main agent should run the full suite once all phase-7 commits land.

## Release notes — Sill 0.2.0 (contract 1)

- Adds per-user packaging and delivery: `packaging/install.sh` and
  `packaging/uninstall.sh` compose the backend service and GNOME desktop assets under
  XDG base directories, with `--prefix`, `--dry-run`, `--build` and opt-in
  `--start-at-login`.
- Installs the `sill` service (v0.2.0, contract 1), `sill-shelf`, `sill-reader`,
  `sill-backend`, D-Bus activation files, fonts with OFL licenses, desktop entry and the
  Sill shelf GNOME Shell extension (disabled until the user enables it).
- Removal preserves `~/.local/share/sill` user data and dev profiles by default;
  `--purge-data` is required to remove product data. No Sill process is launched and no
  login startup is enabled unless requested.
- Installer output and documentation use generic XDG paths; released binaries built via
  `--build` remap checkout, Cargo and rustup paths.

## Reproducible quick commands

```sh
# Install for the current user (builds release binaries if needed)
./packaging/install.sh --build

# Preview without changing files
./packaging/install.sh --dry-run

# Install and opt into login startup
./packaging/install.sh --start-at-login

# Remove package-owned files, preserve user data
./packaging/uninstall.sh

# Remove package-owned files and product data (explicit)
./packaging/uninstall.sh --purge-data

# Diagnose installed service state (read-only)
sill-backend diagnostics --json
```
