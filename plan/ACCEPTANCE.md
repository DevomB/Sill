# Acceptance matrix

All implementation evidence is currently pending. Both workers cover the relevant items together in each phase. The advisor records evidence and gaps; the user decides completion.

| ID | Requirement | Primary phase | Required evidence |
|---|---|---|---|
| A01 | Rust desktop architecture and smallest practical GNOME integration | 1 | Written decision plus actual GNOME feasibility proof |
| A02 | Approved 380px Shelf, typography/tokens, Ink/Paper, fonts/licenses | 4/5 | Visual comparison and packaged-asset review |
| A03 | Above wallpaper, below ordinary windows, primary monitor work area | 5 | Live GNOME stacking check, not only mock screenshots |
| A04 | No focus stealing, notifications, sounds or badges | 5 | Lifecycle and live interaction checks |
| A05 | Ordinary local reader/settings windows, responsive during I/O | 4 | Native Rust application and blocking-I/O checks |
| A06 | One cached disclosure at a time; correct original/AI labeling | 4/5 | Interaction and provenance checks |
| A07 | Scoped More/Less, confirmation and Undo | 2/4/5 | Persistence and UI round trips |
| A08 | Hide/Undo without topic penalty; no future hidden items | 2/3/5 | Selector and interaction tests |
| A09 | Seen/new markers and mild read-completion feedback | 2/4/5 | Persisted state tests |
| A10 | Different selection prefers unseen cache and excludes recent items | 3/5 | Zero-model-call rotation tests |
| A11 | Four-hour updates, one wake catch-up, no overlaps/retry storms | 3 | Fake-clock and concurrency tests |
| A12 | Ready selection stages during pointer/focus/disclosure use | 3/5 | End-to-end pending/commit tests |
| A13 | Ready, updating, pending, no-new, offline, limit, interrupted states | 3/4/5 | Honest-state and preserved-reading tests |
| A14 | Offline cold restart retains selection, summaries and source bodies | 2/6 | Restart test without network/Claude |
| A15 | Full/partial/none access, explicit boundary and real alternatives | 3/4 | Extraction and reader checks |
| A16 | No generated replacement for source text or executable source HTML | 3/4 | Provenance/sanitization tests |
| A17 | Max-two context points, correct term notes, narrow popovers, Notes off | 3/4 | Input/output and UI checks |
| A18 | At most two deeper links to real available articles | 3/4 | Referential-integrity and rendering tests |
| A19 | Four settings tabs; changes persist and affect behavior | 2/3/4 | Atomic validation and real behavior tests |
| A20 | Sonnet CLI only, validated structured output, bounded tool-free jobs | 3 | Fake-CLI tests plus bounded live request when authenticated |
| A21 | Durable local-day app call count, failures count, cap enforced | 3 | Transactional/concurrency/reset tests |
| A22 | No account-wide quota claims or billing changes | 3/4 | UI and CLI-invocation review |
| A23 | Real default sources; no invented design stories in production | 3/7 | Source smokes and distribution inspection |
| A24 | Private IPC, safe URLs, source size/time bounds and path isolation | 2/3/6 | Negative security and contract tests |
| A25 | Full approved keyboard map, focus visibility, target sizes | 4/5 | Keyboard-only and accessibility checks |
| A26 | System appearance, reader override and reduced motion | 4/5 | Both-theme and reduced-motion checks |
| A27 | Reversible user install/startup/removal preserving user data | 7 | Clean-install/removal and recovery test |
| A28 | Documentation, diagnostics, retention and honest verification status | 6/7 | Reproducible commands and evidence ledger |

An untested host-dependent requirement remains unverified. Do not mark it complete because an implementation compiles.
