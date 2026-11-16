# Phase 2: local data and service contract

Inputs from phase 1: the contract at r9 (`contract/`); the storage design and the trace from the design to stored state (`report/phase-1/a-service.md`); the client findings (`report/phase-1/b-desktop.md`); and the ownership table (`report/phase-1/joint.md`), confirmed in the handshake.

Agent A: implement Python persistence/migrations, settings, private service operations, feedback/Undo, local-day call ledger, kept articles, the local search index, the retention rules, and reset and export.

Agent B: implement the Rust client and data types that the application and the shelf share, with contract/error tests; jointly exercise restart, selections, feedback and validation against A's service.

Together: integrate a real client/service flow early, reconcile schema/version errors, test unauthorized/malformed input and atomic updates, then cross-review fixes.

Gate: durable cache/settings/state, authenticated local operations, consistent Rust/Python contract and passing integration checks, with the evidence this phase owes for the acceptance rows that name it (`plan/ACCEPTANCE.md`). The settings the service creates carry the brief's defaults. No model calls are needed for this phase's tests. Carried from phase 1 by the user's decision on 2026-11-15: layering shown on the real desktop. The user runs that demonstration after this phase's work, with the steps in `report/phase-1/b-desktop.md`, and the result is recorded before they decide whether to advance.

Not in this phase: live model requests, shell code in the live session, sources and model processing.

Design cases that bear on stored state: rows 5, 6, 10, 16 and 33 in `plan/DESIGN_REQUESTS.md`. Where one cannot be left unbuilt, build the row's suggestion in one place and name it in the handoff.
