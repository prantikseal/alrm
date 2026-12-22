# SPEC-003: Foreground Watch Loop and Alert Notifications

> **Status:** Approved
> **Author:** Prantik Kumar Seal
> **Reviewer / Approver:** Prantik Kumar Seal (approval delegated to the coding agent for the autonomous continuation, 2026-12-22)
> **Approval date:** 2026-12-22
> **Related requirements:** `FR-6` (`watch`); shared service/CLI primitives from `FR-1`–`FR-5`
> **Related ADRs:** `ADR-001`, `ADR-002`, `ADR-003`, `ADR-004`, `ADR-005`
> **Target PR:** PR 5 (`prantik/feat/watch-and-notifications`); usability fix PR (`prantik/fix/alarm-usability`)

## 1. Scope and Purpose

This specification governs the foreground `alrm watch` feature:

- `AlarmService` constructor extension for injected `Sleeper`/`Notifier`/`SoundPlayer` and the `watch(...)` generator in `src/alrm/service.py`.
- `src/alrm/cli/notifier.py` (`AlertNotifier`, OS notification argv builders, `--exec` command parsing, safe subprocess execution and failure isolation).
- `src/alrm/cli/sound.py` (`CommandSoundPlayer`, default platform sound argv, `--sound` override, non-blocking repeating playback with terminal-bell fallback; see `ADR-005`).
- `watch` CLI subcommand wiring in `src/alrm/cli/{parser,handlers,__init__,presenter}.py` (flags, startup summary, human/JSONL output, signal handling, generator cleanup).
- `tests/test_watch.py` and traceability updates.

**Out of scope:** background daemons, OS service managers, bundled audio files, recurring schedules, README/license (PR 6). Existing `set`/`list`/`cancel`/`snooze`/`dismiss` behavior from `SPEC-002` must remain unchanged except where `SPEC-002` is updated by the usability fix PR.

## 2. Functional Requirements

### 2.1 Service watch loop

- `AlarmService.__init__` remains backward-compatible and gains optional keyword-only dependencies:
  - `sleeper: Sleeper | None = None` — defaults to `SystemSleeper` (`time.sleep`).
  - `notifier: Notifier | None = None` — when omitted, no alert callback is invoked (events are still yielded).
  - `sound: SoundPlayer | None = None` — when omitted, no sound playback is started.
- `create_alarm_service(store_path=None, *, clock=None, sleeper=None, notifier=None, sound=None)` passes the optional dependencies through.
- `AlarmService.watch(*, interval: float = 1.0, once: bool = False, stop_event: threading.Event | None = None) -> Generator[Alarm, None, None]`:
  - `interval` must be finite and `> 0`, else raises `InvalidTimeError` (`"interval must be a positive number"`).
  - Uses `stop_event` if supplied, otherwise a new `threading.Event()`.
  - Each tick calls `poll_due_alarms()` (which loads fresh state under `store.lock()`, transitions due `SCHEDULED`/`SNOOZED` alarms to `RINGING`, persists, and returns only newly ringing alarms in `(next_trigger_at, id)` order) — this provides live reload of changes from other processes.
  - After the poll, the service determines whether any alarm is currently `RINGING` from a fresh `store.load_all()` snapshot. On normal ticks it calls `sound.update(any_ringing)` once (when a sound player is injected); on `once=True` ticks it calls `sound.play_once()` once if any alarm is ringing (newly or already ringing), without starting a repeating loop. Several ringing alarms share the same player.
  - For each newly ringing alarm: if a notifier was injected, calls `notifier.notify(alarm)` once, then yields the alarm. Notifications/events are emitted once per newly ringing alarm regardless of repeated sound playback.
  - If `once=True`, returns immediately after that single tick without sleeping.
  - Otherwise, if `stop_event` is set, returns; otherwise calls `sleeper.sleep(interval)` and repeats. `stop_event` is checked before each tick and after each tick/sleep.
  - The generator's `finally` closes the sound player (stopping any active playback) even on generator close, `KeyboardInterrupt`, or signal-driven stop. `KeyboardInterrupt` during iteration propagates to the CLI, which converts it to a clean exit.
  - Already-`RINGING`, terminal, and future alarms are not yielded again; when the clock later reaches a scheduled trigger it is yielded on that later tick.

### 2.2 Sound playback (`cli/sound.py`, `ADR-005`)

- `SoundPlayer` protocol in `types.py` (injectable fake for tests):
  - `update(ringing: bool) -> None` — called on each normal watch tick; starts/repeats playback while ringing, advances/stops it when not.
  - `play_once() -> None` — plays one sound for `--once` (or rings the bell once on fallback).
  - `close() -> None` — stops/terminates any active playback and releases resources; must be safe to call repeatedly.
- `CommandSoundPlayer(sound_path: str | None = None, *, bell_stream: TextIO | None = None, error_stream: TextIO | None = None, platform_name: str | None = None)` implements `SoundPlayer`.
  - Default argv by platform: macOS `["afplay", "/System/Library/Sounds/Glass.aiff"]`; Linux `["paplay", "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"]`; other platforms unavailable (`None`).
  - `--sound PATH` replaces the file argument for the platform player (expanded with `expanduser()`); empty paths or unsupported platforms are unavailable. `build_sound_argv(platform_name, sound_path)` is the pure argv builder.
  - Normal repeating mode (`update(True)`): if no live process exists, start one non-blocking `subprocess.Popen(argv, shell=False, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL)`. If the previous process is still running, do nothing (no overlap). If the previous process exited with code 0, start the next playback. If spawning fails (`OSError`) or a process exits non-zero, switch once to repeating terminal bell (`"\a"` to `bell_stream`, default stderr) and write one diagnostic to `error_stream`; later `update(True)` calls ring the bell until playback is stopped. `update(False)` stops any active process.
  - `play_once()`: runs the player once (blocking until that single playback finishes, bounded by a timeout) and falls back to one bell + diagnostic on unavailable/failure paths. No repeating loop is created for `--once`.
  - Stopping/cleanup (`update(False)`, `close()`): terminate an active child, wait briefly, kill if necessary, and wait again; `close()` is called from the service watch `finally`. No child process outlives `watch`.
  - Subprocess calls keep `shell=False`; the sound path is always a single argv element. No sound diagnostics/bells are written to stdout.

### 2.3 Notifier adapter (`cli/notifier.py`)

- `AlertNotifier(notify: bool = False, exec_command: str | None = None, *, bell_stream: TextIO | None = None, error_stream: TextIO | None = None, platform_name: str | None = None)` implements the `Notifier` protocol (`notify(alarm: Alarm) -> None`).
  - Defaults: `bell_stream`/`error_stream` = current `sys.stderr`; `platform_name` = `sys.platform`.
  - `notify(alarm)` always writes the terminal bell `"\a"` to the bell stream and flushes.
  - When `notify=True`: builds fixed-platform argv via `build_os_notify_argv(platform_name, alarm)`:
    - macOS (`darwin`): `osascript` with static AppleScript arguments that read message/title from `argv`, followed by the message and title as separate argv values (never interpolated into script/shell syntax).
    - Linux (`linux*`): `notify-send` with `"alrm"` title and message as argv values.
    - Other platforms: returns `None`; a single diagnostic (`alrm: OS notifications are not supported on this platform`) is written to the error stream per notifier instance; no subprocess is launched.
    - Message = `f"{alarm.label or 'Alarm'} ({alarm.id}) at {local_iso}"` where `local_iso` comes from the shared local-time formatter in `cli/presenter.py` (`format_local_time`, second precision, no microseconds). `cli/notifier.py` must not define its own duplicate local-time formatter.
  - When `exec_command` is provided: parsed once at construction with `parse_exec_command` (`shlex.split`); empty/whitespace or unparsable quoting raises `InvalidAlarmError` (`"invalid --exec command: ..."` or `"--exec command must not be empty"`) so the CLI fails before the watch loop starts.
  - Each subprocess execution uses `subprocess.run(argv, shell=False, timeout=10, capture_output=True, text=True, check=False)`.
  - Failures (missing executable/`OSError`, `subprocess.TimeoutExpired`, or non-zero exit) are written to the error stream as `alrm: <diagnostic>` and **never** raise out of `notify`; the alarm remains `RINGING` and the watch loop continues. Successful output is ignored.
  - `notify()` invokes bell, then optional OS notification, then optional exec hook; a failure in one does not prevent the others.

### 2.4 CLI `watch` command

- Parser adds `alrm [--store PATH] watch [--interval S] [--notify] [--sound PATH] [--exec CMD] [--once] [--json]`:
  - `--interval S` default `"1.0"` seconds, parsed as float; non-numeric/NaN/infinite/non-positive raises `InvalidTimeError` (exit 2; JSON envelope if `--json`).
  - `--notify` enables OS desktop notifications.
  - `--sound PATH` overrides the platform sound file for `CommandSoundPlayer`.
  - `--exec CMD` runs the parsed hook command on each ringing event.
  - `--once` polls once, emits events once, plays sound once if any alarm is ringing, and exits without sleeping.
  - `--json` emits JSON Lines events on stdout and keeps stdout pure JSON (no startup summary, bell, diagnostics, or feedback).
- `main` constructs `AlertNotifier` and `CommandSoundPlayer` only for `watch` (or uses an injected `sound: SoundPlayer` passed to `main` for tests), passes them to `create_alarm_service(..., notifier=notifier, sound=sound_player)`, and runs `handlers.run_watch(args, service) -> int`; other commands remain on their existing path.
- `handlers.run_watch`:
  - Validates interval before entering the loop.
  - In human mode only, prints a startup summary before the loop: active alarm count and earliest next trigger, e.g. `Watching 2 alarms. Next trigger: 2026-12-23T07:00:00+05:30 (aaaaaaaa).`; zero active alarms prints `Watching 0 alarms. Next trigger: none.` (JSON mode omits this line to keep stdout pure JSONL).
  - Installs a `SIGTERM` handler that sets `stop_event`; restores the previous handler in `finally`.
  - Catches `KeyboardInterrupt` and returns `0` cleanly.
  - Iterates the `service.watch(...)` generator and closes it in `finally` (`watch_events.close()`) so the service's sound `finally` runs promptly on every exit path.
  - For each alarm yielded:
    - human mode: prints `format_alarm_line(alarm)` (status will be `ringing`, second-precision local time) to stdout, flushed;
    - `--json` mode: prints one JSON object per line (`{"event": "ringing", "alarm": <alarm-object>}`, UTC timestamp second precision) to stdout, flushed;
    - the terminal bell/diagnostics from `AlertNotifier`/`CommandSoundPlayer` go to stderr so JSON stdout stays machine-parseable.
  - `AppError` raised before/during iteration propagates to `main` for standard JSON/human error output and exit codes.
- `--once` exits `0` after one tick even when no alarm was due (stdout contains only the human startup summary in human mode; empty stdout in JSON mode; no bell).

## 3. Non-Functional Requirements

- Zero new runtime dependencies; standard library only (`threading`, `signal`, `subprocess`, `shlex`, `math`, etc.).
- Full strict typing; `mypy --strict` passes.
- Determinism: service watch tests inject fake `Clock`, `Sleeper`, `Notifier`, `SoundPlayer`, and `stop_event`; no real sleep/sound/audio in tests. `CommandSoundPlayer` tests inject fake process/run callables; one subprocess integration test verifies real signal exit.
- Security: no `shell=True`; never interpolate user labels/sound paths into shell syntax (argv elements only); bounded subprocess timeout; no stdout output from notifier/sound internals except committed formats.
- Privacy: no network calls or telemetry.
- Reliability: watch reloads state on every tick; `store.lock()` + atomic persistence continue to prevent corruption; signal exit leaves valid state and terminates any active sound child before exit; sound never overlaps itself or blocks polling.

## 4. Acceptance Criteria

- **AC-003.1:** Given `interval` is `0`, negative, `NaN`, or infinite, when `watch` is validated, then `InvalidTimeError` is raised with no sleep; default interval is `1.0`.
- **AC-003.2:** Given due (including overdue) `SCHEDULED`/`SNOOZED` alarms, when `watch(once=True)` runs, then each transitions to `RINGING`, is persisted, is returned once in `(next_trigger_at, id)` order, the injected notifier is called once per alarm, and an injected `SoundPlayer.play_once()` is called once total if any alarm is ringing; no sleep occurs.
- **AC-003.3:** Given no due alarms (and none already ringing), when `watch(once=True)` runs, then it returns empty, does not save, does not sleep, does not notify, does not call `play_once()`, and closes the sound player.
- **AC-003.4:** Given alarms that become due after the clock advances, when the loop sleeps and polls again, then they fire on the later tick; already-`RINGING` alarms are not emitted again.
- **AC-003.5:** Given `stop_event` is set before or during a sleep, when the loop checks it, then iteration terminates after the current tick/sleep without another tick; with a fake sleeper the exact interval values passed are recorded; the sound player is closed.
- **AC-003.6:** Given a JSON-backed store changed from another service instance during sleep (for example external cancellation), when the next tick runs, then the updated state is observed and the stale alarm is not fired (live reload).
- **AC-003.7:** Given `--interval` invalid values (`abc`, `0`, `-1`, `nan`, `inf`) with `--json`, then `INVALID_TIME` envelope + exit 2; no loop runs, no sound starts, and state is unchanged.
- **AC-003.8:** Given a due alarm and `watch --once --json` with an injected sound player, then stdout contains exactly one JSON line `{"event":"ringing","alarm":{...}}` (UTC timestamp second precision, no microseconds, `ringing` status), stderr may contain the bell, exit is 0, persisted state is `RINGING`, and `play_once()` was called once.
- **AC-003.9:** Given human `watch --once`, then human stdout contains the startup summary line and the `ringing <id> <local_iso> <timezone> <label-or-"-">` line (second precision), stderr contains the bell `"\a"`, and exit is 0; with no alarms the summary is `Watching 0 alarms. Next trigger: none.` and no ringing line appears.
- **AC-003.10:** Given `AlertNotifier(notify=True)` on macOS/Linux, then argv is built with fixed executables (`osascript` / `notify-send`) and the alarm-derived message/title as individual argv elements, preserving shell metacharacters literally; on unsupported platforms no subprocess runs and one diagnostic is written.
- **AC-003.11:** Given `--exec CMD`, then `shlex.split` produces the argv, empty/unbalanced commands raise `InvalidAlarmError` before the loop (JSON envelope/exit 2 in CLI), and valid commands run with `shell=False`, timeout, captured output, and no shell interpolation.
- **AC-003.12:** Given a notifier/hook subprocess raises `OSError`, times out, or exits non-zero, then diagnostics are written to stderr, `notify()` does not raise, the watch event is still emitted, and alarm state is unchanged.
- **AC-003.13:** Given `--notify` on an unsupported platform, then bell still rings, diagnostic appears once to stderr, and no subprocess is attempted.
- **AC-003.14:** Given `SIGINT` or `SIGTERM` while a real `python -m alrm watch` process is running, then it exits with code 0 promptly and leaves valid parseable state; injected sound-player tests confirm generator close/finally reaches `sound.close()` on normal exit, stop-event exit, and consumer close/interrupt.
- **AC-003.15:** Given the existing non-watch commands, then their behavior and all `SPEC-001`/`SPEC-002` tests remain compatible with the approved `SPEC-002` updates; new constructor/factory arguments are optional and additive.
- **AC-003.16:** Given full gates, then `uv run pytest -v`, `uv run ruff format --check .`, `uv run ruff check .`, and `uv run mypy src tests` pass on Python 3.11–3.13, and `tests/test_architecture.py` confirms `cli/` never imports `internal/`.
- **AC-003.17:** Given any alarm is `RINGING`, when normal `watch` ticks run, then `sound.update(True)` is called on each tick and one player instance handles all ringing alarms; when external dismiss/snooze/cancel removes the last ringing alarm, the next tick calls `sound.update(False)`; no duplicate `play_once`/notifier/watch-event firing occurs for already-ringing alarms.
- **AC-003.18:** Given `CommandSoundPlayer` defaults, then argv is `["afplay", "/System/Library/Sounds/Glass.aiff"]` on darwin and `["paplay", "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"]` on linux; `--sound PATH` expands and replaces the file argument; empty/unsupported platforms yield unavailable fallback; all subprocess calls use `shell=False`.
- **AC-003.19:** Given `CommandSoundPlayer.update(True)` with a live process, then a second update does not start overlapping playback; once the process exits 0 a subsequent update starts the next playback; `update(False)`/`close()` terminates/waits for an active process; `OSError` or non-zero exit switches to repeating terminal bell with one diagnostic; `play_once()` plays once (or rings the bell once) and tests use fake processes only.
- **AC-003.20:** Given `--once`, then only `play_once()` is used (no repeating `update` loop), and the player is closed before the command exits; `--notify`, `--exec`, and watch events still fire once per newly ringing alarm with sound active.
- **AC-003.21:** Given human `watch`, then a startup summary prints the active alarm count and earliest next trigger in second precision before the loop, while `--json` stdout remains pure JSONL (no summary/bell/diagnostics); human `watch --once` with no triggers also shows the summary and no ringing line.
- **AC-003.22:** Given displayed times (human lines/tables, OS notification message, JSON alarm objects/events), then microseconds are stripped via the one shared local/UTC formatters (`cli/presenter.py` reuse; `cli/notifier.py` has no duplicate) while persisted state retains full precision.

## 5. Input and Output Contracts

### 5.1 Python API extensions

```python
class SoundPlayer(Protocol):
    def update(self, ringing: bool) -> None: ...
    def play_once(self) -> None: ...
    def close(self) -> None: ...


class AlarmService:
    def __init__(
        self,
        store: AlarmStore,
        *,
        clock: Clock | None = None,
        sleeper: Sleeper | None = None,
        notifier: Notifier | None = None,
        sound: SoundPlayer | None = None,
    ) -> None: ...

    def watch(
        self,
        *,
        interval: float = 1.0,
        once: bool = False,
        stop_event: threading.Event | None = None,
    ) -> Generator[Alarm, None, None]: ...


def create_alarm_service(
    store_path: Path | None = None,
    *,
    clock: Clock | None = None,
    sleeper: Sleeper | None = None,
    notifier: Notifier | None = None,
    sound: SoundPlayer | None = None,
) -> AlarmService: ...


# src/alrm/cli/__init__.py
def main(
    argv: Sequence[str] | None = None,
    *,
    clock: Clock | None = None,
    sound: SoundPlayer | None = None,
) -> int: ...
```

### 5.2 CLI

```sh
alrm [--store PATH] watch [--interval S] [--notify] [--sound PATH] [--exec CMD] [--once] [--json]
```

| Flag | Default | Contract |
|---|---|---|
| `--interval S` | `1.0` | Finite float > 0; parsed by CLI; invalid → `InvalidTimeError` exit 2. |
| `--notify` | off | Enables fixed-platform OS desktop notification (`osascript` / `notify-send`). |
| `--sound PATH` | platform default | Overrides sound file for `CommandSoundPlayer`; unavailable paths fall back to repeating bell. |
| `--exec CMD` | none | `shlex.split` argv executed with `shell=False`, timeout 10s on each ring. |
| `--once` | off | One poll tick, emits events/plays sound once, exits 0 (no sleep). |
| `--json` | off | Emits JSONL ringing events on stdout; startup summary omitted; bell/diagnostics on stderr. |

JSONL event (alarm timestamp is UTC second precision, no microseconds):

```json
{"event": "ringing", "alarm": {"id": "3f9a1c2b", "label": "Morning review", "timezone": "Asia/Kolkata", "status": "ringing", "next_trigger_at": "2026-12-23T01:30:00+00:00"}}
```

Human event: `ringing 3f9a1c2b 2026-12-23T06:30:00+05:30 Asia/Kolkata Morning review` (the standard `format_alarm_line` output for the ringing alarm, second precision). Human startup summary: `Watching <n> alarm(s). Next trigger: <local second-precision time> (<id>).` or `Watching 0 alarms. Next trigger: none.`

Notifier/sound diagnostics: `alrm: <detail>` on stderr; sound fallback bell and `AlertNotifier` bell are `"\a"` on stderr; successful hook output is captured and not printed. `--json` stdout contains only JSON/JSONL documents.

## 6. State Transitions and Invariants

- `watch` only changes state through `poll_due_alarms()`; it never auto-dismisses or auto-snoozes. Ringing alarms stay `RINGING` until the user cancels/dismisses/snoozes them.
- Each alarm is yielded at most once per transition to `RINGING`; state is persisted before notifier/yield, so a crash after persistence does not lose the ringing state but does not re-yield already-ringing alarms.
- Live reload means every tick reads current persisted state under the store lock; external snooze/cancel wins on the next tick. Sound state follows whether any alarm is still ringing on that reloaded snapshot.
- Sound: one `SoundPlayer` per watch; at most one live playback process; `update(True)` starts/repeats without overlap; `update(False)` stops; `close()` always runs in watch `finally` and CLI generator cleanup; `--once` uses `play_once()` once and never starts a repeating loop; sound failure falls back to bell without changing alarm state.
- Notifier/hook/sound failure is isolated: no exception escapes `AlertNotifier.notify` or `CommandSoundPlayer` update/play/close paths, and the alarm remains `RINGING`.
- `--exec` without shell means shell operators/pipes are plain arguments unless the user explicitly invokes a shell (`sh -c ...`); sound/notify argv also keep `shell=False` and never interpolate user input into shell syntax.
- Displayed timestamps (human and JSON) are second precision through shared formatters; persistence keeps full precision.

## 7. Edge Cases and Failure Scenarios

- Invalid intervals (`abc`, `0`, `-1`, `nan`, `inf`), `--once` with no due alarms, multiple due alarms, overdue alarms after sleep, already-ringing alarms, clock advancement between ticks, external cancellation/snooze during sleep, stop event set before/during sleep, external dismiss/snooze/cancel removing the last ringing alarm while sound is active.
- `SIGINT` (KeyboardInterrupt) and `SIGTERM` (handler sets stop event) during watch; handler restored; exit 0; generator close/finally stops sound.
- Sound: default platform argv/fallbacks (`afplay`/`paplay`), custom `--sound` paths (including missing/invalid → bell fallback), missing binary, non-zero process exit, process still running (no overlap), process finished (replays), `update(False)`/`close()` termination, `--once` single play, multiple ringing alarms sharing one player, failure diagnostics on stderr only.
- OS notify platform missing binary/timeout/non-zero exit; unsupported platform diagnostic once; label containing quotes/semicolons stays a single argv value.
- `--exec` empty, whitespace-only, or unbalanced quotes; missing executable; non-zero exit; timeout; bell/hook/OS notify ordering independence.
- Storage error during a tick propagates as `StorageError`/`AppError` with standard exit 3/error envelope; no partial state.
- `--json` stdout remains valid JSON/JSONL even when stderr has bell/sound diagnostics; startup summary is human-only; displayed times omit microseconds.

## 8. Testing Requirements

- **`tests/test_watch.py`:**
  - service: once due/overdue, no due no save/no sleep/no notify/no sound start, already-ringing not repeated, invalid intervals, fake sleeper records intervals, stop_event before/during sleep, clock advance fires later, live reload external cancel via shared `JsonAlarmStore`, injected notifier called once per event in order, injected `SoundPlayer` receives `update(True/False)` each tick, `play_once()` for once, `close()` on every exit/close path, sound follows external dismiss/snooze/cancel of the last ringing alarm.
  - sound: `build_sound_argv` darwin/linux/other + `--sound`/empty path; `CommandSoundPlayer` fake `Popen`/`run` tests for no overlap, replay after exit 0, non-zero fallback to bell + one diagnostic, missing player fallback, `update(False)`/`close()` terminate/wait, `play_once()` single playback, `shell=False` argv; no real audio or sleeping.
  - notifier: `build_os_notify_argv` for darwin/linux/other and shell-metacharacter label with shared second-precision local time; `parse_exec_command` valid/empty/invalid; `AlertNotifier` bell output, `--notify`, `--exec` argv/shell=False/timeout kwargs, OSError/TimeoutExpired/non-zero diagnostics and non-raising behavior, unsupported platform one-time diagnostic, failure in one mechanism does not block others.
  - CLI: `watch --once --json` pure JSONL + persisted ringing + bell stderr + `play_once`; `watch --once` human startup summary + ringing line; no due summary/empty JSON; invalid interval `--json` error; invalid `--exec` error; failing hook/sound still emits event/exit 0; signal exit 0 with valid state; `--notify`/`--exec`/events still fire once per alarm when sound is active.
- **Regression:** existing tests remain green (with `SPEC-002`/`SPEC-003` updates); architecture test passes; full gates across Python 3.11–3.13.

## 9. Observability Requirements

- CLI-only: stdout carries human startup/ringing lines or pure JSONL events; stderr carries terminal bell, fallback bells, and `alrm: ...` notifier/hook/sound diagnostics; exit codes follow `ErrorCode` mapping from `SPEC-002`; no telemetry/network/logging framework.

## 10. Explicit Scope and Non-Goals

**In scope:** files/behavior listed in §1–§2 and traceability §11, including repeating sound playback, `--sound`, startup summary, signal/generator cleanup, and shared local-time formatting.

**Not in scope:** background daemon/service manager, bundled audio files, Windows notifications/locking/sound, recurring alarms, README/license (PR 6).

## 11. Traceability and Approval

| Requirement | Acceptance criteria | Planned modules | Planned tests | PR |
|---|---|---|---|---|
| `FR-6` (`watch`) | `AC-003.1`–`AC-003.22` | `types.py` (`SoundPlayer`), `service.py` (`watch`, extended constructor/factory), `cli/sound.py`, `cli/notifier.py`, `cli/parser.py`, `cli/handlers.py`, `cli/__init__.py`, `cli/presenter.py` | `tests/test_watch.py`, existing regression suites, `tests/test_architecture.py` | PR 5; usability fix PR |

**Approval record:** Approved 2026-12-22 by Prantik Kumar Seal; approval authority delegated to the coding agent for this autonomous run. Sound/ADR-005 and the usability behavior updates were explicitly approved by the owner for the `prantik/fix/alarm-usability` PR. Implementation starts only after this approval record and status were committed. If implementation reveals ambiguity or infeasibility, stop and amend the spec rather than redefining behavior silently.
