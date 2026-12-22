# Specification-to-Code Traceability

This lightweight matrix links product requirements (`docs/prd.md`), feature specifications (`docs/specs/`), architecture decisions (`docs/adr/`), implementation modules, automated tests, and PRs. It is updated in every PR that adds or changes a requirement, spec, module, or test.

## Requirement Matrix (PR 2 Updated)

| Req ID | Feature Spec | ADRs | Implementation Module(s) | Automated Test(s) | Target PR | Status |
|---|---|---|---|---|---|---|
| `FR-1` (`set`) | `SPEC-001` (approved), `SPEC-002` (planned) | `ADR-001`, `ADR-002`, `ADR-003` | PR 2 foundation: `types.py` (`Alarm`, `AlarmStatus`, `ErrorCode`), `errors.py` (`AppError`, `InvalidAlarmError`, `StorageError`), `internal/store.py` (`InMemoryAlarmStore`, `JsonAlarmStore`); PR 3–4: `util.py`, `writer.py`, `service.py`, `cli/*` planned | PR 2: `tests/test_store.py` (`test_given_valid_alarm_when_saved_to_json_then_writes_v1_schema_and_reloads`, `test_given_invalid_alarm_fields_when_saving_then_raises_and_preserves_existing_state`); PR 3–4: `test_alarm_service.py`, `test_cli.py` planned | PR 2, PR 3, PR 4 | In progress |
| `FR-2` (`list`) | `SPEC-001` (approved), `SPEC-002` (planned) | `ADR-001`, `ADR-002` | PR 2 foundation: `types.py`, `errors.py`, `internal/store.py`; PR 3–4: `reader.py`, `service.py`, `cli/presenter.py` planned | PR 2: `tests/test_store.py` (`test_given_empty_in_memory_store_when_loading_twice_then_returns_empty_distinct_lists`, `test_given_missing_json_file_when_loading_then_returns_empty_without_creating_paths`); PR 3–4: `test_alarm_service.py`, `test_cli.py` planned | PR 2, PR 3, PR 4 | In progress |
| `FR-3` (`cancel`) | `SPEC-001` (approved), `SPEC-002` (planned) | `ADR-001`, `ADR-002` | PR 2 foundation: `types.py`, `errors.py`, `internal/store.py`; PR 3–4: `util.py`, `writer.py`, `service.py`, `cli/handlers.py` planned | PR 2: `tests/test_store.py` (`test_given_duplicate_alarm_ids_when_saving_or_initializing_then_invalid_alarm_and_unchanged`, `test_given_json_lock_when_held_then_competing_process_cannot_acquire_until_release`); PR 3–4: `test_alarm_service.py`, `test_cli.py` planned | PR 2, PR 3, PR 4 | In progress |
| `FR-4` (`snooze`) | `SPEC-001` (approved), `SPEC-002` (planned) | `ADR-001`, `ADR-003` | PR 2 foundation: `types.py`, `errors.py`, `internal/store.py`; PR 3–4: `writer.py`, `service.py`, `cli/handlers.py` planned | PR 2: `tests/test_store.py` (`test_given_valid_alarms_when_round_tripped_in_memory_then_utc_normalized_and_copied`, `test_given_manual_json_offsets_when_loading_then_normalizes_to_utc`); PR 3–4: `test_alarm_service.py`, `test_cli.py` planned | PR 2, PR 3, PR 4 | In progress |
| `FR-5` (`dismiss`) | `SPEC-001` (approved), `SPEC-002` (planned) | `ADR-001` | PR 2 foundation: `types.py` (`AlarmStatus`), `errors.py`, `internal/store.py`; PR 3–4: `writer.py`, `service.py`, `cli/handlers.py` planned | PR 2: `tests/test_store.py` (`test_given_corrupt_or_invalid_json_when_loading_then_storage_error_and_file_unchanged`); PR 3–4: `test_alarm_service.py`, `test_cli.py` planned | PR 2, PR 3, PR 4 | In progress |
| `FR-6` (`watch`) | `SPEC-001` (approved), `SPEC-003` (planned) | `ADR-001`, `ADR-002`, `ADR-003`, `ADR-004` | PR 2 foundation: `types.py` (`Clock`, `Sleeper`, `Notifier`, `AlarmStore`), `errors.py`, `internal/store.py`; PR 3/5: `service.py`, `cli/notifier.py`, `cli/handlers.py` planned | PR 2: `tests/test_store.py` (`test_given_json_lock_when_held_then_competing_process_cannot_acquire_until_release`, `test_given_io_failures_when_saving_or_locking_then_storage_error_and_cleanup`), `tests/test_architecture.py::test_given_real_alrm_package_when_checking_architecture_then_no_violations`; PR 5: `test_watch.py` planned | PR 2, PR 3, PR 5 | In progress |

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

## Status Legend

- `Planned` — requirement mapped at PR 1 baseline; spec/modules/tests not yet implemented.
- `Spec approved` — approved `SPEC-NNN` exists; implementation has not started.
- `In progress` — implementation PR opened.
- `Implemented` — code and tests merged and verified against acceptance criteria.

## Notes

- `SPEC-001` was approved on 2026-12-22 and implemented in PR 2; `SPEC-002` is authored/approved before PR 3 (and governs PR 4); `SPEC-003` before PR 5.
- PRs 3–6 replace remaining planned entries and module globs with exact symbols and test names, add PR numbers, and update status.
- Acceptance-criterion-level links live inside each `SPEC-NNN` traceability section; this file stays concise.
- A requirement without an implementation path or test mapping is incomplete and blocks PR approval (quality gate G7).
