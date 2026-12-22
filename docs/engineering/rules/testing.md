# Testing Rules

**Loading:** Always mandatory.  
**Enforcement:** Test execution and type checks are tool-enforced (`pytest`, `mypy`); test quality and naming are review-enforced.

## Naming and Structure

- Name tests in Given/When/Then form: `test_given_<precondition>_when_<action>_then_<expected_outcome>`.
- Use the test body to set up, act, and assert in that order. One behavior per test.
- Test observable behavior, not private implementation details.

## What to Test

- **Happy paths:** creation, listing, state transitions, and output contracts.
- **Edge cases:** day rollover, relative durations, DST transitions (`fold=0` fall-back and spring-forward gaps), ambiguous short IDs, overdue alarms, empty lists.
- **Failure paths:** invalid time, invalid timezone, empty label, non-positive snooze minutes, corrupted JSON state, unknown IDs, invalid state transitions. Assert the specific `AppError` subclass and `code`.
- **Persistence:** round-trip of the documented JSON schema, atomic write behavior, lock-safe read-modify-write, reload across store instances.
- **CLI contracts:** exit codes, human output where stable, `--json` success and error envelopes, `--json` events from `watch`.
- **Architecture:** `tests/test_architecture.py` verifies import boundaries and zero third-party imports.

## Determinism

- Never use real `time.sleep` or wall-clock timing assertions in unit tests. Inject fake `Clock` and `Sleeper` implementations.
- Use `tmp_path` for file-store tests; never write to the developer's real state file.
- Keep tests independent and order-insensitive; use fresh fixtures per test.
- Avoid network access and external services entirely.

## No Fake Tests

- Do not assert that a mock was called in place of asserting real behavior or state.
- Do not write tests that pass regardless of implementation.
- Tests must fail if the behavior they describe regresses.

## Running

- Run the full suite with `uv run pytest -v` before every PR.
- Add or update tests in the same PR as the behavior change.
- Map tests to acceptance criteria and update `docs/traceability.md`.
