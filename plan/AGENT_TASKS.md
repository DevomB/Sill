# Two-worker task allocations

The user creates and manages Agent A and Agent B. These labels identify planned responsibilities, not active agents. Both work on the same phase; neither starts the following phase independently.

| Phase | Agent A | Agent B | Joint integration/refinement |
|---|---|---|---|
| 1 | Assess Python service, persistence, sources/CLI constraints and IPC options; review design/data requirements. | Assess Rust GTK4/libadwaita, native reading/notes/settings, and minimal GNOME desktop-layer routes. | Agree architecture, data/IPC contracts, tests, risks and phase gates; cross-review both proposals. |
| 2 | Build local persistence, settings and authenticated service endpoints. | Build Rust client/data types and contract tests against the service; cover cache/restart/feedback cases with A. | Run one local end-to-end data flow and reconcile schemas, errors and lifecycle behavior. |
| 3 | Implement feed collection, extraction, deduplication and full/partial access handling. | Implement Sonnet CLI adapter, schemas, usage accounting, scheduler and failure handling in the Python service. | Test selection/personalization, provenance, caching, limits and four-hour/wake behavior as one pipeline. |
| 4 | Implement Rust reader content, notes, article navigation and source/AI separation. | Implement Rust application shell/settings/theme/accessibility and preference-to-service wiring. | Compare both themes with the approved design; exercise reader/settings interactions against real service state. |
| 5 | Implement the minimal GNOME bridge, layering, keybinding and lifecycle work using the phase-1 selected route. | Implement the shelf UI/state/feedback/disclosure and connect it to the Rust client/service. | Verify true stacking, focus, pending selections, monitor/work-area behavior and cleanup in GNOME. |
| 6 | Lead service/source/CLI/budget/offline/concurrency integration tests; fix assigned defects. | Lead visual/keyboard/notes/feedback/desktop interaction tests; fix assigned defects. | Both reproduce and cross-review issues, retest fixes, and close acceptance gaps before moving on. |
| 7 | Prepare service packaging, startup/shutdown, diagnostics, data preservation and backend documentation. | Prepare Rust desktop/extension/assets packaging, fonts/licenses, installation and UI documentation. | Test a clean user install and removal, verify rollback/data preservation, and produce an evidence-based release handoff. |

## File ownership

Before each phase starts, the workers propose explicit file ownership for that phase. Ownership is temporary and phase-specific. Shared schemas/tokens or cross-owned files require coordination before edits. The user resolves conflicting decisions; the advisor records them.

The advisor may run read-only review and existing verification commands, maintain this plan, and perform explicitly requested repository administration. Application code, tests, scripts, packaging implementation and fixes belong to the workers.
