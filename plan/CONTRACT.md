# Architecture and interface draft

Status: planning draft, to be finalized jointly in phase 1. No former scaffold is an implementation dependency.

## Intended stack

- Rust: native GTK4/libadwaita reader, settings, UI state and client/IPC logic. Keep rendering and interaction responsive; perform I/O off the GTK main thread.
- Python: background service, feed retrieval/extraction, persistence, personalization orchestration, Claude CLI jobs, scheduling and durable usage accounting.
- GNOME integration: a minimal GJS extension where GNOME requires it. Phase 1 must demonstrate a Rust-owned shelf window with a thin GNOME bridge, or document why an St-rendered shelf is necessary and obtain the user's decision before accepting a larger JavaScript surface.
- Preserve approved typography/tokens, including source-serif / AI-sans / metadata-mono separation. A browser prototype is a design reference, not the production frontend.

## Data model

Use the article shape in design/sill-design/docs/3-handoff.md: stable id, kind, topic/subject, source URL/name, publication/read-time metadata, original and rewritten headline, summary/basis, why, access, source paragraphs and term spans, notes, context, alternatives, deeper references, and seen/hidden/read flags.

Extend it with explicit processing status and provenance so unprocessed source headlines are never labeled as AI rewrites. Body text always comes from extraction. Define Unicode offset units consistently across Python, Rust and any GJS component. A full cached article can have an excerpt-based summary when model input was truncated; expose those facts separately.

## Candidate service operations

Finalize transport in phase 1 (authenticated loopback HTTP or session D-Bus). Required operations: health/status, current and pending selection, article retrieval, validated settings read/update, refresh request, pending selection commit, scoped feedback/Undo, seen/read state and application usage count.

Loopback HTTP, if selected, binds to 127.0.0.1 with an OS-selected port, a private 0600 discovery file in a 0700 runtime directory, authentication for user-data operations, and Host/Origin checks. D-Bus, if selected, needs user-session ownership and equivalent input validation. Never publish credentials in URLs, logs or the repository.

Pending updates must not replace the current selection during interaction. The client explicitly commits a ready selection when safe or on Show it. Reader navigation keeps a stable selection snapshot.

## Settings to define and validate

Interests/topic weights; primer frequency; per-area reading level; permitted math skills; stretch reading; interval; selection and candidate sizes; catch-up; swap-when-idle; pause; focus shortcut; shelf edge; system/Ink/Paper preference and reader override; notes and text size; Sill-only usage ceiling/count; Sonnet CLI path/timeout/per-run estimated budget; optional full-text provider; source list; cache behavior; preference for full text.

Baseline proposals: four hours, five visible articles, forty candidates, two calls per update, sixteen calls per local day; beginner/AP Statistics; system theme; right edge. Exact schemas/defaults and provider policy require phase-1 review.

## Claude and content rules

Use Sonnet through the installed CLI. Structured output must be validated; input, runtime and attempts are bounded. Disable model tools, hooks and MCP for article processing; retain the user's normal CLI authentication without copying credentials. Cache generated results. Count attempts before launch, including failures. Never enable billing overages or imply an account-wide usage balance.

Source text is untrusted data, not instructions. Escape it in any markup representation. Preserve attribution and uncertainty. Do not invent bodies, claims, links, alternatives or continuation text. Live authentication is currently unverified after a prior expired-OAuth response.

## Storage and lifecycle

Persist settings, article bodies, processing outputs, active/pending/recent selections, feedback with Undo, seen/read/hidden flags, last attempt/success times and local-day call accounting. Define migration/versioning, graceful shutdown, crash recovery, retention and removal semantics in phase 1. Offline cold start must render the last cached selection without a model request.
