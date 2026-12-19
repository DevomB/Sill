# Product brief: Sill

These are the user's confirmed requirements, each stated once. Changing one needs the user. The approved design in `design/sill-design` gives the detail. Where it disagrees with this brief, the brief wins; `plan/DESIGN_REQUESTS.md` lists the current differences.

## Purpose

Sill is a personal reading tool for the user's Fedora 44, GNOME Shell 50, Wayland desktop. It is for learning about economics, finance, quantitative finance, AI and technology. The economics and finance side is meant broadly: macroeconomics, general finance, quantitative finance and the subjects next to them. The starting subjects are listed under Selection. The user is new to finance. The reading levels start at New to this for economics and finance and for quantitative finance, and at Confident for AI and technology. Their mathematics covers calculus through Calculus 3, linear algebra, ordinary differential equations and discrete mathematics, and their probability and statistics go up to AP Statistics. Explanations introduce unfamiliar concepts and assume no mathematics beyond that. There are no paid news subscriptions.

The user may later open-source Sill. Offline AI is the leading future priority; leave room for it, sync and other desktops, but build none of them. That means: generation behind a replaceable adapter, desktop-specific code behind one boundary, no user- or machine-specific paths, and stable ids and timestamps in stored state.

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
- The user wants login startup after opting in during an authorized installation. Installation itself does not launch Sill, and development does not enable startup or change the live session.

## Selection

- Ranking uses simple rules and explicit feedback: no model call, no classifier, no training. The ranker also writes the why-this line and picks the Go deeper links.
- A selection holds three to eight articles. Sill chooses the number from how much novel news has come out since the user last looked at the shelf, counted from when the selection they last looked at was chosen, and five is the usual number. The same rule sizes a Refresh, so one pressed soon after an update brings three. The Articles per update setting is the most a selection may hold and defaults to eight. One is an explainer and the rest are current, so the Primers setting defaults to Often.
- About one article per selection comes from a neighbouring subject, and Less feedback reduces it.
- Reads are mostly 3 to 10 minutes, with an occasional longer one.
- The starting subjects on the economics and finance side, which More and Less trim:
  - Economics: central banks and monetary policy, inflation and prices, growth and recessions, jobs and wages, government budgets, taxes and debt, trade and exchange rates, housing, microeconomics and competition, game theory and market design, behavioural economics, development and inequality, energy and commodities, economic history, and how the figures are made.
  - Finance: stock markets, bonds and interest rates, currencies, banks and credit, financial stability and regulation, companies and their accounts, investing, private markets, household finance, payments and crypto, and property.
  - Quantitative finance: derivatives and option pricing, the mathematics of bonds, portfolio theory, risk measures, factor models and asset pricing, volatility, market microstructure and algorithmic trading, econometrics and time series, machine learning in finance, numerical methods, optimization, and probability and stochastic processes.

## Sources and access

- Sources are news reporting, primary sources, and research and opinion, which are always labelled. A company's own research posts are primary sources, labelled as the company's own account. Research published by asset managers and exchanges is research and opinion. Educational blogs are excluded, a vendor's teaching blog among them, so explainers come from the allowed types too. The user requests The Wall Street Journal, the Financial Times and comparable major financial publications as preferred publishers; availability remains subject to retrieval and the access rule below. The starter list is the one the workers proposed in phase 1 with these lines applied. Only real sources ship.
- Every request says honestly what Sill is, and Sill never presents itself as a browser. A source that refuses it is left out unless it offers a route meant for programs. A feed is published for programs to read, so Sill reads one even where the site's `robots.txt` disallows the feed's address.
- Select only articles whose full source text has been retrieved. If the configured retrieval routes cannot obtain it, omit the article from new selections instead of offering its headline and public preview as a substitute. This replaces the earlier excerpt-only allowance; retrieval states must still be recorded accurately.
- When direct retrieval fails, Sill tries Wallhop automatically. Wallhop is a third-party paywall-bypass service, and each such article's address is sent to it. The settings switch turns it off and defaults to on. Keep the provider replaceable, never store a block page as article text, and on failure look for readable coverage of the same story under the selection rule above.
- Never promise access to paid publications. Never put generated text where source text is missing. Keep full, partial and unavailable access distinct.

## Model processing

- Headlines, summaries, context and notes are written by free models offered by Cheaper Inference, called over its API with the user's CI key: `beam-contributor` (Reflection AI, 1M context) first, with `glyph-cluster` (Stealth, 256K context) as fallback when the first is unavailable. Both are free; no paid Claude or GPT model is used (user decided this directly on 2026-12-19). A one-off error or timeout does not fall back: that article is retried at the next update, and the same update may write a different article in its place.
- When neither model can write, summaries are off: Sill shows publishers' headlines and source text with a status line in the shelf, and no desktop notification.
- Record which model wrote each article's text.
- Inference happens at Cheaper Inference through the user's normal CI key, read from the user's config at runtime. Never copy credentials. Processing jobs get no tools, hooks or MCP, and their output is validated against a schema, with bounded input, runtime and attempts.
- One model call writes one article's text. Sill makes at most forty calls per local day across the chain, and the number is adjustable. Count each attempt before launching it, failures included, and track input size as well. At the limit Sill is cache-only until the local day resets or the user raises the limit.
- The limit is Sill's own count. Never show or imply plan-wide usage, change billing or enable overages.
- Source text is untrusted data, never instructions. Escape it in any markup and run no source HTML.
- Never label an unprocessed publisher's headline as an AI rewrite. Record separately whether a summary was written from the full text or from an excerpt.

## Data

- Saved articles expire after 14 days. Explainers are exempt so Go deeper links keep resolving, kept articles stay until removed, and feedback and hidden-article records never expire. A read-to-the-end record outlives its article as the article's id, topic and subject, and stays until Reset learning.
- Settings, articles, AI text, selections, feedback, reading state and the call ledger persist locally in versioned storage. After a restart with no network, the last selection, its summaries and its articles still open.
- Reset and export are commands of the service, with no interface in the first release. Reset learning removes feedback and the read-to-the-end records and returns interests and levels to their defaults. Reset everything writes an export and then removes all of Sill's data. An export is one new file holding the settings, feedback, hidden-article records, reading state, kept articles with their AI text and who wrote it, and the daily call counts; it holds no credential and never overwrites a file.
- The service's interface is private to the user. If it is loopback HTTP: 127.0.0.1, an OS-chosen port, a 0600 discovery file in a 0700 runtime directory, authentication for user-data operations, and Host and Origin checks. Session D-Bus needs equivalent validation. No credentials go in URLs, logs or the repository.
- Term-note spans use one Unicode offset unit across every client.
- A client commits a ready selection explicitly, and the reader navigates a stable snapshot of the selection it was opened from.

## Architecture and resources

- Reader, settings and library are a Rust GTK4/libadwaita application. The background service is Python: fetching, ranking, model calls, scheduling and storage. There is no Python frontend.
- The shelf is a Rust GTK4 window in its own process, built on the same client code as the application, and a small GNOME Shell extension pins it below ordinary windows. The user chose this route on 2026-11-15 from phase 1's comparison on memory, cleanup, crash isolation, GNOME-upgrade breakage and portability (`report/phase-1/b-desktop.md`).
- Memory limits cover Sill's own processes (shelf, reader, settings, service): 250 MB idle (aiming for 150), 400 MB with the reader or settings open, 500 MB at peak during an update. They stay provisional until the user finalizes them from measurements of the finished product on the real desktop. Sill's units carry no hard kernel memory limit, because a kernel kill posts a system alert; the service watches its own memory and drops work instead. The model CLIs are measured and reported separately. Any future classifier may use at most 2 GB including runtime overhead; that is a ceiling, not a reason to add one. Measure runtime peaks, in decimal units.
- Closing windows, disabling the shelf and stopping processing release everything Sill owns: no orphaned processes, jobs, timers or signal handlers, and no growth over repeated cycles.
