# ADR-004: Safe Subprocess Execution for `--notify` and `--exec`

- **Status:** Proposed (accept on PR 1 merge)
- **Date:** 2026-12-22
- **Deciders:** Prantik Kumar Seal (project owner)
- **Related references:** FR-6, SPEC-003, `src/alrm/cli/notifier.py`, `tests/test_watch.py`, PR 5

## Context

`alrm watch` should alert users when an alarm fires. The baseline is the terminal bell. Two optional features require running external processes: `--notify` for OS desktop notifications and `--exec CMD` for a user-defined hook. Alarm labels are user-controlled text, and `--exec` is explicitly user-supplied command text. Naively building shell command strings would create command-injection and quoting bugs.

## Problem

How should optional notification commands and user hooks be executed safely, predictably, and without a runtime dependency, while ensuring failures do not break the watch loop?

## Considered Alternatives

### Alternative 1: `subprocess.run(cmd_string, shell=True)`

- Summary: Build shell strings such as `osascript -e 'display notification "..."'` or pass `--exec` directly to the shell.
- Pros: Trivial to write; users can use shell syntax in `--exec`.
- Cons: Command injection through labels or arguments; platform-specific quoting bugs; unpredictable shell expansion; harder to test.

### Alternative 2: Fixed notification commands only; no user hooks

- Summary: Support only the terminal bell and built-in OS notifications, forbidding `--exec`.
- Pros: Smallest attack surface.
- Cons: Removes the approved extensibility requirement (`--exec CMD`) and limits scriptable workflows; users would still be able to run their own commands outside `alrm`, so the restriction adds little real security for local CLI users.

### Alternative 3: Argv-based `subprocess.run` with `shell=False` (chosen)

- Summary: Invoke fixed platform notifier commands with static argv lists; parse `--exec CMD` with `shlex.split` into argv and execute directly with `shell=False`.
- Pros: No shell interpretation or injection; portable subprocess API; easy to bound with timeout and capture output; testable via small adapter functions.
- Cons: `--exec` users cannot rely on shell features (`|`, redirection, variable expansion) unless they explicitly invoke a shell themselves; requires documenting argv splitting.

## Decision

Adopt Alternative 3 with these rules:

- All external process calls use `subprocess.run` with an argv sequence, `shell=False`, a bounded timeout, and captured output.
- `--notify` uses fixed platform commands:
  - macOS: `osascript` invoked with static script arguments and the message passed as an argv value, not interpolated into shell syntax.
  - Linux: `notify-send` invoked with argv entries.
  - Unsupported platforms: report that OS notification is unavailable; still ring the terminal bell.
- `--exec CMD` is split with `shlex.split`. If parsing fails or yields an empty argv, report a validation error instead of executing anything.
- Never interpolate alarm labels or other user text into shell syntax. Labels passed to notifiers are argv values.
- Notification and hook failures (missing binary, non-zero exit, timeout, split failure) are reported as non-fatal diagnostics; they do not crash `watch`, alter alarm state, or prevent subsequent alarms.
- Hook output is not blindly dumped; capture and report only what is needed for diagnostics.
- `cli/notifier.py` owns these adapters; the service receives a `Notifier` protocol implementation and does not import `subprocess` directly.

## Consequences

- **Positive:** Eliminates shell injection and quoting failures; robust error handling keeps the watch loop alive; behavior is testable by injecting fake notifiers and asserting argv construction without running processes.
- **Negative / trade-offs:** `--exec` does not support shell pipelines directly; users must run `sh -c '...'` themselves if they want shell features; platform notification coverage is limited to macOS/Linux in v1.
- **Invariants created:** No `shell=True` anywhere in `src/alrm/`; notifier/hook failures never corrupt alarm state; notifier adapters are outside domain logic.
- **Deferred / follow-up:** Windows notification adapter is out of scope for v1; richer notification backends require a new ADR.

## Related Specifications and Implementation

- Requirements: FR-6
- Specifications: SPEC-003
- Modules: `src/alrm/cli/notifier.py`, `src/alrm/service.py` (`watch`)
- Tests: `tests/test_watch.py` (argv construction, failure isolation, timeout, clean shutdown)
