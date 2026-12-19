# Phase 3: integration report

Integration owner: `prime`. Branch `phase-3` from phase-2 baseline `d162572`.
This report records the contract, worker commits, gate checks, defects and
remaining items. Detailed live evidence belongs in `report/phase-3/**` only
when the user's conditions for live checks are met.

## Contract

- **Revision r13** at `1584774`: `update.request` and `models.check` params/results
  with vectors; one shared `models` schema for `status.models` and `models.check`;
  phase-3 status/preparing/failed/explainer semantics in `contract/README.md`;
  Cheaper Inference OpenAI-compatible endpoint replacing the Claude/Codex CLI
  adapters (primary `ci/deepseek-v4.1-flash-1214`, fallback `ci/gemini-3.8-flash`;
  bearer key read at startup from `~/.config/cheaper-inference/key`, mode 600,
  never logged or committed; `status.calls.by_role`; no provider field).
- **Check:** `python3 contract/check.py` — 11 vector files pass (158 cases) plus
  the four small-method bounds, exit 0.
- `grep -Rni "claude\|codex\|by_provider" contract` is empty.

## Worker commits reviewed

| Worker | Commits | Notes |
| --- | --- | --- |
| `source` | `0d181f0`, `6362aa8`, `0737323`, `7198b73`, `b549c2c`, `5e0a267`, `4a744d3` | r13 source/article retrieval pipeline; update.request wiring; daemon worker thread via GLib pump; coverage alternatives for partial articles; explainer index fetch/parse and cross-feed same-story dedup; robots check on explainer index; cross-pass story dedup, refreshed coverage, block-page and attempt fixes. Local fixtures only. |
| `model` | `90a47d4`, `0d3533e`, `27597e4` | Cheaper Inference adapter (`service/sill/inference.py`, 18 tests); r13 model fields and call-ledger migration; local ranker, why-lines, deeper links and selection sizing. |
| `reader` | `7e6d870`, `5c9418d` | Phase-3 reader view, model, prose renderer, standalone window; r13 math, notes and boundary tests. |
| `shelf` | `a4c684a`, `5eb9184` | Shelf window and pinned extension (`app/shelf/**`, `extension/`, `shelf/**`); bare UI and extension lifecycle. |
| `shell` | `458576f`, `862c4c1` | Application shell with settings, library and local search; window sizing to reader/settings designs. |
| `prime` | `1584774`, `2119064`, `186b1bb`, `f833184`, `78d88ea`, `ebc171a`, `63cea9b`, `73242bb` | Contract r13, phase record, workspace members and lockfile, integration checks and gate records, this report. |

Integration checkpoints:

- `78d88ea` — workspace members `client`, `reader`, `shell`, `shelf`; `app/Cargo.lock`
  updated; phase record with HEAD `405 tests OK`.
- `ebc171a` — recorded `test_bus.LiveUpdate` timeout at HEAD `78d88ea`.
- `63cea9b` — recorded green checks after source fix `0737323`/`7198b73`.

## Final HEAD gate at `27597e4` (2026-12-19 01:41)

- Service suite (`service/tests`, unittest discover): **Ran 429 tests in 9.832s — OK** (429 pass, 0 fail).
- Contract check: **11 vector files pass (158 cases) + 4 small-method bounds — exit 0**.
- Workspace `cargo check --manifest-path app/Cargo.toml`: **exit 0**, no warnings emitted.
- Commits covered: `73242bb` through `27597e4`; new at this gate: `27597e4` (model), `5eb9184` (shelf).
- Working tree: only `shelf/dev/prelude.js` modified (shelf-owned, not in gate snapshot).

## Previous HEAD gate at `862c4c1` (2026-12-19 01:35)

- Service suite (`service/tests`, unittest discover): **Ran 421 tests in 10.112s — OK** (421 pass, 0 fail).
- Contract check: **11 vector files pass (158 cases) + 4 small-method bounds — exit 0**.
- Workspace `cargo check --manifest-path app/Cargo.toml`: **exit 0**, no warnings emitted at this HEAD.
- Commits covered: `73242bb` through `862c4c1` (source `5e0a267`, `4a744d3`; shell `458576f`, `862c4c1`; shelf `a4c684a`).
- Working tree still has uncommitted worker changes: `app/shelf/src/{ipc,ui}.rs`, `extension/extension.js`, `shelf/{dev/prelude.js,tests/run.sh}` (shelf ui/extension work), `service/sill/{inference,pipeline,selections}.py`, `service/tests/test_inference.py`, and untracked `service/sill/ranker.py` (model why-lines/deeper work). These are not in the gate snapshot.
- Shell/shelf dead-code warnings from earlier HEADs did not appear in this cargo check run.

## Earlier HEAD check at `7198b73` (recorded `63cea9b`)

- Service suite: `cd service/tests && PYTHONPATH=.. python3 -m unittest discover -p "test_*.py" -q`
  — `Ran 412 tests in 9.629s, OK` (412 passed, 0 failed).
- Contract check: `python3 contract/check.py` — 11 files, 158 cases, 4 small-method
  bounds, exit 0.
- Workspace: `cargo check --manifest-path app/Cargo.toml` — exit 0; warnings only:
  - `app/shelf/src/ipc.rs:14` `SHELF_INTERFACE` never used
  - `app/shelf/src/ui.rs:57` `RowWidgets::meta_line` never read
  - `app/shelf/src/ui.rs:159,166` `Ui::summary_box`, `Ui::footer_actions` never read
- Later HEAD `b549c2c` (source explainer index/dedup) added tests; rerun the suite
  before final acceptance.

## Defects and fixes

1. **Service r12-to-r13 migration.** Early service suite failed 218/392 because
   phase-2 code still emitted r12 model fields (`by_provider`, `provider`,
   Claude/Codex config). Fixed by `model` in `0d3533e`.
2. **Shell closure arity.** `app/shell/src/window.rs:80` passed a one-argument
   closure to `LibraryView::build` (`impl Fn(String, Vec<String>)`); fixed in the
   working tree and included in shell commit `458576f`.
3. **LiveUpdate timeout.** At `78d88ea`, `test_bus.LiveUpdate` timed out polling
   `shelf.get` after `update.request` (`g-io-error-quark: Timeout was reached
   (24)`). `source` fixed the daemon to run the updater on its worker thread via
   the GLib pump and keep network off transactions in `0737323`; suite is green
   at `7198b73`.
4. **Contract-facing `provider`.** `inference.py` keeps an internal
   `provider="cheaper"`; contract-facing objects must omit it and `validate()`
   should compare `const`/`enum` by type as well as value if an untyped schema
   relies on them. Model owner to confirm final validation path.
5. **Shelf extension warning/unused fields.** `SHELF_INTERFACE`, `meta_line`,
   `summary_box`, `footer_actions` were unused at `7198b73`; no warnings at `862c4c1`.
6. **Uncommitted worker work.** Shelf ui/extension and model why-lines/deeper
   remain uncommitted at `862c4c1`; rerun the gate after they land.

## Gate status (deterministic / static evidence)

| Gate item | Status | Evidence |
| --- | --- | --- |
| Deterministic fixtures for malformed sources/output | Partly verified | `service/tests/test_sources.py`, contract vectors; full suite 421 OK at `862c4c1` |
| Expired login, missing CLI, fallback triggers, both unavailable, limits, timeouts, offline | Partly verified | `service/tests` suite green; live provider failure paths not exercised without credentials |
| Verified default sources | Pending live proof | `service/sill/source_registry.py`, `feeds.py`, `ingest.py` implemented; live source check not run |
| Never store block pages; honest full/partial/unavailable | Implemented/tested | contract `article.json`/`pipeline.json`, source tests; `block` rejection in `service/sill/` |
| No invented bodies or links | Static review | Reader `7e6d870`: fixtures use `example.com`; honest placeholders/omitted text; no fabrications |
| No live GNOME session code | Static review | Shelf extension is standalone; no live GNOME invocation in repo tests; live shelf load awaits user go-ahead |
| Live proof per provider | Not run | Requires user saying CLI logins/credentials ready; budget ~40 live calls |
| Bare shelf loaded on user's desktop | Not run | Requires user go-ahead |
| Sample read of output | Not run | Requires live models and user sample |

## Live-call status

**No live model calls have been made by the integration owner.** The phase
record authorizes about 40 live model calls in total. All model tests use local
fixtures/fakes. Live requests wait for the user to confirm credentials/logins
are ready; do not run them against the Cheaper Inference endpoint before that.

## Remaining items

1. `shelf` commit pending `shelf/dev/prelude.js` change; rerun gate after it lands.
2. `model` owner: confirm no `provider` field leaks into contract-facing objects
   and validation type-checks `const`/`enum` (defect 4).
3. `shell` owner: committed `458576f` and `862c4c1`; confirm shell tests pass.
4. `source` owner: live/offline source checks clearly separated as deterministic
   fixtures; verify default source registry.
5. `shelf` owner: commit pending `shelf/dev/prelude.js` change; provide extension/load steps for
   the user's go-ahead.
6. Live gate items: verified default sources, per-provider live proof, bare shelf
   on user's desktop, sample read — all require user go-ahead and/or credentials.

## Open items needing user acceptance

- Live shelf on the real desktop (user go-ahead required; will affect the user's
  GNOME session).
- Live model provider proof and sample read of output (requires readiness of
  CLI/Cheaper Inference credentials and staying within ~40 live calls).
- Final user decision that phase 3 is complete.
