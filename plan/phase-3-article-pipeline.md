# Phase 3: sources, model processing and scheduling

The split between the workers below was drafted before phase 1, which gave Agent A the service tree and Agent B the application and the shelf. The advisor reviews it with the user before this phase starts.

Agent A: implement verified RSS/Atom sources, bounded fetches, deduplication, source-paragraph extraction, honest full/partial/unavailable access and replaceable full-text retrieval, with Wallhop tried automatically after direct retrieval fails and block pages rejected. News and explainers both come from the allowed source types.

Agent B: implement the local rules/explicit-feedback ranker, including the why-line templates and Go deeper links, the Python model-CLI adapters for the brief's model chain, structured validation, profile/enrichment prompts, usage accounting, scheduling and recovery states. A scheduled selection is offered only once its AI text is written.

Together: integrate real candidate -> selection -> extracted source -> cached enrichment behavior; retain attribution/uncertainty, the brief's math limits and source/AI separation. Verify Refresh from saved articles, recent-item exclusions, one catch-up, paused/idle behavior and concurrency. Grow the pinned-window spike into a bare shelf on the phase 2 client that shows real selections: rows, the summary, the why line, More and Less, and Refresh. Cross-review and fix failures.

Gate: deterministic fixtures for malformed sources/output, expired login, missing CLI, each fallback trigger, both CLIs unavailable, limits, timeouts and offline states; verified default sources; no invented bodies or links. Record live proof for each provider separately when its login is valid. The user accepted a budget of about forty live model calls for tuning the prompts in this phase, and reads a sample of the output. On the user's go-ahead the bare shelf is loaded on their desktop, and the user judges ranking, Refresh and spare articles on real articles.
