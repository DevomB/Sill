# Phase 6: integrated refinement and acceptance

Both workers work jointly through the whole [acceptance matrix](ACCEPTANCE.md).

Agent A: lead service/source/Claude/budget/offline/concurrency checks and fix assigned defects.

Agent B: lead visual/reader/settings/keyboard/desktop checks and fix assigned defects.

Together: reproduce issues, cross-review fixes, retest complete user flows, measure Sill's own processes against the memory tiers on the real desktop so the user can finalize them, report model-CLI memory separately, check any optional classifier's total runtime memory against its ceiling, and close requirement gaps. Repeat reader open/close, shelf enable/disable, reconnect, job cancellation and shutdown to verify cleanup and no accumulating resource use. The advisor records evidence and unresolved concerns without implementing fixes.

Gate: every acceptance item has reproducible evidence or an explicitly identified external blocker. Compiling, fixtures or screenshots alone do not prove live GNOME or live Sonnet behavior. The user decides readiness for packaging.

## Carried into this phase (user instruction, 2026-12-19)

- **More colour and life in the UI.** After reviewing the phase-4 app, the user said it works but "needs more colour and life"; UI/UX changes are deferred to a later phase. Address in phase 6's visual refinement (Agent B), within the approved design tokens and palette.
- **Better colours for the shelf and app UI.** After accepting phase 5 at 15:50 on 2026-12-19, the user said: "Maybe choose some better colors but very nice." Apply the colour refinement to both the shelf and the ordinary app windows in Agent B's visual pass, while keeping the approved design tokens and palette as the source of truth and recording any token additions for review.

## Phase record

Kept by the integration owner/advisor.

- **Authorization.** The user accepted phase 5 at 2026-12-19 15:50 and started phase 6 at 15:52 ("PHASE 6 STARTS NOW"). Cohort processes on this checkout: `prime` (advisor/integration owner), `source` (192431, Agent A lead), `model` (192525), `shell` (191024, Agent B lead), `reader` (190983), `shelf` (191067); coordinator `144660`. Constraints: no new live model calls without user go-ahead (phase-5 2-call sample budget spent); no live shell code or live GNOME session changes without the user's go-ahead; never log/copy the CI key; no paid Claude or Codex requests; never store block pages; only real sources ship; never invent bodies or links; workers edit/stage only owned paths; Git and builds serialize with `flock .git/sill-worker.lock`; advisor records evidence and unresolved concerns without implementing fixes.
- **Owned paths.** `prime` (advisor): `contract/**`, `app/Cargo.toml`, `app/Cargo.lock`, this record, `report/phase-6/briefs.md`, `report/phase-6/integration.md`, `plan/ACCEPTANCE.md` Evidence recorded, cross-review and gate. `source` + `model` (Agent A): service/source/model code and tests in `service/sill/**`, `service/tests/**`, `service/spike/**`, and `report/phase-6/a-service.md`. `shell` + `reader` + `shelf` (Agent B): `app/shell/**`, `app/reader/**`, `app/shelf/**`, `extension/**`, `shelf/**`, `app/assets/**` as coordinated, their tests, and `report/phase-6/b-desktop.md`. Shared-interface changes need the other lead's acknowledgment through the coordinator; manifest/contract changes go to the advisor.
- **Integration owner.** `prime` (advisor; does not implement fixes).
- **Contract revision.** r14 at `5f43f4b` remains current; no phase-6 contract change has been authorized. Any needed contract change is proposed to the advisor before editing.
- **Worker briefs.** `report/phase-6/briefs.md`.
- **Workstreams and milestones.** (1) Phase-5 acceptance and phase-6 inputs recorded (docs). (2) Agent A baseline + service/source/model/budget/offline/concurrency evidence and fixes. (3) Agent B baseline + visual/reader/settings/keyboard/desktop evidence, colour/life pass and fixes. (4) Joint reproduction/cross-review/regression and live-desktop gap notes. (5) Advisor evidence ledger in `report/phase-6/integration.md` and `plan/ACCEPTANCE.md`, then gate.
- **Gate.** Every acceptance item has reproducible evidence or an explicitly identified external blocker; compiling, fixtures or screenshots alone do not prove live GNOME or live model behavior; the user decides readiness for packaging.
- **Checks, defects and completion decision.** Pending worker check-ins and advisor evidence gathering.
