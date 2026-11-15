# Design requests for Claude Design

## Round 1: answered

The eleven requests of 2026-11-15 (three new states, fallback-model naming, keeping, search, five settings items) were answered by the revision of the same day, which is now the approved package in `design/sill-design`. `CHANGES.md` there indexes each answer.

## Round 2: open

The revision is adopted. Four of its statements differ from product decisions, and six small cases are undefined. Please update `docs/2-behavior.md`, `docs/3-handoff.md` and the affected previews so the package and the decisions agree. None of this changes tokens, type or layout.

### Text that product decisions override

| # | The package says | The decision | Where |
|---|---|---|---|
| 1 | A new selection appears as soon as its articles are fetched and ranked; rows fill in one by one. | A scheduled update swaps in only once its headlines and summaries are written, and the old selection stays up meanwhile. Preparing rows appear only when there is nothing written to show: first launch, a Different selection the user asked for, or after summaries come back. | Behaviour: Refresh, Different selection, the "Some articles not yet prepared" state. Handoff: Processing. |
| 2 | Saved articles expire after 30 days. | One week. Explainers are exempt so Go deeper links keep resolving. Kept articles never expire. | Behaviour: Keeping articles. Handoff: Library, keeping and search; the final checks. |
| 3 | Codex takes over when the Claude CLI "is signed out, missing or fails". | Codex takes over when the Claude CLI is missing, signed out or reports its plan limit reached. A one-off error or timeout retries at the next update and does not fall back. | Behaviour: Which model wrote it. Handoff: Processing. |
| 4 | Evergreen primers default to Sometimes. | Often: one explainer in every selection. | Handoff: Settings and defaults. Settings preview. |

### Undefined cases

| # | Case | What is needed |
|---|---|---|
| 5 | Hidden and kept | Behaviour says hidden articles never appear in the library, and also that hiding a kept article leaves it in Kept. Say which holds. Suggested: a hidden article is absent from All saved, and a kept one stays in Kept. |
| 6 | Empty shelf after first launch | After Clear in settings, or after the computer has been off longer than the expiry, there may be no saved articles, and the first-launch block is never shown again. Either exempt the current selection from Clear and expiry, or give the shelf a line for this state. |
| 7 | Updating in the state order | The precedence list omits Updating. Say where it sits, and what the header shows when an update runs while rows are still preparing. |
| 8 | Summaries off because of a plan limit | The summaries-off sentences cover "signed out" and "were not found". Add wording for Claude at its plan limit with Codex unavailable, without stating or implying how much of a plan is used. |
| 9 | First launch with both CLIs signed out | First launch outranks summaries off, so the footer says "Nothing else is needed from you" when signing in is needed. Give the first-launch footer a variant for this case. |
| 10 | What search matches | Behaviour says the query is matched as a phrase; the LibrarySearch preview marks "bond" inside "bonds". Say whether a match may start or end inside a word. |
