# Specification-to-Code Traceability

This lightweight matrix links product requirements (`docs/prd.md`), feature specifications (`docs/specs/`), architecture decisions (`docs/adr/`), implementation modules, automated tests, and PRs. It is updated in every PR that adds or changes a requirement, spec, module, or test.

## Requirement Matrix (Final Sign-off — PR 6)

| Req ID | Feature Spec | ADRs | Implementation Module(s) | Automated Test(s) | Target PR | Status |
|---|---|---|---|---|---|---|
| `FR-1` (`set`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-002`, `ADR-003` | PR 2: `types.py`, `errors.py`, `internal/store.py`; PR 3: `internal/util.py`, `service.py` (`AlarmService.set_alarm`, `create_alarm_service`); PR 4: `cli/parser.py`, `cli/handlers.py`, `cli/presenter.py`, `cli/__init__.py` (`main`), `__main__.py` | PR 3: `tests/test_alarm_service.py` (rollover, relative, DST tests); PR 4: `tests/test_cli.py` (`test_given_set_when_json_then_emits_alarm_envelope`, `test_given_set_when_human_then_prints_single_line`, `test_given_env_store_and_store_flag_when_setting_then_precedence_applies`) | PR 2, PR 3, PR 4 | Implemented |
| `FR-2` (`list`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-002` | PR 2 foundation; PR 3: `internal/reader.py` (`list_alarms`), `service.py` (`AlarmService.list_alarms`); PR 4: `cli/presenter.py` (`format_alarm_list`, `alarm_list_json`), `cli/handlers.py` | PR 3: `tests/test_alarm_service.py::test_given_mixed_statuses_when_listing_then_filters_sorts_and_includes_all`; PR 4: `tests/test_cli.py` (`test_given_empty_list_when_human_and_json_then_expected_output`, `test_given_multiple_alarms_when_listing_then_sorted_rows_and_all_filter`) | PR 2, PR 3, PR 4 | Implemented |
| `FR-3` (`cancel`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-002` | PR 2 foundation; PR 3: `internal/reader.py` (`resolve_alarm`), `internal/writer.py` (`cancel_alarm`), `service.py` (`AlarmService.cancel_alarm`); PR 4: `cli/handlers.py` (`cancel` branch) | PR 3: `tests/test_alarm_service.py` (ID prefix + cancel tests); PR 4: `tests/test_cli.py::test_given_cancel_when_json_then_success_and_id_errors`, `test_given_domain_error_when_human_then_prints_stderr_only` | PR 2, PR 3, PR 4 | Implemented |
| `FR-4` (`snooze`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-003` | PR 2 foundation; PR 3: `internal/writer.py` (`snooze_alarm`), `service.py` (`AlarmService.snooze_alarm`); PR 4: `cli/handlers.py` (`_parse_minutes`, `snooze` branch) | PR 3: `tests/test_alarm_service.py::test_given_snoozable_alarms_when_snoozing_then_uses_now_plus_minutes_and_validates`; PR 4: `tests/test_cli.py::test_given_snooze_when_json_then_uses_clock_and_validates_minutes` | PR 2, PR 3, PR 4 | Implemented |
| `FR-5` (`dismiss`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001` | PR 2 foundation; PR 3: `internal/writer.py` (`dismiss_alarm`), `service.py` (`AlarmService.dismiss_alarm`); PR 4: `cli/handlers.py` (`dismiss` branch) | PR 3: `tests/test_alarm_service.py::test_given_ringing_or_snoozed_alarms_when_dismissing_then_state_rules_apply`; PR 4: `tests/test_cli.py::test_given_dismiss_when_json_then_state_rules_apply` | PR 2, PR 3, PR 4 | Implemented |
| `FR-6` (`watch`) | `SPEC-001`, `SPEC-002`, `SPEC-003` (approved) | `ADR-001`, `ADR-002`, `ADR-003`, `ADR-004` | PR 2 foundation; PR 3: `internal/reader.py` (`find_due_alarms`), `internal/writer.py` (`mark_due_alarms_ringing`), `service.py` (`AlarmService.poll_due_alarms`); PR 5: `service.py` (`AlarmService.watch`, extended `__init__`/`create_alarm_service`), `cli/notifier.py` (`AlertNotifier`, `build_os_notify_argv`, `parse_exec_command`), `cli/parser.py`, `cli/handlers.py` (`run_watch`), `cli/__init__.py`, `cli/presenter.py` (`watch_event_json`) | PR 3: `tests/test_alarm_service.py` (due polling/no-save/lock tests); PR 5: `tests/test_watch.py` (`test_given_due_alarm_when_cli_watch_once_json_then_emits_jsonl_and_persists_ringing`, `test_given_external_cancel_during_sleep_when_watching_then_state_reload_prevents_firing`, `test_given_watch_signals_when_real_process_runs_then_exits_zero_with_valid_state`) | PR 2, PR 3, PR 5 | Implemented |

## PR 2 (`SPEC-001`) Acceptance Coverage

| Acceptance Criteria | Automated test(s) |
|---|---|
| `AC-001.1` | `tests/test_store.py::test_given_valid_alarm_when_constructed_then_it_is_frozen_and_preserves_fields` |
| `AC-001.2` | `tests/test_store.py::test_given_domain_enums_when_inspecting_values_then_match_spec_contract` |
| `AC-001.3` | `tests/test_store.py::test_given_error_subclasses_when_instantiated_then_code_exit_code_and_message_match` |
| `AC-001.4` | `tests/test_store.py::test_given_empty_in_memory_store_when_loading_twice_then_returns_empty_distinct_lists` |
| `AC-001.5`, `AC-001.6` | `tests/test_store.py::test_given_valid_alarms_when_round_tripped_in_memory_then_utc_normalized_and_copied`, `test_given_manual_json_offsets_when_loading_then_normalizes_to_utc` |
| `AC-001.7`, `AC-001.14` | `tests/test_store.py::test_given_invalid_alarm_fields_when_saving_then_raises_and_preserves_existing_state`, `test_given_io_failures_when_saving_or_locking_then_storage_error_and_cleanup` |
| `AC-001.8` | `tests/test_store.py::test_given_duplicate_alarm_ids_when_saving_or_initializing_then_invalid_alarm_and_unchanged` |
| `AC-001.9` | `tests/test_store.py::test_given_held_in_memory_lock_when_second_thread_acquires_then_blocks_until_release`, `test_given_json_lock_when_held_then_competing_process_cannot_acquire_until_release` |
| `AC-001.10` | `tests/test_store.py::test_given_missing_json_file_when_loading_then_returns_empty_without_creating_paths` |
| `AC-001.11`, `AC-001.12` | `tests/test_store.py::test_given_valid_alarm_when_saved_to_json_then_writes_v1_schema_and_reloads`, `test_given_manual_json_offsets_when_loading_then_normalizes_to_utc` |
| `AC-001.13`, `AC-001.18` | `tests/test_store.py::test_given_corrupt_or_invalid_json_when_loading_then_storage_error_and_file_unchanged`, `test_given_io_failures_when_saving_or_locking_then_storage_error_and_cleanup` |
| `AC-001.15` | `tests/test_store.py::test_given_path_resolution_inputs_when_constructing_json_store_then_precedence_applies` |
| `AC-001.16` | `tests/test_store.py::test_given_io_failures_when_saving_or_locking_then_storage_error_and_cleanup` |
| `AC-001.17` | `tests/test_architecture.py::test_given_real_alrm_package_when_checking_architecture_then_no_violations` |

## PR 3 (`SPEC-002`) Acceptance Coverage

| Acceptance Criteria | Automated test(s) |
|---|---|
| `AC-002.1` | `tests/test_alarm_service.py::test_given_absolute_time_when_parsing_then_valid_forms_parse_and_invalid_raise` |
| `AC-002.2` | `tests/test_alarm_service.py::test_given_relative_duration_when_parsing_then_valid_forms_parse_and_invalid_raise` |
| `AC-002.3` | `tests/test_alarm_service.py::test_given_past_and_future_absolute_times_when_setting_then_rollover_rules_apply` |
| `AC-002.4` | `tests/test_alarm_service.py::test_given_relative_time_when_setting_then_uses_clock_now_and_records_timezone`, `test_given_timezone_inputs_when_resolving_then_env_explicit_and_invalid_are_handled` |
| `AC-002.5` | `tests/test_alarm_service.py::test_given_dst_transitions_when_setting_wall_time_then_fold_zero_rules_apply` |
| `AC-002.6` | `tests/test_alarm_service.py::test_given_past_and_future_absolute_times_when_setting_then_rollover_rules_apply`, `test_given_invalid_set_inputs_when_setting_then_typed_errors_raise_without_saving` |
| `AC-002.7` | `tests/test_alarm_service.py::test_given_mixed_statuses_when_listing_then_filters_sorts_and_includes_all` |
| `AC-002.8` | `tests/test_alarm_service.py::test_given_id_prefixes_when_getting_alarm_then_resolves_or_raises_specific_errors` |
| `AC-002.9` | `tests/test_alarm_service.py::test_given_alarms_when_cancelling_then_state_rules_and_persistence_apply` |
| `AC-002.10` | `tests/test_alarm_service.py::test_given_snoozable_alarms_when_snoozing_then_uses_now_plus_minutes_and_validates` |
| `AC-002.11` | `tests/test_alarm_service.py::test_given_ringing_or_snoozed_alarms_when_dismissing_then_state_rules_apply` |
| `AC-002.12` | `tests/test_alarm_service.py::test_given_due_alarms_when_polling_then_rings_once_in_order_and_persists`, `test_given_no_due_alarms_when_polling_then_no_save_is_performed` |
| `AC-002.13` | `tests/test_alarm_service.py::test_given_mutating_operations_when_called_then_every_save_happens_under_lock` |
| `AC-002.14` | `tests/test_alarm_service.py::test_given_explicit_store_path_when_creating_service_then_json_state_persists` |
| `AC-002.21` | `ruff`, `mypy`, and `pytest` gates (PR 3 and PR 4 bodies) |

## PR 4 (`SPEC-002` CLI) Acceptance Coverage

| Acceptance Criteria | Automated test(s) |
|---|---|
| `AC-002.15` | `tests/test_cli.py::test_given_set_when_json_then_emits_alarm_envelope`, `test_given_cancel_when_json_then_success_and_id_errors`, `test_given_snooze_when_json_then_uses_clock_and_validates_minutes`, `test_given_dismiss_when_json_then_state_rules_apply`, `test_given_env_store_and_store_flag_when_setting_then_precedence_applies` |
| `AC-002.16` | `tests/test_cli.py::test_given_set_when_json_then_emits_alarm_envelope`, `test_given_cancel_when_json_then_success_and_id_errors`, `test_given_snooze_when_json_then_uses_clock_and_validates_minutes`, `test_given_dismiss_when_json_then_state_rules_apply`, `test_given_empty_list_when_human_and_json_then_expected_output`, `test_given_multiple_alarms_when_listing_then_sorted_rows_and_all_filter` |
| `AC-002.17` | `tests/test_cli.py::test_given_invalid_set_inputs_when_json_then_typed_error_envelopes`, `test_given_cancel_when_json_then_success_and_id_errors`, `test_given_snooze_when_json_then_uses_clock_and_validates_minutes`, `test_given_dismiss_when_json_then_state_rules_apply` |
| `AC-002.18` | `tests/test_cli.py::test_given_domain_error_when_human_then_prints_stderr_only`, `test_given_empty_list_when_human_and_json_then_expected_output`, `test_given_multiple_alarms_when_listing_then_sorted_rows_and_all_filter`, `test_given_set_when_human_then_prints_single_line` |
| `AC-002.19` | `tests/test_cli.py::test_given_snooze_when_json_then_uses_clock_and_validates_minutes` |
| `AC-002.20` | `tests/test_cli.py::test_given_python_module_when_running_help_then_exits_zero`, `test_given_missing_command_when_running_main_then_argparse_exits_2`, `tests/test_architecture.py::test_given_real_alrm_package_when_checking_architecture_then_no_violations` |

## PR 5 (`SPEC-003` Watch and Notifications) Acceptance Coverage

| Acceptance Criteria | Automated test(s) |
|---|---|
| `AC-003.1` | `tests/test_watch.py::test_given_invalid_interval_when_watching_then_invalid_time_error`, `test_given_invalid_interval_when_cli_watch_then_typed_error_envelope` |
| `AC-003.2` | `tests/test_watch.py::test_given_due_and_future_alarms_when_watch_once_then_rings_once_without_sleeping` |
| `AC-003.3` | `tests/test_watch.py::test_given_no_due_alarms_when_watch_once_then_no_save_sleep_or_notify`, `test_given_already_ringing_alarm_when_watching_then_not_emitted_again` |
| `AC-003.4` | `tests/test_watch.py::test_given_clock_advance_and_stop_during_sleep_when_watching_then_alarm_fires_once` |
| `AC-003.5` | `tests/test_watch.py::test_given_clock_advance_and_stop_during_sleep_when_watching_then_alarm_fires_once`, `test_given_stop_event_already_set_when_watching_then_no_tick_or_sleep` |
| `AC-003.6` | `tests/test_watch.py::test_given_external_cancel_during_sleep_when_watching_then_state_reload_prevents_firing` |
| `AC-003.7` | `tests/test_watch.py::test_given_invalid_interval_when_cli_watch_then_typed_error_envelope` |
| `AC-003.8` | `tests/test_watch.py::test_given_due_alarm_when_cli_watch_once_json_then_emits_jsonl_and_persists_ringing`, `test_given_no_due_alarm_when_cli_watch_once_json_then_no_output` |
| `AC-003.9` | `tests/test_watch.py::test_given_due_alarm_when_cli_watch_once_human_then_prints_line_and_bell`, `test_given_no_due_alarm_when_cli_watch_once_json_then_no_output` |
| `AC-003.10` | `tests/test_watch.py::test_given_platform_and_alarm_when_building_notify_argv_then_uses_fixed_argv`, `test_given_alert_notifier_when_notifying_then_bell_and_commands_use_safe_subprocess` |
| `AC-003.11` | `tests/test_watch.py::test_given_exec_command_when_parsing_then_splits_or_raises`, `test_given_invalid_exec_when_cli_watch_then_invalid_alarm_error`, `test_given_exec_and_notify_when_cli_watch_once_then_commands_run_without_shell` |
| `AC-003.12` | `tests/test_watch.py::test_given_subprocess_failures_when_notifying_then_diagnostics_without_raising`, `test_given_failing_os_notify_when_exec_hook_succeeds_then_hook_still_runs`, `test_given_failing_exec_when_cli_watch_once_then_event_still_emitted_and_exit_zero` |
| `AC-003.13` | `tests/test_watch.py::test_given_unsupported_platform_when_notifying_twice_then_one_diagnostic_and_bell` |
| `AC-003.14` | `tests/test_watch.py::test_given_watch_signals_when_real_process_runs_then_exits_zero_with_valid_state` |
| `AC-003.15` | Existing `tests/test_store.py`, `tests/test_alarm_service.py`, `tests/test_cli.py`, `tests/test_smoke.py` (75 total tests pass) |
| `AC-003.16` | `tests/test_architecture.py::test_given_real_alrm_package_when_checking_architecture_then_no_violations` plus `ruff`, `mypy`, and `pytest` gates |

## Status Legend

- `Planned` — requirement mapped at PR 1 baseline; spec/modules/tests not yet implemented.
- `Spec approved` — approved `SPEC-NNN` exists; implementation has not started.
- `In progress` — implementation PR opened.
- `Implemented` — code and tests merged and verified against acceptance criteria.

## Notes

- `SPEC-001` was approved on 2026-12-22 and implemented in PR 2; `SPEC-002` was approved on 2026-12-22 and implemented across PR 3 (service core) and PR 4 (CLI); `SPEC-003` was approved on 2026-12-22 and implemented in PR 5 (watch, notifier, signals).
- **Final sign-off (PR 6, 2026-12-22):** `FR-1`–`FR-6` are implemented and verified against all acceptance criteria. The suite has 75 passing tests, including `tests/test_architecture.py`, on Python 3.11, 3.12, and 3.13. PRs #1–#5 are merged; PR 6 adds README, MIT license, and this final traceability sign-off.
- Delivery history: PR #1 engineering foundation (`d7136b1`), PR #2 domain/store (`b0d1af0`), PR #3 scheduling service (`5f57046`), PR #4 CLI (`3d0e2e6`), PR #5 watch/notifications (`1093ece`), PR #6 docs/release.
- Acceptance-criterion-level links live inside each `SPEC-NNN` traceability section; this file stays concise.
- A requirement without an implementation path or test mapping is incomplete and blocks PR approval (quality gate G7).
