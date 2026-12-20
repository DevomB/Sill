# Sill / news-list-n-hop

A personal GNOME desktop reading tool: five articles on a shelf behind your windows, with factual rewritten headlines, short summaries and a reader. Planned, not yet built.

| File | Holds |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Roles, authorization and how the two workers coordinate |
| [PRODUCT_BRIEF.md](PRODUCT_BRIEF.md) | The confirmed requirements |
| [plan/ACCEPTANCE.md](plan/ACCEPTANCE.md) | The evidence each requirement needs |
| [plan/DESIGN_REQUESTS.md](plan/DESIGN_REQUESTS.md) | Where the brief overrides the design, and open requests to Claude Design |
| [design/sill-design](design/sill-design/START-HERE.md) | The approved design |

## Phases

1. [Architecture and feasibility](plan/phase-1-foundation.md)
2. [Local data and service contract](plan/phase-2-local-service.md)
3. [Sources, model processing and scheduling](plan/phase-3-article-pipeline.md)
4. [Rust reader, library and settings](plan/phase-4-reader-settings.md)
5. [Desktop shelf and GNOME integration](plan/phase-5-gnome-shelf.md)
6. [Integrated refinement and acceptance](plan/phase-6-integration.md)
7. [Packaging and delivery](plan/phase-7-delivery.md)

Each phase starts and ends on the user's instruction.

## Packaging and installation

Phase 7 delivers Sill 0.2.0 (service contract 1) as a per-user install built from this checkout:

```sh
./packaging/install.sh --build     # build release binaries if needed, then install for the current user
./packaging/uninstall.sh           # remove installed files; preserve ~/.local/share/sill user data
./packaging/uninstall.sh --purge-data
./packaging/tests/test-clean-install.sh
```

Installation does not launch Sill, enable the extension, alter the live GNOME session, or enable login startup unless `--start-at-login` is passed. See [packaging/README.md](packaging/README.md) for requirements, options, installed layout, recoverability, known limitations and 0.2.0 release notes, and [report/phase-7/integration.md](report/phase-7/integration.md) for phase-7 verification evidence.
