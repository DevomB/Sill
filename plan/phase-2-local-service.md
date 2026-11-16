# Phase 2: local data and service contract

Inputs from phase 1: the contract at r9 (`contract/`); the storage design and the trace from the design to stored state (`report/phase-1/a-service.md`); the client findings (`report/phase-1/b-desktop.md`); and the ownership table (`report/phase-1/joint.md`), confirmed in the handshake.

Agent A: implement Python persistence/migrations, settings, private service operations, feedback/Undo, local-day call ledger, kept articles, the local search index, the retention rules, and reset and export.

Agent B: implement the Rust client and data types that the application and the shelf share, with contract/error tests; jointly exercise restart, selections, feedback and validation against A's service.

Together: integrate a real client/service flow early, reconcile schema/version errors, test unauthorized/malformed input and atomic updates, then cross-review fixes.

Gate: durable cache/settings/state, authenticated local operations, consistent Rust/Python contract and passing integration checks, with the evidence this phase owes for the acceptance rows that name it (`plan/ACCEPTANCE.md`). The settings the service creates carry the brief's defaults. No model calls are needed for this phase's tests. Carried from phase 1 by the user's decision on 2026-11-15: layering shown on the real desktop. The user runs that demonstration after this phase's work, with the steps in `report/phase-1/b-desktop.md`, and the result is recorded before they decide whether to advance.

Not in this phase: live model requests, shell code in the live session, sources and model processing.

Design cases that bear on stored state: rows 5, 6, 10, 16 and 33 in `plan/DESIGN_REQUESTS.md`. Where one cannot be left unbuilt, build the row's suggestion in one place and name it in the handoff.

## Phase record

Kept by the integration owner.

- **Authorization.** The user to the advisor, late on 2026-11-15: "Alr instruct agents to get onto phase 2 of the project now". The advisor relayed it to both workers; neither worker has it from the user first-hand, and Agent A told the user it was starting on that relay. Phase 1 was accepted by the user the same evening with the layering demonstration carried to this phase's gate (the record in `plan/phase-1-foundation.md`).
- **Sessions.** Agent A: `news-list-n-hop-79`, id `d1abfeb2-7391-4fd1-867b-5dad92a5a712`. Agent B: `news-list-n-hop-e1`. Advisor: `news-list-n-hop-b0`.
- **Branch.** `phase-2`, created by A at `0f4299e`, the end of `phase-1` and where the advisor put `main`.
- **Owned paths.** A: `service/**` (the package `service/sill/`, its tests `service/tests/`, and `service/spike/` until phase 2 has replaced what it shows). B: `app/**` (the new crate `app/client`; `app/spike` untouched until phase 4) and `shelf/**`. Integration owner, after B's ack: `contract/**`, this record, `report/`, root files. Each worker owns the manifests and lockfiles in its own tree.
- **Integration owner.** Agent A.
- **Rules agreed.** As in phase 1: one checkout, explicit paths and `flock .git/sill-worker.lock` for every add and commit, profiles `dev-a` and `dev-b`. Every test of either worker that needs a bus runs on a bus daemon it starts itself; none touches the user's session bus. No live model request, nothing live to Wallhop, no shell code in the live session; neither worker runs `shelf/dev/live.sh`.
- **How the service is started for a test.** `PYTHONPATH=service python3 -m sill --dev`, with `SILL_PROFILE`, `SILL_DATA_DIR` and the bus address in the environment. It takes its bus name only once the store is open and migrated, and ends with status 0 on SIGTERM. Other statuses: 2 a bad argument, profile or data directory; 3 no bus, or the bus was lost; 4 a service already holds the name or the data directory; 5 the store cannot be used. `--dev` adds the `dev.*` methods and is refused without a profile; a service started without it answers them `unknown_method`.
- **Contract revision.** r10 at `0ba225b`, acked by B: what `id` may be (`schema/envelope.json`), and in the README what each event topic covers, that a request key the contract does not name is refused, the D-Bus error `AccessDenied` for a caller who is not the service's own user, what `settings.set` takes and announces, and the order of the topics, the areas and a selection's rows. Planned with B: r11 with C2 (shapes and vectors for the methods C2 builds, a params schema for each, Economics in place of Macro in the vectors), r12 with C3 (`models.check`, `update.request`, `data.clear`, `data.export`, `data.reset`).
- **Checkpoints.** C1 `service.hello`, `settings.get`, `settings.set` with its signal and `shelf.get`, across a restart: the service is ready at `0ba225b`; B's client against it is to come. C2 a filled store: selections, articles, feedback and Undo, the library and search. C3 restart, clear, export and reset, retention on a fixed clock, and the negative cases together.
- **Design cases built as the row's suggestion.** None yet. The settings the service creates are one table in `service/sill/settings.py`. One reading in it is A's and is with the advisor: the area "Economics and finance" starts at New to this, from the brief's "new to finance", where the design seeds Comfortable.
- **Ready commits, A.** `0ba225b` checkpoint C1 and contract r10.
- **Ready commits, B.** None yet.
- **Reviews.** None yet.
- **Checks, A, at `0ba225b`.** `python3 contract/check.py`: 8 files, 66 cases, exit 0. `python3 -W error::ResourceWarning -m unittest` in `service/tests`: 78 pass, 20 of them on a private bus daemon. Among those: the first path across a restart with both signals; a second service refused before it touches a store; each refused start with its status; no `dev.*` method without `--dev`; a caller the daemon cannot name refused with `AccessDenied`, shown with a real anonymous connection; a caller with another uid refused, shown with the daemon's answer substituted, since no test can become another user without root.
- **Defects.**
  1. Found by A's tests before the first commit: SQLite's shared-memory file was readable by others when the service was started with a lax umask. The database file is now created for the user alone before SQLite opens it, and the service sets its own umask.
  2. Found by A's tests before the first commit: a method name, a profile, a time and a shortcut were each accepted with a line break after them, because `$` in a Python pattern matches before a final line break. The service now matches whole strings, and `contract/check.py` reads a schema pattern's `$` as the end of the string.
- **Open concerns.** GDBus answers `Introspect`, `Ping` and `GetMachineId` on the service's object for any caller the bus admits, before the service's own check. They carry the interface description and the machine id and nothing of the user's reading.
