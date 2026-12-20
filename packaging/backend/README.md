# Sill backend packaging

The backend half of a per-user Sill installation: the Python service, its launchers,
D-Bus session activation, opt-in login startup and a diagnostics command. It is standard
library only and never hardcodes a user or machine path. The desktop half (Rust binaries,
fonts, desktop entries, GNOME Shell extension and shelf activation) lives in
`packaging/desktop/`; the top-level `packaging/install.sh` and `packaging/uninstall.sh`
drive both.

Installing or removing the backend writes/removes files and, when a session bus is
reachable, asks `org.freedesktop.DBus` to reload its activation configuration
(`org.freedesktop.DBus.ReloadConfig`) so the service `.service` file is picked up without
a logout. It never launches Sill, starts/restarts a service, connects to Sill's own bus
name, downloads anything or calls a model. It never touches `~/.local/share/sill*` except
`uninstall --purge-data`, which removes only the installed product's
`$XDG_DATA_HOME/sill` directory and never a development profile's data. Set
`SILL_SKIP_DBUS_RELOAD=1` to disable the reload call (used by the top-level installer so
the composed backend+desktop install reloads once).

## Layout

All directories are derived from `PREFIX`, `HOME` and the XDG base directories:

| Path | Purpose |
| --- | --- |
| `$BINDIR/sill-service` | POSIX wrapper: `python3 -m sill "$@"` with `PYTHONPATH` set to the installed service root |
| `$BINDIR/sill-backend` | POSIX wrapper for this module: install/uninstall/autostart/diagnostics |
| `$LIBDIR/sill/service/sill/` | Installed service package (data files included; no `__pycache__`) |
| `$LIBDIR/sill/install.py` | Installed copy of the packaging module |
| `$LIBDIR/sill/sill-service.desktop.in` | Autostart template |
| `$LIBDIR/sill/install.json` | Marker recording the generated paths, service version and contract |
| `$XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.Service.service` | D-Bus session activation for the service launcher |
| `$XDG_CONFIG_HOME/autostart/invalid.sill.Sill.desktop` | Login startup entry, installed only on opt-in |
| `$XDG_DATA_HOME/sill/` | User data (default product profile; created mode 0700 by the service on first start) |

The desktop package owns `$BINDIR/sill`; the backend intentionally does not install or
replace that name. The desktop entry launches the shelf/application; GNOME session D-Bus
activation starts `sill-service` on demand.

Defaults: `PREFIX=$HOME/.local` (`SILL_PREFIX`/`PREFIX` may override), `BINDIR=$PREFIX/bin`,
`LIBDIR=$PREFIX/lib`, `XDG_DATA_HOME=$HOME/.local/share`,
`XDG_CONFIG_HOME=$HOME/.config`. `SILL_*` path variables take precedence for the packaging
scripts; CLI flags override them.

## Commands

```sh
# from a checkout, or replace with an installed $LIBDIR/sill/install.py
python3 packaging/backend/install.py install [--prefix DIR] [--dry-run] [--start-at-login]
python3 packaging/backend/install.py uninstall [--prefix DIR] [--dry-run] [--purge-data]
python3 packaging/backend/install.py autostart enable|disable|status
python3 packaging/backend/install.py diagnostics [--profile NAME] [--json]
python3 packaging/backend/install.py --version      # or: version
```

`packaging/backend/install.sh` and `uninstall.sh` are POSIX convenience wrappers around the
same module. The top-level `packaging/install.sh` calls `install.py` directly with the
exported `SILL_REPO_ROOT`, `SILL_PREFIX`, `SILL_BINDIR`, `SILL_LIBDIR`,
`SILL_XDG_DATA_HOME`, `SILL_XDG_CONFIG_HOME`, `SILL_SOURCE_SERVICE`, `SILL_PYTHON`,
`SILL_DRY_RUN`, `SILL_START_AT_LOGIN` and (for removal) `SILL_PURGE_DATA`; the Python module
also accepts the same values through flags (the flags win).

- `install` copies the service package, writes wrappers, the D-Bus activation file and the
  install marker, then asks a reachable session bus to reload its activation configuration.
  It is idempotent and leaves existing user data untouched. With `--dry-run` it prints every
  planned action and changes nothing (and makes no bus call).
- `install --start-at-login` additionally writes the autostart entry. An existing entry at
  that path that this package did not write is never overwritten (install fails with an
  error before touching it).
- `uninstall` removes only artifacts owned by this package (wrappers carrying the package
  marker, the D-Bus file naming `invalid.sill.Sill.Service`, the installed service tree and
  managed autostart entries). An unmanaged autostart file is left alone. User data survives
  by default; `--purge-data` removes only `$XDG_DATA_HOME/sill` (the product data directory,
  not `sill-dev-*`).
- `autostart enable|disable|status` manages the same opt-in entry directly; `enable` requires
  the installed service launcher so it cannot create a broken entry. `status` prints whether
  the managed entry is present.
- `sill-backend --version` (or `version`) prints `sill <service version> (contract <N>)`.
- `sill-backend diagnostics` reports the service version/contract, profile, bus name, object
  path, data directory state (mode, privacy, ownership, writability), store/lock paths and
  schema/revision, log location, launcher/D-Bus/autostart state and the retention rules. It
  reads metadata and store state locally, never connects to a bus and never calls the
  network or a model. `--json` emits the same document as machine-readable JSON.

## Login startup (`general.start_at_login`)

`general.start_at_login` is stored in the settings document for every profile. For the
installed product (empty `SILL_PROFILE`) changing it now also syncs the operating system's
autostart state: writing the setting to `true` writes
`$XDG_CONFIG_HOME/autostart/invalid.sill.Sill.desktop` pointing at the installed
`sill-service` launcher, and `false` removes that file if it carries our marker.
Development profiles never modify the OS autostart state, so development cannot change the
live session; their setting remains a stored value only.

This autostart file starts only the background service (`sill-service`), not the shelf or
extension. The entry is written with the marker line `# Sill login startup entry (managed
by sill-service)` and `X-GNOME-Autostart-enabled=true`. It is written only when the launcher
exists; if a user's own unmanaged file occupies the path, sync refuses to overwrite or
delete it (the setting still saves, and the service logs a line on stderr). The same rules
apply to the installer's `--start-at-login` option and `sill-backend autostart`.

Enabling startup does not start Sill immediately. Log out and back in (or start
`sill-service` / activate the bus name) for the entry to take effect. Enabling the GNOME
Shell extension remains a separate explicit step.

## Service startup, shutdown and data directory

`sill-service` is a thin POSIX wrapper: it prepends the installed `$LIBDIR/sill/service` to
`PYTHONPATH` and runs `python3 -m sill "$@"`. `SILL_PYTHON` selects a different Python
interpreter. It leaves `SILL_PROFILE`, `SILL_DATA_DIR` and `XDG_*` from the environment
untouched, so the installed product runs with the empty profile (bus
`invalid.sill.Sill.Service`, data `$XDG_DATA_HOME/sill`) while development profiles remain
explicit overrides. The service imports GTK/Gio only through `python3-gi` at run time; the
packaging tools and diagnostics do not need `gi`.

Behavior of the service process (`service/sill/__main__.py`, `dbus_transport.py`):

1. Sets a restrictive umask (077), validates the profile and the data directory.
2. Prepares `$XDG_DATA_HOME/sill` with mode 0700. It refuses a non-absolute path, a
   directory owned by another user, or a directory others can enter/read (`mode & 077`); it
   never changes an existing accepted directory's mode. On first start it also creates the
   SQLite store `sill.db` and lock file `lock` with owner-only permissions.
3. Takes an exclusive lock on `lock`. A second service for the same profile exits with
   status 4 and `sill: refused: a Sill service is already running for this profile.` It
   does not queue or take over the bus name.
4. Owns the well-known bus name with `DO_NOT_QUEUE`, runs migrations, serves the contract-1
   JSON D-Bus API (`invalid.sill.Sill.Service1` at `/invalid/sill/Sill/Service`).
5. On `SIGTERM` or `SIGINT` shuts down cleanly with status 0: stops the updater, unregisters
   objects, releases the bus name and lock, checkpoints/closes the store. Other startup
   failures use status 2 (usage), 3 (bus unavailable) or 5 (store too new/unreadable); the
   message is printed to stderr as `sill: <message>`.

Logs go to stderr only (`sill: ...` lines); there is no persistent log file. Under D-Bus
activation or autostart the session manager or journal captures stderr. The default profile
is activated by writing the D-Bus service file; development profiles run from the checkout
with `python3 -m sill --dev` and their own `SILL_PROFILE`/`SILL_DATA_DIR`. To activate
development profiles on demand too, `packaging/dev-activation.sh --profile <dev-name>`
writes matching `.DevX.service` files for the service, application and shelf and refreshes
the session bus (never part of the installed product).

## Persistence, migration, retention, export and reset

- **Storage**: `$XDG_DATA_HOME/sill/sill.db` (SQLite, WAL, `synchronous=full`,
  `foreign_keys=on`, `secure_delete=on`) plus `lock`. Schema migrations run transactionally
  at startup; a store written by a newer schema is refused with status 5 rather than
  downgraded. Existing data is preserved across install, upgrade/reinstall and uninstall.
- **Retention** (`retention.py`): a saved article expires **14 days** after it was fetched
  unless it is kept, part of a shown or waiting selection, or an explainer (`primer`).
  `Clear` removes saved articles regardless of age except kept articles, selection rows and
  explainers still linked from a staying article. Kept articles remain until the user
  removes them. Feedback, hidden-article records and read-to-the-end records never expire;
  read records outlive their article until "Reset learning". The daily model-call ledger
  survives retention and Clear and counts 40 calls per local day by default (setting range
  2–64). A sweep runs at startup and hourly.
- **Export** (`export.py`): creates exactly one new zip file (mode 0600, never overwrites) in
  the chosen directory with `manifest.json` (format, service version, contract, schema
  version, exported time, record counts), `settings.json`, `feedback.jsonl`,
  `hidden.jsonl`, `reading.jsonl`, `calls.jsonl` and kept articles under `kept/`. It
  includes no credentials, model keys or hidden prompt state.
- **Reset learning** (`reset.py`): deletes feedback and read-to-the-end records and restores
  default interests/levels; kept/saved/hidden articles and other settings stay.
- **Reset everything**: requires a successful export first, then removes all user content,
  settings and the call ledger while keeping the store revision counter and `created_at`.
- **API**: Clear, export and both resets are the service's `data.clear`, `data.export` and
  `data.reset` methods on `invalid.sill.Sill.Service1`; the packaging tools never call them
  implicitly.

## Known limits

- Login startup starts the background service only; the shelf/application UI and the GNOME
  Shell extension have their own startup/enable paths owned by the desktop package.
- The settings-to-autostart sync applies to the installed product profile only (by design;
  development profiles never touch hosted session startup). If the user moves
  `XDG_CONFIG_HOME` after installing with `--start-at-login`, the old entry path is recorded
  in `install.json` and is removed by uninstall; re-run `autostart enable` in the new
  location to create the entry there.
- There is no persistent log file; diagnostics points at stderr/journald.
