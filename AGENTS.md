# Project rules

Sill is a desktop reading tool for GNOME, planned and not yet built. The user manages the project and creates every agent.

## Roles

- **Workers.** The user creates every implementation agent. The current cohort has three workers, allocated in the authorized phase file. All work on the same numbered phase at once, on separate tasks, then integrate, review, test and refine together before the phase ends.
- **Advisor.** Maintains the brief, the plans, the acceptance matrix and review findings, and does the repository administration the user asks for. It does not write application code, merge worker changes, launch agents or start a phase.
- **Claude Design** owns the visual design. Workers build only what it has approved.

## Authorization

- A phase starts and ends on the user's instruction. A plan's existence authorizes nothing.
- No model or runtime download and no training is authorized.
- Loading shell code into the live GNOME session needs the user's go-ahead. Never apply a memory limit to the GNOME session or otherwise put it at risk.
- Live model requests wait until the user says the CLI logins are ready.

## What to read

1. `PRODUCT_BRIEF.md`: the requirements.
2. The file in `plan/` for the authorized phase: your tasks and the gate.
3. `design/sill-design/START-HERE.md` and the documents it lists. `plan/DESIGN_REQUESTS.md` says where the brief overrides the design and which cases are still undefined.
4. `plan/ACCEPTANCE.md`: the evidence each requirement needs.

## How workers coordinate

All workers share one checkout, on the phase branch (`phase-1` for phase 1). `main` changes only when the user accepts a phase.

1. Before editing, exchange a handshake over intersession messaging and agree each worker's owned paths, the shared contract and one integration owner.
2. Edit and stage only your own paths. Serialize Git operations and builds, and never switch branches, stash, rebase or reset under the other worker.
3. The integration owner owns shared schemas, manifests, lockfiles, exports and tokens. The other worker reviews.
4. A change to a shared interface needs the other worker's acknowledgment first. A message does not lock a file or authorize a phase.
5. Integrate small complete paths early. Each handoff names the commit, the files, the contract revision and the checks run with their results. Send defects to their owner, cross-review fixes and rerun the integrated checks.
6. Report the joint gate and open concerns. The user decides whether to advance.

Keep one short phase record at the end of the phase file: the user's authorization, all worker session IDs, owned paths, contract revision, integration owner and checkpoints, ready commits and reviews, checks, defects, advisor findings and the user's completion decision.

Without messaging, use that record and messages through the user, and pause dependent changes until the contract is agreed. Do not spawn replacement agents, overwrite the other worker's changes or build a chat service. Avoid status-only messages.

## Always

- Preserve `design/sill-design`. Ask before deleting plans or design materials, and preserve unrelated user work.
- State each requirement once, in the brief. Other files point to it and do not repeat it.
- Add a document only when no existing file can hold the content.
