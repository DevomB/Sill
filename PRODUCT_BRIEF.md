# Product brief: Sill

Status: confirmed user intent with implementation details still under review.

## User and purpose

A personal tool on the user's existing Fedora 44 / GNOME Shell 50.6 / Wayland desktop, to learn about macroeconomics, AI, technology, finance and quantitative finance. The user is a beginner in finance and comfortable with probability/statistics through AP Statistics. Explanations should introduce unfamiliar concepts without assuming advanced mathematics. There are no paid news subscriptions. The user may later open-source Sill for others to install; leave room for that, for offline AI, for sync and for other desktops, and build none of them now (plan/DECISIONS.md 16).

## Confirmed experience

- The reading shelf sits above the wallpaper and behind ordinary windows on the regular desktop, not on the lock screen or in an always-on-top overlay.
- The approved design is Sill's recommended Shelf direction in design/sill-design (revision of 2026-11-15), with its tokens, typography, Ink/Paper themes and behavior preserved. Where it differs from plan/DECISIONS.md, the decisions win.
- Factual rewritten headlines remove clickbait while retaining attribution and uncertainty.
- One small dropdown/disclosure shows a cached quick summary at a time.
- Articles open inside the local application's reader.
- Original source words and AI-generated material remain visibly distinct.
- More/Less feedback targets topic, subject, source or difficulty, with Undo. Hide affects one article rather than its topic.
- Recommendations include relevant educational material and gradual discovery beyond current interests.
- Refresh about every four hours while awake, with at most one overdue catch-up. A different selection can be requested when nothing appeals; reuse unseen cached material first.
- New selections must not replace content while the shelf is being used. Reading stays available during updates and when offline or limited.
- Each five-article selection holds four current articles and one explainer, with about one article from an adjacent subject and mostly 3–10 minute reads. Sources are news reporting, primary sources, and labeled research and opinion; educational blogs are excluded.
- Keeping articles, the Library and local search are in the first release, as designed. The interface says "kept" and "saved", never "bookmark".
- A scheduled selection appears only once its headlines and summaries are written; the old one stays up meanwhile. Publishers' own headlines are shown only when nothing written exists: first launch, a Different selection the user asked for, or while summaries are off.
- One shelf on the primary monitor across all workspaces. Login startup is opt-in.

## Processing and access

Rank articles initially with simple rules and explicit feedback (user's answer to question 1). No classifier download, model training or Sonnet ranking call is required for that baseline. Use the locally installed Claude CLI with Sonnet for headline rewriting, summaries and explanations. When the Claude CLI is missing, signed out or reports its plan limit reached, fall back to the locally installed Codex CLI with gpt-6.1-terra; one-off errors and timeouts retry at the next update instead. When neither CLI is available, show original headlines and readable source text with an in-shelf status line saying summaries are off, and no desktop notification. CLI execution is local; inference uses Anthropic's service, or OpenAI's on fallback. Cache articles and generated work locally. Opening an existing summary or article must not launch a new model request.

Initial defaults: five articles per selection, forty ranking candidates, and sixteen application-launched model calls per local day across both CLIs, as an adjustable trial. Define enrichment batching during phase 1 and revisit the sixteen then; the former two-call proposal is not a requirement because ranking now uses local rules. At the limit Sill is cache-only until the local-day reset or until the user raises the limit. Count failed attempts. Limits are Sill's own activity, not an account-wide subscription meter; do not change billing or enable overages.

Freely readable sources provide a dependable base. When direct retrieval fails, Sill tries Wallhop automatically. Wallhop is a third-party paywall-bypass service whose coverage and longevity are unvalidated, so keep the provider replaceable and switchable off, and never store a block page as article text. Excerpt-only articles are shown with the approved label, capped at one or two per selection. Never promise universal access to paid publications. Preserve full/partial/unavailable distinctions and never use generated text to fill missing source paragraphs. Saved articles expire after one week; explainers, kept articles, feedback and hidden-article records do not.

## Architecture and ownership

Rust remains preferred for reader/settings and Python is acceptable for the backend. For the shelf, the user explicitly permits JavaScript/GJS or another suitable technology when it gives better resource use and lifecycle cleanup. Measure the feasible GNOME routes instead of maximizing the amount of Rust, and compare them on memory, cleanup, crash isolation, GNOME-upgrade breakage and portability; the user picks from that evidence. The superseded Python frontend scaffold was deleted.

Memory limits apply to Sill's own processes: shelf, reader, settings and service. Provisional tiers, which the user finalizes after phase 1 reports measurements: idle at most 250 MB (aiming for 150), reader or settings open at most 400 MB, peak during an update at most 500 MB. The model CLIs are measured and reported separately. Any future classifier must not exceed 2 GB of runtime memory including weights, libraries and working buffers. The classifier allowance is a ceiling, not a reason to add a model; the first version uses rules. Phase 1 must define measurement/accounting, peak checks and safe limit behavior. Closing windows, disabling the shelf and stopping processing must release owned resources and leave no orphaned jobs, timers or signal handlers.

Claude Design owns the visual design. The user creates and manages implementation agents. Both agents work on the same phase concurrently. The advisor handles planning, review and repository administration, not application implementation or agent creation.

## Known external dependency

A prior bounded CLI request reported an expired OAuth token despite auth status reporting signed in. Treat live Sonnet availability as unverified until the user reauthenticates with the CLI's normal login and a worker verifies a bounded request. The Codex CLI is installed and lists gpt-6.1-terra, but its login is likewise unverified. This does not block drafting or reviewing the plan.
