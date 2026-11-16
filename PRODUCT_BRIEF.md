# Product brief: Sill

These are the user's confirmed requirements, each stated once. Changing one needs the user. The approved design in `design/sill-design` gives the detail. Where it disagrees with this brief, the brief wins; `plan/DESIGN_REQUESTS.md` lists the current differences.

## Purpose

Sill is a personal reading tool for the user's Fedora 44, GNOME Shell 50, Wayland desktop. It is for learning about economics, finance, quantitative finance, AI and technology. The economics and finance side is meant broadly: macroeconomics, general finance, quantitative finance and the subjects next to them that the user has not named, which the workers propose for the user's review. The user is new to finance. Their mathematics covers calculus through Calculus 3, linear algebra, ordinary differential equations and discrete mathematics, and their probability and statistics go up to AP Statistics. Explanations introduce unfamiliar concepts and assume no mathematics beyond that. There are no paid news subscriptions.

The user may later open-source Sill. Leave room for that, and for offline AI, sync and other desktops, but build none of them. That means: generation behind a replaceable adapter, desktop-specific code behind one boundary, no user- or machine-specific paths, and stable ids and timestamps in stored state.

## Experience

- A shelf of a few articles sits above the wallpaper and behind ordinary windows, on the primary monitor, across all workspaces. It is not on the lock screen and is never an always-on-top overlay. It never raises itself, takes focus on its own, or posts notifications, sounds or badges.
- Follow the approved design: its tokens, type, Ink and Paper themes, wording, states and key map. Never ship its sample stories or mock desktop controls.
- Headlines are rewritten to be factual, without clickbait, keeping attribution and uncertainty. The source's words and AI text always look different.
- One quick summary is open at a time. Opening a stored summary or article never starts a model request.
- Articles open in Sill's own reader. Keeping articles, the Library and local search are in the first release; the interface says "kept" and "saved", never "bookmark". Highlights, personal notes and audio are not in it.
- More and Less apply to a topic, subject, source or difficulty, with Undo. Hide removes one article for good and says nothing about its topic. Reaching the end of an article counts as mild interest. Nothing outside Sill is tracked.
- Updates run about every four hours while the computer is awake, with at most one catch-up after sleep. The shelf has a Refresh button for asking for other articles when nothing appeals; it uses unseen saved articles first and prepares new ones when none are left. For now no spare articles are written in advance for it; the user decides that again on real articles at the end of phase 3.
- A scheduled selection appears only once its headlines and summaries are written, and never while the shelf is in use; the old one stays up meanwhile. Publishers' own headlines are shown only when nothing written exists: on first launch, for a Refresh the user asked for, or while summaries are off.
- Reading keeps working while updating, offline, at the daily limit and with summaries off.
- Starting at login is opt-in. Nothing starts by itself after installation.

## Selection

- Ranking uses simple rules and explicit feedback: no model call, no classifier, no training. The ranker also writes the why-this line and picks the Go deeper links.
- A selection holds three to eight articles. Sill chooses the number from how much novel news has come out since the user last looked at the shelf, and five is the usual number. The same rule sizes a Refresh, so one pressed soon after an update brings three. One is an explainer and the rest are current, so the Primers setting defaults to Often.
- About one article per selection comes from a neighbouring subject, and Less feedback reduces it.
- Reads are mostly 3 to 10 minutes, with an occasional longer one.

## Sources and access

- Sources are news reporting, primary sources, and research and opinion, which are always labelled. Educational blogs are excluded, so explainers come from the allowed types too. Workers propose the starter list in phase 1 for the user's review. Only real sources ship.
- An article whose full text cannot be retrieved is shown with the "Excerpt only" label, at most one or two per selection (phase 1 sets the exact cap). Fully readable articles are preferred.
- When direct retrieval fails, Sill tries Wallhop automatically. Wallhop is a third-party paywall-bypass service, and each such article's address is sent to it. The settings switch turns it off and defaults to on. Keep the provider replaceable, never store a block page as article text, and on failure show the excerpt and readable coverage of the same story.
- Never promise access to paid publications. Never put generated text where source text is missing. Keep full, partial and unavailable access distinct.

## Model processing

- Headlines, summaries, context and notes are written by Sonnet through the Claude CLI. When that CLI is missing, signed out or reports its plan limit reached, Sill uses gpt-6.1-terra through the Codex CLI. A one-off error or timeout does not fall back: that article is retried at the next update, and the same update may write a different article in its place.
- When neither CLI can write, summaries are off: Sill shows publishers' headlines and source text with a status line in the shelf, and no desktop notification.
- Record which model wrote each article's text.
- The CLIs run locally with the user's normal logins; inference happens at Anthropic, or at OpenAI on fallback. Never copy credentials. Processing jobs get no tools, hooks or MCP, and their output is validated against a schema, with bounded input, runtime and attempts.
- Sill makes at most sixteen model calls per local day across both CLIs. The number is adjustable and is a trial figure: phase 1 defines how many calls an update makes and proposes a new one. Count each attempt before launching it, failures included, and track input size as well. At the limit Sill is cache-only until the local day resets or the user raises the limit.
- The limit is Sill's own count. Never show or imply plan-wide usage, change billing or enable overages.
- Source text is untrusted data, never instructions. Escape it in any markup and run no source HTML.
- Never label an unprocessed publisher's headline as an AI rewrite. Record separately whether a summary was written from the full text or from an excerpt.

## Data

- Saved articles expire after one week. Explainers are exempt so Go deeper links keep resolving, kept articles stay until removed, and feedback and hidden-article records never expire.
- Settings, articles, AI text, selections, feedback, reading state and the call ledger persist locally in versioned storage. After a restart with no network, the last selection, its summaries and its articles still open. Phase 1 defines reset and export.
- The service's interface is private to the user. If it is loopback HTTP: 127.0.0.1, an OS-chosen port, a 0600 discovery file in a 0700 runtime directory, authentication for user-data operations, and Host and Origin checks. Session D-Bus needs equivalent validation. No credentials go in URLs, logs or the repository.
- Term-note spans use one Unicode offset unit across every client.
- A client commits a ready selection explicitly, and the reader navigates a stable snapshot of the selection it was opened from.

## Architecture and resources

- Reader, settings and library are a Rust GTK4/libadwaita application. The background service is Python: fetching, ranking, model calls, scheduling and storage. There is no Python frontend.
- The user picks the shelf technology from phase 1's comparison of the feasible routes on memory, cleanup, crash isolation, GNOME-upgrade breakage and portability. Language is not a criterion, and GJS is permitted.
- Memory limits cover Sill's own processes (shelf, reader, settings, service) and are provisional until the user finalizes them from phase 1's measurements: 250 MB idle (aiming for 150), 400 MB with the reader or settings open, 500 MB at peak during an update. The model CLIs are measured and reported separately. Any future classifier may use at most 2 GB including runtime overhead; that is a ceiling, not a reason to add one. Measure runtime peaks, in decimal units.
- Closing windows, disabling the shelf and stopping processing release everything Sill owns: no orphaned processes, jobs, timers or signal handlers, and no growth over repeated cycles.
