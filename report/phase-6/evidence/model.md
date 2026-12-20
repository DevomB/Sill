# Phase 6 model evidence

Model worker commits:
- `9a79b676ad33a19163f99cbdb1649fa27f17c463` — switch model chain to r14 identifiers (`beam-contributor` primary, `glyph-cluster` fallback).
- `0d5d1aebc88960825cd2da36d0db55a179240a35` — validated model writing, availability states and bounded fallback chain.
- `545ec552ecd2a9280561bbc36f52046a66d2f915` — factual prompt preservation instructions plus fake-API and pipeline evidence tests.
- `c0e30bffc197a0ab1c591cc6463b324a62ccd6e0` — `Pipeline.stop()` clean worker shutdown for daemon close.
- `34d2ac73bbdb7bb73c0a601133561f79122c4f7e` — memory-guard shedding wired into pipeline and writer.
- `e59e0ff9049bc0b53c9dc4a653f05ef2570868b6` — Pipeline default constructs a real `memory.Guard` honoring `SILL_MEMORY_SOFT_MB`.
- `7a7572808bdd06eed351b64f008e97aeb8b6a863` — test that the default guard honors `SILL_MEMORY_SOFT_MB`.

Final integrated service verification after the last edit (`7a75728`, with source `22e1531`):

```sh
flock .git/sill-worker.lock env PYTHONPATH=service python3 -m unittest discover -s service/tests
python3 contract/check.py
```

Result: `Ran 513 tests in 10.665s` — `OK`; contract `check.py` exit 0. No live model, network or GNOME session calls were made by this worker.

## A14 — Offline cold restart keeps selection, summaries and text

- Source-owned tests included in the 502-test run: `test_agent_a.OfflineColdRestartTests.test_selection_summaries_and_text_survive_a_restart_with_no_network`, `test_agent_a.SchedulerEvidenceTests` and `test_agent_a.PreparingAndBudgetTests`; model pipeline offline tests `test_pipeline.UpdateRequestTests.test_refuses_offline_busy_and_limit` and `test_pipeline.PipelineBehaviourTests.test_offline_found_mid_pass_is_reported_and_not_failed_at`.
- Restart uses local `Store` reopen with no network; all pass. Source commits `4789ce0`/`89850d9` hold the source-side additions.

## A20 — Model chain, fallback triggers, validated bounded tool-free jobs, recorded model/basis

Deterministic loopback-API tests added in `545ec552` (`service/tests/test_writer.py`, `FakeApiWriterTests`) plus existing `WriterChainTests`/`test_inference`:
- `test_fake_api_primary_success_is_tool_free_and_records_served_model`: real `Inference` over fake loopback HTTP; request body has only `model`, `messages`, `response_format`, `stream`, no tools/hooks/provider; bearer key sent and absent from stored AI/result; stored `written_by.model` is the endpoint-reported model; `summary_basis` full; one `ok` ledger row.
- `test_fake_api_signed_out_and_plan_limit_fall_back_to_fallback`: primary 401/402 falls back to `glyph-cluster`; ledger records both attempts and outcomes; states persist.
- `test_fake_api_one_off_error_does_not_fall_back`: primary 500 makes one request, records error, leaves row unprepared.
- `test_fake_api_missing_key_counts_attempts_makes_no_request_and_keeps_no_ai`: mode/key missing makes no HTTP request, counts both attempts as `missing`, records input size, summaries off.
- `test_fake_api_both_unavailable_turns_summaries_off_and_keeps_publisher_text`: summaries off, row `prepared=none`, `ai=null`, original headline only.
- Existing chain tests cover missing/signed-out/plan-limit fallback, error/timeout/invalid and client-exception no-fallback, semantic validation, term validation, excerpt/full basis, hostile source text staying data, one-call-per-article, written model recorded; `test_inference.test_check_uses_get_models_without_model_call` covers GET /models.
- Credentials are read from the key file at runtime and are not copied; export no-credential test `test_agent_a.ExportSafeTests.test_export_contains_no_credential_and_never_overwrites` passes.

Live sample status: the authorized two-call live budget was already spent by the coordinator/user before this commit. Observed with the CI key: `beam-contributor` returned HTTP 200 with reported model `beam-contributor`; `glyph-cluster` returned HTTP 400 before the r14 switch. No further live calls were made. Contract r14 remains frozen (`glyph-cluster` stays fallback; no new model name invented). A successful live `glyph-cluster` call was not observed, so that live cell is **skipped/not confirmed**, not passed. HTTP 400 maps to one-off `error` (no fallback); per the brief, the article retries at the next update.

## A21 — Durable local-day call count, failures counted, limit enforced

- `test_writer.WriterChainTests.test_attempt_is_counted_before_the_client_is_called` (ledger reserve before client, including failure).
- `test_writer.WriterLimitTests`: `test_limit_blocks_cache_only_until_raised_same_day`, `test_limit_resets_on_the_next_local_day`, `test_limit_is_checked_even_if_a_row_was_already_written`.
- `test_agent_a.PreparingAndBudgetTests.test_budget_limit_is_durable_across_a_restart`.
- `test_data.Ledger` tests: `test_at_the_limit_an_attempt_is_refused_and_not_stored`, `test_reaching_the_limit_ends_with_the_day`, `test_the_limit_comes_before_a_selection_that_waits`; `test_bus` local-day count retained; `test_pipeline.ModelWritingPipelineTests.test_offline_limit_failure_leaves_no_pending_selection`.
- All are part of the 502-test OK run. Ledger rows record `local_day`, `started_at`, `role`, `purpose`, `input_bytes` and outcome; reserves happen inside the store transaction before calling the model; input bytes are recorded for every attempt.

## A34 — Scheduled selection swaps only once written

- `test_pipeline.ModelWritingPipelineTests.test_selection_is_offered_only_after_selected_rows_are_written`: pending selection exists only after all selected rows have AI text; no shown selection.
- `test_slow_write_keeps_shown_selection_until_pending_is_ready_then_swaps`: fake client blocks on an event; while blocked the service shelf still serves the old shown selection with `updating=true` and no pending selection; after release, pending appears only when the new row is ready; `shelf.commit` swaps atomically and the new selection is shown. Service-side proof; actual GTK controls are owned by shelf/source and their checks are separate.
- `test_failed_primary_does_not_offer_a_selection_and_next_update_retries`, `test_one_off_failure_is_replaced_by_another_article_in_the_same_update`, `test_offline_limit_failure_leaves_no_pending_selection`: failed update leaves no pending selection; retry/replacement behavior.
- Preparing status only arises from `models.preparing` when a shown selection has waiting rows and from pipeline status; tests in `test_models_scheduler` and `test_pipeline` cover the cases.

## A35 — Without AI text, only source words and original headline

- `test_pipeline.ModelWritingPipelineTests.test_unavailable_models_show_original_headline_and_never_ai_text`: with both models missing, `shelf.get` status summaries off, selection row `prepared=none`, `headline_rewritten=null`, `summary=null`, `headline_original` present, opening lines present; `article.get` has `ai=null`, original headline; `library.list` query for rewritten AI text returns 0.
- `test_writer.WriterChainTests.test_unprocessed_row_is_not_ready_and_keeps_no_ai` and `test_fake_api_both_unavailable_turns_summaries_off_and_keeps_publisher_text`.
- No service code labels an unprocessed publisher headline as AI. GTK rendering/source-type styling and visual no-AI check were not run by this worker (shelf/source-owned); marked **not run here**.

## A37 — Rewritten headlines stay factual and preserve attribution/uncertainty

- `service/sill/prompts.py` SYSTEM now requires keeping every name, number, date, unit and quotation exact, preserving attribution and source uncertainty/hedging (`may`, `could`, `reportedly`, `alleged`), never strengthening hedged/attributed claims, dropping qualifications or overstating the headline.
- `test_writer.WriterInputTests.test_prompt_requires_exact_names_numbers_attribution_and_uncertainty`: fixture with Reuters attribution, Acme Corp, USD 2.5 billion, date 3 December and hedging (`may`, `could`); asserts prompt instructions, source text in untrusted user payload, and validated AI keeps the hedged summary and attribution unchanged.
- Existing `test_output_is_cleaned_of_control_characters`, semantic validation and excerpt tests pass.
- The user's reading of live samples is **not performed / not claimed** by this worker: live budget is exhausted and no more live calls are authorized. A deterministic fixture check cannot prove model behavior on a live headline; that acceptance cell remains open for the user/coordinator.

## A38 — Replaceable generation adapter, desktop boundary, stored records

- Source-owned `test_agent_a_ext.BoundaryTests.test_generation_is_behind_the_replaceable_inference_adapter` and `test_desktop_specific_code_is_in_dbus_transport_only` pass in the 502-test run; `test_export` checks stored records/export in source commits.
- Generation uses one OpenAI-compatible adapter module (`service/sill/inference.py`) with no CLI/tools/hooks/MCP; writer calls `client.complete` through the replaceable boundary. No desktop GTK imports in model modules.
- Stored records inspectable via `test_data`/`test_models_scheduler`; full inspection is shared with source/lead.

## A30 — Service memory guard in the live daemon path

- `service/sill/memory.py` provides PSS sampling, `limit_mb()` honoring `SILL_MEMORY_SOFT_MB` (default 200 MB) and `Guard(soft_mb, read).over()`.
- `Pipeline(..., guard=...)` defaults to a sentinel that builds `memory.Guard(soft_mb=memory.limit_mb() or None)`; explicit `guard=None` disables guarding. Before ingestion, after ingestion, before ranking/preparing and before every writer attempt, a refusal sheds the pass with `memory_shed`, records `failed_update_at`, publishes no pending selection and makes no model call; the writer also checks before ledger reservation.
- Source `22e1531` removed the explicit `guard=memory.Guard()` from `_daemon_updater`, so the live daemon inherits the default and honors `SILL_MEMORY_SOFT_MB`.
- Tests in the 513-test run: `test_pipeline.ShutdownTests` (default guard real, `SILL_MEMORY_SOFT_MB=123.5`, explicit disabled, pre/post-ingestion shed, writer no-call), `test_writer.WriterChainTests.test_memory_guard_stops_before_reserving_or_calling`, and source `test_agent_a_ext.DaemonGuardWiringTests` (default 200, env 37.5, disabled 0).

## Skipped / open live checks (honest status)

1. Successful live `glyph-cluster` call: **not confirmed**; live budget used, observed HTTP 400 before r14 commit; no new model name allowed by user/contract.
2. A37 user reading of live rewritten headline/summary samples: **not done** by model worker; deterministic fixture test passes, actual live sample reading remains for user/coordinator.
3. A35 actual GTK visual no-AI rendering check: **not run** by model worker; service output test passes; shelf/source owns visual evidence.
4. A34 actual GTK controls end-to-end swap: **not run** by model worker; service slow-writer/pending/commit test passes; shelf/source owns visual controls evidence.
