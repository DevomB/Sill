# Phase 6 Agent A service / source / model evidence

Agent A (lead `source` 192431 + `model` 192525). No live model, network or GNOME session calls were made in phase 6 by these workers. All evidence below is deterministic: temp stores, fake transports/API loopbacks, fixed clocks.

## Commits

- `4789ce0` — source evidence tests `service/tests/test_agent_a.py` (23 tests: sources/UA, fetch bounds, packet safety, scheduler, offline cold restart, retention, Wallhop switch, export, budget).
- `89850d9` — source extended evidence `service/tests/test_agent_a_ext.py` (8 tests: Refresh/zero-model + hidden/seen, extraction safety/access states, deeper links, boundaries).
- `545ec55` — model: factual prompt preservation + fake-API/pipeline evidence tests.
- `6f27cb3`, `3e90a56` — source: `service/sill/memory.py` own-memory PSS guard (`pss_mb`, `limit_mb` with `SILL_MEMORY_SOFT_MB`, `over_limit`, `Guard`) and tests.
- `c0e30bf` — model: `Pipeline.stop()`/`_Stopped`; fixes the orphaned update worker on shutdown.
- `34d2ac7` — model: `guard=memory.Guard` wiring in `Pipeline` and `writer.write_article`; memory checks at start, after ingestion, before ranking, before `_prepare_shown`, before each write/fallback/replacement, and before each ledger reserve; outcome `failed=True`, reason `memory_shed`, no pending selection, no model call, zero ledger rows.
- `82a83ce` — source: `dbus_transport.stop_updater()` called in `serve()` finally before `store.close()`; `ShutdownLifecycleTests`.
- `a1504a6`, `e59e0ff` — advisor defect fix: `Pipeline` defaults to `memory.Guard(soft_mb=memory.limit_mb() or None)` (honors `SILL_MEMORY_SOFT_MB`); the daemon updater pipeline has a real guard.
- `22e1531` — source: `_daemon_updater` dropped the explicit `guard=memory.Guard()` so the live daemon inherits `Pipeline`'s default `memory.limit_mb()` guard and honors `SILL_MEMORY_SOFT_MB`; `DaemonGuardWiringTests` asserts default, 37.5 override and disabled at 0.

## Verification after last edit

```sh
flock .git/sill-worker.lock env PYTHONPATH=service python3 -m unittest discover -s service/tests
```

`Ran 513 tests in 10.924s` — `OK` at `22e1531` (includes `a1504a6`, model `e59e0ff`, and the env-honoring daemon guard fix). `python3 contract/check.py` — 158 cases + 4 bounds, exit 0. `PYTHONPATH=service python3 -m unittest discover -s service/tests -p 'test_agent_a*.py' -q` — 37 tests OK before the daemon guard test update; `DaemonGuardWiringTests` passes after it.

## Per-row evidence (service side)

| ID | Status | Evidence |
| --- | --- | --- |
| A06 | Service pass; client UI pending Agent B | `ExtractionSafetyTests.test_script_is_never_extracted_as_article_text`; stored article/source provenance fields in `test_data`/`test_sources`; source labels (news/research/opinion/explainer) from `source_registry`. |
| A07 | Service pass; UI round trips pending Agent B | `test_settings` atomic validation/defaults/topics/areas, `test_data` persistence. |
| A08 | Service pass; Hide UI pending | `RefreshAndHiddenTests.test_hidden_article_never_returns_to_refresh_or_library_all_and_survives_refetch`. |
| A09 | Service pass; UI restart pending | `RefreshAndHiddenTests.test_seen_and_read_survive_restart_and_no_external_requests`; no external HTTP/analytics in app source (Agent B grep). |
| A10 | Service pass; shelf Refresh UI pending Agent B | `RefreshAndHiddenTests.test_refresh_makes_no_model_call_and_shows_saved_unread`: `shelf.different` leaves `call_ledger` unchanged and excludes the previously shown selection; model `test_selections` covers first-show selection with zero calls. |
| A11 | Service pass | `SchedulerEvidenceTests`: 4-hour slot, one catch-up after sleep, no stacking, busy no overlap, failure waits full interval. |
| A14 | Service pass; UI cold-restart pending | `OfflineColdRestartTests`: reopen store offline keeps selection/summaries/text/kept/search (`_RefusingUpdater` offline); `test_pipeline` offline refusal/status tests. |
| A15 | Service pass; reader provenance UI pending | `ExtractionSafetyTests.test_access_states_are_honest_for_full_partial_and_none` (full/partial/block page/timeout), `test_sources` partial `ld_free=False` and short page, `test_agent_a.WallhopSwitchTests` (provider success, block page never stored, switch off). |
| A16 | Service pass; UI rendering pending | `test_script_is_never_extracted_as_article_text`; `test_sources.ExplainerTests.test_index_page_is_not_fetched_when_robots_disallows_it`; control characters cleaned/refused in `test_textnorm`/`test_extract`. |
| A18 | Service pass; reader rendering pending | `DeeperLinkTests.test_deeper_links_resolve_to_stored_full_articles_within_bounds` (≤2, stored full, headline present). |
| A20 | Fake-API pass; live `glyph-cluster` not confirmed | Model evidence `report/phase-6/evidence/model.md` + `test_writer.FakeApiWriterTests`; source boundary test confirms only `inference.py` reaches model endpoint. |
| A21 | Service pass | `PreparingAndBudgetTests.test_budget_limit_is_durable_across_a_restart`; `test_writer` reserve-before-client, limit/cache, reset on next day. |
| A23 | Service pass | `SourceRegistryTests`: only verified real sources, labels, allowed types, honest UA `Sill/0.1 (desktop news reader)`; `ingest` robots enforced on feed+article+explainer index (`82a83ce` era commit earlier + robots index test). |
| A24 | Service pass | `FetchBoundsTests`: safe http(s) URLs, body cap, redirect/timeout, honest control-character refusal, private bus name, export refuses store-internal dir. |
| A29 | Service pass | Deterministic scheduled/refresh/after-look/time-away tests in `test_selections`/`test_agent_a_ext`. |
| A30 | Service pass; live desktop PSS pending Agent B | Services: `ShutdownLifecycleTests` (worker unwinds on `stop_updater` before close, store reopens clean), `DaemonGuardWiringTests` (daemon pipeline holds real `memory.Guard`), `MemoryGuardTests` (`pss_mb`, `limit_mb` env override, `over_limit` zero disable), model `test_pipeline.ShutdownTests` memory shed before ingestion/after ingestion/before model call, `test_writer` guard shed zero ledger. Live service/reader/library/settings PSS measurement is Agent B / desktop work, not claimed here. |
| A31 | Service pass | `WallhopSwitchTests` + `test_sources.ProviderTests`/`RetrievalTests` (Wallhop after direct failure, block page rejection, never stored). |
| A33 | Service pass | `RetentionTests.test_expired_articles_leave_display_and_kept_survives_clear` + `test_retention`. |
| A34 | Service pass; GTK controls pending Agent B | Model `test_pipeline.ModelWritingPipelineTests` slow-writer/pending/commit; source `ExtractionSafetyTests` access states; no pending selection after memory shed. |
| A35 | Service pass; GTK rendering pending Agent B | Model `test_unavailable_models_show_original_headline_and_never_ai_text`; `test_writer` both unavailable summaries off + original headline; source stored `ai=null` behavior in `test_agent_a_ext`. |
| A36 | Service pass | `ExportSafeTests`: no credential words, never overwrites, reset everything empties store keeps rev. |
| A37 | Prompt/service pass; live sample reading not done | Model `test_prompt_requires_exact_names_numbers_attribution_and_uncertainty`; `prompts.py` instructions. Live samples not read (live budget spent). |
| A38 | Service pass | `BoundaryTests` (only `inference.py` reaches model endpoint; only `dbus_transport.py` imports `gi`); replaceable Inference adapter. |

## Defects found and fixed in phase 6 (Agent A)

1. **Orphaned update worker at shutdown (A30)** — `Pipeline` worker blocked on a service-step reply while `serve()` finally closed the store without joining it; reproduced `worker alive after close: True`. Model fixed with `Pipeline.stop()` (`c0e30bf`); source wired `stop_updater(service)` into `serve()` finally before `store.close()` (`82a83ce`) and added lifecycle proof.
2. **No own-memory shed guard in the service (A30)** — brief requires the service watch its own memory; no implementation existed. Added `service/sill/memory.py` (`6f27cb3`, `3e90a56`), model wired guard checks into `Pipeline`/`writer` (`34d2ac7`), and the live daemon guard was wired in `_daemon_updater` plus `Pipeline` default (`a1504a6`, `e59e0ff`) after the advisor defect.
3. Earlier source fixes from phase-3 review (cross-pass duplicate skip, stale coverage refresh, provider partial after direct block, HTTP block status precedence, attempts on full outcomes) remain covered by `test_sources`/`test_coverage`/`test_extract` in the suite.

## Open / not claimed

- Live `glyph-cluster` success and A37 reading of live rewritten samples: not performed; phase-5 two-call budget was spent; no new live calls without user go-ahead.
- UI/client-side evidence (A06–A10 controls, A15/A16/A18/A34/A35 GTK rendering, A30 live desktop PSS): Agent B's `report/phase-6/b-desktop.md`.
- No live GNOME session, no live model/network calls by Agent A in phase 6.
