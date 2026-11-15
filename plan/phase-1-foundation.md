# Phase 1: architecture and feasibility

Status: draft, awaiting user instruction. Both user-created workers work in this phase together.

Agent A: assess Python service, storage, source and Claude/Codex CLI constraints and IPC options; trace approved design behavior to required state/data; propose a starter source list from the allowed types for the user's review.

Agent B: assess Rust GTK4/libadwaita reader/settings and feasible shelf technologies, including GJS where better suited; prove wallpaper/window layering and input behavior on GNOME 50 Wayland; identify supported native notes/accessibility patterns.

Together: compare the feasible approaches, finalize schemas/transport, file ownership, test strategy, source/access defaults and phase gates. Compare the feasible shelf routes on memory, cleanup, crash isolation, GNOME-upgrade breakage and portability, for the user's decision. Establish peak-memory accounting for Sill's own processes against the provisional tiers (idle 250 MB, reader/settings open 400 MB, update peak 500 MB) and for the at-most-2-GB future classifier cap, including runtime overhead and shared GNOME Shell attribution. Measure the model CLIs separately and report all figures so the user can set final numbers. Propose an answer to each review finding listed in README.md. Test lifecycle cleanup without applying a destructive memory limit to the whole GNOME session. Initial ranking is rules/feedback; do not add a classifier just because it has a memory allowance. Cross-review and refine. Preserve approved visual design and user requirements.

Gate: user-reviewed architecture decision, demonstrated desktop-layer feasibility, stable initial contract and explicit phase-2 task ownership. Do not silently select a Python frontend or replace the desktop shelf with an ordinary overlay/browser page.
