# Phase 3: sources, Claude and scheduling

Both workers stay in phase 3 until the shared gate passes.

Agent A: implement verified RSS/Atom sources, bounded fetches, deduplication, source-paragraph extraction, honest full/partial/unavailable access and replaceable full-text retrieval.

Agent B: implement Python Sonnet CLI adapter, structured validation, profile/ranking/enrichment prompts, usage accounting, scheduling and recovery states.

Together: integrate real candidate -> selection -> extracted source -> cached enrichment behavior; retain attribution/uncertainty, AP Statistics math limits and source/AI separation. Verify cached different selections, recent-item exclusions, one catch-up, paused/idle behavior and concurrency. Cross-review and fix failures.

Gate: deterministic fixtures for malformed sources/output, expired login, missing CLI, limits, timeouts and offline states; verified default sources; no invented bodies or links. Record live Sonnet proof separately when login is valid.
