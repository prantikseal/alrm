# SPEC-002: Scheduling, Alarm Service, and CLI Commands

> **Status:** Approved
> **Author:** Prantik Kumar Seal
> **Reviewer / Approver:** Prantik Kumar Seal (approval delegated to the coding agent for the autonomous continuation, 2026-12-22)
> **Approval date:** 2026-12-22
> **Related requirements:** `FR-1`, `FR-2`, `FR-3`, `FR-4`, `FR-5`, `FR-6`
> **Related ADRs:** `ADR-001`, `ADR-002`, `ADR-003`
> **Target PRs:** PR 3 (`prantik/feat/alarm-service-core`) and PR 4 (`prantik/feat/cli-commands`)

## 1. Scope and Purpose

This specification governs the scheduling core and the five non-watch CLI commands:

- **PR 3:** `src/alrm/internal/util.py` (time/relative parsing, timezone resolution, trigger calculation, ID generation, system clock), `internal/reader.py`, `internal/writer.py`, `src/alrm/service.py` (`AlarmService`, `create_alarm_service`), public re-exports in `src/alrm/__init__.py`, and `tests/test_alarm_service.py`.
- **PR 4:** `src/alrm/cli/{__init__,parser,handlers,presenter}.py`, `src/alrm/__main__.py`, and `tests/test_cli.py`.

**Out of scope:** `watch`, polling loop, notifications/hooks (`SPEC-003`, PR 5); README/license (PR 6); recurring schedules; background daemons; database; audio backends. `FR-6` is listed only for shared service/CLI primitives used later.

## 2. Functional Requirements

### 2.1 Time input grammar (`util.py`)

- **Absolute wall times:** one or two digit hour, two digit minute, optional two digit second, 24-hour clock: `H:MM`, `HH:MM`, `H:MM:SS`, `HH:MM:SS`. Regex: `^([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?$`. Hours `0–23`, minutes `0–59`, seconds `0–59`. No whitespace or sign.
- **Relative durations:** `+` followed by one or more positive/zero-valued `[0-9]+` segments in `h`, `m`, `s` order: `^\+(([0-9]+)h)?(([0-9]+)m)?(([0-9]+)s)?$` with at least one segment present, and a resulting duration strictly greater than zero. Example: `+15m`, `+1h30m`, `+45s`, `+1h5s`. `+0m`, `+`, `+1d`, `+30m1h`, `15m`, and negative durations are invalid.
- Invalid time/duration input raises `InvalidTimeError`.

### 2.2 Timezone resolution and scheduling

- `--tz IANA` is validated via `zoneinfo.ZoneInfo`; unknown or empty names raise `InvalidTimezoneError`. When omitted, the local timezone name is resolved in this order: non-empty `TZ` environment variable (strip one leading `:`), `/etc/localtime` symlink path suffix after `zoneinfo/`, first non-empty line of `/etc/timezone`, otherwise `UTC`. Every resolved name must be accepted by `ZoneInfo`; an invalid `TZ` value raises `InvalidTimezoneError`.
- `Clock.now()` must return a timezone-aware datetime; service converts it to UTC. A naive value raises `InvalidTimeError`.
- **Absolute times:** resolve the wall time in the alarm timezone for the current local date. If that instant is `<= now` (in UTC), schedule it on the next calendar day in the alarm timezone. If it is `> now`, schedule it today.
- **DST:** construct wall times with `datetime(..., tzinfo=ZoneInfo(zone))` using `fold=0` (Python/zoneinfo default).
  - **Ambiguous fall-back times:** `fold=0`, i.e. the first occurrence (before the clocks move back). Example: `2026-11-01 01:30 America/New_York` = `2026-11-01T05:30:00+00:00`.
  - **Nonexistent spring-forward times:** the standard `zoneinfo` fold=0 normalization shifts forward by the gap. Example: `2026-03-08 02:30 America/New_York` resolves to `2026-03-08T07:30:00+00:00` (03:30 EDT). Both examples are mandatory tests.
- **Relative durations:** trigger = `now_utc + duration`. The resolved timezone name (explicit or local) is still recorded on the alarm for display; no rollover applies.
- **ID generation:** 8 lowercase hex characters from `secrets.token_hex(4)`, guaranteed not to collide with existing alarm IDs. Generated when `set_alarm` creates an alarm.
- **Label validation:** `None` is allowed; a supplied string must contain at least one non-whitespace character. Text is stored verbatim. Blank/whitespace-only labels raise `InvalidAlarmError`.

### 2.3 Alarm state machine and operations

States and allowed transitions (unchanged from `docs/architecture.md`):

| Operation | Allowed from | Result | Trigger |
|---|---|---|---|
| `set_alarm` | — | `SCHEDULED` | Computed per §2.2. |
| `poll_due_alarms` | `SCHEDULED`, `SNOOZED` with `next_trigger_at <= now` | `RINGING` | Unchanged. |
| `cancel_alarm` | `SCHEDULED`, `RINGING`, `SNOOZED` | `CANCELLED` | Unchanged. |
| `snooze_alarm` | `SCHEDULED`, `RINGING` | `SNOOZED` | `now_utc + minutes`; default `minutes=5`. |
| `dismiss_alarm` | `RINGING`, `SNOOZED` | `DISMISSED` | Unchanged. |
| Any other state/operation | — | raises `InvalidAlarmStateError` | — |

- `cancel_alarm`, `snooze_alarm`, `dismiss_alarm`, and `poll_due_alarms` hold `with store.lock():` around load → validate → transform → save so cross-process updates are serialized.
- `list_alarms` and `get_alarm` read a loaded snapshot (`store.load_all()`), relying on atomic replacement for consistency.
- `snooze_alarm` requires `minutes` to be a true positive `int` (`bool` rejected) or raises `InvalidAlarmError`.
- ID lookup accepts a full ID or any unique prefix (`id.startswith(input)`), case-sensitive. Empty/whitespace-only IDs raise `InvalidAlarmError`; zero matches raise `AlarmNotFoundError`; multiple matches raise `AmbiguousAlarmIdError`.
- `list_alarms` returns active alarms (`SCHEDULED`, `SNOOZED`, `RINGING`) sorted by `(next_trigger_at, id)`; `include_all=True` (`--all`) adds `CANCELLED` and `DISMISSED`, same order.
- `poll_due_alarms` returns only alarms newly transitioned to `RINGING` in this call, sorted by `(next_trigger_at, id)`; already-ringing and terminal alarms are ignored and not returned. If none are due it does not call `save_all`.
- Terminal alarms are persisted with their last `next_trigger_at`; no operation other than list `--all` exposes them by default.

### 2.4 Public service API (`service.py`, `__init__.py`)

- `AlarmService(store, *, clock=None)` uses the injected `Clock`, or `SystemClock` (returns `datetime.now(UTC)`) when omitted.
- Methods: `set_alarm`, `list_alarms`, `get_alarm`, `cancel_alarm`, `snooze_alarm`, `dismiss_alarm`, `poll_due_alarms` with signatures in §5.1.
- `create_alarm_service(store_path=None, *, clock=None) -> AlarmService` builds a `JsonAlarmStore(store_path)` and returns an `AlarmService`; this is the public seam that lets `cli/` obtain a service without importing `alrm.internal`.
- `src/alrm/__init__.py` re-exports the public contract: `Alarm`, `AlarmStatus`, `ErrorCode`, `AlarmStore`, `Clock`, `Sleeper`, `Notifier`, `AlarmService`, `create_alarm_service`, `AppError` and all concrete error subclasses, plus `__version__`.

### 2.5 CLI commands (`cli/`, PR 4)

Global synopsis: `alrm [--store PATH] <command> ...`. `--store PATH` is a global option before the subcommand; when omitted, `JsonAlarmStore` environment/default resolution applies. Each command accepts `--json` (placed after the subcommand).

| Command | Positional / options | Behavior |
|---|---|---|
| `set TIME [--label TEXT] [--tz IANA] [--json]` | `TIME` per §2.1; label/tz per §2.2 | Calls `set_alarm`; prints created alarm. |
| `list [--all] [--json]` | `--all` includes terminal alarms | Calls `list_alarms(include_all=...)`. |
| `cancel ID [--json]` | `ID` prefix per §2.3 | Calls `cancel_alarm`. |
| `snooze ID [--minutes N] [--json]` | `--minutes` default `5`; parsed from string so non-integers become domain errors | Calls `snooze_alarm`. |
| `dismiss ID [--json]` | `ID` prefix | Calls `dismiss_alarm`. |

- `cli/parser.py` builds the argparse parser; `cli/handlers.py` dispatches; `cli/presenter.py` renders human/JSON output; `cli/__init__.py` exposes `main(argv: Sequence[str] | None = None, *, clock: Clock | None = None) -> int`. `__main__.py` executes `raise SystemExit(main())`.
- `main` catches `AppError` and returns its `exit_code`; success returns `0`. `cli/` imports only stdlib, `alrm.service`, `alrm.types`, `alrm.errors`, and its own submodules (never `alrm.internal`).
- `--json` success shapes:
  - `set`/`cancel`/`snooze`/`dismiss`: one JSON object `{"alarm": <alarm-object>}` followed by a newline.
  - `list`: one JSON object `{"alarms": [<alarm-object>, ...]}` followed by a newline.
  - `<alarm-object>` fields: `id` (string), `label` (string or null), `timezone` (string), `status` (lowercase enum value), `next_trigger_at` (UTC ISO 8601 string, e.g. `2026-12-23T01:30:00+00:00`).
- `--json` error shape: `{"error": {"code": "<ErrorCode value>", "message": "<message>"}}` to stdout, followed by a newline, with `exit_code` from the error and nothing on stderr. Argparse usage errors (unknown command/flag/missing positional) remain standard argparse stderr + exit 2 and are not JSON-enveloped.
- Human mode:
  - Single-alarm commands (`set`, `cancel`, `snooze`, `dismiss`) print one line:
    `<status> <id> <local_iso> <timezone> <label-or-"-">`
    where `<local_iso>` is `next_trigger_at.astimezone(ZoneInfo(alarm.timezone)).isoformat()`.
  - `list`: if empty print `No alarms.`; otherwise a space-aligned table with columns in order `STATUS ID NEXT_TRIGGER TIMEZONE LABEL` (rows use the same local ISO and `-` for missing label).
  - Domain errors in human mode print `error: <message>` to stderr and nothing to stdout, returning `exit_code`.
- `--minutes` strings that are not base-10 integers, or are non-positive, raise `InvalidAlarmError` (`"snooze minutes must be a positive integer"`); booleans are not accepted by the service.

## 3. Non-Functional Requirements

- Zero third-party runtime dependencies; `util.py`, `reader.py`, `writer.py`, `service.py`, and `cli/` use stdlib + `alrm` modules only.
- All public and private functions fully annotated; `mypy --strict` passes.
- Deterministic tests: all service/CLI tests inject a fake `Clock`; no real sleeps, network, or wall-clock assertions.
- Platform support: macOS/Linux, Python 3.11+; `zoneinfo` uses OS tz data (CI Ubuntu includes it).
- No telemetry or network calls; no stdout/stderr writes from service/internal modules (CLI owns output).
- Persistence remains lock-safe and atomic via the existing `AlarmStore` contract (`SPEC-001`).

## 4. Acceptance Criteria

- **AC-002.1:** Given valid absolute times (`7:05`, `07:05`, `23:59:59`), when parsed, then the resulting time is correct; given malformed/out-of-range values (`24:00`, `12:60`, `7:5`, `07:00:60`, `abc`, empty), then `InvalidTimeError` is raised.
- **AC-002.2:** Given valid relative durations (`+15m`, `+1h30m`, `+45s`, `+1h5s`), when parsed, then the resulting `timedelta` is exact; given `+`, `+0m`, `+1d`, `+30m1h`, `15m`, or negative input, then `InvalidTimeError` is raised.
- **AC-002.3:** Given an absolute time later today in the alarm timezone, when setting it, then it schedules today; given an absolute time earlier than or equal to now, when setting it, then it schedules on the next calendar day in that timezone.
- **AC-002.4:** Given a relative duration, when setting it, then the trigger is now UTC plus the duration and the resolved explicit/local timezone is recorded; given an unknown/empty `--tz`, then `InvalidTimezoneError` is raised.
- **AC-002.5:** Given DST fall-back in `America/New_York`, when setting `01:30`, then the first occurrence (`fold=0`, `05:30Z`) is used; given the spring-forward gap, when setting `02:30`, then `07:30Z` (03:30 EDT) is used.
- **AC-002.6:** Given valid input, when `set_alarm` succeeds, then it persists a `SCHEDULED` alarm with a unique `^[0-9a-f]{8}$` ID, the supplied/None label verbatim, resolved timezone name, and UTC trigger; a blank label raises `InvalidAlarmError`.
- **AC-002.7:** Given mixed alarm statuses, when listing without `--all`, then only `SCHEDULED`, `SNOOZED`, `RINGING` are returned sorted by `(next_trigger_at, id)`; with `--all`, terminal alarms are included in the same order.
- **AC-002.8:** Given full IDs or unique prefixes, when resolving an alarm, then the single match is returned; unknown IDs raise `AlarmNotFoundError`, ambiguous prefixes raise `AmbiguousAlarmIdError`, and empty/whitespace IDs raise `InvalidAlarmError`.
- **AC-002.9:** Given an active alarm, when cancelling, then status becomes `CANCELLED` and is persisted; given a terminal alarm, then `InvalidAlarmStateError` is raised and state is unchanged.
- **AC-002.10:** Given a `SCHEDULED` or `RINGING` alarm, when snoozing with default or custom positive minutes, then status becomes `SNOOZED` with trigger `now + minutes`; given `SNOOZED`/terminal state or non-positive/bool minutes, then `InvalidAlarmStateError`/`InvalidAlarmError` is raised respectively.
- **AC-002.11:** Given a `RINGING` or `SNOOZED` alarm, when dismissing, then status becomes `DISMISSED` and is persisted; given `SCHEDULED` or terminal state, then `InvalidAlarmStateError` is raised.
- **AC-002.12:** Given due `SCHEDULED`/`SNOOZED` alarms (including overdue ones), when `poll_due_alarms` runs, then each transitions to `RINGING`, is persisted, and is returned once sorted by `(next_trigger_at, id)`; already-ringing, future, and terminal alarms are untouched; no due alarms means no save.
- **AC-002.13:** Given concurrent-style mutation through the service, when any mutating operation runs, then it performs load/validate/save inside a single `with store.lock():` block.
- **AC-002.14:** Given an explicit temp store path and fake clock, when `create_alarm_service(path, clock=...)` is used, then alarms persist through `JsonAlarmStore` across service instances; `alrm` package exports the full public contract.
- **AC-002.15:** Given the CLI, when running `set`, `list`, `cancel`, `snooze`, and `dismiss` with global `--store`, then the matching service operation is performed and success exits `0`.
- **AC-002.16:** Given `--json`, when a command succeeds, then stdout is exactly one JSON document with the §2.5 shape (alarm fields and UTC ISO timestamp) plus newline.
- **AC-002.17:** Given `--json` and a domain failure, then stdout is one `{"error":{"code","message"}}` envelope, stderr is empty, and the process returns the `AppError.exit_code`; argparse usage failures remain argparse behavior.
- **AC-002.18:** Given human mode, then single-alarm output/table format matches §2.5, empty list prints `No alarms.`, and domain errors print `error: <message>` to stderr with empty stdout.
- **AC-002.19:** Given `snooze --minutes` as `abc`, `0`, or `-1` with `--json`, then the result is an `INVALID_ALARM` JSON error envelope with exit `2`.
- **AC-002.20:** Given the CLI, when running `python -m alrm ...` / `alrm ...`, then `main` returns the exit code, catches `AppError`, and CLI modules import only allowed public/stdlib modules (AST architecture test passes).
- **AC-002.21:** Given the full test suite and gates, then `uv run pytest -v`, `uv run ruff format --check .`, `uv run ruff check .`, and `uv run mypy src tests` pass on Python 3.11–3.13.

## 5. Input and Output Contracts

### 5.1 Python API

```python
# src/alrm/service.py
class AlarmService:
    def __init__(self, store: AlarmStore, *, clock: Clock | None = None) -> None: ...

    def set_alarm(
        self,
        time_text: str,
        *,
        label: str | None = None,
        timezone_name: str | None = None,
    ) -> Alarm: ...

    def list_alarms(self, *, include_all: bool = False) -> list[Alarm]: ...
    def get_alarm(self, alarm_id: str) -> Alarm: ...
    def cancel_alarm(self, alarm_id: str) -> Alarm: ...
    def snooze_alarm(self, alarm_id: str, minutes: int = 5) -> Alarm: ...
    def dismiss_alarm(self, alarm_id: str) -> Alarm: ...
    def poll_due_alarms(self) -> list[Alarm]: ...


def create_alarm_service(
    store_path: Path | None = None,
    *,
    clock: Clock | None = None,
) -> AlarmService: ...


# src/alrm/cli/__init__.py
def main(argv: Sequence[str] | None = None, *, clock: Clock | None = None) -> int: ...
```

### 5.2 Error mapping

| Condition | Error class | `code` | Exit |
|---|---|---|---|
| Bad absolute/relative time or interval string | `InvalidTimeError` | `INVALID_TIME` | 2 |
| Unknown/empty timezone (`--tz` or invalid `TZ`) | `InvalidTimezoneError` | `INVALID_TIMEZONE` | 2 |
| Blank label, empty ID, invalid snooze minutes | `InvalidAlarmError` | `INVALID_ALARM` | 2 |
| ID resolves to zero alarms | `AlarmNotFoundError` | `ALARM_NOT_FOUND` | 1 |
| ID prefix matches multiple alarms | `AmbiguousAlarmIdError` | `AMBIGUOUS_ALARM_ID` | 1 |
| Disallowed state transition | `InvalidAlarmStateError` | `INVALID_ALARM_STATE` | 1 |
| State storage failure (bubbled from store) | `StorageError` | `STORAGE_ERROR` | 3 |

### 5.3 CLI options and JSON envelope examples

```sh
alrm --store /tmp/alarms.json set 07:00 --label "Morning review" --tz Asia/Kolkata --json
alrm --store /tmp/alarms.json list --all --json
alrm cancel 3f9 --json
alrm snooze 3f9a1c2b --minutes 15 --json
alrm dismiss 3f9a1c2b --json
```

```json
{"alarm": {"id": "3f9a1c2b", "label": "Morning review", "timezone": "Asia/Kolkata", "status": "scheduled", "next_trigger_at": "2026-12-23T01:30:00+00:00"}}
{"alarms": []}
{"error": {"code": "ALARM_NOT_FOUND", "message": "alarm not found: deadbeef"}}
```

Human single-line example: `scheduled 3f9a1c2b 2026-12-23T06:30:00+05:30 Asia/Kolkata Morning review`.

## 6. State Transitions and Invariants

- All stored timestamps are timezone-aware; service passes UTC to the store, and the store returns UTC-normalized `next_trigger_at` values.
- Generated IDs match `^[0-9a-f]{8}$` and are unique across the persisted collection at creation time.
- Terminal states (`CANCELLED`, `DISMISSED`) are immutable from the service's perspective; all mutating operations reject them.
- `snooze_alarm` always computes from the current `Clock`, never from the old trigger.
- `RINGING` alarms are not returned again by polling until they are snoozed/dismissed (which changes state) or otherwise updated.
- Mutating service methods never partially persist: validation happens before `save_all`; the store's lock + atomic replace protects the write.
- `list_alarms`/`get_alarm` never mutate state and never write to the store.

## 7. Edge Cases and Failure Scenarios

- Absolute time equal to `now` or earlier rolls to tomorrow in the alarm timezone; relative `+0s`/`+` invalid.
- DST fall-back first occurrence (`fold=0`); DST spring-forward gap shift-forward example in §2.2; tests cover both with `America/New_York`.
- Timezone names are validated before constructing `Alarm`; invalid local `TZ` raises `InvalidTimezoneError`.
- ID prefix shorter than 8 characters; ambiguous prefixes; unknown IDs; empty/whitespace IDs.
- Snooze minutes: `True`/`False` rejected as bool, `0`/negative rejected, non-integers rejected in CLI handler, default 5 used when omitted.
- Cancel/dismiss/snooze from another process while a watch loop runs is serialized by `store.lock()` in PR 5.
- `set_alarm` generation collision retries with fresh random IDs; unique IDs enforced by store validation.
- CLI `--json` errors keep stdout parseable and stderr empty; human errors write only stderr; argparse usage errors are unaffected.
- A missing/failed store raises `StorageError` and the CLI returns exit 3 with the standard error envelope.

## 8. Testing Requirements

- **`tests/test_alarm_service.py` (PR 3):** parsing (absolute/relative valid/invalid), timezone resolution, rollover, relative trigger, DST fold/gap examples, ID/label validation, list filtering/sorting, ID prefix errors, all state transitions/invalid transitions, snooze default/custom minutes and validation, overdue polling/no duplicate ringing/no-save-when-empty, lock usage through real `JsonAlarmStore` persistence across instances, and `create_alarm_service`.
- **`tests/test_cli.py` (PR 4):** success flows for all five commands (human + `--json`), `--all`, global `--store`, JSON error envelopes/exit codes for invalid time/tz/minutes/unknown/ambiguous/state errors, human error stderr/stdout separation, empty list output, `python -m alrm`/main return codes, and argparse usage errors.
- All tests are deterministic with injected fake `Clock` implementations; no real sleeps/network; Given/When/Then naming; complete type annotations.
- Full gates: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, `uv run pytest -v` on Python 3.11–3.13.

## 9. Observability Requirements

- CLI-scoped only: deterministic `ErrorCode` values and exit codes from §5.2; JSON envelopes on stdout; human diagnostics on stderr; no logging framework, telemetry, or network calls.
- `service.py`/`internal` never write to stdout/stderr; only `cli/` prints.

## 10. Explicit Scope and Non-Goals

**In scope:** the files and behavior listed in §1–§2 and traceability §11.

**Not in scope:** `watch`/polling loop, signals, OS notifications, `--exec` hooks (all `SPEC-003` PR 5); README/license; recurring alarms; retroactive firing of missed alarms without a running watch; persistent clock/timezone configuration; Windows locking.

## 11. Traceability and Approval

| Requirement | Acceptance criteria | Planned modules | Planned tests | PR |
|---|---|---|---|---|
| `FR-1`, `FR-2`, `FR-3`, `FR-4`, `FR-5` | `AC-002.1`–`AC-002.18`, `AC-002.21` | `internal/util.py`, `internal/reader.py`, `internal/writer.py`, `service.py`, `__init__.py`, `cli/{parser,handlers,presenter,__init__}.py`, `__main__.py` | `tests/test_alarm_service.py`, `tests/test_cli.py`, `tests/test_architecture.py` | PR 3, PR 4 |
| `FR-6` (`watch` primitives) | `AC-002.12`, `AC-002.13`, `AC-002.20` | `internal/reader.py` (`find_due_alarms`), `internal/writer.py` (`mark_due_alarms_ringing`), `service.py` (`poll_due_alarms`) | `tests/test_alarm_service.py` | PR 3 (full watch in PR 5 / `SPEC-003`) |

**Approval record:** Approved 2026-12-22 by Prantik Kumar Seal; approval authority delegated to the coding agent for this autonomous run. Implementation starts only after this approval record and status were committed. Any ambiguity or infeasibility discovered during implementation must stop work and amend this spec rather than silently redefining behavior.
