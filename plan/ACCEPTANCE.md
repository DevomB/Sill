# Acceptance matrix

What must be shown before Sill is called done. The requirements themselves are in `PRODUCT_BRIEF.md` and the approved design; this table names the evidence and does not repeat their values. Workers gather it phase by phase, the advisor records it and the gaps under "Evidence recorded", and the user decides completion. A row with nothing recorded is pending.

| ID | Requirement | Phase | Evidence |
| --- | --- | --- | --- |
| A01 | Shelf route chosen by the user from the phase-1 comparison; Rust reader, library and settings; Python service | 1/2 | Written comparison, the user's decision, and layering shown on the real desktop |
| A02 | Approved shelf, tokens, type, Ink and Paper, left or right edge without mirroring, fonts and licenses | 4/5 | Visual comparison and packaged-asset review |
| A03 | Above the wallpaper, below ordinary windows, primary monitor work area, all workspaces, not on the lock screen | 5 | Live GNOME stacking check, not only mock screenshots; lock and unlock check |
| A04 | No focus stealing, notifications, sounds or badges, in every state | 5 | Lifecycle and live interaction checks |
| A05 | Ordinary reader, library and settings windows, responsive during I/O | 4 | Blocking-I/O checks on the native application |
| A06 | One stored disclosure at a time; source and AI text correctly labeled | 4/5 | Interaction and provenance checks |
| A07 | Scoped More and Less, confirmation and Undo | 2/4/5 | Persistence and UI round trips |
| A08 | Hide and Undo without a topic penalty; hidden articles never return | 2/3/5 | Selector and interaction tests |
| A09 | Seen and new markers, and the mild read-completion signal; nothing outside Sill tracked | 2/4/5 | Persisted state tests; code review for outside tracking |
| A10 | Refresh is on the shelf, prefers unseen saved articles and excludes recent ones | 3/5 | Zero-model-call rotation tests; shelf button and key check |
| A11 | Scheduled updates, one catch-up after sleep, no overlaps or retry storms | 3 | Fake-clock and concurrency tests |
| A12 | A ready selection waits while the pointer, focus or an open disclosure is on the shelf; only the shelf commits it; the reader keeps the selection it was opened from | 3/5 | End-to-end pending and commit tests; reader navigation across a swap |
| A13 | Every designed state, one footer line at a time in the designed order | 3/4/5 | Honest-state and preserved-reading tests |
| A14 | Offline cold restart keeps the selection, summaries and article text | 2/6 | Restart test with no network and no model CLI |
| A15 | Accurate retrieval states and the brief's source-access eligibility rule; real alternatives and truthful source boundaries | 3/4 | Extraction and selector checks, including full-text retrieval failure; reader provenance checks |
| A16 | No generated text in place of source text; no executable source HTML; source text treated as untrusted; no unprocessed headline labeled AI | 3/4 | Provenance, sanitization and injection tests |
| A17 | At most two context points, correct term notes that assume no mathematics beyond the brief's level, narrow-window popovers, Notes off | 3/4 | Input/output and UI checks, and the user's reading of live samples |
| A18 | At most two Go deeper links, each to a real available article | 3/4 | Referential-integrity and rendering tests |
| A19 | The designed settings tabs and controls with the brief's defaults; changes persist and take effect | 2/3/4 | Atomic validation and real behavior tests |
| A20 | The brief's model chain and fallback triggers; summaries off when neither CLI can write; validated output from bounded tool-free jobs; the writing model and the summary's basis recorded, the model shown once and never in an AI well; credentials never copied | 3/4 | Fake-CLI tests for both adapters and each trigger, plus one bounded live request per provider once signed in |
| A21 | Durable local-day call count across both CLIs, failures counted, limit enforced | 3 | Transactional, concurrency and reset tests |
| A22 | No plan-wide usage claims and no billing changes | 3/4 | UI and CLI-invocation review |
| A23 | Real default sources of the allowed types only; research and opinion, and a company's own posts, labelled; no design sample stories; every request says honestly what Sill is | 3/7 | Source smoke tests, a check of the requests Sill sends, and distribution inspection |
| A24 | Private service interface, safe URLs, source size and time bounds, path isolation | 2/3/6 | Negative security and contract tests |
| A25 | The full designed key map, visible focus, target sizes | 4/5 | Keyboard-only and accessibility checks |
| A26 | System appearance, reader override and reduced motion | 4/5 | Both-theme and reduced-motion checks |
| A27 | Reversible install, opt-in login startup and removal that preserve user data; no user- or machine-specific paths | 7 | Clean install, removal and recovery test |
| A28 | Documentation, diagnostics, retention and honest verification status | 6/7 | Reproducible commands and an evidence ledger |
| A29 | The brief's selection size and composition, from rules and explicit feedback with no model call | 3 | Deterministic selector tests on fixtures, including the size after a look, after time away and for a Refresh |
| A30 | Sill's own processes within the finalized memory tiers; the service sheds work at its own threshold and no unit carries a hard limit; model CLIs reported separately; no growth or orphans over repeated lifecycle runs | 1/5/6 | Peak measurements by one stated method on a named setup; a test of the service's guard; repeated open/close and enable/disable runs |
| A31 | Wallhop tried automatically after direct retrieval fails; no block page stored as article text; the switch turns it off | 3 | Fake-provider tests for success, block page and outage; switch check |
| A32 | Keep toggle in the summary, reader and library; Library with Kept and All saved; local search offline with no model call | 2/4/5 | Persistence and UI checks against the design; offline search test |
| A33 | The brief's retention rules; kept articles survive Clear | 2/3 | Fake-clock retention tests |
| A34 | A scheduled selection swaps in only once written; Preparing rows only in the brief's three cases | 3/5 | End-to-end update tests with a slow fake CLI |
| A35 | Without AI text, rows and reader show only the source's words in the source type styles, with nothing labeled AI | 4/5 | Rendering checks with both CLIs unavailable |
| A36 | Reset learning, reset everything and export as the brief defines them; an export holds no credential and never overwrites a file | 2/6 | Round trips on a filled store, and inspection of an export |
| A37 | Rewritten headlines stay factual and keep the original's attribution and uncertainty | 3 | Hedge and names-and-numbers checks on fixtures, and the user's reading of live samples |
| A38 | Room left for open-sourcing: generation behind a replaceable adapter, desktop-specific code behind one boundary, stable ids and timestamps in stored state | 2/6 | Review of the two boundaries; inspection of stored records and an export |

A requirement not tested on the real desktop or with a real model stays unverified. Do not mark it done because the code compiles.

Review update, 2026-11-20: the user revised selection access and retention in the brief. Workers must reconcile the active phase-2 defaults, storage and contract checks with that revision, and test selection eligibility in phase 3. Earlier evidence remains historical and does not verify the revised requirements. This update changes planning references only; no worker implementation was edited or exercised.

## Evidence recorded

| ID | Recorded | Still missing |
| --- | --- | --- |
| A01 | Phase 1, 2026-11-15. The route comparison on the brief's five criteria is in `report/phase-1/b-desktop.md` under Shelf routes, and both workers recommend the pinned GTK window. Layering, input and focus pass on both routes in a headless nested GNOME Shell 50.6: run by Agent B, rerun by Agent A at `629fea2`, and the advisor read the recorded results and screenshots, then reran the pinned-window suites at `ef6bd0d` with the same counts. The user chose the pinned GTK window on 2026-11-15, and accepted phase 1 the same day with the demonstration on the real desktop still to come. | Layering shown on the real desktop. The user runs it after the phase 2 work, so it is part of the phase 2 gate. |
| A30 | Phase 1, 2026-11-15. Summed PSS in decimal MB on the setup named in `report/phase-1/joint.md` under Memory. Every sum is inside its provisional tier and the model CLIs are reported apart. Thirty enable and disable cycles on each route returned the same actor count each time. | Figures from the live shell, and memory held by the GPU. The phase 5 and 6 measurements on the built product, from which the user finalizes the tiers. |
