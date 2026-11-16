# Phase 6: integrated refinement and acceptance

Both workers work jointly through the whole [acceptance matrix](ACCEPTANCE.md).

Agent A: lead service/source/Claude/budget/offline/concurrency checks and fix assigned defects.

Agent B: lead visual/reader/settings/keyboard/desktop checks and fix assigned defects.

Together: reproduce issues, cross-review fixes, retest complete user flows, measure Sill's own processes against the memory tiers on the real desktop so the user can finalize them, report model-CLI memory separately, check any optional classifier's total runtime memory against its ceiling, and close requirement gaps. Repeat reader open/close, shelf enable/disable, reconnect, job cancellation and shutdown to verify cleanup and no accumulating resource use. The advisor records evidence and unresolved concerns without implementing fixes.

Gate: every acceptance item has reproducible evidence or an explicitly identified external blocker. Compiling, fixtures or screenshots alone do not prove live GNOME or live Sonnet behavior. The user decides readiness for packaging.
