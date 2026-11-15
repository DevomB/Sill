# Sill / news-list-n-hop

Planning repository for a personal GNOME desktop reading assistant. The approved Claude Design package is in [design/sill-design](design/sill-design/START-HERE.md).

The intended stack is a Rust GTK4/libadwaita reader and settings application, a Python background service, and a desktop shelf whose technology the user picks from the phase-1 comparison. Desktop-layer feasibility is a phase-1 decision, not a completed implementation.

Start with [plan/README.md](plan/README.md), [task allocations](plan/AGENT_TASKS.md), and the [product brief](PRODUCT_BRIEF.md).

The user manages the work and creates both implementation agents. They work together on one phase at a time. The advisor maintains planning/review materials and repository setup only. No application implementation is present, no workers are active, and development requires the user's instruction.

`design/sill-design/` holds the approved design, revised on 2026-11-15 (archive: `design/sill-design-v2.zip`). The original export is preserved at `design/sill-design.zip` and in git history.
