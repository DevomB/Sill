# Phase 5: desktop shelf and GNOME integration

Both workers stay in phase 5 until the shared gate passes.

Agent A: implement the phase-1 selected minimal GNOME bridge, true desktop-layer placement, focus shortcut, monitor/work-area handling and lifecycle cleanup.

Agent B: implement shelf UI and client state using Rust wherever the validated route permits; disclosure, scoped feedback/Undo, freshness/seen state and pending selection behavior.

Together: test the actual shelf above wallpaper and below ordinary windows, input/focus, one open summary, cache-only interactions, disabled/ready actions, reconnect, themes and reduced motion. Cross-review and refine on the target GNOME session.

Gate: actual layering and focus evidence, complete shelf interactions and approved keyboard map, no focus stealing or notifications, clean enable/disable. Any larger GJS fallback requires the user-reviewed phase-1 decision.
