# ADR-006: Two-Phase Bulk Actions, Confirmation Outside the Lock

- **Status:** Accepted (owner-approved for the bulk-actions PR)
- **Date:** 2026-12-22
- **Deciders:** Prantik Kumar Seal (project owner)
- **Related references:** FR-3, FR-5, SPEC-002, `src/alrm/service.py`, `src/alrm/internal/reader.py`, `src/alrm/internal/writer.py`, `src/alrm/cli/handlers.py`, `tests/test_alarm_service.py`, `tests/test_cli.py`

## Context

`cancel --all` and `dismiss --all` affect multiple alarms. The CLI must show the number of eligible alarms and ask for confirmation before changing state. A `watch` process and other terminal commands share the same JSON store (`ADR-002`). Holding the store lock while waiting for a human would block every other command and `watch` polling; acting on every currently eligible alarm after confirmation could modify alarms that were created after the count was shown.

## Problem

How should confirmed bulk actions count, prompt, and mutate alarms without holding the lock during the prompt and without silently acting on alarms the user did not see?

## Considered Alternatives

### Alternative 1: Acquire the store lock before the prompt

- Summary: Lock the store, count eligible alarms, ask `Dismiss N alarms? [y/N]`, then mutate and save before releasing.
- Pros: Simple, no drift between count and mutation.
- Rejected because: blocks `watch` and all other terminal commands for as long as the user waits (indefinitely on an idle prompt), violating the lock's short critical-section role.

### Alternative 2: Prompt without a lock, then re-load and act on all eligible alarms

- Summary: Count from one snapshot, prompt, then acquire the lock, reload, and transition every alarm whose status is eligible at that moment.
- Pros: Lock is held only during the mutation.
- Rejected because: an alarm created or changed by another terminal after the prompt was shown would be modified even though it was not counted in the question.

### Alternative 3: Two-phase bulk action acting only on counted IDs (chosen)

- Summary: Read an unlocked snapshot and collect the eligible alarm IDs; prompt outside the lock; after acceptance acquire one store lock, reload, and transition only those counted IDs whose current status is still eligible, save once if the actual count is greater than zero, and return the actual count.
- Pros: Lock is held only for the single read-modify-write; the prompt never blocks other processes; the action is limited to the alarms shown in the question; concurrent removal/state changes are handled safely; zero-match bulk actions skip the prompt and report 0.
- Cons: The final applied count can be lower than the prompt count if alarms changed concurrently; the prompt may still say "Dismiss 2 alarms?" and then print "Dismissed 1 alarm." when one was already handled elsewhere. This is the honest and safe outcome.

## Decision

Adopt Alternative 3 with these rules:

- `AlarmService.dismissable_alarm_ids()` and `cancellable_alarm_ids()` return eligible IDs from a store snapshot without holding the lock: dismiss eligible is `RINGING`/`SNOOZED`; cancel eligible is `SCHEDULED`/`RINGING`/`SNOOZED`.
- `AlarmService.dismiss_alarms(alarm_ids)` and `cancel_alarms(alarm_ids)` acquire exactly one `with store.lock():` around load → filter to the supplied IDs that are still eligible → transition → save once if actual count > 0; save is skipped for count 0. They return the actual number transitioned.
- The CLI counts from the preview IDs, handles confirmation entirely outside the service lock, and passes those same IDs to the service method.
- Confirmation prompt is written to stderr (`Dismiss <n> alarm(s)? [y/N] ` / `Cancel <n> alarm(s)? [y/N] `); only `y`/`yes` (case-insensitive, surrounding whitespace trimmed) proceeds. Enter/empty, other input, EOF, and `Ctrl+C` abort without changes. `--yes` skips the prompt. With `--json` or a non-terminal stdin, a positive-count bulk action fails before prompting unless `--yes` is supplied. A count of zero skips the prompt and succeeds with 0.
- `--yes` has no effect on single-target `cancel`/`dismiss`; single-target commands never prompt.
- `clear` is not a bulk alias: it raises a validation error suggesting `alrm dismiss --all` or `alrm cancel --all` and changes nothing.
- No new lock, store schema, or runtime dependency is introduced; `ADR-002`'s lock-file and atomic-replace rules remain unchanged.

## Consequences

- **Positive:** Prompting cannot block `watch`/other terminals; bulk changes happen under one short lock/save; the user-visible count is honest; concurrent state is respected; behavior is deterministic and testable with fake `AlarmStore`/stdin.
- **Negative / trade-offs:** Actual count may be lower than prompt count under concurrent edits; confirmation is interactive on stderr and intentionally incompatible with piped `y` without `--yes` (script must use `--yes`).
- **Invariants created:** Never hold the store lock while waiting for input; bulk mutation touches only counted IDs that remain eligible; bulk mutation performs at most one save; zero-match bulk does not require confirmation or mutate state; `--json` stdout stays pure JSON.
- **Deferred / follow-up:** Bulk `snooze`, undo, and non-interactive selection filters are out of scope.

## Related Specifications and Implementation

- Requirements: FR-3 (`cancel`), FR-5 (`dismiss`)
- Specifications: SPEC-002 §2.3, §2.4, §2.5, §4, §6, §7, §8
- Modules: `service.py` (`dismissable_alarm_ids`, `cancellable_alarm_ids`, `dismiss_alarms`, `cancel_alarms`), `internal/reader.py`, `internal/writer.py`, `cli/{parser,handlers,presenter}.py`
- Tests: `tests/test_alarm_service.py`, `tests/test_cli.py`
