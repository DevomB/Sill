# Phase 2: local data and service contract

Ownership is the table agreed at the end of phase 1 (`report/phase-1/joint.md`), confirmed in the handshake.

Agent A: implement Python persistence/migrations, settings, private service operations, feedback/Undo, local-day call ledger, kept articles, the local search index, the retention rules, and reset and export.

Agent B: implement the Rust client and data types that the application and the shelf share, with contract/error tests; jointly exercise restart, selections, feedback and validation against A's service.

Together: integrate a real client/service flow early, reconcile schema/version errors, test unauthorized/malformed input and atomic updates, then cross-review fixes.

Gate: durable cache/settings/state, authenticated local operations, consistent Rust/Python contract and passing integration checks. No model calls are needed for this phase's tests.
