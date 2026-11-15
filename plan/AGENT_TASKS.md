# Two-agent allocation and coordination

The user creates Agent A and Agent B. Both work on the same numbered phase, with disjoint tasks inside it, then integrate and refine together. Neither advances independently. The advisor reviews and maintains plans; all app implementation and fixes belong to the workers.

| Phase | Agent A | Agent B |
|---|---|---|
| 1 | Service/storage/source/Claude constraints and IPC proposal | Rust/GTK and GNOME feasibility, native reader interactions |
| 2 | Persistence, settings, authenticated service, feedback, kept articles, search index and retention | Rust client/types, contract tests and an early service-to-reader path |
| 3 | Feeds, extraction, deduplication and full-text access with automatic Wallhop | Rules/feedback ranker, model-CLI enrichment (Claude, Codex fallback), budgets and scheduling |
| 4 | Rust reader, article navigation, notes and source fidelity; reader without AI text, Keep | Rust app shell, five-tab settings, themes and accessibility; Library and local search |
| 5 | GNOME layering, shortcut, work areas and lifecycle | Shelf UI/client state, disclosures, feedback and pending selections |
| 6 | Service/source/CLI/offline/concurrency verification and fixes | Visual/reader/settings/keyboard/desktop verification and fixes |
| 7 | Service packaging, diagnostics, storage/recovery documentation | Rust desktop/extension/assets, installation and UI documentation |

## Per-phase workflow

1. Record user authorization, common baseline/contract revision, both session IDs, owned paths and first integration checkpoint.
2. The user chose one shared checkout. Keep edits disjoint, stage only owned paths, serialize Git operations and builds, and never switch branches, stash, rebase or reset under the other worker.
3. Designate one worker as integration owner, including shared schemas, manifests/lockfiles, exports and tokens. The peer reviews. The advisor does not implement or merge app changes.
4. Verify both sessions have intersession messaging and exchange a handshake. Use chat for ownership/contract proposals, ready commits, blockers and review requests. Require acknowledgment before shared-interface changes. Chat does not lock files or synchronize checkouts.
5. Integrate small complete paths early. Each handoff includes commit, affected files, contract revision and checks/results. Route defects to owners, cross-review fixes, and rerun integrated checks.
6. Report the joint gate and open concerns. The user decides whether to advance.

If messaging is unavailable, use repository handoff notes and user-mediated messages. Pause dependent changes until contracts are agreed. Do not spawn replacements, overwrite the other worker's changes, or build a separate chat service.

Keep one short phase record: authorization; session/branch/path ownership; contract revision; integration owner/checkpoint; ready commits/review; checks; defects; advisor findings; user's completion decision. Avoid repeated status-only messages.
