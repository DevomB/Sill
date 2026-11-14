# Phase 1: architecture and feasibility

Status: draft, awaiting user instruction. Both user-created workers work in this phase together.

Agent A: assess Python service, storage, source/Claude constraints and IPC options; trace approved design behavior to required state/data.

Agent B: assess Rust GTK4/libadwaita frontend and minimal GNOME integration; prove wallpaper/window layering and input behavior on GNOME 50 Wayland; identify supported native notes/accessibility patterns.

Together: compare the feasible approaches, finalize schemas/transport, file ownership, test strategy, source/access defaults, resource targets and phase gates. Cross-review and refine. Preserve approved visual design and user requirements.

Gate: user-reviewed architecture decision, demonstrated desktop-layer feasibility, stable initial contract and explicit phase-2 task ownership. Do not silently select a Python frontend or replace the desktop shelf with an ordinary overlay/browser page.
