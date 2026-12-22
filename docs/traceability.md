# Specification-to-Code Traceability

This lightweight matrix links product requirements (`docs/prd.md`), feature specifications (`docs/specs/`), architecture decisions (`docs/adr/`), implementation modules, automated tests, and PRs. It is updated in every PR that adds or changes a requirement, spec, module, or test.

## Requirement Matrix (PR 1 Baseline)

| Req ID | Feature Spec | ADRs | Implementation Module(s) | Automated Test(s) | Target PR | Status |
|---|---|---|---|---|---|---|
| `FR-1` (`set`) | `SPEC-001`, `SPEC-002` | `ADR-001`, `ADR-002`, `ADR-003` | `types.py`, `errors.py`, `store.py`, `util.py`, `writer.py`, `service.py`, `cli/*` | `test_store.py`, `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-2` (`list`) | `SPEC-001`, `SPEC-002` | `ADR-001`, `ADR-002` | `reader.py`, `service.py`, `cli/presenter.py` | `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-3` (`cancel`) | `SPEC-001`, `SPEC-002` | `ADR-001`, `ADR-002` | `util.py`, `writer.py`, `service.py`, `cli/handlers.py` | `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-4` (`snooze`) | `SPEC-001`, `SPEC-002` | `ADR-001`, `ADR-003` | `writer.py`, `service.py`, `cli/handlers.py` | `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-5` (`dismiss`) | `SPEC-001`, `SPEC-002` | `ADR-001` | `writer.py`, `service.py`, `cli/handlers.py` | `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-6` (`watch`) | `SPEC-003` | `ADR-001`, `ADR-002`, `ADR-003`, `ADR-004` | `service.py`, `cli/notifier.py`, `cli/handlers.py` | `test_watch.py`, `test_architecture.py` | PR 5 | Planned |

## Status Legend

- `Planned` — requirement mapped at PR 1 baseline; spec/modules/tests not yet implemented.
- `Spec approved` — approved `SPEC-NNN` exists; implementation has not started.
- `In progress` — implementation PR opened.
- `Implemented` — code and tests merged and verified against acceptance criteria.

## Notes

- `SPEC-001` is authored and approved before PR 2; `SPEC-002` before PR 3 (and governs PR 4); `SPEC-003` before PR 5.
- PRs 2–6 replace module globs (for example `cli/*`) with exact symbols and test names, add PR numbers, and update status.
- Acceptance-criterion-level links live inside each `SPEC-NNN` traceability section; this file stays concise.
- A requirement without an implementation path or test mapping is incomplete and blocks PR approval (quality gate G7).
