# Project roles and authorization

The user manages this project and creates the implementation agents.

The advisor agent may maintain plans, requirements, design traceability, review findings, acceptance criteria, and repository administration explicitly requested by the user. The advisor does not implement application code, launch worker agents, or begin a build phase on its own.

Two user-created worker agents implement the application. Both work on the same numbered phase concurrently, with explicit task ownership inside that phase, then integrate, review, test and refine together before advancing. A change of phase requires the user's instruction. Plans are drafts until reviewed by the user; their existence does not authorize development.

Preserve the approved Claude Design export in design/sill-design. Do not ship its invented stories or mock desktop controls as production features. Ask before deleting plans or user-supplied design materials. Preserve unrelated user work.

Preferred architecture: Rust for the desktop application and performance-sensitive client logic; Python for the background service and article/Claude orchestration; only the GNOME-required integration layer in GJS. The exact desktop-layer route must be validated in phase 1. No Python frontend is planned.
