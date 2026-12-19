# Phase 5: desktop shelf and GNOME integration

Agent A: implement the GNOME Shell extension that pins the shelf window: true desktop-layer placement, focus shortcut, monitor/work-area handling and lifecycle cleanup.

Agent B: implement the shelf's interface and client state as the pinned GTK window on the shared Rust client. Implement disclosure, scoped feedback/Undo, Keep, the Library button, the Refresh button, freshness/seen state and pending selection behavior, and the rows and states without AI text: opening lines, Preparing, summaries off and first launch.

Together: build what `report/phase-1/b-desktop.md` lists as this route's costs and proposals: no window shown until the extension answers, the moment of focus when the last other window is minimized, the renderer's cold start, colours that hold while the window is unfocused, pinning only a window whose process owns the shelf's bus name, and the extension starting and stopping the shelf. Test the actual shelf above wallpaper and below ordinary windows, input/focus, one open summary, cache-only interactions, disabled/ready actions, reconnect, themes and reduced motion. Test `shelf.mark_seen` on its own, because it sets the size of the next selection: a look is pointer entry, a click or the shortcut as the extension confirms it, never GTK's `is-active`. Cross-review and refine on the target GNOME session.

Gate: actual layering and focus evidence, complete shelf interactions and approved keyboard map, no focus stealing or notifications (the summaries-off case is a status line, not a notification), and measured compliance with the memory tiers. Repeated enable/disable must remove owned actors, timers, subscriptions, signal handlers and pending jobs without orphaned processes or accumulating retained resources.

## Carried into this phase (user instruction, 2026-12-19)

- **Model chain switch to the free Cheaper Inference API.** `PRODUCT_BRIEF.md` Model processing now names free Cheaper Inference models called over its API with the user's CI key: `beam-contributor` primary, `glyph-cluster` fallback when the first is unavailable; no paid Claude or GPT. Phase 3/4 code still implements the contract r13 `claude` and `codex` CLI adapters. Replace the adapters with the CI API call, read the key from the user's config at runtime (never copy it), and update the contract, schemas, tests, `models.check`/status and the written-by record to match. Do not make paid Claude or Codex requests.
- **Live model sample read.** One bounded live model request per model in the new chain with the CI key, as acceptance A20 requires, once the CI API call is in place.
