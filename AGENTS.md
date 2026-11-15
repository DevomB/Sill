# Project roles and authorization

The user manages this project and creates the implementation agents.

The advisor agent may maintain plans, requirements, design traceability, review findings, acceptance criteria, and repository administration explicitly requested by the user. The advisor does not implement application code, launch worker agents, or begin a build phase on its own.

Two user-created worker agents implement the application. Both work on the same numbered phase concurrently, with explicit task ownership inside that phase, then integrate, review, test and refine together before advancing. A change of phase requires the user's instruction. Plans are drafts until reviewed by the user; their existence does not authorize development.

Follow plan/AGENT_TASKS.md: confirm each worker's intersession tools/session ID, agree the common contract and owned paths, designate a worker integration owner, and acknowledge shared-interface changes. Chat messages do not lock files, synchronize worktrees, or authorize a new phase. The advisor does not act as an implementation worker.

Preserve the approved Claude Design export in design/sill-design. Do not ship its invented stories or mock desktop controls as production features. Ask before deleting plans or user-supplied design materials. Preserve unrelated user work.

Preferred architecture: Rust for reader/settings and performance-sensitive client logic; Python for the background service and article/Claude orchestration. The user picks the shelf technology from a phase-1 comparison of memory, cleanup, crash isolation, GNOME-upgrade breakage and portability; GJS is explicitly permitted where it works better on GNOME. The language preference must not override those priorities. No Python frontend is planned.

Confirmed resource ceilings, for Sill's own processes (shelf, reader, settings, service): provisional tiers of 250 MB idle, 400 MB with the reader or settings open and 500 MB peak during an update, which the user finalizes after phase 1 reports measurements. The model CLIs are measured and reported separately. Any future classifier at most 2 GB including its runtime overhead, not only weights. Initial ranking uses simple rules and explicit feedback; no classification model or custom training is required. Phase gates must verify peak memory and lifecycle cleanup, including shared-process attribution without risking the GNOME session.
