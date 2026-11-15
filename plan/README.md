# Sill plan

Status: planning; product questions answered on 2026-11-15, no phase started. The user creates both workers and authorizes each phase. The advisor maintains plans/reviews; it does not implement the app or launch agents.

Target: a personal Fedora 44 / GNOME 50 Wayland reading assistant that the user may later open-source. Rust reader/settings, Python service; the user picks the shelf technology from the phase-1 comparison, with GJS permitted. Follow the approved [Sill design](../design/sill-design/START-HERE.md) and [product brief](../PRODUCT_BRIEF.md).

## Phases

1. [Architecture and feasibility](phase-1-foundation.md)
2. [Local data and service contract](phase-2-local-service.md)
3. [Sources, Claude and scheduling](phase-3-article-pipeline.md)
4. [Rust reader and settings](phase-4-reader-settings.md)
5. [Desktop shelf and GNOME integration](phase-5-gnome-shelf.md)
6. [Integrated refinement and acceptance](phase-6-integration.md)
7. [Packaging and delivery](phase-7-delivery.md)

Both agents work on the same phase concurrently. [AGENT_TASKS.md](AGENT_TASKS.md) contains their allocation and coordination rules. [DECISIONS.md](DECISIONS.md) records the user's confirmed answers. [ACCEPTANCE.md](ACCEPTANCE.md) is the acceptance matrix phase 6 works through. [DESIGN_REQUESTS.md](DESIGN_REQUESTS.md) holds the open second round of requests to Claude Design; the first round was answered by the design revision adopted on 2026-11-15. Confirmed answers do not authorize development.

## Constraints and review gates

| Area | Must hold |
|---|---|
| Desktop | Shelf above wallpaper and behind normal windows; ordinary reader/settings windows; no focus stealing or notifications. Prove the GNOME route in phase 1. |
| Design | Approved tokens, Ink/Paper themes, source-serif / AI-sans / metadata-mono distinction, keyboard map, reduced motion and accessible focus. A publisher's headline is never set in sans and a rewritten one never in serif; no AI well names a model. |
| Reading | One cached disclosure; accurate source text, explicit partial-content boundary, linked notes, Notes off, navigation and honest alternatives. Excerpt-only articles capped per selection. Wallhop tried automatically after direct retrieval fails; never store a block page as article text. Keep/Kept, the Library and local search as designed. Rows and reader without AI text show only the source's words. Do not ship design sample stories. |
| Personalization | Initial ranker: simple rules and explicit feedback. Four news plus one explainer, about one adjacent-discovery article, mostly 3–10 minute reads. Scoped More/Less, Undo, Hide without topic penalty, diversity and reading-level controls. No custom training or classifier required. |
| Resources | Sill's own processes (shelf, reader, settings, service), provisional until the user finalizes them after phase 1: idle at most 250 MB, reader/settings open at most 400 MB, update peak at most 500 MB. Model CLIs reported separately. Any future classifier at most 2 GB including runtime overhead. Check peaks and repeated lifecycle cleanup. |
| Processing | Claude CLI with Sonnet for generation; Codex CLI with gpt-6.1-terra when Claude is missing, signed out or plan-limited; originals with an in-shelf "summaries off" line when neither works. Private local state; validated output, bounded jobs, no processing tools/hooks/MCP or billing changes. Preserve original text. |
| Updates | Four-hour awake refreshes, one catch-up, cached different selections, safe staging during interaction, usable reading while updating/offline/limited. A scheduled selection swaps in only once written. Login startup is opt-in. |
| Data | Persist preferences/feedback/saved and kept articles; one-week expiry for saved articles, with explainers, kept articles, feedback and hidden-article records retained; version storage, source snapshots and generated annotations; define reset/export. Validate private IPC and source access. |
| Delivery | Demonstrate integrated behavior, actual GNOME checks, offline restart, app-only usage enforcement and data-preserving installation/removal. Record unverified external checks honestly. |

The approved design behavior/handoff documents are the detailed acceptance reference, except where DECISIONS.md overrides them. The adopted revision still differs in four places, all sent back in DESIGN_REQUESTS.md: a new selection appearing as soon as it is fetched (DECISIONS 22: only once written), 30-day expiry (23: one week, explainers exempt), Codex taking over on any Claude failure (10: missing, signed out or plan-limited only), and Primers defaulting to Sometimes (2: Often). Workers finalize technical schemas, IPC, file ownership and test commands jointly in phase 1.

Carried over from the retired contract draft, still required:

- Source text is untrusted data, never instructions. Escape it in any markup; no executable source HTML.
- Record processing status and provenance, so an unprocessed source headline is never labeled an AI rewrite. A fully cached article can still have an excerpt-based summary when model input was truncated; expose those facts separately.
- Define one Unicode offset unit for term-note spans across Python, Rust and any GJS client.
- Count a model attempt before launching it, failures included. Never put credentials in URLs, logs or the repository.
- The client explicitly commits a ready selection when safe or on Show it. Reader navigation keeps a stable selection snapshot.
- If loopback HTTP is chosen: 127.0.0.1, an OS-selected port, a 0600 discovery file in a 0700 runtime directory, authentication for user-data operations and Host/Origin checks. Session D-Bus needs equivalent validation.

## Resolve risks early

Review findings from 2026-11-15, not yet decided. Phase 1 proposes an answer to each for the user's review.

- Ranking inputs: scoped More/Less, reading level, stretch reading, "Add a topic", neighbouring subjects, Go deeper and the why-line need each candidate's subject, difficulty and math level before ranking, and no model sees candidates any more. The design's sample why-lines ("A primer. It uses arithmetic only.", "Connects to today's rate decision.") assume all of that plus links between stories. Decide where the labels come from, then write the template set from what the ranker really knows.
- Budget unit: sixteen calls a day and forty candidates were sized for two calls per update. The design now writes AI text per article, so one update may cost five calls or more and sixteen would cover about three updates. Define calls per update first, then re-derive both numbers. Stop after one sign-in failure instead of spending the day's attempts on an expired login.
- Sign-in status: the CLI's status command reported signed in while its token was expired. The summaries-off state and Check again need a status derived from real request outcomes; decide whether a check costs a counted call.
- Window focus: the shelf opens the reader, the library, search and settings in another process. Verify those windows take focus on GNOME 50 Wayland and that GNOME posts no "is ready" notification of its own.
- Shell testing: on Wayland, new extension code loads only after logging out, which ends the workers' own sessions. Test in a nested `gnome-shell --devkit` session first (`mutter-devkit` is not installed) and load into the live session only with the user's go-ahead.
- Shared singletons: both workers share one live shell, extension id, service address, data directory, daily call ledger and CLI logins. Give development builds their own names and directories, and let one worker at a time test in the real session.
- Live model output: every gate can currently pass without a real model call, yet "reject a rewrite more certain than the original" cannot be schema-validated and prompts can only be tuned on real output. Consider making a working CLI login a precondition for phase 3.
- First usable version: ranking rules need the user's judgment on real selections, and no shelf exists until phase 5. Consider growing the phase-1 feasibility spike into a bare shelf showing real articles by the end of phase 3.
- Selection slots: the explainer, the stretch article and the adjacent-discovery article each claim one of five slots. Define the combined rule.
- Explainers: feeds do not serve evergreen material. Go deeper and "tied to a current story" need an explainer index and a matching rule, and no phase owns them yet.
- Second client: phase 2 builds and contract-tests one Rust client. A GJS shelf needs a second client and the same tests, and it favours session D-Bus.
- Wording: "saved" means stored on the computer and "kept" means held by the user until removed. Use those two words in schemas and interface text, never "bookmark".
- GNOME layering and native reader notes can determine the architecture; test these before extensive UI work. Compare the shelf routes on the five criteria in DECISIONS.md 15, with careful attribution of an in-shell shelf's contribution to the shared GNOME Shell process.
- Full-text extraction, charts/tables/math/code and source corrections need accurate coverage and an extensible content model.
- Separate displayed count from prepared-pool size; five displayed articles do not automatically leave a spare cached selection.
- Rank quality needs representative user judgments; similarity alone does not establish usefulness or credibility.
- Budget for input size/runtime as well as call count. Handle expired login and an empty first-launch cache explicitly.
- Keep source fetching, ranking, generation and desktop integration separable. Do not build offline generators, sync or multi-user hosting until requested.

Environment observations: a prior live Claude request returned expired OAuth despite a signed-in status; reverify through the normal CLI when live processing is authorized. On 2026-11-15: GNOME Shell 50.6 on Wayland, Claude Code CLI 2.1.325, Codex CLI 0.169.0 with gpt-6.1-terra in its model list (login not verified), `mutter-devkit` not installed, IBM Plex and Newsreader fonts not installed. No implementation is present. Repository: [DevomB/news-list-n-hop](https://github.com/DevomB/news-list-n-hop), private.
