# Phase 1: architecture and feasibility

Status: awaiting the user's instruction.

Agent A: assess the Python service, storage, sources, the Claude and Codex CLIs and the IPC options. Trace the approved design's behavior to the state and data it needs. Propose a starter source list from the allowed types.

Agent B: assess the Rust GTK4/libadwaita reader, library and settings, and the feasible shelf routes, including GJS. Prove wallpaper and window layering, input and focus on GNOME 50 Wayland. Identify native patterns for margin notes and accessibility.

Together: compare the shelf routes on the brief's five criteria, for the user's decision. Settle schemas, transport, file ownership and the test strategy, recording the tradeoffs. Define how memory is measured and attributed, including an in-shell shelf's share of GNOME Shell; measure against the provisional tiers, measure the model CLIs separately, and report the figures so the user can set final numbers. Define safe behavior at a memory limit and test lifecycle cleanup. Answer the open questions below. Cross-review.

Gate: the user's architecture decision, layering demonstrated on the real desktop, a stable first contract, a proposed answer to each open question, and agreed phase-2 ownership. Do not choose a Python frontend or replace the shelf with an ordinary overlay or browser page.

## Open questions

Each needs a proposed answer in the phase report, for the user's review.

1. **Ranking labels.** More and Less by subject and difficulty, reading level, stretch reading, added topics, neighbouring subjects, Go deeper and the why-this line all need each candidate's subject, difficulty and math level before ranking, with no model. The design's sample why-lines also assume links between stories. Where do the labels come from, and which why-line templates can the ranker honestly fill?
2. **Calls per update.** The daily limit of sixteen and the pool of forty candidates were sized for two calls per update, and AI text is now written per article. How many calls does an update make, how many spare articles are prepared for Different selection, and what should both numbers be?
3. **Sign-in status.** The Claude CLI has reported "signed in" with an expired token. How does Sill know a CLI can write, does Check again cost a counted call, and how does it avoid spending a day's attempts on a dead login?
4. **Window focus.** The shelf opens the reader, library, search and settings in another process. Do those windows take focus, with no "is ready" notification from GNOME?
5. **Testing shell code.** On Wayland, new extension code loads only after logging out, which ends the workers' own sessions. What is the nested test setup, and when is the live session used?
6. **Shared singletons.** The two workers share one live shell, extension id, service address, data directory, call ledger and CLI logins. What do development builds use instead?
7. **Live model output.** "Reject a rewrite more certain than the original" cannot be checked by a schema, and prompts can only be tuned on real output. Should working CLI logins be a precondition for phase 3?
8. **First usable version.** Ranking rules need the user's judgment on real selections, and the shelf arrives in phase 5. Can the feasibility spike grow into a bare shelf showing real articles by the end of phase 3?
9. **Selection slots.** The explainer, the stretch article and the neighbouring-subject article each claim one of five slots. What is the combined rule?
10. **Explainers.** Feeds do not carry evergreen material. Where does the explainer index come from, how is one matched to a current story, and which phase builds it?
11. **Second client.** A GJS shelf needs its own client beside the Rust one. How are both held to the same contract tests, and does that settle the transport?
12. **Content model.** How are tables, charts, math, code and source corrections represented so the reader shows them accurately?
13. **Excerpt-only cap.** The brief leaves the exact number of excerpt-only articles per selection to this phase. What is the cap, and what does the selector do when too few fully readable candidates exist?
14. **Reset and export.** The brief has this phase define both. What does a reset clear and what does it keep, what does an export contain and in which format, and does either need a control the design does not have?

## Environment, checked 2026-11-15

- GNOME Shell 50.6 on Wayland. Mutter has no layer-shell support, so every shelf route needs a Shell extension. `gnome-shell --devkit` exists, but `mutter-devkit` is not installed.
- Rust 1.100, Python 3.14.10, GJS 1.88.1. GTK4 4.22.5 and libadwaita 1.9.4 are installed without their `-devel` packages, so the Rust application cannot be compiled yet.
- Claude Code CLI 2.1.325 and Codex CLI 0.169.0, which lists `gpt-6.1-terra`. Neither login is verified; an earlier Claude request returned an expired token.
- IBM Plex and Newsreader fonts are not installed.
- Memory seen: GNOME Shell about 326 MB resident, the Claude CLI about 275 MB in an interactive session, the Codex CLI about 120 MB. A one-shot Claude request has not been measured.

## Needed from the user before or during this phase

- Install `gtk4-devel` and `libadwaita-devel`, and decide on `mutter-devkit`. Workers do not install system packages themselves.
- Sign in to the Claude CLI again, confirm the Codex login, and say when live requests may be made.
