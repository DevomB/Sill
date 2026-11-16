# Phase 3: sources, model processing and scheduling

Agent A: implement verified RSS/Atom sources, bounded fetches, deduplication, source-paragraph extraction, honest full/partial/unavailable access and replaceable full-text retrieval, with Wallhop tried automatically after direct retrieval fails and block pages rejected. News and explainers both come from the allowed source types.

Agent B: implement the local rules/explicit-feedback ranker, including the why-line templates and Go deeper links, the Python model-CLI adapters for the brief's model chain, structured validation, profile/enrichment prompts, usage accounting, scheduling and recovery states. A scheduled selection is offered only once its AI text is written.

Together: integrate real candidate -> selection -> extracted source -> cached enrichment behavior; retain attribution/uncertainty, the brief's math limits and source/AI separation. Verify Refresh from saved articles, recent-item exclusions, one catch-up, paused/idle behavior and concurrency. Cross-review and fix failures.

Gate: deterministic fixtures for malformed sources/output, expired login, missing CLI, each fallback trigger, both CLIs unavailable, limits, timeouts and offline states; verified default sources; no invented bodies or links. Record live proof for each provider separately when its login is valid. The user judges on real articles whether Refresh needs spare articles written in advance.
