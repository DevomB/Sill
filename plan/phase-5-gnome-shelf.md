# Phase 5: desktop shelf and GNOME integration

Both workers stay in phase 5 until the shared gate passes.

Agent A: implement the phase-1 selected minimal GNOME bridge, true desktop-layer placement, focus shortcut, monitor/work-area handling and lifecycle cleanup.

Agent B: implement shelf UI and client state on the route the user chose from the phase-1 comparison; GJS is explicitly permitted. Implement disclosure, scoped feedback/Undo, Keep, the Library button, freshness/seen state and pending selection behavior, and the rows and states without AI text: opening lines, Preparing, summaries off and first launch.

Together: test the actual shelf above wallpaper and below ordinary windows, input/focus, one open summary, cache-only interactions, disabled/ready actions, reconnect, themes and reduced motion. Cross-review and refine on the target GNOME session.

Gate: actual layering and focus evidence, complete shelf interactions and approved keyboard map, no focus stealing or notifications (the summaries-off case is a status line, not a notification), and measured compliance with the memory tiers. Repeated enable/disable must remove owned actors, timers, subscriptions, signal handlers and pending jobs without orphaned processes or accumulating retained resources.
