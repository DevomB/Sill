# Product brief: Sill

Status: confirmed user intent with implementation details still under review.

## User and purpose

A personal tool on the user's existing Fedora 44 / GNOME Shell 50.6 / Wayland desktop, to learn about macroeconomics, AI, technology, finance and quantitative finance. The user is a beginner in finance and comfortable with probability/statistics through AP Statistics. Explanations should introduce unfamiliar concepts without assuming advanced mathematics. There are no paid news subscriptions.

## Confirmed experience

- The reading shelf sits above the wallpaper and behind ordinary windows on the regular desktop, not on the lock screen or in an always-on-top overlay.
- The approved design is Sill's recommended Shelf direction in design/sill-design, with its tokens, typography, Ink/Paper themes and behavior preserved.
- Factual rewritten headlines remove clickbait while retaining attribution and uncertainty.
- One small dropdown/disclosure shows a cached quick summary at a time.
- Articles open inside the local application's reader.
- Original source words and AI-generated material remain visibly distinct.
- More/Less feedback targets topic, subject, source or difficulty, with Undo. Hide affects one article rather than its topic.
- Recommendations include relevant educational material and gradual discovery beyond current interests.
- Refresh about every four hours while awake, with at most one overdue catch-up. A different selection can be requested when nothing appeals; reuse unseen cached material first.
- New selections must not replace content while the shelf is being used. Reading stays available during updates and when offline or limited.

## Processing and access

Use the locally installed Claude CLI with Sonnet for personalization, headline rewriting, summaries and explanations. CLI execution is local; model inference uses Anthropic's service. Cache articles and generated work locally. Opening an existing summary or article must not launch a new model request.

Proposed initial defaults, subject to review: five articles per selection, forty ranking candidates, two model calls per update, and sixteen application-launched calls per local day. Count failed attempts. Limits are Sill's own activity, not an account-wide subscription meter; do not change billing or enable overages.

Freely readable sources provide a dependable base. Wallhop is an optional full-text provider whose coverage remains unvalidated. Never promise universal access to paid publications. Preserve full/partial/unavailable distinctions and never use generated text to fill missing source paragraphs.

## Architecture and ownership

The user prefers as much desktop work in Rust as practical and is comfortable with Python for the backend. Plan a Rust GTK4/libadwaita application, Python background service, and the minimum necessary GNOME integration layer. Validate the desktop-layer route before fixing the implementation architecture. The superseded Python frontend scaffold was deleted.

Claude Design owns the visual design. The user creates and manages implementation agents. Both agents work on the same phase concurrently. The advisor handles planning, review and repository administration, not application implementation or agent creation.

## Known external dependency

A prior bounded CLI request reported an expired OAuth token despite auth status reporting signed in. Treat live Sonnet availability as unverified until the user reauthenticates with the CLI's normal login and a worker verifies a bounded request. This does not block drafting or reviewing the plan.
