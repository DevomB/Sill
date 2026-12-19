# Phase 4: Rust reader, library and settings

Agent A: implement native Rust reader content, article navigation, exact source text, term notes/context, narrow-window behavior, partial boundaries and deeper links, plus the reader without AI text, the Keep toggle and the written-by line.

Agent B: implement native Rust app shell and five settings tabs, persisted controls, themes, typography, focus/keyboard and accessibility; connect settings to the actual service. Implement the Library (Kept, All saved) and local search as a view of the same application window.

Together: wire real service data, test offline cached reading and offline search, compare Ink/Paper with the approved export and refine interactions. Keep I/O/model work off the UI thread. Notes off shows only original source text. Where DESIGN_REQUESTS.md still lists a difference, follow the brief, and leave its undefined cases unbuilt.

Gate: responsive Rust application windows, faithful approved design, honest provenance/access states, working settings and meaningful reader/keyboard integration checks. No Python frontend.

## Phase record

Kept by the integration owner.

- **Authorization.** The user authorized phase 4 on 2026-12-19 09:39: "Start phase 4". Cohort: six omp RPC workers on this checkout at the phase-3 green baseline `3e88406` (phase 3 closed): `prime` (integration owner), `reader` (Agent A), `shell` (Agent B), `source`, `model` and `shelf` (standby/refinement). Constraints: no model or runtime download; no live model requests without the user's go-ahead; no shell code loaded into the user's live GNOME session without the user's go-ahead; only real sources ship; never invent bodies or links; keep I/O and model work off the UI thread; leave DESIGN_REQUESTS.md undefined cases unbuilt.
- **Cohort session IDs.** `prime` 2653abe2-b199-40b6-8f12-94c303d7779d; `reader` a423e408-b2de-4fa5-866b-81e0add9975e; `shell` 39680778-422d-4b6f-9a88-d6a4bb46ff62; `source` 855154c0-bc56-4fd8-ad18-e9f029721c70; `model` 51890edf-0945-4e45-8ce4-6ed83ce7a6e4; `shelf` 2e23e258-c7e0-4565-b914-779f75d60f46.
- **Owned paths.** `prime`: `contract/**`, `app/Cargo.toml`, `app/Cargo.lock`, this record, `report/phase-4/**`, cross-review, integration and the gate. `reader` (Agent A): `app/reader/**` and the reader CLI bug. `shell` (Agent B): `app/shell/**` (app shell, settings, library, local search). `source`, `model`, `shelf`: standby/refinement on their existing service/shelf paths as dispatched; no new shared-interface change without `prime` coordinating. Workers edit and stage only their own paths; Git operations and builds take `flock .git/sill-worker.lock`.
- **Integration owner.** `prime`.
- **Contract revision.** r13 (unchanged at phase-4 start; `python3 contract/check.py` green at `3e88406`). Any phase-4 contract change is owned by `prime` and acknowledged by the affected worker before editing.
- **Worker briefs.** `report/phase-4/briefs.md`.
