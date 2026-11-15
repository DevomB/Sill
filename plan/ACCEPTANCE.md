# Acceptance matrix

Restored and revised on 2026-11-15 for the answers in [DECISIONS.md](DECISIONS.md). All implementation evidence is currently pending. Both workers cover the relevant items together in each phase. The advisor records evidence and gaps; the user decides completion.

| ID | Requirement | Primary phase | Required evidence |
|---|---|---|---|
| A01 | Shelf route chosen by the user from the phase-1 comparison (memory, cleanup, crash isolation, GNOME-upgrade breakage, portability); Rust reader/settings; Python service | 1 | Written comparison, the user's decision, and actual GNOME feasibility proof |
| A02 | Approved 380px Shelf on the left or right edge without mirroring, typography/tokens, Ink/Paper, fonts/licenses | 4/5 | Visual comparison and packaged-asset review |
| A03 | Above wallpaper, below ordinary windows, primary monitor work area, all workspaces | 5 | Live GNOME stacking check, not only mock screenshots |
| A04 | No focus stealing, notifications, sounds or badges, including when summaries are off | 5 | Lifecycle and live interaction checks |
| A05 | Ordinary local reader/settings windows, responsive during I/O | 4 | Native Rust application and blocking-I/O checks |
| A06 | One cached disclosure at a time; correct original/AI labeling | 4/5 | Interaction and provenance checks |
| A07 | Scoped More/Less, confirmation and Undo | 2/4/5 | Persistence and UI round trips |
| A08 | Hide/Undo without topic penalty; no future hidden items | 2/3/5 | Selector and interaction tests |
| A09 | Seen/new markers and mild read-completion feedback | 2/4/5 | Persisted state tests |
| A10 | Different selection prefers unseen cache and excludes recent items | 3/5 | Zero-model-call rotation tests |
| A11 | Four-hour updates, one wake catch-up, no overlaps/retry storms | 3 | Fake-clock and concurrency tests |
| A12 | Ready selection stages during pointer/focus/disclosure use | 3/5 | End-to-end pending/commit tests |
| A13 | Ready, updating, pending, no-new, offline, limit, interrupted, preparing, summaries-off and first-launch states, one footer line at a time in the designed order | 3/4/5 | Honest-state and preserved-reading tests |
| A14 | Offline cold restart retains selection, summaries and source bodies | 2/6 | Restart test without network or model CLI |
| A15 | Full/partial/none access, explicit boundary and real alternatives; excerpt-only articles capped per selection | 3/4 | Extraction, selector and reader checks |
| A16 | No generated replacement for source text; no executable source HTML; source text handled as untrusted data in prompts and markup; an unprocessed headline is never labeled an AI rewrite | 3/4 | Provenance, sanitization and injection tests |
| A17 | Max-two context points, correct term notes, narrow popovers, Notes off | 3/4 | Input/output and UI checks |
| A18 | At most two deeper links to real available articles | 3/4 | Referential-integrity and rendering tests |
| A19 | Five settings tabs with the designed controls and the defaults in DECISIONS.md; changes persist and affect behavior | 2/3/4 | Atomic validation and real behavior tests |
| A20 | Claude CLI (Sonnet) first, Codex CLI (gpt-6.1-terra) on missing, signed-out or plan-limited Claude and not on one-off failures; originals with summaries off when neither works; validated structured output, bounded tool-free jobs; writing model recorded and shown once after the article, never in an AI well | 3/4 | Fake-CLI tests for both adapters and each fallback trigger, plus a bounded live request per provider when authenticated |
| A21 | Durable local-day app call count across both CLIs, failures count, cap enforced | 3 | Transactional/concurrency/reset tests |
| A22 | No account-wide quota claims or billing changes | 3/4 | UI and CLI-invocation review |
| A23 | Real default sources from the allowed types (reporting, primary, labeled research and opinion); no educational blogs; no invented design stories in production | 3/7 | Source smokes and distribution inspection |
| A24 | Private IPC, safe URLs, source size/time bounds and path isolation | 2/3/6 | Negative security and contract tests |
| A25 | Full approved keyboard map including B, L and / and the library keys, focus visibility, target sizes | 4/5 | Keyboard-only and accessibility checks |
| A26 | System appearance, reader override and reduced motion | 4/5 | Both-theme and reduced-motion checks |
| A27 | Reversible user install/startup/removal preserving user data; login startup is opt-in; no user- or machine-specific paths | 7 | Clean-install/removal and recovery test |
| A28 | Documentation, diagnostics, retention and honest verification status | 6/7 | Reproducible commands and evidence ledger |
| A29 | Rules and explicit-feedback ranking with no model call: four news plus one explainer, about one adjacent-discovery article, mostly 3–10 minute reads | 3 | Deterministic selector tests on fixtures |
| A30 | Sill's own processes within the memory tiers the user finalizes after phase 1 (provisional: idle 250 MB, reader/settings open 400 MB, update peak 500 MB); model CLIs reported separately; no growth or orphans across repeated lifecycle runs | 1/5/6 | Peak measurements by one stated method on a named reference setup; repeated open/close and enable/disable runs |
| A31 | Wallhop tried automatically after direct retrieval fails; a block page is never stored as article text; the settings switch turns it off | 3 | Fake-provider tests for success, block page and outage; switch check |
| A32 | Keep/Kept toggle in the summary, reader and library; Library with Kept and All saved; local search that works offline with no model call | 2/4/5 | Persistence and UI checks against the design; offline search test |
| A33 | One-week expiry for saved articles; explainers exempt; kept articles survive expiry and Clear; feedback and hidden-article records survive expiry | 2/3 | Fake-clock retention tests |
| A34 | A scheduled selection swaps in only once written; Preparing rows appear only on first launch, a requested Different selection, or after summaries come back | 3/5 | End-to-end update tests with a slow fake CLI |
| A35 | Without AI text, rows and reader show the publisher's headline in serif and opening lines of at most about 60 words, with nothing labelled AI; a publisher's headline is never in sans and a rewritten one never in serif | 4/5 | Rendering checks with both CLIs unavailable |

An untested host-dependent requirement remains unverified. Do not mark it complete because an implementation compiles.
