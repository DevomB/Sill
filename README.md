# Sill

A personal GNOME desktop reading tool for economics, finance, quantitative finance, AI and technology.

Sill keeps a small shelf of current articles behind your windows, with factual rewritten headlines, short summaries and concept notes. Articles open in a native GTK4 reader with a library, local search, saved articles and reading settings. A local Python service fetches, ranks and prepares articles, including explanations and scheduling, without turning the desktop into a feed reader.

**Status:** implemented through phase 7 as Sill 0.2.0 (service contract 1), targeting Fedora 44, GNOME Shell 50 and Wayland. Live desktop refinement and acceptance are ongoing.

## Architecture

| Part | Location | Role |
| --- | --- | --- |
| Application | `app/shell`, `app/reader` | Rust GTK4/libadwaita reader, library and settings |
| Shelf | `app/shelf` | Rust GTK4 shelf window pinned below ordinary windows |
| Client | `app/client` | Shared D-Bus client and document types |
| Service | `service/sill` | Python backend for feeds, retrieval, ranking, model calls, scheduling and local storage |
| Shell integration | `extension` | GNOME Shell extension that pins the shelf |
| Contract | `contract` | Shared service contract and checks |
| Packaging | `packaging` | Per-user install, D-Bus activation and uninstall |
| Design and history | `design`, `plan`, `report` | Approved design, phased plan and verification records |

## Quick start

Requirements: Linux with GNOME Shell 50, Python 3 with PyGObject, `glib-compile-schemas`, and — when building — a Rust toolchain. The shelf extension currently targets GNOME Shell 50.

```sh
./packaging/install.sh --build
```

Log out and back in once so GNOME Shell notices the new extension directory and schema, then enable the extension explicitly:

```sh
gnome-extensions enable sill-shelf@sill.invalid
```

Start Sill from the desktop application entry (`Sill`) or by running `sill`. The application, shelf and backend start on demand through session D-Bus activation. Installation does not launch Sill, alter GNOME settings, or enable login startup unless `--start-at-login` is passed.

To uninstall while preserving user data:

```sh
./packaging/uninstall.sh
```

See [packaging/README.md](packaging/README.md) for install options, development profiles, the installed layout and clean-install tests.

## Development

Build and test the Rust workspace from `app/`:

```sh
cd app
cargo test --workspace
```

Run the service tests and contract check from the repository root:

```sh
PYTHONPATH=service python3 -m unittest discover -s service/tests -q
python3 contract/check.py
```

Verify the packaging flow in a disposable home directory:

```sh
./packaging/tests/test-clean-install.sh
```

## Documentation

- [Product brief](PRODUCT_BRIEF.md) — confirmed requirements
- [Approved design](design/sill-design/START-HERE.md) — visual and interaction design
- [Phased plan](plan/phase-1-foundation.md) — architecture through delivery
- [Packaging guide](packaging/README.md) — install, uninstall and activation details
- [Verification reports](report/phase-7/integration.md) — phase evidence
