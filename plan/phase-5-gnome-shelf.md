# Phase 5: desktop shelf and GNOME integration

Agent A: implement the GNOME Shell extension that pins the shelf window: true desktop-layer placement, focus shortcut, monitor/work-area handling and lifecycle cleanup.

Agent B: implement the shelf's interface and client state as the pinned GTK window on the shared Rust client. Implement disclosure, scoped feedback/Undo, Keep, the Library button, the Refresh button, freshness/seen state and pending selection behavior, and the rows and states without AI text: opening lines, Preparing, summaries off and first launch.

Together: build what `report/phase-1/b-desktop.md` lists as this route's costs and proposals: no window shown until the extension answers, the moment of focus when the last other window is minimized, the renderer's cold start, colours that hold while the window is unfocused, pinning only a window whose process owns the shelf's bus name, and the extension starting and stopping the shelf. Test the actual shelf above wallpaper and below ordinary windows, input/focus, one open summary, cache-only interactions, disabled/ready actions, reconnect, themes and reduced motion. Test `shelf.mark_seen` on its own, because it sets the size of the next selection: a look is pointer entry, a click or the shortcut as the extension confirms it, never GTK's `is-active`. Cross-review and refine on the target GNOME session.

Gate: actual layering and focus evidence, complete shelf interactions and approved keyboard map, no focus stealing or notifications (the summaries-off case is a status line, not a notification), and measured compliance with the memory tiers. Repeated enable/disable must remove owned actors, timers, subscriptions, signal handlers and pending jobs without orphaned processes or accumulating retained resources.
