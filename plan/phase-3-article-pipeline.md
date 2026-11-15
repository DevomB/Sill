# Phase 3: sources, Claude and scheduling

Both workers stay in phase 3 until the shared gate passes.

Agent A: implement verified RSS/Atom sources, bounded fetches, deduplication, source-paragraph extraction, honest full/partial/unavailable access and replaceable full-text retrieval, with Wallhop tried automatically after direct retrieval fails and block pages rejected. News and explainers both come from the allowed source types.

Agent B: implement the local rules/explicit-feedback ranker, Python model-CLI adapters for enrichment (Claude Sonnet first, Codex gpt-6.1-terra when Claude is missing, signed out or plan-limited), structured validation, profile/enrichment prompts, usage accounting, scheduling and recovery states. Ranking itself does not call Sonnet or require a classifier; the ranker also writes the why-line from templates and chooses Go deeper links. A scheduled selection is offered only once its AI text is written.

Together: integrate real candidate -> selection -> extracted source -> cached enrichment behavior; retain attribution/uncertainty, AP Statistics math limits and source/AI separation. Verify cached different selections, recent-item exclusions, one catch-up, paused/idle behavior and concurrency. Cross-review and fix failures.

Gate: deterministic fixtures for malformed sources/output, expired login, missing CLI, each fallback trigger, both CLIs unavailable, limits, timeouts and offline states; verified default sources; no invented bodies or links. Record live proof for each provider separately when its login is valid.
