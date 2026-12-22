# ADR-003: Injected Clock, Sleeper, and Notifier Protocols

- **Status:** Proposed (accept on PR 1 merge)
- **Date:** 2026-12-22
- **Deciders:** Prantik Kumar Seal (project owner)
- **Related references:** FR-1, FR-4, FR-6, SPEC-002, SPEC-003, `src/alrm/types.py`, `src/alrm/service.py`, `tests/test_alarm_service.py`, `tests/test_watch.py`

## Context

Alarm behavior depends on the current time (rollover, relative durations, snoozing, due detection, overdue recovery, DST) and on waiting between watch polls. Tests must cover these paths deterministically and quickly without sleeping in real time or depending on the machine's wall clock. Notification side effects should also be verifiable without triggering real desktop notifications.

## Problem

How should time reads, waiting, and notification delivery be represented so service and watch logic are deterministic under test without adding dependencies or over-abstracting?

## Considered Alternatives

### Alternative 1: Direct `datetime.now()` and `time.sleep()` with monkeypatching in tests

- Summary: Call standard library functions directly and patch them in tests.
- Pros: No extra protocols; least production code.
- Cons: Tests become coupled to patch targets and import style; patching `datetime` is awkward; parallel or nested calls can leak state; encourages fragile tests.

### Alternative 2: Add `freezegun` or similar time-mocking dependency

- Summary: Use a third-party library to freeze time in tests.
- Pros: Convenient API for some cases.
- Cons: Adds a dev dependency and implicit global patching; does not solve `Sleeper` control cleanly; conflicts with the minimal-tooling constraint.

### Alternative 3: Small protocols injected through constructors (chosen)

- Summary: Define `Clock`, `Sleeper`, and `Notifier` protocols in `types.py`; production defaults wrap standard-library calls; tests inject explicit fakes.
- Pros: Zero runtime dependencies; explicit and deterministic control of time, waiting, and alerts; tests read as Given/When/Then scenarios with exact instants; aligns with dependency inversion used for `AlarmStore`.
- Cons: A few extra small classes/protocols and constructor parameters; contributors must remember to pass dependencies rather than call `time` directly.

## Decision

Adopt Alternative 3:

- `Clock` exposes a method returning the current timezone-aware instant (exact name/signature finalized in `SPEC-001`/`SPEC-002`).
- `Sleeper` exposes a wait/sleep operation used by the `watch` loop; tests use a fake that advances the fake clock deterministically rather than blocking.
- `Notifier` abstracts alert delivery (terminal bell, OS notification, hook); `watch`/service depend on the protocol while concrete adapters live in `cli/notifier.py` or a small production adapter.
- `AlarmService` receives these dependencies via constructor injection. Production wiring happens at the CLI entry point; tests pass fakes.
- Domain code must not call `datetime.now()`, `time.sleep()`, or `subprocess` directly. It uses the injected dependencies. (Pure conversion/parsing helpers in `util.py` that operate on already-known datetimes are not side effects.)
- No DI container or service locator is introduced.

## Consequences

- **Positive:** Rollover, snooze, due detection, overdue recovery, and watch polling are tested deterministically in milliseconds; no flaky wall-clock tests; notification failures can be simulated.
- **Negative / trade-offs:** Slight additional ceremony at the composition root and in tests; requires discipline to keep side-effect calls behind protocols.
- **Invariants created:** Every wait and time read in service/watch flows goes through injected protocols; tests never sleep in real time.
- **Deferred / follow-up:** Exact protocol method signatures and error behavior are defined in `SPEC-001`–`SPEC-003`.

## Related Specifications and Implementation

- Requirements: FR-1, FR-4, FR-6
- Specifications: SPEC-002, SPEC-003
- Modules: `src/alrm/types.py`, `src/alrm/service.py`, `src/alrm/cli/notifier.py`
- Tests: `tests/test_alarm_service.py`, `tests/test_watch.py`
