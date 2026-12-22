# SPEC-002: Scheduling, Alarm Service, and CLI Commands

> **Status:** Approved
> **Author:** Prantik Kumar Seal
> **Reviewer / Approver:** Prantik Kumar Seal (approval delegated to the coding agent for the autonomous continuation, 2026-12-22)
> **Approval date:** 2026-12-22
> **Related requirements:** `FR-1`, `FR-2`, `FR-3`, `FR-4`, `FR-5`, `FR-6`
> **Related ADRs:** `ADR-001`, `ADR-002`, `ADR-003`, `ADR-006`
> **Target PRs:** PR 3 (`prantik/feat/alarm-service-core`), PR 4 (`prantik/feat/cli-commands`), bulk follow-up (`prantik/feat/bulk-actions`)

## 1. Scope and Purpose

This specification governs the scheduling core and the five non-watch CLI commands:

- **PR 3:** `src/alrm/internal/util.py` (time/relative parsing, timezone resolution, trigger calculation, ID generation, system clock), `internal/reader.py`, `internal/writer.py`, `src/alrm/service.py` (`AlarmService`, `create_alarm_service`), public re-exports in `src/alrm/__init__.py`, and `tests/test_alarm_service.py`.
- **PR 4:** `src/alrm/cli/{__init__,parser,handlers,presenter}.py`, `src/alrm/__main__.py`, and `tests/test_cli.py`.

**Out of scope:** `watch`, polling loop, notifications/hooks (`SPEC-003`, PR 5); README/license (PR 6); recurring schedules; background daemons; database; audio backends. `FR-6` is listed only for shared service/CLI primitives used later.

## 2. Functional Requirements

### 2.1 Time input grammar (`util.py`)

- **Absolute wall times:** one or two digit hour, two digit minute, optional two digit second, 24-hour clock: `H:MM`, `HH:MM`, `H:MM:SS`, `HH:MM:SS`. Regex: `^([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?$`. Hours `0–23`, minutes `0–59`, seconds `0–59`. No whitespace or sign.
- **Durations:** optional leading `+` followed by one or more positive/zero-valued `[0-9]+` segments in `h`, `m`, `s` order: `^\+?(([0-9]+)h)?(([0-9]+)m)?(([0-9]+)s)?$` with at least one segment present, and a resulting duration strictly greater than zero. Bare and leading-`+` forms are equivalent: `set 2m` behaves like `set +2m`, and `set 1h30m` like `set +1h30m`; examples also include `+15m`, `+45s`, `+1h5s`. Clock times are unchanged. `0m`, `+`, `1d`, `30m1h`, and negative durations are invalid.
- **One duration parser:** `internal/util.py` exposes one shared parser (`parse_duration`) and one duration-parts constant (`_DURATION_PARTS`); every duration caller (set durations and snooze-minute conversion) uses it. The parser supports optional leading-`+` and bare forms for `set`; clock-time parsing (`parse_absolute_time`) remains separate.
- **Overflow:** durations and snooze minutes that cannot be represented by `timedelta` or added to the injected clock without exceeding `datetime` limits raise domain errors, never `OverflowError`/`ValueError` tracebacks: `InvalidTimeError` (`INVALID_TIME`, exit 2) for `set` durations, and `InvalidAlarmError` (`INVALID_ALARM`, exit 2) for snooze minutes.
- **Invalid set input:** raises `InvalidTimeError` with a message containing examples of both forms (clock time and duration), e.g. `HH:MM` / `HH:MM:SS` and `2m`, `1h30m`, `+2m`, `+1h30m`.

### 2.2 Timezone resolution and scheduling

- `--tz IANA` is validated via `zoneinfo.ZoneInfo`; unknown or empty names raise `InvalidTimezoneError`. When omitted, the local timezone name is resolved in this order: non-empty `TZ` environment variable (strip one leading `:`), `/etc/localtime` symlink path suffix after `zoneinfo/`, first non-empty line of `/etc/timezone`, otherwise `UTC`. Every resolved name must be accepted by `ZoneInfo`; an invalid `TZ` value raises `InvalidTimezoneError`.
- `Clock.now()` must return a timezone-aware datetime; service converts it to UTC. A naive value raises `InvalidTimeError`.
- **Absolute times:** resolve the wall time in the alarm timezone for the current local date. If that instant is `<= now` (in UTC), schedule it on the next calendar day in the alarm timezone. If it is `> now`, schedule it today.
- **DST:** construct wall times with `datetime(..., tzinfo=ZoneInfo(zone))` using `fold=0` (Python/zoneinfo default).
  - **Ambiguous fall-back times:** `fold=0`, i.e. the first occurrence (before the clocks move back). Example: `2026-11-01 01:30 America/New_York` = `2026-11-01T05:30:00+00:00`.
  - **Nonexistent spring-forward times:** the standard `zoneinfo` fold=0 normalization shifts forward by the gap. Example: `2026-03-08 02:30 America/New_York` resolves to `2026-03-08T07:30:00+00:00` (03:30 EDT). Both examples are mandatory tests.
- **Relative durations:** bare (`2m`, `1h30m`) and `+`-prefixed durations trigger = `now_utc + duration`; overflow when adding raises `InvalidTimeError`. The resolved timezone name (explicit or local) is still recorded on the alarm for display; no rollover applies.
- **ID generation:** 8 lowercase hex characters from `secrets.token_hex(4)`, guaranteed not to collide with existing alarm IDs. Generated when `set_alarm` creates an alarm.
- **Label validation:** `None` is allowed; a supplied string must contain at least one non-whitespace character and must not contain newlines or control characters (`unicodedata` category `Cc`, including `\n`, `\r`, `\t`). Text is stored verbatim. Blank or control-containing labels raise `InvalidAlarmError` with a clear message.

### 2.3 Alarm state machine and operations

States and allowed transitions (unchanged from `docs/architecture.md`):

| Operation | Allowed from | Result | Trigger |
|---|---|---|---|
| `set_alarm` | — | `SCHEDULED` | Computed per §2.2. |
| `poll_due_alarms` | `SCHEDULED`, `SNOOZED` with `next_trigger_at <= now` | `RINGING` | Unchanged. |
| `cancel_alarm` | `SCHEDULED`, `RINGING`, `SNOOZED` | `CANCELLED` | Unchanged. |
| `snooze_alarm` | `SCHEDULED`, `RINGING`, `SNOOZED` | `SNOOZED` | `now_utc + minutes`; default `minutes=5`; re-snoozing a `SNOOZED` alarm moves its trigger again from now. |
| `dismiss_alarm` | `RINGING`, `SNOOZED` | `DISMISSED` | Unchanged. |
| Any other state/operation | — | raises `InvalidAlarmStateError` | — |

- `cancel_alarm`, `snooze_alarm`, `dismiss_alarm`, and `poll_due_alarms` hold `with store.lock():` around load → validate → transform → save so cross-process updates are serialized.
- `list_alarms` and `get_alarm` read a loaded snapshot (`store.load_all()`), relying on atomic replacement for consistency.
- `snooze_alarm` requires `minutes` to be a true positive `int` (`bool` rejected); huge values are converted through the shared duration parser and raise `InvalidAlarmError` instead of overflowing. Re-snoozing a `SNOOZED` alarm is allowed.
- Target lookup accepts an ID or ID prefix first (case-sensitive `id.startswith(input)` across all alarms), then falls back to an **exact label** match (case-insensitive, `.casefold()`) among active alarms only (`SCHEDULED`, `RINGING`, `SNOOZED`). ID matches win: if any ID prefix matches, label matching is not consulted. Empty/whitespace-only input raises `InvalidAlarmError`; zero matches raise `AlarmNotFoundError`; multiple matches raise `AmbiguousAlarmIdError` whose message lists every matching ID and label in `id (label)` form (using `-` when no label), sorted by ID. `get_alarm`, `cancel_alarm`, `snooze_alarm`, and `dismiss_alarm` share this resolver.
- `list_alarms` returns active alarms (`SCHEDULED`, `SNOOZED`, `RINGING`) sorted by `(next_trigger_at, id)`; `include_all=True` (`--all`) adds `CANCELLED` and `DISMISSED`, same order.
- `poll_due_alarms` returns only alarms newly transitioned to `RINGING` in this call, sorted by `(next_trigger_at, id)`; already-ringing and terminal alarms are ignored and not returned. If none are due it does not call `save_all`.
- Terminal alarms are persisted with their last `next_trigger_at`; no operation other than list `--all` exposes them by default.

### 2.3.1 Bulk actions and confirmation (`cancel --all` / `dismiss --all`, `ADR-006`)

- **Eligibility:** `dismiss --all` targets all alarms currently in `RINGING` or `SNOOZED` (not `SCHEDULED`, not terminal). `cancel --all` targets all alarms currently in `SCHEDULED`, `SNOOZED`, or `RINGING` (not terminal). Target statuses transition to `DISMISSED` / `CANCELLED` respectively; every other alarm is left untouched.
- **Preview methods:** `AlarmService.dismissable_alarm_ids()` and `cancellable_alarm_ids()` return eligible alarm IDs from a `store.load_all()` snapshot without acquiring the store lock and without mutating state.
- **Bulk mutation methods:** `dismiss_alarms(alarm_ids)` and `cancel_alarms(alarm_ids)` each run under exactly one `with store.lock():` block: reload, transition only supplied IDs whose current status is still eligible, save once if the actual count is greater than zero (skip save when 0), and return the actual transitioned count. IDs not present, no longer eligible, or newly added alarms after preview are untouched.
- **CLI exactly-one rule:** `cancel` and `dismiss` require exactly one of `TARGET` or `--all`. Neither or both raise `InvalidAlarmError` (`INVALID_ALARM`, exit 2) before any state change; with `--json` this is a JSON error envelope. With `TARGET`, behavior is the existing single-alarm operation and never prompts (even on non-TTY/JSON); `--yes` is accepted and ignored for single targets.
- **Two-phase bulk flow:** the CLI previews eligible IDs/count before prompting. If the count is 0, it skips the question and mutation call entirely, reports 0, acquires no store lock, and creates no state/lock file (even without `--yes`, with `--json`, or with non-terminal stdin); direct service calls with an empty ID list still acquire one lock, read, and write nothing. If count > 0:
  - `--yes` skips the question entirely (works with `--json` and non-terminal stdin).
  - Without `--yes`, if stdin is not a terminal (`isatty()` false) or `--json` is set, fail before prompting with `InvalidAlarmError` (`INVALID_ALARM`, exit 2), no prompt and no state change.
  - Otherwise prompt on **stderr** with trailing space: `Dismiss <count> alarm? [y/N] ` / `Cancel <count> alarm? [y/N] ` (singular `alarm` when count is 1, otherwise `alarms`; e.g. `Dismiss 5 alarms? [y/N] `). Read one line from stdin. Only `y` or `yes` after trimming surrounding whitespace and lower-casing proceeds. Empty/Enter, any other text, EOF, and `Ctrl+C` abort with no changes, no stdout, stderr `Aborted.`, exit `0`. The store lock is not held while waiting for input.
  - After acceptance, the same preview IDs are passed to the bulk mutation; it acts only on those still eligible and reports the actual count (which may be lower than the prompted count under concurrent changes). If all previewed alarms became ineligible, it reports 0 and writes nothing (still one locked read).
- **Outputs:** human success prints `Dismissed <count> alarm(s).` or `Cancelled <count> alarm(s).` (`1 alarm`, otherwise `alarms`); count 0 prints `Dismissed 0 alarms.` / `Cancelled 0 alarms.`. `--json` bulk success emits one pure JSON document `{"action": "dismiss", "count": <actual>}` or `{"action": "cancel", "count": <actual>}` followed by newline. Prompt/abort diagnostics are stderr only; declined/aborted bulk commands produce empty stdout.
- **`clear`:** `alrm clear [--json]` is recognized but always rejected with `InvalidAlarmError` (`INVALID_ALARM`, exit 2) whose message suggests both `alrm dismiss --all` and `alrm cancel --all`; it changes nothing (no store write or load needed). Without `--json` the error is on stderr; with `--json` it is the standard JSON error envelope on stdout.
- **Rounding:** `format_duration` rounds remaining time **up** to the next whole second (`math.ceil`), so `set 1s` never displays `Rings in 0s` and a 0.001s positive remainder displays `1s`.

### 2.4 Public service API (`service.py`, `__init__.py`)

- `AlarmService(store, *, clock=None)` uses the injected `Clock`, or `SystemClock` (returns `datetime.now(UTC)`) when omitted.
- Methods: `set_alarm`, `list_alarms`, `get_alarm`, `cancel_alarm`, `snooze_alarm`, `dismiss_alarm`, `poll_due_alarms`, `time_remaining`, `dismissable_alarm_ids`, `cancellable_alarm_ids`, `dismiss_alarms`, and `cancel_alarms` with signatures in §5.1. `time_remaining(alarm)` returns `max(alarm.next_trigger_at - now_utc, 0)` using the injected clock.
- `create_alarm_service(store_path=None, *, clock=None) -> AlarmService` builds a `JsonAlarmStore(store_path)` and returns an `AlarmService`; this is the public seam that lets `cli/` obtain a service without importing `alrm.internal`.
- `src/alrm/__init__.py` re-exports the public contract: `Alarm`, `AlarmStatus`, `ErrorCode`, `AlarmStore`, `Clock`, `Sleeper`, `Notifier`, `AlarmService`, `create_alarm_service`, `AppError` and all concrete error subclasses, plus `__version__`.

### 2.5 CLI commands (`cli/`, PR 4)

Global synopsis: `alrm [--store PATH] <command> ...`. `--store PATH` is a global option before the subcommand; when omitted, `JsonAlarmStore` environment/default resolution applies. Each command accepts `--json` (placed after the subcommand).

| Command | Positional / options | Behavior |
|---|---|---|
| `set TIME [--label TEXT] [--tz IANA] [--json]` | `TIME` per §2.1 (clock or bare/`+` duration); label/tz per §2.2 | Calls `set_alarm`; prints created alarm; human mode adds a second feedback line with time remaining and `watch` reminder. |
| `list [--all] [--json]` | `--all` includes terminal alarms | Calls `list_alarms(include_all=...)`. |
| `cancel [TARGET] [--all] [--yes] [--json]` | Exactly one of `TARGET` (ID prefix or exact label per §2.3) or `--all`; `--yes` skips bulk confirmation | Single target calls `cancel_alarm`; `--all` uses confirmed bulk cancel per §2.3.1. |
| `snooze TARGET [--minutes N] [--json]` | `TARGET` prefix/label; `--minutes` default `5` (positive integer string; invalid/huge become domain errors); re-snooze allowed | Calls `snooze_alarm`. |
| `dismiss [TARGET] [--all] [--yes] [--json]` | Exactly one of `TARGET` or `--all`; `--yes` skips bulk confirmation | Single target calls `dismiss_alarm`; `--all` uses confirmed bulk dismiss per §2.3.1. |
| `clear [--json]` | Always rejected; no state change | Exits with `INVALID_ALARM` suggesting `dismiss --all` or `cancel --all` (§2.3.1). |

- `cli/parser.py` builds the argparse parser; `cli/handlers.py` dispatches; `cli/presenter.py` renders human/JSON output; `cli/__init__.py` exposes `main(argv: Sequence[str] | None = None, *, clock: Clock | None = None, sound: SoundPlayer | None = None) -> int` (sound wiring is defined in `SPEC-003`). `__main__.py` executes `raise SystemExit(main())`.
- **Command suggestions:** an unknown subcommand (for example `alrm dismis`) is never auto-run; argparse exits `2` with usage/error and a `Did you mean '<command>'?` suggestion produced with `difflib.get_close_matches`. Unknown flags/missing arguments keep standard argparse behavior without a command suggestion.
- `main` catches `AppError` and returns its `exit_code`; success returns `0`. `cli/` imports only stdlib, `alrm.service`, `alrm.types`, `alrm.errors`, and its own submodules (never `alrm.internal`).
- `--json` success shapes:
  - single-target `set`/`cancel`/`snooze`/`dismiss`: one JSON object `{"alarm": <alarm-object>}` followed by a newline.
  - bulk `cancel --all`/`dismiss --all`: one JSON object `{"action": "cancel"|"dismiss", "count": <actual count>}` followed by a newline.
  - `list`: one JSON object `{"alarms": [<alarm-object>, ...]}` followed by a newline.
  - `<alarm-object>` fields: `id` (string), `label` (string or null), `timezone` (string), `status` (lowercase enum value), `next_trigger_at` (UTC ISO 8601 string at second precision, e.g. `2026-12-23T01:30:00+00:00`; microseconds are stripped from displayed JSON even if persisted state holds them). `--json` stdout is pure JSON: no feedback, startup banners, bells, or diagnostics are written to stdout.
- `--json` error shape: `{"error": {"code": "<ErrorCode value>", "message": "<message>"}}` to stdout, followed by a newline, with `exit_code` from the error and nothing on stderr. Argparse usage errors (unknown command/flag/missing positional) remain standard argparse stderr + exit 2 and are not JSON-enveloped.
- Human mode:
  - Single-target commands (`set`, `cancel TARGET`, `snooze`, `dismiss TARGET`) print one line:
    `<status> <id> <local_iso> <timezone> <label-or-"-">`
    where `<local_iso>` is the shared local-time formatter output: `next_trigger_at.astimezone(ZoneInfo(alarm.timezone)).isoformat(timespec="seconds")` (no microseconds). The shared formatter lives in `cli/presenter.py` and is reused by `cli/notifier.py`.
  - `set` in human mode additionally prints a second line with time remaining and the watch reminder, using `service.time_remaining(alarm)` and a compact duration formatter: `Rings in <duration>. alrm watch must be running to hear it.` (for example `Rings in 1h 30m. alrm watch must be running to hear it.`). `format_duration` rounds up with `math.ceil` to the next whole second, so a positive sub-second remainder is `1s` and exact seconds are unchanged. JSON mode does not add this line.
  - Bulk `cancel --all` / `dismiss --all` in human mode print `Cancelled <count> alarm(s).` / `Dismissed <count> alarm(s).` after confirmation (singular `alarm` for 1, otherwise `alarms`); declined/aborted bulk commands print nothing to stdout and exit 0 with `Aborted.` on stderr.
  - `list`: if empty print `No alarms.`; otherwise a space-aligned table with columns in order `STATUS ID NEXT_TRIGGER TIMEZONE LABEL` (rows use the same local second-precision formatter and `-` for missing label).
  - Domain errors in human mode print `error: <message>` to stderr and nothing to stdout, returning `exit_code`.
- `--minutes` strings that are not base-10 integers, or are non-positive, raise `InvalidAlarmError` (`"snooze minutes must be a positive integer"`); huge positive integer strings raise `InvalidAlarmError` (too large) rather than overflowing; booleans are not accepted by the service. Labels with newlines/control characters raise `InvalidAlarmError` (`"alarm label must not contain newlines or control characters"`).

## 3. Non-Functional Requirements

- Zero third-party runtime dependencies; `util.py`, `reader.py`, `writer.py`, `service.py`, and `cli/` use stdlib + `alrm` modules only.
- All public and private functions fully annotated; `mypy --strict` passes.
- Deterministic tests: all service/CLI tests inject a fake `Clock`; no real sleeps, network, or wall-clock assertions.
- Platform support: macOS/Linux, Python 3.11+; `zoneinfo` uses OS tz data (CI Ubuntu includes it).
- No telemetry or network calls; no stdout/stderr writes from service/internal modules (CLI owns output).
- Persistence remains lock-safe and atomic via the existing `AlarmStore` contract (`SPEC-001`).

## 4. Acceptance Criteria

- **AC-002.1:** Given valid absolute times (`7:05`, `07:05`, `23:59:59`), when parsed, then the resulting time is correct; given malformed/out-of-range values (`24:00`, `12:60`, `7:5`, `07:00:60`, `abc`, empty), then `InvalidTimeError` is raised with a message showing examples of both clock-time and duration forms.
- **AC-002.2:** Given valid durations (`+15m`, `+1h30m`, `+45s`, `+1h5s`, and bare `2m`, `1h30m`), when parsed through the shared duration parser, then the resulting `timedelta` is exact; `2m`/`+2m` and `1h30m`/`+1h30m` schedule identically; given ``, `+`, `0m`, `+0m`, `1d`, `30m1h`, or negative input, then `InvalidTimeError` is raised.
- **AC-002.3:** Given an absolute time later today in the alarm timezone, when setting it, then it schedules today; given an absolute time earlier than or equal to now, when setting it, then it schedules on the next calendar day in that timezone.
- **AC-002.4:** Given a bare or `+`-prefixed relative duration, when setting it, then the trigger is now UTC plus the duration and the resolved explicit/local timezone is recorded; given an unknown/empty `--tz`, then `InvalidTimezoneError` is raised.
- **AC-002.5:** Given DST fall-back in `America/New_York`, when setting `01:30`, then the first occurrence (`fold=0`, `05:30Z`) is used; given the spring-forward gap, when setting `02:30`, then `07:30Z` (03:30 EDT) is used.
- **AC-002.6:** Given valid input, when `set_alarm` succeeds, then it persists a `SCHEDULED` alarm with a unique `^[0-9a-f]{8}$` ID, the supplied/None label verbatim, resolved timezone name, and UTC trigger; blank labels and labels containing newline/control characters raise `InvalidAlarmError`.
- **AC-002.7:** Given mixed alarm statuses, when listing without `--all`, then only `SCHEDULED`, `SNOOZED`, `RINGING` are returned sorted by `(next_trigger_at, id)`; with `--all`, terminal alarms are included in the same order.
- **AC-002.8:** Given lookup input, full IDs and unique prefixes resolve across all alarms; when no ID prefix matches, an exact label resolves case-insensitively among active alarms only; ID matches win over labels; zero matches raise `AlarmNotFoundError`, empty/whitespace input raises `InvalidAlarmError`, and ambiguous ID or label matches raise `AmbiguousAlarmIdError` whose message lists each matching ID and label.
- **AC-002.9:** Given an active alarm, when cancelling, then status becomes `CANCELLED` and is persisted; given a terminal alarm, then `InvalidAlarmStateError` is raised and state is unchanged.
- **AC-002.10:** Given a `SCHEDULED`, `RINGING`, or `SNOOZED` alarm, when snoozing with default or custom positive minutes, then status becomes `SNOOZED` with trigger `now + minutes` (re-snooze moves the trigger again); given terminal state or non-positive/bool/huge minutes, then `InvalidAlarmStateError`/`InvalidAlarmError` is raised respectively without traceback.
- **AC-002.11:** Given a `RINGING` or `SNOOZED` alarm, when dismissing, then status becomes `DISMISSED` and is persisted; given `SCHEDULED` or terminal state, then `InvalidAlarmStateError` is raised.
- **AC-002.12:** Given due `SCHEDULED`/`SNOOZED` alarms (including overdue ones), when `poll_due_alarms` runs, then each transitions to `RINGING`, is persisted, and is returned once sorted by `(next_trigger_at, id)`; already-ringing, future, and terminal alarms are untouched; no due alarms means no save.
- **AC-002.13:** Given concurrent-style mutation through the service, when any mutating operation runs, then it performs load/validate/save inside a single `with store.lock():` block.
- **AC-002.14:** Given an explicit temp store path and fake clock, when `create_alarm_service(path, clock=...)` is used, then alarms persist through `JsonAlarmStore` across service instances; `alrm` package exports the full public contract.
- **AC-002.15:** Given the CLI, when running `set`, `list`, `cancel`, `snooze`, and `dismiss` with global `--store`, then the matching service operation is performed and success exits `0`.
- **AC-002.16:** Given `--json`, when a command succeeds, then stdout is exactly one JSON document with the §2.5 shape (alarm fields and UTC ISO timestamp) plus newline.
- **AC-002.17:** Given `--json` and a domain failure, then stdout is one `{"error":{"code","message"}}` envelope, stderr is empty, and the process returns the `AppError.exit_code`; argparse usage failures remain argparse behavior.
- **AC-002.18:** Given human mode, then single-alarm output/table format matches §2.5 with second-precision times (no microseconds); `set` adds the time-remaining/watch reminder line; empty list prints `No alarms.`; and domain errors print `error: <message>` to stderr with empty stdout.
- **AC-002.19:** Given `snooze --minutes` as `abc`, `0`, `-1`, or a huge integer string with `--json`, then the result is an `INVALID_ALARM` JSON error envelope with exit `2` and no traceback.
- **AC-002.20:** Given the CLI, when running `python -m alrm ...` / `alrm ...`, then `main` returns the exit code, catches `AppError`, and CLI modules import only allowed public/stdlib modules (AST architecture test passes).
- **AC-002.21:** Given the full test suite and gates, then `uv run pytest -v`, `uv run ruff format --check .`, `uv run ruff check .`, and `uv run mypy src tests` pass on Python 3.11–3.13.
- **AC-002.22:** Given huge duration input to `set` (for example `999999999999999999999h` or a value whose trigger exceeds datetime range) or huge `--minutes`, then a domain error is returned (`INVALID_TIME` for set, `INVALID_ALARM` for snooze minutes), never an `OverflowError` traceback, and no state is written.
- **AC-002.23:** Given human `set`, then stdout contains the created alarm line plus `Rings in <duration>. alrm watch must be running to hear it.` using the time remaining from the injected clock; `--json` stdout remains only the `{"alarm": ...}` document (no feedback).
- **AC-002.24:** Given a mistyped subcommand such as `alrm dismis`, then the CLI exits `2`, prints an argparse error plus `Did you mean 'dismiss'?` (from `difflib`), and never runs the suggested command or writes state.
- **AC-002.25:** Given a label containing newline/control characters via service or CLI, then `InvalidAlarmError`/`INVALID_ALARM` is returned and no alarm is persisted; given stored fractional-second timestamps, then human and `--json` displayed times omit microseconds while persisted state remains full precision.
- **AC-002.26:** Given mixed alarm statuses, when `dismiss --all` is confirmed, then every `RINGING`/`SNOOZED` alarm becomes `DISMISSED` while `SCHEDULED`/terminal alarms are untouched, and the actual count is printed; when `cancel --all` is confirmed, then every `SCHEDULED`/`SNOOZED`/`RINGING` alarm becomes `CANCELLED` while terminal alarms are untouched, and the actual count is printed. Each bulk mutation performs load/transform/save inside one `with store.lock():` block (and no save when count is 0).
- **AC-002.27:** Given `cancel` or `dismiss`, exactly one of `TARGET` or `--all` is required; neither or both raise `InvalidAlarmError` (exit 2, JSON envelope under `--json`) with no state change; single-target commands never prompt and accept non-TTY/`--json` without `--yes`.
- **AC-002.28:** Given a bulk action with zero eligible alarms, then no question is asked, the command succeeds (exit 0), reports count 0 in human or JSON form even without `--yes`, with `--json`, or with non-terminal stdin, acquires no store lock, creates no state/lock file, and changes no state.
- **AC-002.29:** Given a positive-count bulk action on an interactive terminal without `--yes`, then a prompt `Dismiss <n> alarm(s)? [y/N] ` or `Cancel <n> alarm(s)? [y/N] ` is written to stderr while the store lock is not held; only `y`/`yes` (case-insensitive, surrounding whitespace trimmed) proceeds; Enter/empty, other text, EOF, and `Ctrl+C` leave state unchanged, write nothing to stdout, write `Aborted.` to stderr, and exit 0.
- **AC-002.30:** Given a positive-count bulk action with `--yes`, then no question is asked and the action proceeds even with `--json` or non-terminal stdin; without `--yes`, `--json` or non-terminal stdin fails before prompting with `InvalidAlarmError`/`INVALID_ALARM` (exit 2, JSON error envelope under `--json`), no prompt and no state change.
- **AC-002.31:** Given a bulk confirmation where alarms are changed concurrently between preview and acceptance, then only the previewed IDs still eligible under the mutation lock are transitioned; removed/terminal alarms and alarms added after the preview are not acted on; the output count is the actual transitioned count (0 with no save if none remain).
- **AC-002.32:** Given `--yes --json` bulk success, then stdout is one pure JSON document `{"action": "cancel"|"dismiss", "count": <n>}` plus newline; human success prints `Cancelled <n> alarm(s).` / `Dismissed <n> alarm(s).`; prompts/aborts/diagnostics never appear on stdout.
- **AC-002.33:** Given `alrm clear` (with or without `--json`), then it exits with `InvalidAlarmError`/`INVALID_ALARM` (exit 2) suggesting `dismiss --all` or `cancel --all`, changes no state, and uses the standard human stderr or JSON error envelope based on `--json`.
- **AC-002.34:** Given remaining time with a positive fractional-second part, then displayed `Rings in` duration rounds up to the next whole second (`math.ceil`); exact whole seconds are unchanged, and `set 1s` never displays `Rings in 0s`.
- **AC-002.35:** Given the full suite and gates, then `uv sync --locked`, `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, and `uv run pytest -v` pass, including CI on Python 3.11–3.13.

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
    def time_remaining(self, alarm: Alarm) -> timedelta: ...
    def dismissable_alarm_ids(self) -> list[str]: ...
    def cancellable_alarm_ids(self) -> list[str]: ...
    def dismiss_alarms(self, alarm_ids: Sequence[str]) -> int: ...
    def cancel_alarms(self, alarm_ids: Sequence[str]) -> int: ...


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
| Blank/control-containing label, empty target, invalid/huge snooze minutes, missing/both TARGET and --all, bulk confirmation without `--yes` on JSON/non-TTY, `clear` | `InvalidAlarmError` | `INVALID_ALARM` | 2 |
| Bad absolute/duration time or huge `set` duration | `InvalidTimeError` | `INVALID_TIME` | 2 |
| Target resolves to zero alarms | `AlarmNotFoundError` | `ALARM_NOT_FOUND` | 1 |
| ID prefix or active label matches multiple alarms | `AmbiguousAlarmIdError` | `AMBIGUOUS_ALARM_ID` | 1 |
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
- `snooze_alarm` always computes from the current `Clock`, never from the old trigger; `SNOOZED` alarms can be re-snoozed and move forward again.
- `RINGING` alarms are not returned again by polling until they are snoozed/dismissed (which changes state) or otherwise updated.
- Mutating service methods never partially persist: validation happens before `save_all`; the store's lock + atomic replace protects the write.
- `list_alarms`/`get_alarm` never mutate state and never write to the store.
- All duration parsing flows through `internal/util.parse_duration`; arithmetic that would overflow raises domain errors. Labels never contain newlines/controls. Displayed timestamps are second-precision; persisted timestamps keep full precision.
- ID/label lookup precedence is deterministic: non-matching ID prefixes fall through to active-label matching only; ambiguity messages include every matching `id (label)`.
- Bulk actions use the two-phase protocol in `ADR-006`: the store lock is never held while prompting; bulk mutation methods lock once, act only on previewed IDs still eligible, save at most once, and return the actual count. Zero-match bulk actions skip the prompt and succeed with 0. `clear` is always rejected and changes nothing. Remaining-time formatting rounds positive fractions up to the next whole second.

## 7. Edge Cases and Failure Scenarios

- Absolute time equal to `now` or earlier rolls to tomorrow in the alarm timezone; relative `+0s`/`+` invalid.
- DST fall-back first occurrence (`fold=0`); DST spring-forward gap shift-forward example in §2.2; tests cover both with `America/New_York`.
- Timezone names are validated before constructing `Alarm`; invalid local `TZ` raises `InvalidTimezoneError`.
- ID prefix shorter than 8 characters; ambiguous prefixes; unknown targets; empty/whitespace targets; exact label matches among active and terminal alarms (terminal labels ignored); ID matches winning even when a label also matches; ambiguity messages listing IDs and labels.
- Durations: bare `2m`/`1h30m` equal `+2m`/`+1h30m`; clock times unchanged; invalid input mentions both forms; huge duration/minute values produce domain errors, never tracebacks.
- Snooze minutes: `True`/`False` rejected as bool, `0`/negative rejected, non-integers rejected in CLI handler, huge values rejected, default 5 used when omitted; re-snooze on `SNOOZED` allowed; terminal states rejected.
- Labels with newline/control characters rejected; displayed times (human and JSON) contain no microseconds; `--json` stdout remains pure JSON despite sound fallback/feedback.
- Cancel/dismiss/snooze from another process while a watch loop runs is serialized by `store.lock()` in PR 5.
- `set_alarm` generation collision retries with fresh random IDs; unique IDs enforced by store validation.
- CLI `--json` errors keep stdout parseable and stderr empty; human errors write only stderr; argparse usage errors are unaffected except unknown-command suggestions.
- A missing/failed store raises `StorageError` and the CLI returns exit 3 with the standard error envelope.
- Bulk: `cancel --all` / `dismiss --all` with both or neither target; zero eligible (no prompt); `--yes` with JSON/non-TTY; `--json`/non-TTY without `--yes` (fail before prompt); interactive `y`, `YES`, ` y ` accepted; `n`, empty Enter, arbitrary text, EOF, `Ctrl+C` aborted with no state/stdout and exit 0; prompt while lock not held; alarm removed/state-changed or added between preview and acceptance (only counted still-eligible IDs acted on, actual count reported, zero remaining skips save); `clear` rejected with suggestions and no change; `set 1s` rounding up (never `Rings in 0s`).

## 8. Testing Requirements

- **`tests/test_alarm_service.py`:** parsing (absolute/duration/bare/optional-plus valid/invalid), timezone resolution, rollover, relative trigger, DST fold/gap examples, ID/label validation including control chars, list filtering/sorting, ID prefix/label/ambiguity lookup, all state transitions/invalid transitions including re-snooze, snooze default/custom/overflow minutes, huge duration overflow, `time_remaining`, overdue polling/no duplicate ringing/no-save-when-empty, lock usage through real `JsonAlarmStore` persistence across instances, and `create_alarm_service`.
- **`tests/test_cli.py`:** success flows for all five commands (human + `--json`), `--all`, global `--store`, JSON error envelopes/exit codes for invalid time/tz/minutes/overflow/unknown/ambiguous/state/control-label errors, set feedback + watch reminder, label lookup, command suggestions, second-precision human/JSON times, human error stderr/stdout separation, empty list output, `python -m alrm`/main return codes, argparse usage errors, and all bulk/confirmation/clear/rounding scenarios: accepted `y`/`YES`, declined `n`/empty/other/EOF/`Ctrl+C`, non-TTY and `--json` without `--yes`, `--yes` bypass, zero-match no-prompt, both/neither target+`--all`, race changes during prompt, lock-not-held-during-prompt, actual count lower than prompt, `clear` guidance/no-change, and `set 1s` rounding.
- **`tests/test_store.py`:** label control-character rejection on write/load and unchanged schema version 1.
- All tests are deterministic with injected fake `Clock`, `SoundPlayer`, and `Sleeper` implementations; no real sleeps/network/sound; Given/When/Then naming; complete type annotations.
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
| `FR-1`, `FR-2`, `FR-3`, `FR-4`, `FR-5` | `AC-002.1`–`AC-002.35` | `internal/util.py`, `internal/reader.py`, `internal/writer.py`, `service.py`, `__init__.py`, `cli/{parser,handlers,presenter,__init__}.py`, `__main__.py` | `tests/test_alarm_service.py`, `tests/test_cli.py`, `tests/test_architecture.py` | PR 3, PR 4; bulk follow-up |
| `FR-6` (`watch` primitives) | `AC-002.12`, `AC-002.13`, `AC-002.20` | `internal/reader.py` (`find_due_alarms`), `internal/writer.py` (`mark_due_alarms_ringing`), `service.py` (`poll_due_alarms`) | `tests/test_alarm_service.py` | PR 3 (full watch in PR 5 / `SPEC-003`) |

**Approval record:** Approved 2026-12-22 by Prantik Kumar Seal; approval authority delegated to the coding agent for this autonomous run. The bulk-action/confirmation/clear/time-rounding updates were explicitly approved by the owner for the `prantik/feat/bulk-actions` PR. Implementation starts only after this approval record and status were committed. Any ambiguity or infeasibility discovered during implementation must stop work and amend this spec rather than silently redefining behavior.
