# `alrm` Architecture

> **Status:** Draft for PR 1 review  
> **Related documents:** [Engineering Plan](plan.md) · [PRD](prd.md) · [Engineering Constitution](engineering/constitution.md) · [ADRs](adr/) · [Traceability](traceability.md)

## 1. Architectural Goals

- Mirror Better's backend module shape on a small CLI: a **public contract at the module root**, **private internals split by concern**, and a **thin transport layer**.
- Keep the core alarm logic independent of argparse, terminal formatting, and filesystem details.
- Make time and waiting deterministic in tests through injected protocols.
- Keep runtime dependencies at zero so installation is trivial and the long-term maintenance surface is small.
- Avoid speculative abstractions: introduce only the seams justified by a known requirement or accepted ADR.

## 2. Module Layout and Dependency Direction

```text
src/alrm/
├── __init__.py        # public package exports only
├── __main__.py        # `python -m alrm` entry point
├── types.py           # Alarm DTO, AlarmStatus, ErrorCode, Clock/Sleeper/Notifier/SoundPlayer/AlarmStore protocols
├── errors.py          # AppError base + typed domain/storage errors
├── service.py         # public AlarmService; the only implementation boundary CLI imports
├── internal/          # private implementation; never imported by cli/ or external callers
│   ├── store.py       # InMemoryAlarmStore + JsonAlarmStore (locking, atomic replace, schema checks)
│   ├── reader.py      # read queries and ID resolution
│   ├── writer.py      # state transitions and persistence coordination
│   └── util.py        # duration/time parsing, rollover, DST helpers, ID generation, label validation
└── cli/               # thin transport adapter (equivalent to Better's routes/views)
    ├── __init__.py    # main(argv) entry point
    ├── parser.py      # argparse subcommands and flags
    ├── handlers.py    # parsed args -> AlarmService calls; AppError -> exit code
    ├── presenter.py   # human tables/banners, local-time formatting, --json envelopes
    ├── notifier.py    # terminal bell, optional OS notify, optional --exec hook
    └── sound.py       # CommandSoundPlayer: non-blocking repeating sound with bell fallback
```

### Allowed Dependency Direction

```text
cli  ────────▶ service ────────▶ types, errors
 │                │
 │                └────────────▶ internal (reader, writer, store, util)
 │                                  │
 │                                  └────────▶ types, errors
 └── imports alrm.service, alrm.types, alrm.errors only (never internal)
```

- `types.py` imports only the standard library and nothing else from `alrm`. `errors.py` imports only the standard library and `alrm.types` (for `ErrorCode`); it must not import `internal`, `service`, or `cli`.
- `internal/` may import `types`, `errors`, and sibling internal modules; it never imports `service` or `cli`.
- `service.py` orchestrates `internal` and exposes the public contract. It does not import `cli`.
- `cli/` imports `alrm.service`, `alrm.types`, and `alrm.errors` (plus its own submodules). It must not import `alrm.internal`.
- No module under `src/alrm/` imports a third-party package.

These boundaries are enforced in CI by `tests/test_architecture.py` using stdlib `ast`, in addition to `mypy --strict` and `ruff`.

## 3. Public Contract (`types.py`, `errors.py`, `service.py`)

- **`types.py`** owns the domain DTO `Alarm`, `AlarmStatus`, `ErrorCode`, and the protocols that isolate side effects:
  - `Clock` supplies the current timezone-aware instant.
  - `Sleeper` waits for a duration and supports test doubles.
  - `Notifier` delivers a one-shot fired-alarm notification.
  - `SoundPlayer` owns the repeating watch sound lifecycle (`update`, `play_once`, `close`). See `ADR-005`.
  - `AlarmStore` reads and writes persisted alarm records.
- **`errors.py`** defines `AppError` with an internal `code`, a process `exit_code`, and a user-facing `message`, plus domain subclasses such as `InvalidTimeError`, `InvalidTimezoneError`, `InvalidAlarmError`, `AlarmNotFoundError`, `AmbiguousAlarmIdError`, `InvalidAlarmStateError`, and `StorageError`.
- **`service.py`** exposes `AlarmService` operations corresponding to the CLI surface: set, list, get, cancel, snooze, dismiss, due polling, and watch. The CLI never manipulates the store or alarm records directly. `AlarmService` also provides `time_remaining(alarm)` using its injected `Clock` for user feedback.

Concrete field names, method signatures, error codes, and exit-code values are fixed by `SPEC-001` and `SPEC-002` before implementation; this document defines their responsibilities only.

## 4. Storage Seam

- `AlarmStore` is the protocol consumed by the service. `InMemoryAlarmStore` supports fast, deterministic tests. `JsonAlarmStore` is the file-backed implementation used by the CLI.
- Default location: `~/.local/state/alrm/alarms.json`, overridable by `ALRM_STATE_FILE` or a `--store` option.
- Read-modify-write operations take an advisory lock on a sibling lock file (`<state>.lock`) via `fcntl.flock`, write to a temporary file in the same directory, flush/replace atomically with `os.replace`, and validate the JSON schema on load.
- Bulk actions preview eligible IDs from an unlocked snapshot, confirm outside the lock, then mutate only those counted IDs that remain eligible under one short lock; see `ADR-006`.
- Locking the lock file rather than the data file keeps the lock stable when `os.replace` swaps the data file inode.
- Corrupted, unreadable, or invalid-schema state raises `StorageError`; it must not be silently overwritten.
- `watch` reloads state from the store on every poll tick so commands issued in other terminals are observed without restarting the loop.
- No database, ORM, or third-party serialization library is used. See `ADR-002`.

## 5. Time and Scheduling Model

- Every stored or computed instant is timezone-aware. Naive `datetime` values are rejected at module boundaries.
- Alarm timezones use `zoneinfo.ZoneInfo` and validate IANA names. Omitting `--tz` resolves the system local timezone at set time and records the chosen zone with the alarm.
- Absolute times (`HH:MM`, `HH:MM:SS`) are resolved in the alarm's timezone; if the time is not in the future today, the next calendar day is scheduled (rollover).
- Relative durations are computed from the injected `Clock` instant. Duration inputs accept bare or leading-`+` forms (`2m`, `1h30m`, `+2m`, `+1h30m`) through one shared duration parser; clock times are unchanged. Oversized durations and snooze minutes raise domain errors instead of overflowing.
- DST transitions are explicit, tested behavior: fall-back resolves to the first occurrence (`fold=0`), and spring-forward gap handling is defined and tested in `SPEC-002`.
- Due-ness for `watch` is `now >= next_trigger_at`, so overdue alarms fire after delays or sleep rather than being skipped.
- All time reads go through `Clock`; all waits go through `Sleeper`. See `ADR-003`.

## 6. Alarm State Machine

States: `SCHEDULED`, `RINGING`, `SNOOZED`, `DISMISSED`, `CANCELLED`.

| From | Event | To | Notes |
|---|---|---|---|
| — | `set` | `SCHEDULED` | Trigger computed by rollover/relative rules. |
| `SCHEDULED` | clock reaches trigger | `RINGING` | Performed by `watch` polling and persisted. |
| `SNOOZED` | clock reaches trigger | `RINGING` | Same due rule as `SCHEDULED`. |
| `RINGING` | user `snooze` | `SNOOZED` | New trigger is now + minutes. |
| `SCHEDULED` | user `snooze` | `SNOOZED` | New trigger is now + minutes. |
| `SNOOZED` | user `snooze` | `SNOOZED` | Re-snooze: new trigger is now + minutes. |
| `RINGING` | user `dismiss` | `DISMISSED` | Terminal. |
| `SNOOZED` | user `dismiss` | `DISMISSED` | Terminal. |
| `SCHEDULED`, `RINGING`, `SNOOZED` | user `cancel` | `CANCELLED` | Terminal. |
| `RINGING`, `SNOOZED` | confirmed `dismiss --all` | `DISMISSED` | Applies only to counted IDs still eligible; one lock/save. |
| `SCHEDULED`, `RINGING`, `SNOOZED` | confirmed `cancel --all` | `CANCELLED` | Applies only to counted IDs still eligible; one lock/save. |
| Any other transition | — | rejected | Raises `InvalidAlarmStateError`. |

Invariants:

- Terminal states (`DISMISSED`, `CANCELLED`) are never automatically reactivated.
- A ringing alarm is fired once per ringing episode; repeated watch ticks do not emit duplicate alerts until state changes.
- IDs are unique; lookup accepts a full ID or unique ID prefix first, then an exact label (case-insensitive) among active alarms. ID matches win; ambiguous matches raise `AmbiguousAlarmIdError` with matching IDs and labels.
- State changes are persisted before success is reported to the user.
- Bulk actions never hold the store lock while prompting; confirmation is on stderr (unless `--yes`), zero matches skip the prompt and succeed with 0, and only alarms counted in the prompt that are still eligible are changed under one store lock. `--json`/non-terminal stdin require `--yes` for positive counts.
- `clear` is not an alias for bulk actions; it exits with a validation error suggesting `dismiss --all` or `cancel --all` and changes nothing.
- Labels reject newlines and control characters; human/JSON displayed times omit microseconds; remaining-time display rounds up to the next whole second.

## 7. CLI Transport and Notifications

- `cli/` parses arguments, calls `AlarmService`, formats output, and maps `AppError` to a non-zero exit code. It contains no scheduling or persistence logic.
- Human output is readable text/tables; `--json` produces stable machine-readable envelopes. JSON errors use `{"error": {"code": "...", "message": "..."}}` with a non-zero exit code.
- `watch` runs in the foreground, handles `SIGINT`/`SIGTERM` cleanly, and supports `--once` for one evaluation. Human `watch` prints the active alarm count and next trigger at start; `--json` stdout stays pure JSONL.
- Alerting baseline is the terminal bell. `--notify` uses fixed platform commands, and `--exec CMD` runs a user hook; both use argv-based subprocess calls with `shell=False`. Notification failures are reported but non-fatal to the watch loop. See `ADR-004`.
- While any alarm is `RINGING`, `watch` drives one injectable `SoundPlayer` loop (`--sound PATH` overrides the platform sound file; missing/unusable playback falls back to a repeating terminal bell). Playback never blocks polling, overlaps itself, or outlives `watch`; several ringing alarms share one player. See `ADR-005`.
- CLI output: human `set` adds a second line with time remaining (rounded up to the next whole second) and a reminder that `watch` must be running; displayed times have second precision (no microseconds); command typos get a `difflib` suggestion only (never auto-run); `--json` stdout remains pure JSON.
- Bulk CLI: `cancel --all` and `dismiss --all` require exactly one of `TARGET` or `--all`, print the actual changed count (human or `{"action", "count"}` JSON), and use two-phase confirmation per `ADR-006`. Single-target commands never prompt.

## 8. Observability (CLI-Scoped)

`alrm` has no telemetry, logging backend, or network reporting. Observability means deterministic, inspectable CLI behavior:

- Stable `ErrorCode` values and non-zero exit codes for failures.
- Structured `--json` success and error envelopes on stdout, with diagnostics on stderr.
- Structured JSON Lines event stream from `alrm watch --json`.
- No sensitive data collection and no outbound calls.

## 9. Architectural Governance

Three processes govern structural changes (see [Engineering Plan §3A](plan.md#3a-architectural-governance--decision-records-amendment)):

1. **Architecture Design:** Capture decisions in this document and `docs/adr/` before code changes.
2. **Mandatory Architectural Review:** Required for changes to module boundaries, public contracts, persistence, dependency direction, core scheduling/state invariants, concurrency/lifecycle, security-sensitive subprocess handling, or any accepted ADR. Details and triggers are in [rules/architecture.md](engineering/rules/architecture.md).
3. **Architecture Conformance Verification:** CI runs `tests/test_architecture.py` with the stdlib AST checker, alongside `mypy --strict` and `ruff check`.

Accepted ADRs are binding. If a task conflicts with an ADR, stop and propose a superseding ADR for human approval rather than implementing around it.

## 10. Architecture Decision Records

| ADR | Decision | Status |
|---|---|---|
| [ADR-001](adr/ADR-001-layered-module-boundaries.md) | Root public contract, `internal/`, thin `cli/` layering | Proposed (accept on PR 1 merge) |
| [ADR-002](adr/ADR-002-json-file-store.md) | Protocol-backed JSON file store with `flock` + atomic `os.replace` | Proposed (accept on PR 1 merge) |
| [ADR-003](adr/ADR-003-injected-time-and-sleeper.md) | Injected `Clock`, `Sleeper`, and `Notifier` protocols | Proposed (accept on PR 1 merge) |
| [ADR-004](adr/ADR-004-safe-subprocess-hooks.md) | Argv-based `shell=False` subprocesses for `--notify` and `--exec` | Proposed (accept on PR 1 merge) |
| [ADR-005](adr/ADR-005-repeating-sound-player.md) | Repeating alarm sound behind an injectable `SoundPlayer` protocol | Accepted (owner-approved for usability fix PR) |
| [ADR-006](adr/ADR-006-bulk-confirmation-locking.md) | Two-phase bulk actions: confirm outside the lock, act on counted IDs under one lock | Accepted (owner-approved for bulk-actions PR) |

## 11. Deliberate Non-Goals

- No background daemon, service manager integration, or system cron wiring in v1.
- No database, remote API, or sync layer.
- No plugin system or dependency-injection container; constructor arguments are sufficient.
- No generic event bus or storage abstraction beyond the `AlarmStore` protocol.
