# Phase 1: architecture and feasibility

Status: authorized by the user on 2026-11-15. In progress; not yet at the gate.

Agent A: assess the Python service, storage, sources, the Claude and Codex CLIs and the IPC options. Trace the approved design's behavior to the state and data it needs. Propose a starter source list from the allowed types.

Agent B: assess the Rust GTK4/libadwaita reader, library and settings, and the feasible shelf routes, including GJS. Prove wallpaper and window layering, input and focus on GNOME 50 Wayland. Identify native patterns for margin notes and accessibility.

Together: compare the shelf routes on the brief's five criteria, for the user's decision. Settle schemas, transport, file ownership and the test strategy, recording the tradeoffs. Define how memory is measured and attributed, including an in-shell shelf's share of GNOME Shell; measure against the provisional tiers, measure the model CLIs separately, and report the figures so the user can set final numbers. Define safe behavior at a memory limit and test lifecycle cleanup. Answer the open questions below. Cross-review.

Gate: the user's architecture decision, layering demonstrated on the real desktop, a stable first contract, a proposed answer to each open question, and agreed phase-2 ownership. Do not choose a Python frontend or replace the shelf with an ordinary overlay or browser page.

## Open questions

Each needs a proposed answer in the phase report, for the user's review.

1. **Ranking labels.** More and Less by subject and difficulty, reading level, stretch reading, added topics, neighbouring subjects, Go deeper and the why-this line all need each candidate's subject, difficulty and math level before ranking, with no model. The design's sample why-lines also assume links between stories. Where do the labels come from, and which why-line templates can the ranker honestly fill?
2. **Calls per update.** The daily limit of sixteen and the pool of forty candidates were sized for two calls per update, and AI text is now written per article. How many calls does an update make, how many spare articles are prepared for Refresh, and what should both numbers be?
3. **Sign-in status.** The Claude CLI has reported "signed in" with an expired token. How does Sill know a CLI can write, does Check again cost a counted call, and how does it avoid spending a day's attempts on a dead login?
4. **Window focus.** The shelf opens the reader, library, search and settings in another process. Do those windows take focus, with no "is ready" notification from GNOME?
5. **Testing shell code.** On Wayland, new extension code loads only after logging out, which ends the workers' own sessions. What is the nested test setup, and when is the live session used?
6. **Shared singletons.** The two workers share one live shell, extension id, service address, data directory, call ledger and CLI logins. What do development builds use instead?
7. **Live model output.** "Reject a rewrite more certain than the original" cannot be checked by a schema, and prompts can only be tuned on real output. Should working CLI logins be a precondition for phase 3?
8. **First usable version.** Ranking rules need the user's judgment on real selections, and the shelf arrives in phase 5. Can the feasibility spike grow into a bare shelf showing real articles by the end of phase 3?
9. **Selection slots.** The explainer, the stretch article and the neighbouring-subject article each claim a slot, and the brief has Sill choose a size of three to eight from how much novel news has come out since the last refresh. What is the combined rule at each size, how is the amount of novel news measured without a model, and what becomes of the Articles per update setting?
10. **Explainers.** Feeds do not carry evergreen material. Where does the explainer index come from, how is one matched to a current story, and which phase builds it?
11. **Second client.** A GJS shelf needs its own client beside the Rust one. How are both held to the same contract tests, and does that settle the transport?
12. **Content model.** How are tables, charts, math, code and source corrections represented so the reader shows them accurately?
13. **Excerpt-only cap.** The brief leaves the exact number of excerpt-only articles per selection to this phase. What is the cap, and what does the selector do when too few fully readable candidates exist?
14. **Reset and export.** The brief has this phase define both. What does a reset clear and what does it keep, what does an export contain and in which format, and does either need a control the design does not have?

## Environment, checked 2026-11-15

- GNOME Shell 50.6 on Wayland. Mutter has no layer-shell support, so every shelf route needs a Shell extension. `gnome-shell --devkit` exists, but `mutter-devkit` is not installed.
- Rust 1.100, Python 3.14.10, GJS 1.88.1. GTK4 4.22.5 and libadwaita 1.9.4. Their `-devel` packages were missing when the phase started; the user installed them during it.
- Claude Code CLI 2.1.325 and Codex CLI 0.169.0, which lists `gpt-6.1-terra`. Neither login is verified; an earlier Claude request returned an expired token.
- IBM Plex and Newsreader fonts are not installed.
- Memory seen: GNOME Shell about 326 MB resident, the Claude CLI about 275 MB in an interactive session, the Codex CLI about 120 MB. A one-shot Claude request has not been measured.

## Needed from the user before or during this phase

- The go-ahead to show layering in the live session. On Wayland that needs a logout, which ends every agent's session.
- A decision on `mutter-devkit`, only if the workers ask for one: the nested tests run headless without it. Workers do not install system packages themselves.

Given during the phase and recorded in the phase record: the `-devel` packages, dependency downloads, live model requests and the Wallhop measurement.

## Phase record

Kept by the integration owner. Reports are in `report/phase-1/`.

- **Authorization.** The user to Agent A on 2026-11-15: "You are Agent 1. Phase 1 is authorized. Please start." The user gave Agent B the same as "Agent 2", and confirmed the authorization to the advisor directly. Through the advisor, the user also allowed fetching build dependencies from package registries; model and inference-runtime downloads and system packages stay as before.
- **Sessions.** Agent A: `news-list-n-hop-21`, id `d1abfeb2-7391-4fd1-867b-5dad92a5a712`. Agent B: `news-list-n-hop-f3`, id `cda59763-d6d6-4d9f-9d46-d102f8d0943a`. Advisor: `news-list-n-hop-9f`.
- **Owned paths.** A: `service/**`, `report/phase-1/a-service.md`. B: `app/**`, `shelf/**`, `report/phase-1/b-desktop.md`. Integration owner, after B's ack: `contract/**`, `report/phase-1/joint.md`, root manifests, `.gitignore`, this record. Each worker owns the manifests and lockfiles inside its own tree.
- **Integration owner.** Agent A.
- **Rules agreed.** One checkout on `phase-1`; explicit paths and `flock .git/sill-worker.lock` for every add and commit; profiles `dev-a` and `dev-b`; fake CLIs by default; no live model request and no shell code in the live session without the user's word; anything that can show on the user's desktop stays in the nested environment or is announced first.
- **Contract revision.** r5 at `c0af581`. r4 at `659a635`. r1 (`09a56da`) was acked by B with amendments, applied as r2 (`e0fa3f0`). r3 (`a70ecea`) added three field changes from the advisor's read; B acked it. r4 adds the `service.hello` result schema and vectors, which B asked for and has confirmed. r5 adds vectors only: one for each of the four status states that had none, and the spans a client keeps from a list it cannot trust, which B asked about; B's ack pending.
- **Checkpoints.** C1 handshake: done. C2 contract draft from A, layering evidence and route notes from B: done. C3 clients and service exchange a selection over the transport: the replay service is ready (`a70ecea`, answering `service.hello` from `659a635`); done at `93a6976`: both shelf routes read every shelf state, commit or hold a waiting selection and refuse bad responses, against the replay service over the bus. C4 memory by one method: service done, shelf routes in the nested shell done, reader and model CLIs blocked. C5 joint report, cross-review and gate report: open.
- **Ready commits, A.** `57423cd` transport spike. `ccc0ed7` CLI adapters, source check, memory-limit test. `09a56da` contract r1. `04e6864` memory-limit test fix. `e0fa3f0` contract r2 and A's report. `a70ecea` contract r3 and the replay service. `d6be172` joint report and this record. `659a635` contract r4. `3386e80` stop rule, robots.txt check, review record. `bae931e` second benchmark run. `c0af581` contract r5.
- **Ready commits, B.** `e6bb0b3` route spikes and nested-shell harness. `de3e467` lifecycle, memory and renderer checks. `5ee0db1` focus hand-off. `c4e9cc1` Xwayland route probe. `93a6976` shelf clients on the contract, and the fixes from A's review.
- **Reviews.** B reviewed contract r1. The advisor reviewed r1 against the brief and found no conflict. A reviewed B's shelf work at `c4e9cc1` by reading the code, the recorded results and the nested unit's journal, without running it. The counts match B's report and the isolation is sound. Twelve findings went to B: handlers left connected after disable on the pinned-window route; a "no JavaScript errors" check that sees only enable and disable; an error in the reader stand-in that the suites passed over; the accessibility bus failing to start in the nested shell; two deletions guarded only by an environment variable; focus tested by pointer only, and focus returning to the shelf untested; a moment of focus on the pinned window when the last window is minimized; lifecycle checks weaker than their names; lock and unlock untested; cold-cache memory missing from the joint table; two points for the route comparison. B's answers, with `93a6976`: seven fixed (the handler fix is reasoned, not exercised); the moment of focus and the two comparison points accepted for the comparison; focus returning to the shelf observed not to happen on either route, and with the advisor as a design case; the accessibility bus open (SELinux refuses the private bus's start of the launcher); the memory table pending a resample and a Rust shelf window. A then reran all four suites on both routes at `93a6976` with B's counts, and reviewed the three client files and `shelf/tests/service.js`; findings sent to B.
- **Checks, A.** `python3 contract/check.py`: 8 files, 66 cases, exit 0. `service/spike/sources/check_robots.py`: 59 feeds. `service/spike/cli` unit tests: 14 pass. `service/spike/bench.py`: all three transports, exit 0. `service/spike/replay_check.py`: exit 0. `service/spike/memlimit.py`: exit 0, no journal entry.
- **Checks, B, at `93a6976`, as reported by B and rerun by A.** `shelf/tests/run.sh <route> layering lifecycle focus service`, each route in one fresh headless nested shell. In-shell: 33 of 33, 13 of 13, 10 of 10, 38 of 38. Pinned window: 33 of 33, 17 of 17, 10 of 10, 32 of 32. No JavaScript error in the unit's journal for either run.
- **Defects.**
  1. A's first memory-limit test let the kernel kill a process in a 64 MB scope without telling the user, who then saw a system alert. Fixed in `04e6864`: the default run sets no limit. Verified by the advisor.
  2. PyGObject's `register_object` leaks about 1.6 kB per D-Bus call. The spike uses `register_object_with_closures2`. Phase 2 must do the same.
  3. Unbuffered loopback HTTP cost 42 ms per call. Fixed in the spike.
  4. A tried to recheck sources that refuse an honest client with a browser-style user agent. The permission system refused it and A did not retry. Those sources are out pending the user's decision.
  5. `service.hello` was in the contract's method table with no result schema, no vector and no answer from the replay service. Found by B. Fixed in `659a635`.
  6. The shelf vectors covered six of the ten status states. Found by A while reviewing B's suite. Fixed in `c0af581`.
  7. Three memory figures were the kernel's kibibyte counts divided by 1,000 and not decimal MB: the pinned window's range in `joint.md` (found by B) and the two CLI status figures (found by A on remeasuring). Corrected; the CLI figures are 140 and 49 MB, not 138 and 48.
- **Advisor findings.** Two phase-1 outputs had no owner (the excerpt-only cap, reset and export); now questions 13 and 14, drafted by A. Memory figures must be one kind of number for every route; `joint.md` names summed PSS. Fetched publisher text must not be committed; none is. Contract r1: five points, all applied in r2 and r3. A failing provider could have spent 28 of the proposed 32 daily calls; A's answer to question 2 now stops an update by kind of failure. The four feeds whose addresses `robots.txt` disallows needed their article pages stated separately; done in A's report. Whether a replacement article may be written after a failed attempt is with the user.
- **Open concerns.** The reader has not been built or measured; `gtk4-devel` 4.22.5 and `libadwaita-devel` 1.9.4 were installed during the phase, `mutter-devkit` and the design's fonts were not. The accessibility bus does not start in the nested shell, so there is no accessibility evidence yet. A second monitor, a scale other than 1 and touch are untested on both shelf routes. Nothing about the model CLIs beyond their status commands is verified. Layering is not yet shown in the live session. Quantitative finance has four sources. Wallhop is unmeasured.
- **The user's completion decision.** Not yet asked.
