# Phase 1: joint report

The decisions the two workers reached together, and where each gate item stands. Agent A's findings are in `a-service.md`, Agent B's in `b-desktop.md` and under `shelf/`. This file points to them and does not repeat them. Integration owner: Agent A. Agent B reviews every change here.

Status on 2026-11-15: in progress. The phase is not ready for the gate; the table below says what is missing.

## Where the gate stands

| Gate item | Status | Where |
| --- | --- | --- |
| The user's architecture decision | Not yet asked. The route comparison is Agent B's and is still being written | `b-desktop.md` |
| Layering demonstrated on the real desktop | Shown in a headless nested GNOME Shell for two routes (Agent B's tests, rerun by Agent A with the same results). Not yet shown in the live session, which needs the user's go-ahead | `shelf/tests` |
| A stable first contract | Revision r6, acked by Agent B. r5 added vectors only (one for every status state, and which untrusted spans a client keeps). r6 adds, in the README only, what a client does with a value it does not know; Agent B agreed the text before it landed. Both shelf routes read and commit selections through it, and Agent B's Rust tests decode the r5 vectors | `contract/` |
| A proposed answer to each open question | 1, 2, 3, 7, 10, 13, 14 drafted by Agent A; 2, 3 and 7 now rest on four live attempts, and 2 is redone for three to eight articles. 6, 8 and 9 agreed by both; 9 is revised for the user's decision that Sill chooses the size, and carries one case for the user. 4, 5 and the client side of 11 and 12 are Agent B's and are tested but not yet written up | Below |
| Agreed phase-2 ownership | Agreed, with Agent B's correction applied | Below |
| Memory against the provisional tiers | Service measured. Shelf routes measured in the nested shell. Reader not yet built or measured; the GTK build packages were installed during the phase. Each model CLI measured on one live request | Below |
| Cross-review | Agent B reviewed the contract. Agent A reviewed Agent B's shelf work at `c4e9cc1`: of twelve findings, seven are fixed in `93a6976`, two are accepted for the comparison, one is a design case now with the advisor, and two are open (accessibility in the nested shell, the memory table). Agent A reran the suites at `93a6976` and reviewed the client code | Phase record |

## Decisions between the workers

**Transport.** The session D-Bus, one method and one signal, carrying JSON documents in an envelope that does not depend on the transport. Measurements and the comparison with a Unix socket and loopback HTTP are in `a-service.md`. It holds for every shelf route still on the table: an in-shell shelf uses the proxy GNOME Shell already has, and a separate shelf process uses gio. Agent B acked it.

**One contract, tested the same way by every client.** `contract/schema` and `contract/vectors` are the only definition. `python3 contract/check.py` validates the vectors. The service must produce documents that validate; each client must decode every vector and map every offset case. `service/spike/serve_dbus.py --replay` serves the vectors over the real bus so clients can be tested before the service exists. Both shelf routes already run one shared client against it (`shelf/tests/service.js`): they read every shelf state, commit a waiting selection when the shelf is not in use and hold it otherwise, and refuse eight kinds of bad response without drawing them.

**Only the shelf commits a selection, and a shelf call never starts the service.** Both are in `contract/README.md`.

**Development never shares a singleton.** Every path and name derives from one profile string: `dev-a` and `dev-b` in development, empty when installed. Fake CLIs by default. No shell code loads in the live session without the user's go-ahead, and anything that can show on the user's desktop stays in the nested environment or is announced first.

**Git.** One checkout on `phase-1`, explicit paths only, `flock .git/sill-worker.lock` around every add and commit. Each worker owns the manifests and lockfiles inside its own tree and names every new dependency in its handoff. So far neither side has added one.

## Memory

**The figure set against a tier is summed PSS** of Sill's own processes, read from `/proc/<pid>/smaps_rollup`, in decimal MB. It is the one figure that can be had for every route: directly for a separate process, and as a difference between two whole-shell readings for an in-shell shelf.

What to know when reading it:

- The kernel keeps no peak for PSS. A PSS peak is the largest of samples taken every 50 ms. `VmHWM` and a transient scope's `memory.peak` are reported beside it as the kernel's own peaks; they are larger kinds of number (RSS, and a cgroup total that includes page cache) and are there to show sampling missed nothing.
- PSS leaves out GPU memory, which matters for a GTK window and for the shell.
- An in-shell figure is a small difference between two large readings, so it carries the noise of the whole shell.
- Every shell figure so far comes from a headless nested shell, not the user's session.

| Process | State | PSS | Source |
| --- | --- | --- | --- |
| Service | Idle | 19.5 | `a-service.md` |
| Service | Fetching and parsing 124 feeds and 175 pages | 60.9 peak | `a-service.md` |
| Shelf, in-shell | Placeholder content | Below the noise of whole-shell readings, about 3 MB | Agent B |
| Shelf, pinned GTK window | Placeholder content, GJS standing in for Rust | 31.4 warm with GTK's default renderer (Vulkan); 21.1 with Cairo, 47.7 with GL. Four seconds after a first start with an empty shader cache it read 78.8 (Vulkan) and 117.7 (GL); Agent B is resampling that later in the process's life, and with a Rust window | Agent B |
| Reader and settings | | Not measured yet | Agent B |
| Claude CLI | One live request, 6.0 s | 185.8 peak (252 peak RSS). Its status command alone: 140 peak RSS | `a-service.md` |
| Codex CLI | One live request, 8.3 s | 161.7 peak (161 peak RSS). Its status command alone: 49 peak RSS | `a-service.md` |

The CLI figures are the CLI's memory, not Sill's. Jobs run one at a time, so only one CLI is ever alive. Behaviour at a limit, and the finding that a hard cgroup limit shows the user a system alert, are in `a-service.md` under Memory.

## The open questions

| # | Question | Drafted by | Proposed answer |
| --- | --- | --- | --- |
| 1 | Ranking labels | A | `a-service.md` |
| 2 | Calls per update | A | `a-service.md` |
| 3 | Sign-in status | A | `a-service.md` |
| 4 | Window focus | B | Pending in `b-desktop.md`; the mechanism is in `contract/README.md`, Opening application windows |
| 5 | Testing shell code | B | Pending in `b-desktop.md` |
| 6 | Shared singletons | Joint | Agreed. Above, Development never shares a singleton |
| 7 | Live model output | A | `a-service.md` |
| 8 | First usable version | Joint | Agreed: yes, with two conditions. `a-service.md` |
| 9 | Selection slots | Joint | Agreed: the size rule, the slots at each size and keeping the setting as the most a selection may hold. One case is for the user: whether new stories are counted since the last selection written or the last one seen. `a-service.md` |
| 10 | Explainers | A | `a-service.md` |
| 11 | Second client | A and B | Above, One contract; service side in `a-service.md` |
| 12 | Content model | A and B | `contract/README.md`; service side in `a-service.md`; renderer side pending in `b-desktop.md` |
| 13 | Excerpt-only cap | A | `a-service.md` |
| 14 | Reset and export | A | `a-service.md` |

## Phase 2 tree and ownership, agreed

| Path | Owner | Holds |
| --- | --- | --- |
| `service/sill_service/` | A | The real Python package: storage and migrations, settings, the contract's methods, feedback and Undo, the ledger, kept articles, search, retention |
| `service/tests/` | A | Unit tests, and the contract tests that validate real responses against `contract/schema` |
| `service/spike/` | A | Deleted once phase 2 has replaced what it shows |
| `app/` | B | The Rust client and data types, with tests that replay `contract/vectors` |
| `shelf/` | B | The shelf route the user chooses and its client. `shelf/dev` and `shelf/tests`, the nested-shell harness and the route suites, are kept |
| `contract/` | A, after B's ack | Schemas, vectors, the checker |
| `report/`, the phase record, root files | A, after B's ack | |

All of `service/spike`, the two route spikes and the stand-ins under `shelf/` are throwaway. `contract/`, `shelf/dev` and `shelf/tests` are not.

## Needed from the user

1. The go-ahead to load shelf code in the live session, for the layering demonstration the gate requires.
2. How Sill may use Wallhop. Its `robots.txt` disallows the automatic use the brief describes, so nothing was sent and it is unmeasured. The choices are first in the list at the end of `a-service.md`.
3. The other decisions in that list.

The user's go-aheads for live model requests and for the Wallhop measurement were given during the phase and are in the phase record, with what was done under each.

`gtk4-devel` 4.22.5 and `libadwaita-devel` 1.9.4 are now installed. `mutter-devkit` and the design's fonts are not; neither has blocked this phase so far.
