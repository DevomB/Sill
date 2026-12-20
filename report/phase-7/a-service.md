# Phase 7 Agent A — Backend packaging report

## Summary

Backend packaging is implemented as a stdlib-only Python installer module plus POSIX shell
wrappers, a managed opt-in login-startup entry, a versioned backend CLI/diagnostics command,
a README for the backend package, and integration tests that operate only in throwaway
`HOME`/`XDG` trees. Install and remove are reversible; user data in the product data
directory is preserved across both unless `--purge-data` is explicitly requested. Nothing in
the packaging tools launches Sill, enables login startup by default, or runs network/model
calls.

## Commits

Implementation commit: `ef04ca60da8d16ddd6a99175ca2eece5c77c9175`
("phase 7: package and test the backend service"), parent `feb8e7214065526434400ad6cbbb200c94b1b456`.

Report commit is the commit containing this file (parent is the implementation commit).

## Files owned and changed

- `packaging/backend/install.py` — installer/uninstaller, autostart manager, diagnostics,
  `sill-backend` CLI. Supports `PREFIX` / `SILL_PREFIX`, `BINDIR` / `SILL_BINDIR`,
  `LIBDIR` / `SILL_LIBDIR`, `XDG_DATA_HOME`, `XDG_CONFIG_HOME` and matching flags.
- `packaging/backend/install.sh`, `packaging/backend/uninstall.sh` — POSIX wrappers.
- `packaging/backend/sill-service.desktop.in` — opt-in autostart template with marker
  `# Sill login startup entry (managed by sill-service)`.
- `packaging/backend/README.md` — layout, startup/shutdown, opt-in login startup, persistence,
  migration/retention, export/reset, diagnostics and limits.
- `packaging/tests/test_backend_packaging.py` — 5 integration tests using throwaway trees.
- `service/sill/autostart.py` — minimal autostart writer/sync helper for the installed product
  profile, with protection for unmanaged/symlink entries.
- `service/sill/core.py` — after a successful `settings.set` changing
  `general.start_at_login` in the installed product profile (`profile == ""`), calls
  `autostart.sync`; dev profiles never change OS login startup. No API/contract change.

Installed layout (defaults):

- `$PREFIX/bin/sill-service` — runs the installed service package with `PYTHONPATH` set.
- `$PREFIX/bin/sill-backend` — installed backend CLI/diagnostics; embeds install-time
  `SILL_PREFIX`/`BINDIR`/`LIBDIR` defaults, while XDG paths remain runtime env-driven.
- `$PREFIX/lib/sill/install.py`, `install.sh`, `uninstall.sh`, `sill-service.desktop.in`,
  `install.json`, and `$PREFIX/lib/sill/service/sill/**`.
- `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.Service.service` — session activation
  pointing at `$PREFIX/bin/sill-service` (`Exec=`).
- `$XDG_CONFIG_HOME/autostart/invalid.sill.Sill.desktop` — created only with
  `install --start-at-login`, `sill-backend autostart enable`, or product setting sync.
- Product data remains `$XDG_DATA_HOME/sill` (created mode 0700 by the service, not by
  install/diagnostics).

No `/home/kryptik`, checkout path, dev profile name, or machine-specific path is embedded in
installed files; D-Bus and autostart paths derive from env at runtime.

## Startup, shutdown, single instance

`$PREFIX/bin/sill-service` is `#!/bin/sh`, uses `${SILL_PYTHON:-python3}`, computes its
installed service path relative to itself, sets `PYTHONPATH`, and `exec`s
`python3 -m sill "$@"`. The service owns `invalid.sill.Sill.Service` (product profile) and
exits: `0` after SIGTERM/SIGINT clean shutdown, `2` bad arguments, `3` missing display,
`4` single-instance lock held (`sill: refused: a Sill service is already running for this
profile.`), `5` store/migration failure. On first start the data dir is created mode 0700,
store/lock files mode 0600, and a second instance for the same profile is refused without
disturbing the first. Activation via D-Bus session starts the same launcher on demand.

Diagnostics:

- `sill-backend --version` / `sill-backend version` prints `sill 0.2.0 (contract 1)`.
- `sill-backend diagnostics [--json] [--profile ...]` reports version, contract, service
  package, Python/gi availability, profile, bus name, object path, data dir path and mode/
  privacy/ownership, store schema/revision (read-only; never creates or migrates), lock/log
  paths, launchers, D-Bus activation file, autostart state and setting, and retention rules.
  It makes no network/model calls and does not connect to the bus.

## Opt-in login startup

Setting `general.start_at_login` existed but had no OS autostart writer in the baseline
shelf shell. It is now synced when the installed service handles `settings.set` for that
field in the product profile (`profile == ""`): true writes the managed XDG autostart entry
when `$PREFIX/bin/sill-service` exists; false removes only a marker-bearing entry. Enable
refuses to overwrite an unmanaged or symlink entry; disable refuses to remove one. If the
launcher is absent or the entry is unmanaged, the setting is still stored and the service
logs `autostart: login startup unchanged (service launcher absent or entry not ours)`.
Development profiles (`SILL_PROFILE` set) never touch the live session's autostart. Plain
install does not launch Sill or enable startup.

## Verification

Run on the final code (after the autostart guard edits), under
`flock .git/sill-worker.lock`:

1. `PYTHONPATH=service python3 -m unittest discover -s packaging/tests -p "test_backend_packaging.py" -q`
   → `Ran 5 tests in 1.425s`, `OK`.
   Covers: dry-run; default and custom prefix/XDG installs; versioned `install.json`;
   D-Bus activation target; no forbidden/machine paths or checkout paths; diagnostics text
   and JSON; non-mutating diagnostics on absent store; autostart enable/status/disable;
   reversible uninstall preserving data and mode 0700; `--purge-data` removing only product
   data dir; unmanaged autostart preservation; product `settings.set` sync and dev-profile
   isolation; installed service on a private `dbus-daemon` (mode 0700 data dir, 0600 store/
   lock, second instance exit 4, clean SIGTERM exit 0, restart after lock release).
2. `PYTHONPATH=service python3 -m unittest discover -s service/tests -q`
   → `Ran 513 tests in 9.921s`, `OK`.
3. `python3 contract/check.py`
   → exit 0; all case groups ok (`article.json` 13, `data.json` 24, `errors.json` 21,
   `events.json` 6, `feedback.json` 16, `library.json` 10, `offsets.json` 34,
   `pipeline.json` 10, `service.json` 5, `settings.json` 5, `shelf.json` 17) and
   `ok the largest answer of each small method (4 methods)`.

Earlier manual checks also verified installed `sill-backend --version`, diagnostics,
autostart enable/disable/status and private-bus start/stop/single-instance refusal. No
live dev service or live `~/.local/share/sill-dev-a` / `dbus-1` DevB files were touched
(read-only `ls`/stat only).

## Known limitations / notes

- The product `sill` CLI launcher is owned by the desktop/CLI packaging agent; this agent
  provides `sill-service` and `sill-backend`. Use `sill-backend --version` for the backend
  version diagnostic.
- OS autostart sync is invoked only from `Service.settings_set` for the installed product
  profile. Dev profiles keep the setting stored but never write the live autostart path.
- Default launcher paths are embedded at install time. Moving an installed prefix requires
  reinstall (or passing explicit path env/flags) so wrappers and autostart `Exec=` still
  resolve; XDG paths for the autostart entry are resolved from runtime env.
- Uninstall removes only package files and the managed autostart/D-Bus entry; it intentionally
  preserves `$XDG_DATA_HOME/sill` unless `--purge-data` is passed. Unmanaged autostart files
  are never removed or overwritten.
- D-Bus session activation is installed for the product profile bus
  `invalid.sill.Sill.Service`; development profiles continue to use their own launcher/
  `SILL_PROFILE` invocation.
- The service has no persistent log file; it logs one line per event to stderr, captured by
  the session manager. Diagnostics report this explicitly.
- No service API or contract revision changes; service version remains `0.2.0`, contract `1`.
