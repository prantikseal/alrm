# Specification-to-Code Traceability

This lightweight matrix links product requirements (`docs/prd.md`), feature specifications (`docs/specs/`), architecture decisions (`docs/adr/`), implementation modules, automated tests, and PRs. It is updated in every PR that adds or changes a requirement, spec, module, or test.

## Requirement Matrix (Updated through Bulk Actions)

| Req ID | Feature Spec | ADRs | Implementation Module(s) | Automated Test(s) | Target PR | Status |
|---|---|---|---|---|---|---|
| `FR-1` (`set`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-002`, `ADR-003` | PR 2: `types.py`, `errors.py`, `internal/store.py`; PR 3: `internal/util.py`, `service.py` (`AlarmService.set_alarm`, `create_alarm_service`); PR 4: `cli/parser.py`, `cli/handlers.py`, `cli/presenter.py`, `cli/__init__.py` (`main`), `__main__.py` | PR 3: `tests/test_alarm_service.py` (rollover, relative, DST tests); PR 4: `tests/test_cli.py` (`test_given_set_when_json_then_emits_alarm_envelope`, `test_given_set_when_human_then_prints_single_line`, `test_given_env_store_and_store_flag_when_setting_then_precedence_applies`) | PR 2, PR 3, PR 4 | Implemented |
| `FR-2` (`list`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-002` | PR 2 foundation; PR 3: `internal/reader.py` (`list_alarms`), `service.py` (`AlarmService.list_alarms`); PR 4: `cli/presenter.py` (`format_alarm_list`, `alarm_list_json`), `cli/handlers.py` | PR 3: `tests/test_alarm_service.py::test_given_mixed_statuses_when_listing_then_filters_sorts_and_includes_all`; PR 4: `tests/test_cli.py` (`test_given_empty_list_when_human_and_json_then_expected_output`, `test_given_multiple_alarms_when_listing_then_sorted_rows_and_all_filter`) | PR 2, PR 3, PR 4 | Implemented |
| `FR-3` (`cancel`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-002`, `ADR-006` | PR 2 foundation; PR 3: `internal/reader.py` (`resolve_alarm`), `internal/writer.py` (`cancel_alarm`), `service.py` (`AlarmService.cancel_alarm`); PR 4: `cli/handlers.py` (`cancel` branch); bulk follow-up: `reader.py` (`CANCELLABLE_STATUSES`, `cancellable_alarms`), `writer.py` (`cancel_alarms`), `service.py` (`cancellable_alarm_ids`, `cancel_alarms`), `cli/{parser,handlers,presenter}.py` (bulk/cancel/confirmation) | PR 3/4 tests; bulk follow-up: `tests/test_alarm_service.py` (`test_given_mixed_alarms_when_bulk_cancelling_then_active_change_under_one_lock`, `test_given_ineligible_or_unknown_ids_when_bulk_acting_then_skips_and_skips_empty_save`), `tests/test_cli.py` (bulk cancel/confirmation/zero/race/`clear` tests) | PR 2, PR 3, PR 4; bulk follow-up | Implemented |
| `FR-4` (`snooze`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-003` | PR 2 foundation; PR 3: `internal/writer.py` (`snooze_alarm`), `service.py` (`AlarmService.snooze_alarm`); PR 4: `cli/handlers.py` (`_parse_minutes`, `snooze` branch) | PR 3: `tests/test_alarm_service.py::test_given_snoozable_alarms_when_snoozing_then_uses_now_plus_minutes_and_validates`; PR 4: `tests/test_cli.py::test_given_snooze_when_json_then_uses_clock_and_validates_minutes` | PR 2, PR 3, PR 4 | Implemented |
| `FR-5` (`dismiss`) | `SPEC-001`, `SPEC-002` (approved) | `ADR-001`, `ADR-006` | PR 2 foundation; PR 3: `internal/writer.py` (`dismiss_alarm`), `service.py` (`AlarmService.dismiss_alarm`); PR 4: `cli/handlers.py` (`dismiss` branch); bulk follow-up: `reader.py` (`DISMISSABLE_STATUSES`, `dismissable_alarms`), `writer.py` (`dismiss_alarms`), `service.py` (`dismissable_alarm_ids`, `dismiss_alarms`), `cli/{parser,handlers,presenter}.py` (bulk/dismiss/confirmation) | PR 3/4 tests; bulk follow-up: `tests/test_alarm_service.py` (`test_given_mixed_alarms_when_bulk_dismissing_then_eligible_change_under_one_lock`, `test_given_ineligible_or_unknown_ids_when_bulk_acting_then_skips_and_skips_empty_save`), `tests/test_cli.py` (bulk dismiss/confirmation/zero/race tests) | PR 2, PR 3, PR 4; bulk follow-up | Implemented |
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
| `AC-003.15` | Existing `tests/test_store.py`, `tests/test_alarm_service.py`, `tests/test_cli.py`, `tests/test_smoke.py` (101 total tests pass after the usability fix PR) |
| `AC-003.16` | `tests/test_architecture.py::test_given_real_alrm_package_when_checking_architecture_then_no_violations` plus `ruff`, `mypy`, and `pytest` gates |

## Usability and Reuse Fix PR (prantik/fix/alarm-usability) Coverage

Owner-approved fixes; specs `SPEC-001`–`SPEC-003` and `ADR-005` updated before implementation. One atomic code/test commit per fix.

| Fix | Acceptance criteria | Modules / reuse | Automated tests |
|---|---|---|---|
| 1. Repeating sound while any alarm rings (`--sound`, fallback bell, non-blocking, lifecycle, `--once` once) | `AC-003.17`–`AC-003.20` | `types.py` (`SoundPlayer`), `service.py` (`watch`), `cli/sound.py`, `cli/parser.py`, `cli/handlers.py`, `cli/__init__.py`; `ADR-005` | `tests/test_watch.py` sound service tests (`test_given_due_and_future_alarms_when_watch_once_then_rings_once_without_sleeping`, `test_given_clock_advance_and_stop_during_sleep_when_watching_then_alarm_fires_once`, `test_given_ringing_alarm_when_external_cancel_during_sleep_then_sound_stops`, `test_given_multiple_ringing_alarms_when_ticking_then_sound_updates_once_per_tick`, `test_given_generator_closed_while_ringing_when_watching_then_sound_closes`), sound adapter tests (`test_given_platform_and_sound_path_when_building_sound_argv_then_uses_platform_players`, `test_given_command_sound_player_when_ringing_then_repeats_without_overlap_and_stops`, `test_given_spawn_failure_when_updating_sound_then_repeating_bell_fallback_once`, `test_given_sound_exits_nonzero_when_updating_then_falls_back_without_respawn`, `test_given_play_once_when_sound_succeeds_or_fails_then_runs_once_or_bells_once`, `test_given_missing_sound_when_cli_watch_once_json_then_pure_json_and_bell_fallback`), CLI due tests |
| 2. Bare durations (`2m`, `1h30m`) equal `+` forms; clock times unchanged; examples show both forms | `AC-002.2` | `internal/util.py` shared `parse_duration` (used by `parse_set_time`/service and `writer.snooze_alarm`), `_DURATION_PARTS`; `service.py` | `tests/test_alarm_service.py` (`test_given_duration_when_parsing_then_bare_and_plus_forms_parse_and_invalid_raise`, `test_given_bare_and_plus_durations_when_setting_then_triggers_are_equivalent`, `test_given_invalid_set_time_when_setting_then_message_shows_clock_and_duration_examples`), `tests/test_cli.py::test_given_invalid_set_inputs_when_json_then_typed_error_envelopes` |
| 3. Overflow-safe durations and `--minutes` domain errors | `AC-002.22` | `internal/util.py` (`_DurationOverflowError`, `parse_duration` guards), `service.py`, `internal/writer.py` | `tests/test_alarm_service.py` (`test_given_huge_duration_when_setting_then_invalid_time_error_without_saving`, `test_given_huge_minutes_when_snoozing_then_invalid_alarm_error_and_state_unchanged`), `tests/test_cli.py` (`test_given_huge_duration_when_cli_set_then_invalid_time_envelope_without_state`, huge cases in `test_given_snooze_when_json_then_uses_clock_and_validates_minutes`) |
| 4. Dismiss/snooze/cancel by ID prefix or exact active label (case-insensitive); ID wins; ambiguity lists IDs+labels | `AC-002.8` | `internal/reader.py` (`resolve_alarm`, `_describe_matches`), `cli/parser.py` help | `tests/test_alarm_service.py` (`test_given_exact_label_when_resolving_then_case_insensitive_active_only_and_id_wins`, `test_given_ambiguous_identifier_when_resolving_then_message_lists_ids_and_labels`, `test_given_labels_when_mutating_then_resolves_case_insensitively_for_actions`), `tests/test_cli.py` (`test_given_labels_when_cli_actions_then_resolves_case_insensitive_active_alarms`, `test_given_ambiguous_label_when_cli_action_then_error_lists_ids_and_labels`, `test_given_id_prefix_and_label_when_cli_action_then_id_match_wins`) |
| 5. `difflib` command suggestions, never auto-run | `AC-002.24` | `cli/parser.py` (`_ArgumentParser`, `_suggest_command`, `_COMMANDS`) | `tests/test_cli.py::test_given_misspelled_command_when_running_main_then_suggests_without_running` |
| 6. Re-snooze snoozed alarms | `AC-002.10` | `internal/writer.py` (`_SNOOZABLE_STATUSES` includes `SNOOZED`) | `tests/test_alarm_service.py::test_given_snoozable_alarms_when_snoozing_then_uses_now_plus_minutes_and_validates`, `tests/test_cli.py::test_given_snooze_when_json_then_uses_clock_and_validates_minutes` |
| 7. `set` time-remaining + `watch` reminder; `watch` startup count/next trigger | `AC-002.23`, `AC-003.21` | `service.py` (`time_remaining`), `cli/presenter.py` (`format_duration`, `format_set_feedback`, `format_watch_header`), `cli/handlers.py` | `tests/test_alarm_service.py::test_given_alarm_when_asking_time_remaining_then_uses_injected_clock_and_clamps`, `tests/test_cli.py::test_given_set_when_human_then_prints_single_line`, `tests/test_cli.py::test_given_fractional_timestamp_when_displaying_then_microseconds_are_omitted`, `tests/test_watch.py` (`test_given_due_alarm_when_cli_watch_once_human_then_prints_line_and_bell`, `test_given_no_alarms_when_cli_watch_once_human_then_prints_empty_summary`) |
| 8. No microseconds in displayed times; label control/newline rejection; pure JSON stdout; shared local-time formatter | `AC-002.25`, `AC-003.22` | `internal/util.py` (`validate_label`), `internal/store.py`, `service.py`, `cli/presenter.py` (`format_local_time`, `format_utc_time`), `cli/notifier.py` reuses formatter | `tests/test_alarm_service.py::test_given_control_characters_in_label_when_setting_then_invalid_alarm_without_saving`, `tests/test_store.py` label-control cases, `tests/test_cli.py::test_given_fractional_timestamp_when_displaying_then_microseconds_are_omitted`, `tests/test_watch.py::test_given_fractional_timestamp_when_building_notify_argv_then_omits_microseconds`, `test_given_missing_sound_when_cli_watch_once_json_then_pure_json_and_bell_fallback` |

## Bulk Actions Follow-up PR (`prantik/feat/bulk-actions`) Coverage

Owner-approved public CLI changes; `SPEC-002` and `ADR-006` were updated before implementation. No v2 or migration.

| Change | Acceptance criteria | Modules / decisions | Automated tests |
|---|---|---|---|
| 1. Bulk `cancel --all` / `dismiss --all`; exactly one of `TARGET` or `--all`; count printed; zero succeeds with 0; one store lock | `AC-002.26`, `AC-002.27`, `AC-002.28`, `AC-002.32` | `internal/reader.py` (`CANCELLABLE_STATUSES`, `DISMISSABLE_STATUSES`, `cancellable_alarms`, `dismissable_alarms`), `internal/writer.py` (`_bulk_transition`, `cancel_alarms`, `dismiss_alarms`), `service.py` (`dismissable_alarm_ids`, `cancellable_alarm_ids`, `dismiss_alarms`, `cancel_alarms`), `cli/parser.py` (`--all`), `cli/handlers.py` (`_execute_bulk`), `cli/presenter.py` (`format_bulk_result`, `bulk_result_json`); `ADR-006` | `tests/test_alarm_service.py` (`test_given_mixed_alarms_when_bulk_dismissing_then_eligible_change_under_one_lock`, `test_given_mixed_alarms_when_bulk_cancelling_then_active_change_under_one_lock`, `test_given_ineligible_or_unknown_ids_when_bulk_acting_then_skips_and_skips_empty_save`), `tests/test_cli.py` (`test_given_bulk_dismiss_yes_human_then_dismisses_eligible_and_prints_count`, `test_given_bulk_cancel_yes_json_then_emits_action_count_and_cancels`, `test_given_bulk_zero_matches_then_succeeds_without_prompt_or_yes`, `test_given_cancel_or_dismiss_when_target_and_all_invalid_then_error_no_change`, `test_given_single_target_when_non_tty_then_never_prompts`) |
| 2. Confirmation on stderr; only `y`/`yes`; Enter/EOF/Ctrl+C abort; `--yes`; no TTY/`--json` fail without `--yes`; skip prompt on 0; no lock while waiting; only counted IDs still eligible | `AC-002.29`, `AC-002.30`, `AC-002.31` | `cli/handlers.py` (`_confirm_bulk_action`, `_execute_bulk`), `service.py` bulk methods, `cli/__init__.py` (`execute` optional output for aborts); `ADR-006` | `tests/test_cli.py` (`test_given_bulk_tty_when_answer_is_yes_then_confirms_and_acts`, `test_given_bulk_tty_when_declined_or_eof_or_interrupted_then_aborts_no_change`, `test_given_bulk_positive_without_yes_when_json_or_non_tty_then_fails_before_prompt`, `test_given_bulk_prompt_when_race_changes_alarms_then_only_counted_eligible_ids_act`) |
| 3. Time remaining rounds up to next whole second | `AC-002.33` | `cli/presenter.py` (`format_duration` uses `math.ceil`) | `tests/test_cli.py::test_given_remaining_fraction_when_formatting_then_rounds_up_to_whole_second` (also `test_given_set_when_human_then_prints_single_line`) |

> **Owner review follow-up:** the special `alrm clear` guidance stub was removed; `clear` is now handled as an ordinary unknown subcommand by argparse (`invalid choice`, exit 2, no state change), verified by `tests/test_cli.py::test_given_clear_when_run_then_argparse_rejects_as_unknown_without_change`.

## Status Legend

- `Planned` — requirement mapped at PR 1 baseline; spec/modules/tests not yet implemented.
- `Spec approved` — approved `SPEC-NNN` exists; implementation has not started.
- `In progress` — implementation PR opened.
- `Implemented` — code and tests merged and verified against acceptance criteria.

## Notes

- `SPEC-001` was approved on 2026-12-22 and implemented in PR 2; `SPEC-002` was approved on 2026-12-22 and implemented across PR 3 (service core) and PR 4 (CLI); `SPEC-003` was approved on 2026-12-22 and implemented in PR 5 (watch, notifier, signals).
- **Final sign-off (PR 6, 2026-12-22):** `FR-1`–`FR-6` are implemented and verified against all acceptance criteria. The suite had 75 passing tests at PR 6, including `tests/test_architecture.py`, on Python 3.11, 3.12, and 3.13. PRs #1–#5 are merged; PR 6 adds README, MIT license, and final traceability sign-off.
- **Usability and reuse fix sign-off (PR 7, `prantik/fix/alarm-usability`):** all eight owner-approved fixes are covered by the updated specs, `ADR-005`, and **101 passing tests** (no real sound/sleep in tests). `SPEC-001`–`SPEC-003`, README, architecture, and traceability were updated in the same PR; no schema version bump, migration, compatibility alias, or third-party runtime dependency was added.
- **Bulk-actions follow-up (PR #8, `prantik/feat/bulk-actions`):** owner-approved public CLI changes implemented with `SPEC-002`/`ADR-006` updated first: confirmed `cancel --all`/`dismiss --all`, two-phase no-lock-prompt/one-lock mutation, `--yes`, zero-match no-prompt, and rounded-up remaining time. Suite has **115 passing tests** (no new dependency/schema change).
- **Clear-guidance removal review follow-up (`prantik/fix/remove-clear-guidance`):** at owner request the special `alrm clear` guidance stub was removed from specs, architecture, ADR-006, code, README, and traceability; `clear` now follows the standard unknown-subcommand path (exit 2, no state change) and the suite remains at **115 passing tests**.
- Delivery history: PR #1 engineering foundation (`d7136b1`), PR #2 domain/store (`b0d1af0`), PR #3 scheduling service (`5f57046`), PR #4 CLI (`3d0e2e6`), PR #5 watch/notifications (`1093ece`), PR #6 docs/release, PR #7 usability/reuse fixes (`bac0726`), PR #8 bulk actions (`5f71ffd`), clear-guidance removal follow-up PR.
- Acceptance-criterion-level links live inside each `SPEC-NNN` traceability section; this file stays concise.
- A requirement without an implementation path or test mapping is incomplete and blocks PR approval (quality gate G7).
