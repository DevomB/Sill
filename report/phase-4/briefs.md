# Phase 4 worker briefs

Checkout at `3e88406`. Contract revision r13. Integration owner: `prime`.
All workers edit and stage only their owned paths and serialize Git/builds with
`flock .git/sill-worker.lock`. Read `plan/DESIGN_REQUESTS.md`: follow the brief
where it overrides the package and leave undefined cases unbuilt.

## `reader` (Agent A) — `app/reader/**`

Implement the native Rust reader content and navigation end to end on the shared
client: exact source text, article navigation, term notes and context popovers,
narrow-window behavior, partial access boundaries and deeper links, the reader
without AI text (source type styles only, nothing labelled AI), the Keep toggle,
and the written-by line. Keep I/O and model work off the UI thread; wire real
service data; notes off shows only original source text.

First fix the live-testing CLI bug: `app/reader/src/main.rs` uses
`adw::Application`, which consumes positional args as files, so
`sill-reader <article-id> [profile]` dies with "This application can not open
files." Make the documented CLI work.

Add CLI/keyboard integration checks and focused tests; commit milestones and
report to `prime` with commit, files, contract revision and checks run.

## `shell` (Agent B) — `app/shell/**`

Implement the native Rust application shell and five settings tabs wired to the
actual service: persisted controls, Ink/Paper themes, typography, focus/keyboard
and accessibility. Implement Library (Kept, All saved) and local search as views
of the same application window, offline and with no model call. Compare Ink and
Paper against the approved export and refine interactions. Keep I/O and model
work off the UI thread.

Add focused shell/Library/search tests; commit milestones and report to `prime`
with commit, files, contract revision and checks run.

## Standby crew

- `source` — `service/sill/**` source/fetch/dedup/extraction/access modules:
  answer reader/settings integration questions on the service side; finish live
  default-source proof only when the user says go-ahead (no live model calls, no
  GNOME session changes).
- `model` — `service/sill/**` ranker/model/scheduler: report state of scheduler,
  `models.check`, ledger and status integration; fix only what blocks phase-4
  reader/settings wiring; no live model calls.
- `shelf` — `app/shelf/**`, `extension/`, `shelf/**`: report shelf-side impact of
  phase-4 shell changes; do not enable extensions in the user's live GNOME
  session without explicit go-ahead.

## Gate (all)

Responsive Rust application windows, faithful approved design, honest
provenance/access states, working settings, and meaningful reader/keyboard
integration checks. No Python frontend.
