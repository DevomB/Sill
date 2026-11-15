# Phase 2: local data and service contract

Both workers stay in phase 2 until the shared gate passes.

Agent A: implement Python persistence/migrations, settings, private service operations, feedback/Undo, local-day call ledger, kept articles, the local search index and the retention rules.

Agent B: implement Rust client/data types and contract/error tests; jointly exercise restart, selections, feedback and validation against A's service.

Together: integrate a real client/service flow early, reconcile schema/version errors, test unauthorized/malformed input and atomic updates, then cross-review fixes.

Gate: durable cache/settings/state, authenticated local operations, consistent Rust/Python contract and passing integration checks. No model calls are needed for this phase's tests.
