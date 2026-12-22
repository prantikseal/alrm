# SPEC-003: Foreground Watch Loop and Alert Notifications

> **Status:** Approved
> **Author:** Prantik Kumar Seal
> **Reviewer / Approver:** Prantik Kumar Seal (approval delegated to the coding agent for the autonomous continuation, 2026-12-22)
> **Approval date:** 2026-12-22
> **Related requirements:** `FR-6` (`watch`); shared service/CLI primitives from `FR-1`–`FR-5`
> **Related ADRs:** `ADR-001`, `ADR-002`, `ADR-003`, `ADR-004`
> **Target PR:** PR 5 (`prantik/feat/watch-and-notifications`)

## 1. Scope and Purpose

This specification governs the foreground `alrm watch` feature:

- `AlarmService` constructor extension for injected `Sleeper`/`Notifier` and the `watch(...)` generator in `src/alrm/service.py`.
- `src/alrm/cli/notifier.py` (`AlertNotifier`, OS notification argv builders, `--exec` command parsing, safe subprocess execution and failure isolation).
- `watch` CLI subcommand wiring in `src/alrm/cli/{parser,handlers,__init__,presenter}.py` (flags, human/JSONL output, signal handling).
- `tests/test_watch.py` and traceability updates.

**Out of scope:** background daemons, OS service managers, bundled audio playback, recurring schedules, README/license (PR 6). Existing `set`/`list`/`cancel`/`snooze`/`dismiss` behavior from `SPEC-002` must remain unchanged.

## 2. Functional Requirements

### 2.1 Service watch loop

- `AlarmService.__init__` remains backward-compatible and gains optional keyword-only dependencies:
  - `sleeper: Sleeper | None = None` — defaults to `SystemSleeper` (`time.sleep`).
  - `notifier: Notifier | None = None` — when omitted, no alert callback is invoked (events are still yielded).
- `create_alarm_service(store_path=None, *, clock=None, sleeper=None, notifier=None)` passes the optional dependencies through.
- `AlarmService.watch(*, interval: float = 1.0, once: bool = False, stop_event: threading.Event | None = None) -> Iterator[Alarm]`:
  - `interval` must be finite and `> 0`, else raises `InvalidTimeError` (`"interval must be a positive number"`).
  - Uses `stop_event` if supplied, otherwise a new `threading.Event()`.
  - Each tick calls `poll_due_alarms()` (which loads fresh state under `store.lock()`, transitions due `SCHEDULED`/`SNOOZED` alarms to `RINGING`, persists, and returns only newly ringing alarms in `(next_trigger_at, id)` order) — this provides live reload of changes from other processes.
  - For each newly ringing alarm: if a notifier was injected, calls `notifier.notify(alarm)` once, then yields the alarm.
  - If `once=True`, returns immediately after that single tick without sleeping.
  - Otherwise, if `stop_event` is set, returns; otherwise calls `sleeper.sleep(interval)` and repeats. `stop_event` is checked before each tick and after each tick/sleep.
  - Already-`RINGING`, terminal, and future alarms are not yielded again; when the clock later reaches a scheduled trigger it is yielded on that later tick.
  - The generator stops cleanly when the consumer closes it; `KeyboardInterrupt` during iteration propagates to the CLI, which converts it to a clean exit.

### 2.2 Notifier adapter (`cli/notifier.py`)

- `AlertNotifier(notify: bool = False, exec_command: str | None = None, *, bell_stream: TextIO | None = None, error_stream: TextIO | None = None, platform_name: str | None = None)` implements the `Notifier` protocol (`notify(alarm: Alarm) -> None`).
  - Defaults: `bell_stream`/`error_stream` = current `sys.stderr`; `platform_name` = `sys.platform`.
  - `notify(alarm)` always writes the terminal bell `"\a"` to the bell stream and flushes.
  - When `notify=True`: builds fixed-platform argv via `build_os_notify_argv(platform_name, alarm)`:
    - macOS (`darwin`): `osascript` with static AppleScript arguments that read message/title from `argv`, followed by the message and title as separate argv values (never interpolated into script/shell syntax).
    - Linux (`linux*`): `notify-send` with `"alrm"` title and message as argv values.
    - Other platforms: returns `None`; a single diagnostic (`alrm: OS notifications are not supported on this platform`) is written to the error stream per notifier instance; no subprocess is launched.
    - Message = `f"{alarm.label or 'Alarm'} ({alarm.id}) at {local_iso}"` where `local_iso` is the trigger converted to the alarm timezone.
  - When `exec_command` is provided: parsed once at construction with `parse_exec_command` (`shlex.split`); empty/whitespace or unparsable quoting raises `InvalidAlarmError` (`"invalid --exec command: ..."` or `"--exec command must not be empty"`) so the CLI fails before the watch loop starts.
  - Each subprocess execution uses `subprocess.run(argv, shell=False, timeout=10, capture_output=True, text=True, check=False)`.
  - Failures (missing executable/`OSError`, `subprocess.TimeoutExpired`, or non-zero exit) are written to the error stream as `alrm: <diagnostic>` and **never** raise out of `notify`; the alarm remains `RINGING` and the watch loop continues. Successful output is ignored.
  - `notify()` invokes bell, then optional OS notification, then optional exec hook; a failure in one does not prevent the others.

### 2.3 CLI `watch` command

- Parser adds `alrm [--store PATH] watch [--interval S] [--notify] [--exec CMD] [--once] [--json]`:
  - `--interval S` default `"1.0"` seconds, parsed as float; non-numeric/NaN/infinite/non-positive raises `InvalidTimeError` (exit 2; JSON envelope if `--json`).
  - `--notify` enables OS desktop notifications.
  - `--exec CMD` runs the parsed hook command on each ringing event.
  - `--once` polls once and exits without sleeping.
  - `--json` emits JSON Lines events on stdout.
- `main` constructs `AlertNotifier` only for `watch`, passes it to `create_alarm_service(..., notifier=notifier)`, and runs `handlers.run_watch(args, service) -> int`; other commands remain on their existing path.
- `handlers.run_watch`:
  - Validates interval before entering the loop.
  - Installs a `SIGTERM` handler that sets `stop_event`; restores the previous handler in `finally`.
  - Catches `KeyboardInterrupt` and returns `0` cleanly.
  - For each alarm yielded by `service.watch(interval=..., once=..., stop_event=...)`:
    - human mode: prints `format_alarm_line(alarm)` (status will be `ringing`) to stdout, flushed;
    - `--json` mode: prints one JSON object per line (`{"event": "ringing", "alarm": <alarm-object>}`) to stdout, flushed;
    - the terminal bell/diagnostics from `AlertNotifier` go to stderr so JSON stdout stays machine-parseable.
  - `AppError` raised before/during iteration propagates to `main` for standard JSON/human error output and exit codes.
- `--once` exits `0` after one tick even when no alarm was due (stdout empty in JSON/no human output; no bell).

## 3. Non-Functional Requirements

- Zero new runtime dependencies; standard library only (`threading`, `signal`, `subprocess`, `shlex`, `math`, etc.).
- Full strict typing; `mypy --strict` passes.
- Determinism: service watch tests inject fake `Clock`, `Sleeper`, `Notifier`, and `stop_event`; no real sleep in those tests. One subprocess integration test verifies real signal exit.
- Security: no `shell=True`; never interpolate user labels into shell syntax; bounded subprocess timeout; no stdout output from notifier internals except committed formats.
- Privacy: no network calls or telemetry.
- Reliability: watch reloads state on every tick; `store.lock()` + atomic persistence continue to prevent corruption; signal exit leaves valid state.

## 4. Acceptance Criteria

- **AC-003.1:** Given `interval` is `0`, negative, `NaN`, or infinite, when `watch` is validated, then `InvalidTimeError` is raised with no sleep; default interval is `1.0`.
- **AC-003.2:** Given due (including overdue) `SCHEDULED`/`SNOOZED` alarms, when `watch(once=True)` runs, then each transitions to `RINGING`, is persisted, is returned once in `(next_trigger_at, id)` order, and the injected notifier is called once per alarm; no sleep occurs.
- **AC-003.3:** Given no due alarms, when `watch(once=True)` runs, then it returns empty, does not save, does not sleep, and does not notify.
- **AC-003.4:** Given alarms that become due after the clock advances, when the loop sleeps and polls again, then they fire on the later tick; already-`RINGING` alarms are not emitted again.
- **AC-003.5:** Given `stop_event` is set before or during a sleep, when the loop checks it, then iteration terminates after the current tick/sleep without another tick; with a fake sleeper the exact interval values passed are recorded.
- **AC-003.6:** Given a JSON-backed store changed from another service instance during sleep (for example external cancellation), when the next tick runs, then the updated state is observed and the stale alarm is not fired (live reload).
- **AC-003.7:** Given `--interval` invalid values (`abc`, `0`, `-1`, `nan`, `inf`) with `--json`, then `INVALID_TIME` envelope + exit 2; no loop runs and state is unchanged.
- **AC-003.8:** Given a due alarm and `watch --once --json`, then stdout contains exactly one JSON line `{"event":"ringing","alarm":{...}}` (with UTC timestamp and `ringing` status), stderr may contain the bell, exit is 0, and persisted state is `RINGING`.
- **AC-003.9:** Given human `watch --once`, then stdout contains the `ringing <id> <local_iso> <timezone> <label-or-"-">` line, stderr contains the bell `"\a"`, and exit is 0; no human startup noise is printed when nothing is due.
- **AC-003.10:** Given `AlertNotifier(notify=True)` on macOS/Linux, then argv is built with fixed executables (`osascript` / `notify-send`) and the alarm-derived message/title as individual argv elements, preserving shell metacharacters literally; on unsupported platforms no subprocess runs and one diagnostic is written.
- **AC-003.11:** Given `--exec CMD`, then `shlex.split` produces the argv, empty/unbalanced commands raise `InvalidAlarmError` before the loop (JSON envelope/exit 2 in CLI), and valid commands run with `shell=False`, timeout, captured output, and no shell interpolation.
- **AC-003.12:** Given a notifier/hook subprocess raises `OSError`, times out, or exits non-zero, then diagnostics are written to stderr, `notify()` does not raise, the watch event is still emitted, and alarm state is unchanged.
- **AC-003.13:** Given `--notify` on an unsupported platform, then bell still rings, diagnostic appears once to stderr, and no subprocess is attempted.
- **AC-003.14:** Given `SIGINT` or `SIGTERM` while a real `python -m alrm watch` process is running, then it exits with code 0 promptly and leaves valid parseable state.
- **AC-003.15:** Given the existing non-watch commands, then their behavior and all `SPEC-001`/`SPEC-002` tests remain unchanged; new constructor/factory arguments are optional and additive.
- **AC-003.16:** Given full gates, then `uv run pytest -v`, `uv run ruff format --check .`, `uv run ruff check .`, and `uv run mypy src tests` pass on Python 3.11–3.13, and `tests/test_architecture.py` confirms `cli/` never imports `internal/`.

## 5. Input and Output Contracts

### 5.1 Python API extensions

```python
class AlarmService:
    def __init__(
        self,
        store: AlarmStore,
        *,
        clock: Clock | None = None,
        sleeper: Sleeper | None = None,
        notifier: Notifier | None = None,
    ) -> None: ...

    def watch(
        self,
        *,
        interval: float = 1.0,
        once: bool = False,
        stop_event: threading.Event | None = None,
    ) -> Iterator[Alarm]: ...


def create_alarm_service(
    store_path: Path | None = None,
    *,
    clock: Clock | None = None,
    sleeper: Sleeper | None = None,
    notifier: Notifier | None = None,
) -> AlarmService: ...
```

### 5.2 CLI

```sh
alrm [--store PATH] watch [--interval S] [--notify] [--exec CMD] [--once] [--json]
```

| Flag | Default | Contract |
|---|---|---|
| `--interval S` | `1.0` | Finite float > 0; parsed by CLI; invalid → `InvalidTimeError` exit 2. |
| `--notify` | off | Enables fixed-platform OS desktop notification (`osascript` / `notify-send`). |
| `--exec CMD` | none | `shlex.split` argv executed with `shell=False`, timeout 10s on each ring. |
| `--once` | off | One poll tick, then exit 0 (no sleep). |
| `--json` | off | Emits JSONL ringing events on stdout; bell/diagnostics on stderr. |

JSONL event:

```json
{"event": "ringing", "alarm": {"id": "3f9a1c2b", "label": "Morning review", "timezone": "Asia/Kolkata", "status": "ringing", "next_trigger_at": "2026-12-23T01:30:00+00:00"}}
```

Human event: `ringing 3f9a1c2b 2026-12-23T06:30:00+05:30 Asia/Kolkata Morning review` (the standard `format_alarm_line` output for the ringing alarm).

Notifier diagnostics: `alrm: <detail>` on stderr; bell is `"\a"` on stderr; successful hook output is captured and not printed.

## 6. State Transitions and Invariants

- `watch` only changes state through `poll_due_alarms()`; it never auto-dismisses or auto-snoozes. Ringing alarms stay `RINGING` until the user cancels/dismisses/snoozes them.
- Each alarm is yielded at most once per transition to `RINGING`; state is persisted before notifier/yield, so a crash after persistence does not lose the ringing state but does not re-yield already-ringing alarms.
- Live reload means every tick reads current persisted state under the store lock; external snooze/cancel wins on the next tick.
- Notifier/hook failure is isolated: no exception escapes `AlertNotifier.notify`, and the alarm remains `RINGING`.
- `--exec` without shell means shell operators/pipes are plain arguments unless the user explicitly invokes a shell (`sh -c ...`).

## 7. Edge Cases and Failure Scenarios

- Invalid intervals (`abc`, `0`, `-1`, `nan`, `inf`), `--once` with no due alarms, multiple due alarms, overdue alarms after sleep, already-ringing alarms, clock advancement between ticks, external cancellation/snooze during sleep, stop event set before/during sleep.
- `SIGINT` (KeyboardInterrupt) and `SIGTERM` (handler sets stop event) during watch; handler restored; exit 0.
- OS notify platform missing binary/timeout/non-zero exit; unsupported platform diagnostic once; label containing quotes/semicolons stays a single argv value.
- `--exec` empty, whitespace-only, or unbalanced quotes; missing executable; non-zero exit; timeout; bell/hook/OS notify ordering independence.
- Storage error during a tick propagates as `StorageError`/`AppError` with standard exit 3/error envelope; no partial state.
- `--json` stdout remains valid JSONL even when stderr has bell/diagnostics.

## 8. Testing Requirements

- **`tests/test_watch.py`:**
  - service: once due/overdue, no due no save/no sleep/no notify, already-ringing not repeated, invalid intervals, fake sleeper records intervals, stop_event before/during sleep, clock advance fires later, live reload external cancel via shared `JsonAlarmStore`, injected notifier called once per event in order.
  - notifier: `build_os_notify_argv` for darwin/linux/other and shell-metacharacter label; `parse_exec_command` valid/empty/invalid; `AlertNotifier` bell output, `--notify`, `--exec` argv/shell=False/timeout kwargs, OSError/TimeoutExpired/non-zero diagnostics and non-raising behavior, unsupported platform one-time diagnostic, failure in one mechanism does not block others.
  - CLI: `watch --once --json` JSONL + persisted ringing + bell stderr; `watch --once` human line; no due output; invalid interval `--json` error; invalid `--exec` error; failing hook still emits event/exit 0; real subprocess SIGINT/SIGTERM clean exit 0 with valid state.
- **Regression:** existing 54 tests remain green; architecture test passes; full gates across Python 3.11–3.13.

## 9. Observability Requirements

- CLI-only: stdout carries human ringing lines or JSONL events; stderr carries terminal bell and `alrm: ...` notifier/hook diagnostics; exit codes follow `ErrorCode` mapping from `SPEC-002`; no telemetry/network/logging framework.

## 10. Explicit Scope and Non-Goals

**In scope:** files/behavior listed in §1–§2 and PR 5 traceability.

**Not in scope:** background daemon/service manager, audio playback, windows notifications/locking, recurring alarms, README/license (PR 6).

## 11. Traceability and Approval

| Requirement | Acceptance criteria | Planned modules | Planned tests | PR |
|---|---|---|---|---|
| `FR-6` (`watch`) | `AC-003.1`–`AC-003.16` | `service.py` (`watch`, extended constructor/factory), `cli/notifier.py`, `cli/parser.py`, `cli/handlers.py`, `cli/__init__.py`, `cli/presenter.py` | `tests/test_watch.py`, existing regression suites, `tests/test_architecture.py` | PR 5 |

**Approval record:** Approved 2026-12-22 by Prantik Kumar Seal; approval authority delegated to the coding agent for this autonomous run. Implementation starts only after this approval record and status were committed. If implementation reveals ambiguity or infeasibility, stop and amend the spec rather than redefining behavior silently.
