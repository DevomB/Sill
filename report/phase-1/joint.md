# Phase 1: joint report

The decisions the two workers reached together, and where each gate item stands. Agent A's findings are in `a-service.md`, Agent B's in `b-desktop.md` and under `shelf/`. This file points to them and does not repeat them. Integration owner: Agent A. Agent B reviews every change here.

Status on 2026-11-15: both workers' reports are written and cross-reviewed. Agent A has rerun every suite and check of Agent B's, and Agent B's clients are tested against Agent A's replay service and the contract's vectors. The user has chosen the pinned GTK window and accepted the proposals put to them. What remains is the layering demonstration in the live session, and the user's decision that the phase is complete.

## Where the gate stands

| Gate item | Status | Where |
| --- | --- | --- |
| The user's architecture decision | Made on 2026-11-15: the shelf is a pinned GTK window in its own process, and the brief now says so. Agent B compared the routes on the brief's five criteria and recommended it. Agent A agreed from the service side: one client of the contract in place of two, and no untrusted text laid out inside the compositor | `b-desktop.md`, Shelf routes |
| Layering demonstrated on the real desktop | Shown in a headless nested GNOME Shell for two routes, maximized and fullscreen windows included (Agent B's tests, rerun by Agent A at `629fea2` with the same results, and the pinned-window route again at `c03801d`). Not yet shown in the live session, which needs the user's go-ahead and a logout; the steps are in `b-desktop.md` and load only the pinned-window route unless the user wants to compare the two | `shelf/tests`, `shelf/dev/live.sh` |
| A stable first contract | Revision r9, acked by Agent B. r5 added vectors only (one for every status state, and which untrusted spans a client keeps). r6 to r8 add, in the README only, what a client does with a field or value it does not know and when a new mark type is additive. r9 says, in the README only, which selection the size of the next one is counted from, after the user's decision. Agent B agreed each text before it landed. Both shelf routes read and commit selections through it, and the Rust spike's tests decode the vectors | `contract/` |
| A proposed answer to each open question | Every question has one, and the user accepted those put to them (phase record). 1, 2, 3, 7, 10, 13, 14 drafted by Agent A; 2, 3 and 7 now rest on four live attempts, and 2 is redone for three to eight articles. 6, 8 and 9 agreed by both; 9 is revised for the user's decisions that Sill chooses the size and counts from when they last looked at the shelf. 4, 5 and the client side of 11 and 12 are written by Agent B in `b-desktop.md` | Below |
| Agreed phase-2 ownership | Agreed, with Agent B's correction applied | Below |
| Memory against the provisional tiers | Service measured. Both shelf routes and a Rust reader, library and settings measured in the nested shell by Agent B; Agent A reran the application's figures. Each model CLI measured on one live request. Every sum is inside its tier | Below |
| Cross-review | Agent B reviewed the contract. Agent A reviewed Agent B's shelf work at `c4e9cc1`: of twelve findings, seven are fixed in `93a6976`, two are accepted for the comparison, one is a design case now with the advisor, and two are open (accessibility in the nested shell, the memory table). Agent A reran the suites at `93a6976` and reviewed the client code; Agent B applied those six findings and closed the two open ones in `3381e4a`. Agent A read the Rust spike at `3381e4a`; Agent B applied all seven findings in `629fea2`. Agent A then reran every suite and check at `629fea2` with Agent B's counts, and reviewed `b-desktop.md` and the live-session helper without running it: twelve points sent, none against the recommendation. Agent B applied all twelve in `c03801d`. Agent A read that change, found each point met, and reran the pinned-window suites, the Rust tests, the application checks, the focus suite with the Rust reader on both routes and the renderer memory script, with Agent B's counts | Phase record |

## Decisions between the workers

**Transport.** The session D-Bus, one method and one signal, carrying JSON documents in an envelope that does not depend on the transport. Measurements and the comparison with a Unix socket and loopback HTTP are in `a-service.md`. It holds for every shelf route still on the table: an in-shell shelf uses the proxy GNOME Shell already has, and a separate shelf process uses gio. Agent B acked it.

**One contract, tested the same way by every client.** `contract/schema` and `contract/vectors` are the only definition. `python3 contract/check.py` validates the vectors. The service must produce documents that validate; each client must decode every vector and map every offset case. `service/spike/serve_dbus.py --replay` serves the vectors over the real bus so clients can be tested before the service exists. Both shelf routes already run one shared client against it (`shelf/tests/service.js`): they read every shelf state, commit a waiting selection when the shelf is not in use and hold it otherwise, and refuse eight kinds of bad response without drawing them.

**Only the shelf commits a selection, and a shelf call never starts the service.** Both are in `contract/README.md`.

**Development never shares a singleton.** Every path and name derives from one profile string: `dev-a` and `dev-b` in development, empty when installed. Fake CLIs by default. No shell code loads in the live session without the user's go-ahead, and anything that can show on the user's desktop stays in the nested environment or is announced first.

**Git.** One checkout on `phase-1`, explicit paths only, `flock .git/sill-worker.lock` around every add and commit. Each worker owns the manifests and lockfiles inside its own tree and names every new dependency in its handoff. The service has none. The Rust spike has five crates from crates.io, locked in `app/spike/Cargo.lock`: `gtk4` 0.11, `libadwaita` 0.9, `serde`, `serde_json` and `unicode-segmentation`. They build against the installed `gtk4-devel` and `libadwaita-devel`.

## Memory

**The figure set against a tier is summed PSS** of Sill's own processes, read from `/proc/<pid>/smaps_rollup`, in decimal MB. It is the one figure that can be had for every route: directly for a separate process, and as a difference between two whole-shell readings for an in-shell shelf.

What to know when reading it:

- The kernel keeps no peak for PSS. A PSS peak is the largest of samples taken every 50 ms. `VmHWM` and a transient scope's `memory.peak` are reported beside it as the kernel's own peaks; they are larger kinds of number (RSS, and a cgroup total that includes page cache) and are there to show sampling missed nothing.
- PSS leaves out GPU memory, which matters for a GTK window and for the shell.
- An in-shell figure is a small difference between two large readings, so it carries the noise of the whole shell.
- Every shell figure so far comes from a headless nested shell, not the user's session.
- A GTK window that starts with an empty shader cache keeps the larger figure for the life of its process. It is not a start-up spike. A cache warmed by one program does not make another program's window warm: in two runs the GJS stand-in read 74.0 and 76.1 on a cache that held only the Rust window's pipelines, and 31.8 and 33.8 on its next start.

| Process | State | PSS | Source |
| --- | --- | --- | --- |
| Service | Idle | 19.5 | `a-service.md` |
| Service | Fetching and parsing 124 feeds and 175 pages | 60.9 peak | `a-service.md` |
| Shelf, in-shell | Placeholder content | Below the noise of whole-shell readings, about 3 MB | Agent B |
| Shelf, pinned GTK window, Rust | Rows read from the replay service | 21.2 to 23.2 warm with GTK's default renderer (Vulkan), eighteen starts over three runs; 10.7 to 11.3 with Cairo; 37.6 to 38.0 with GL. Started with an empty shader cache: 70.3 to 70.7 (Vulkan) and 107.6 to 108.0 (GL), the same 45 seconds later | Agent B; Agent A's rerun read inside every range |
| Application, reader open | The article with every block type | 46.3 to 46.7 warm; 75.2 to 75.4 on a first run with an empty cache | Agent B; Agent A's two reruns read 46.5 and 46.3 warm, 75.4 and 75.3 cold |
| Application, reader with library and settings | Warm | 47.1 to 48.1 | Agent B, widened in `31e6d38` to take in Agent A's second rerun; Agent A read 47.9 and 47.1 |
| Claude CLI | One live request, 6.0 s | 185.8 peak (252 peak RSS). Its status command alone: 140 peak RSS | `a-service.md` |
| Codex CLI | One live request, 8.3 s | 161.7 peak (161 peak RSS). Its status command alone: 49 peak RSS | `a-service.md` |

Against the provisional tiers, with the service's 19.5 idle and 60.9 peak:

| Tier | In-shell shelf | Pinned window, warm | Pinned window and application both started cold |
| --- | --- | --- | --- |
| Idle, 250 (aiming for 150) | 22.5 | 42.7 | 90.2 |
| Reader, library and settings open, 400 | 70.6 | 90.8 | 165.6 |
| Peak, 500: the same during an update | 112.0 | 132.2 | 207.0 |

Each sum takes the largest figure of its range, and 3 for the in-shell shelf. The first two columns count the application with all three windows open, 48.1. The cold application was measured with the reader alone, 75.4, so the last column counts that; the other two windows added 1.4 when warm. The peak row is the row above it with the service fetching.

The CLI figures are the CLI's memory, not Sill's. Jobs run one at a time, so only one CLI is ever alive. Behaviour at a limit, and the finding that a hard cgroup limit shows the user a system alert, are in `a-service.md` under Memory.

## The open questions

| # | Question | Drafted by | Proposed answer |
| --- | --- | --- | --- |
| 1 | Ranking labels | A | `a-service.md` |
| 2 | Calls per update | A | `a-service.md` |
| 3 | Sign-in status | A | `a-service.md` |
| 4 | Window focus | B | `b-desktop.md`: yes on both routes, given an activation token; the mechanism is in `contract/README.md`, Opening application windows |
| 5 | Testing shell code | B | `b-desktop.md`: an isolated headless nested shell for development, the live session only for what that cannot show |
| 6 | Shared singletons | Joint | Agreed. Above, Development never shares a singleton |
| 7 | Live model output | A | `a-service.md` |
| 8 | First usable version | Joint | Agreed: yes, with two conditions. `a-service.md` |
| 9 | Selection slots | Joint | Agreed: the size rule, the slots at each size and keeping the setting as the most a selection may hold. The user decided that new stories are counted since they last looked at the shelf; how the service knows is in contract r9. `a-service.md` |
| 10 | Explainers | A | `a-service.md` |
| 11 | Second client | A and B | Above, One contract; service side in `a-service.md`, client side in `b-desktop.md` |
| 12 | Content model | A and B | `contract/README.md`; service side in `a-service.md`; renderer side in `b-desktop.md`. How a formula is drawn is not settled |
| 13 | Excerpt-only cap | A | `a-service.md` |
| 14 | Reset and export | A | `a-service.md` |

## Phase 2 tree and ownership, agreed

| Path | Owner | Holds |
| --- | --- | --- |
| `service/sill_service/` | A | The real Python package: storage and migrations, settings, the contract's methods, feedback and Undo, the ledger, kept articles, search, retention |
| `service/tests/` | A | Unit tests, and the contract tests that validate real responses against `contract/schema` |
| `service/spike/` | A | Deleted once phase 2 has replaced what it shows |
| `app/` | B | The Rust client and data types, with tests that replay `contract/vectors` |
| `shelf/` | B | The extension that pins the shelf window, now that the user has chosen that route; the window itself is Rust, a second binary beside the application under `app/`, so both share one client. `shelf/dev` and `shelf/tests`, the nested-shell harness and the route suites, are kept. The in-shell spike's controller and model stay until the Rust window replaces the GJS stand-in in the suites |
| `contract/` | A, after B's ack | Schemas, vectors, the checker |
| `report/`, the phase record, root files | A, after B's ack | |

All of `service/spike`, the two route spikes and the stand-ins under `shelf/` are throwaway. `contract/`, `shelf/dev` and `shelf/tests` are not. One dependency delays the deletion: the pinned window's GJS stand-in imports `shelfController.js` and `shelfModel.js` from `shelf/route-inshell`, and the window route's suites run that stand-in. Those two files and the stand-in stay until the Rust shelf window takes its place in the suites, which is phase 5 work. The in-shell extension itself is no longer used.

## Needed from the user

1. A time for the layering demonstration in the live session, which the gate requires. It needs a logout, which ends every agent's session, so `b-desktop.md` gives steps the user can follow alone. Only the pinned-window route is loaded.
2. The decision that the phase is complete.
3. Not blocking the gate: whether probability stays at AP Statistics, the application id, and the Wallhop measurement if it is wanted before phase 3 (all three at the end of `a-service.md`); where the design's fonts come from (`b-desktop.md`).

The user's go-aheads for live model requests and for the Wallhop measurement, and the four decisions on Wallhop, the size of a selection, Refresh and spare articles, were given during the phase and are in the phase record, with what was done under each.

`gtk4-devel` 4.22.5 and `libadwaita-devel` 1.9.4 are now installed. `mutter-devkit` and the design's fonts are not; neither has blocked this phase so far.
