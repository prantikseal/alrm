# SPEC-001: Alarm Domain Contract and Persistent Store

> **Status:** Approved
> **Author:** Prantik Kumar Seal
> **Reviewer / Approver:** Prantik Kumar Seal
> **Approval date:** 2026-12-22
> **Related requirements:** `FR-1`, `FR-2`, `FR-3`, `FR-4`, `FR-5`, `FR-6`  
> **Related ADRs:** `ADR-001`, `ADR-002`, `ADR-003`  
> **Target PR:** PR 2 (`prantik/feat/alarm-domain-and-store`)

## 1. Scope and Purpose

This specification defines the public domain contract and persistence layer for `alrm` in PR 2:

- `src/alrm/types.py`: `Alarm` data transfer object, `AlarmStatus`, `ErrorCode`, and the `Clock`, `Sleeper`, `Notifier`, and `AlarmStore` protocols.
- `src/alrm/errors.py`: `AppError`, its typed subclasses, stable codes, and exit codes.
- `src/alrm/internal/store.py`: `InMemoryAlarmStore` and `JsonAlarmStore`, including path resolution, JSON schema validation, advisory locking, and atomic writes.

It also includes a one-line correction to `docs/architecture.md` clarifying that `types.py` imports only the standard library while `errors.py` may import `ErrorCode` from `types.py` (matching `ADR-001` and the AST checker).

**Out of scope for PR 2:** time parsing, rollover, DST resolution, alarm ID generation, `AlarmService`, reader/writer orchestration, CLI parsing/output, watch loop, notifications, and README/license files. Those belong to PRs 3–6 and remain governed by their own approved specifications.

## 2. Functional Requirements

### 2.1 Domain types (`types.py`)

- `Alarm` is a frozen dataclass with exactly these fields:
  - `id: str` — 8 lowercase hexadecimal characters (`^[0-9a-f]{8}$`).
  - `label: str | None` — `None` or a string containing at least one non-whitespace character and no newlines or control characters (`unicodedata` category `Cc`, including `\n`, `\r`, `\t`); text is stored verbatim (no trimming).
  - `timezone: str` — valid IANA timezone name (for example `Asia/Kolkata` or `UTC`), resolvable by `zoneinfo.ZoneInfo`.
  - `status: AlarmStatus`.
  - `next_trigger_at: datetime` — timezone-aware datetime. Stores normalize it to UTC on save and return UTC-normalized values on load.
- `AlarmStatus` is a `StrEnum` with exact values:
  - `SCHEDULED = "scheduled"`
  - `RINGING = "ringing"`
  - `SNOOZED = "snoozed"`
  - `DISMISSED = "dismissed"`
  - `CANCELLED = "cancelled"`
- `ErrorCode` is a `StrEnum` with exact values:
  - `INVALID_TIME = "INVALID_TIME"`
  - `INVALID_TIMEZONE = "INVALID_TIMEZONE"`
  - `INVALID_ALARM = "INVALID_ALARM"`
  - `ALARM_NOT_FOUND = "ALARM_NOT_FOUND"`
  - `AMBIGUOUS_ALARM_ID = "AMBIGUOUS_ALARM_ID"`
  - `INVALID_ALARM_STATE = "INVALID_ALARM_STATE"`
  - `STORAGE_ERROR = "STORAGE_ERROR"`
- Protocols are defined in `types.py` with the exact method signatures in §5.1. `types.py` imports only the Python standard library and nothing else from `alrm`.

### 2.2 Error hierarchy (`errors.py`)

- `AppError` derives from `Exception`. Each concrete subclass sets class-level `code: ErrorCode` and `exit_code: int`; instances expose `message: str`, `code`, and `exit_code`, and `str(error) == message`.
- `errors.py` imports only the standard library and `ErrorCode` from `alrm.types`; it must not import `internal`, `service`, or `cli`.
- Public subclasses and their mappings are defined in §5.2.

### 2.3 Stores (`internal/store.py`)

- `InMemoryAlarmStore(initial: Sequence[Alarm] | None = None)` stores alarms in memory for deterministic tests. `initial=None` means an empty store.
- `JsonAlarmStore(path: Path | None = None)` persists the full alarm collection as a JSON document and exposes its resolved location as `path: Path`.
- Path resolution precedence for `JsonAlarmStore`:
  1. explicit `path` argument (expanded with `expanduser()`);
  2. non-empty `ALRM_STATE_FILE` environment variable (expanded with `expanduser()`);
  3. default `Path.home() / ".local" / "state" / "alrm" / "alarms.json"`.
- Both stores expose `lock()`, `load_all()`, and `save_all(alarms)` per §5.1 and enforce validation and storage invariants in §6.
- The persistent JSON schema is fixed at version `1` in §5.3. Missing state file means an empty collection. Corrupt or invalid state raises `StorageError` and is never silently overwritten.
- `JsonAlarmStore` uses an exclusive advisory lock on `<state>.lock` via `fcntl.flock` and atomic replacement (`tempfile` in the same directory + `os.replace`). `save_all` itself does not acquire the lock; callers performing read-modify-write must wrap the sequence in `with store.lock():`.
- Both stores validate input alarms and return copies; returned lists are new lists whose mutation does not affect stored state.

## 3. Non-Functional Requirements

- **Dependencies:** zero third-party runtime imports in `types.py`, `errors.py`, and `internal/store.py`.
- **Type safety:** public and private functions are fully annotated; `uv run mypy src tests` passes under `strict = true`.
- **Determinism:** store tests use fixed timezone-aware datetimes and temporary directories; no wall-clock dependence in PR 2.
- **Reliability:** state writes never truncate the existing file in place; failures preserve the previous file (if any) and leave no temporary files.
- **Platforms:** Python 3.11+ on macOS and Linux (POSIX `fcntl`); Windows locking is out of scope for v1.
- **Privacy / observability:** no network calls, telemetry, or stdout output from `types.py`, `errors.py`, or `internal/store.py`; failures are communicated only through typed exceptions with deterministic codes and messages.

## 4. Acceptance Criteria

- **AC-001.1:** Given valid field values, when constructing `Alarm`, then all fields are accessible and attribute reassignment raises `FrozenInstanceError`/`AttributeError` (frozen dataclass).
- **AC-001.2:** Given `AlarmStatus` and `ErrorCode`, then their member names and string values exactly match §2.1.
- **AC-001.3:** Given any concrete error class in §5.2, when instantiated with a message, then `error.code`, `error.exit_code`, `error.message`, and `str(error)` match §5.2.
- **AC-001.4:** Given an empty `InMemoryAlarmStore`, when `load_all()` is called, then it returns `[]` and repeated calls return distinct list objects.
- **AC-001.5:** Given valid alarms, when saved and loaded through either store, then the loaded alarms equal the canonical (UTC-normalized) saved alarms and mutating the returned list does not change the store.
- **AC-001.6:** Given an alarm whose `next_trigger_at` has a non-UTC offset (for example `+05:30`), when saved and loaded, then the loaded value represents the same instant in UTC (`tzinfo` offset zero).
- **AC-001.7:** Given an alarm with an invalid ID format, a blank/whitespace-only label, a label containing a newline or control character, an invalid IANA timezone, a naive `next_trigger_at`, or a non-`AlarmStatus` status, when passed to `save_all` or the `InMemoryAlarmStore` constructor, then `InvalidAlarmError` is raised and any previously stored state is unchanged.
- **AC-001.8:** Given a collection with duplicate alarm IDs, when passed to `save_all` or the `InMemoryAlarmStore` constructor, then `InvalidAlarmError` is raised and existing state is unchanged.
- **AC-001.9:** Given a held `InMemoryAlarmStore.lock()`, when another thread attempts to acquire the store lock, then it blocks until release; given a held `JsonAlarmStore.lock()`, then `<state>.lock` exists and a competing non-blocking `flock` from another process fails until release, after which it succeeds.
- **AC-001.10:** Given a `JsonAlarmStore` whose state file does not exist, when `load_all()` is called, then it returns `[]` and does not create the state file or its parent directory.
- **AC-001.11:** Given valid alarms, when `save_all()` succeeds, then parent directories are created if needed, the file is valid UTF-8 JSON matching §5.3, and no temporary files remain in the directory.
- **AC-001.12:** Given a persisted file written by one `JsonAlarmStore` instance, when loaded by a new instance pointed at the same path, then all alarms and statuses are preserved and `next_trigger_at` values are UTC ISO 8601 instants.
- **AC-001.13:** Given state file content that is invalid JSON, non-object root, missing or extra keys, `version` other than integer `1`, `alarms` not a list, a malformed record, a label containing newline/control characters, unknown status, invalid timezone, naive timestamp, or duplicate IDs, when `load_all()` is called, then `StorageError` is raised and the file is not modified.
- **AC-001.14:** Given an invalid alarm collection passed to `JsonAlarmStore.save_all`, then `InvalidAlarmError` is raised before the state file is created or modified; given an I/O failure during directory creation, temporary write, or replace, then `StorageError` is raised, any previous file remains intact, and temporary files are cleaned up.
- **AC-001.15:** Given no explicit path and `ALRM_STATE_FILE` unset/empty, `JsonAlarmStore().path` is `Path.home() / ".local" / "state" / "alrm" / "alarms.json"`; given a non-empty `ALRM_STATE_FILE`, that expanded path is used; given an explicit `path` argument, it overrides the environment variable.
- **AC-001.16:** Given lock acquisition fails (for example uncreatable/unwritable lock path), when `lock()` is entered, then `StorageError` is raised rather than leaking `OSError`.
- **AC-001.17:** Given the source tree, `tests/test_architecture.py` passes and confirms zero third-party imports and the approved layering; by construction and review, `types.py` imports only stdlib and `errors.py` imports only stdlib plus `alrm.types`.
- **AC-001.18:** Given any expected storage failure, then only `AppError` subclasses with codes from §5.2 escape public store methods; raw `OSError`, `JSONDecodeError`, `KeyError`, `ValueError`, or `UnicodeDecodeError` do not leak.

## 5. Input and Output Contracts

### 5.1 Public Python API

```python
# src/alrm/types.py
@dataclass(frozen=True)
class Alarm:
    id: str
    label: str | None
    timezone: str
    status: AlarmStatus
    next_trigger_at: datetime


class Clock(Protocol):
    def now(self) -> datetime: ...


class Sleeper(Protocol):
    def sleep(self, seconds: float) -> None: ...


class Notifier(Protocol):
    def notify(self, alarm: Alarm) -> None: ...


class AlarmStore(Protocol):
    def lock(self) -> AbstractContextManager[None]: ...
    def load_all(self) -> list[Alarm]: ...
    def save_all(self, alarms: Sequence[Alarm]) -> None: ...
```

- `Clock.now()` must return a timezone-aware datetime; callers needing UTC convert it. The protocol does not catch naive returns.
- `Sleeper.sleep()` receives a non-negative duration in seconds.
- `Notifier.notify()` delivers one alert; implementations may raise, and callers decide failure isolation.
- `AlarmStore.lock()` returns a context manager providing exclusive access for the duration of the `with` block. It is not re-entrant; callers must not nest acquisitions.

```python
# src/alrm/errors.py
class AppError(Exception):
    code: ClassVar[ErrorCode]
    exit_code: ClassVar[int]
    message: str

    def __init__(self, message: str) -> None: ...


# src/alrm/internal/store.py
class InMemoryAlarmStore:
    def __init__(self, initial: Sequence[Alarm] | None = None) -> None: ...


class JsonAlarmStore:
    def __init__(self, path: Path | None = None) -> None: ...
    @property
    def path(self) -> Path: ...
```

`JsonAlarmStore.path` is the resolved/expanded path (not necessarily absolute). `InMemoryAlarmStore` has no filesystem path. Both store classes implement the three `AlarmStore` methods with the §5.1 signatures.

### 5.2 Error codes and exit codes

| Error class | `code` | `exit_code` | Intended use |
|---|---|---|---|
| `InvalidTimeError` | `ErrorCode.INVALID_TIME` (`"INVALID_TIME"`) | `2` | Malformed absolute/relative time or duration (PR 3/4). |
| `InvalidTimezoneError` | `ErrorCode.INVALID_TIMEZONE` (`"INVALID_TIMEZONE"`) | `2` | Unknown or malformed IANA timezone (PR 2 validation, PR 3/4 input). |
| `InvalidAlarmError` | `ErrorCode.INVALID_ALARM` (`"INVALID_ALARM"`) | `2` | Invalid alarm fields or collection invariants such as duplicate IDs. |
| `AlarmNotFoundError` | `ErrorCode.ALARM_NOT_FOUND` (`"ALARM_NOT_FOUND"`) | `1` | Lookup/cancel/snooze/dismiss of an unknown ID (PR 3/4). |
| `AmbiguousAlarmIdError` | `ErrorCode.AMBIGUOUS_ALARM_ID` (`"AMBIGUOUS_ALARM_ID"`) | `1` | ID prefix matches multiple alarms (PR 3/4). |
| `InvalidAlarmStateError` | `ErrorCode.INVALID_ALARM_STATE` (`"INVALID_ALARM_STATE"`) | `1` | Disallowed state transition (PR 3/4). |
| `StorageError` | `ErrorCode.STORAGE_ERROR` (`"STORAGE_ERROR"`) | `3` | State file I/O, locking, JSON, schema, version, or persisted-data integrity failure. |

All concrete classes are direct subclasses of `AppError`. `AppError` is not instantiated directly by application code. Human-readable messages are non-empty strings; when wrapping OS/JSON errors, preserve the original exception as `__cause__` and include the affected path where helpful without stack traces.

### 5.3 JSON file schema (version 1)

```json
{
  "version": 1,
  "alarms": [
    {
      "id": "3f9a1c2b",
      "label": "Morning review",
      "timezone": "Asia/Kolkata",
      "status": "scheduled",
      "next_trigger_at": "2026-12-23T01:30:00+00:00"
    }
  ]
}
```

- File encoding is UTF-8; the top-level value is an object with exact keys `version` and `alarms` (no extra keys).
- `version` is the integer `1` (booleans are rejected).
- `alarms` is a JSON array (possibly empty); each element is an object with exact keys `id`, `label`, `timezone`, `status`, `next_trigger_at` (no extra keys).
- `label` is `null` or a string with at least one non-whitespace character and no newline/control characters (same `Cc` rule as §2.1).
- `status` is one of the lowercase `AlarmStatus` values from §2.1.
- `timezone` is a valid IANA name.
- `next_trigger_at` is an ISO 8601 string with an explicit timezone offset (for example `+00:00`, `Z`, or `+05:30`); loads accept any valid aware offset and normalize to UTC; saves always write a UTC ISO 8601 string with `+00:00` (fractional seconds permitted if present in the value).
- IDs are unique within `alarms` and match `^[0-9a-f]{8}$`.

### 5.4 Store behavior and file operations

- `load_all()` returns a new `list[Alarm]`; objects are canonical (UTC `next_trigger_at`). For `JsonAlarmStore`, a missing file returns `[]`; an existing file is fully parsed and validated.
- `save_all(alarms)` validates and canonicalizes the entire collection in memory first, then for `JsonAlarmStore`:
  1. creates parent directories if needed;
  2. creates a temporary file in the same directory;
  3. writes UTF-8 JSON + newline, flushes and closes the temporary file;
  4. replaces the target atomically with `os.replace`;
  5. on any failure, removes the temporary file if it exists and raises `StorageError`, leaving any previous file intact.
- `JsonAlarmStore.lock()` creates parent directories if needed, opens `<state>.lock` for append/update (creating it if absent), acquires `fcntl.flock(fd, LOCK_EX)`, yields, then releases the lock and closes the file in `finally`. Failures acquiring the lock raise `StorageError`.
- `load_all()` and `save_all()` neither acquire nor release the advisory lock; the caller owns the lock scope. `save_all` is atomic on its own, while read-modify-write correctness across processes requires `with store.lock(): ...`.
- In-memory locking uses a `threading.Lock` (non-reentrant). In-memory state is copied on read/write so callers cannot mutate stored lists; `Alarm` instances are immutable.

## 6. State Transitions and Invariants

- The store does **not** enforce alarm state-machine transitions; those belong to the service/writer in PR 3/4. It persists and returns any valid `AlarmStatus`, including terminal states.
- DTO invariants enforced by store validation: ID format, label non-blank and free of newline/control characters when present, valid IANA timezone, `AlarmStatus` instance, timezone-aware `next_trigger_at`; duplicate IDs rejected per collection.
- Canonicalization invariant: persisted/served `next_trigger_at` values are UTC-normalized; fractional seconds and any source offset are preserved as the same instant.
- Immutability invariant: `Alarm` is frozen; store returns fresh lists; modifying a returned list never mutates stored state.
- Persistence invariants: file content is always a complete version-1 JSON document or absent; corrupt/unsupported content is never overwritten silently; lock file is distinct from the state file and stable across atomic replacement; no temporary files remain after success or failure.
- Error invariant: expected IO/JSON/schema problems are translated to `StorageError`; invalid input objects to `InvalidAlarmError`. No raw low-level exception escapes a public store method.

## 7. Edge Cases and Failure Scenarios

| Scenario | Expected behavior |
|---|---|
| Missing state file | `load_all()` returns `[]`; does not create file or parent dirs. |
| Empty or whitespace-only state file | Invalid JSON → `StorageError`; file unchanged. |
| Root JSON is a list/string/null | Invalid schema → `StorageError`. |
| Missing or extra top-level/record keys | `StorageError`. |
| `version` is `2`, `"1"`, `true`, or missing | `StorageError`. |
| `alarms` is not a list | `StorageError`. |
| Record status not one of the five lowercase values | `StorageError`. |
| Invalid IANA timezone string in file | `StorageError`. |
| Naive or unparsable `next_trigger_at` | `StorageError`. |
| Duplicate IDs in file | `StorageError`. |
| Duplicate IDs passed to `save_all`/constructor | `InvalidAlarmError`; existing store/file unchanged. |
| ID not 8 lowercase hex characters | `InvalidAlarmError` on write; `StorageError` on load. |
| Label empty/whitespace-only or containing newline/control characters | `InvalidAlarmError` on write; `StorageError` on load. |
| Non-UTC aware timestamp on write | Accepted; persisted and returned as the same UTC instant. |
| State path parent missing on `save_all`/`lock` | Created (`parents=True, exist_ok=True`); permission failure → `StorageError`. |
| Unwritable directory / replace failure | `StorageError`; previous file intact; temp cleaned up. |
| Lock file path cannot be opened | `StorageError`. |
| Concurrent read-modify-write | Correctness requires caller-held `lock()`; atomic replace prevents partial reads. |
| `ALRM_STATE_FILE=""` | Treated as unset; default path used. |
| `ALRM_STATE_FILE="~/alarms.json"` | `~` expanded via `expanduser()`. |
| Explicit `path` plus `ALRM_STATE_FILE` set | Explicit path wins. |

## 8. Testing Requirements

Tests live in `tests/test_store.py` and follow Given/When/Then naming with complete type annotations. Required coverage:

- **Types/errors:** enum values, frozen `Alarm`, consultation of all concrete `AppError` subclasses (`code`, `exit_code`, `message`).
- **InMemory store:** empty load, save/load round-trip, UTC normalization, fresh-list copy, invalid-field rejection, duplicate IDs, prior state unchanged on failed save, lock exclusion across threads.
- **Json store success:** missing file, parent directory creation, exact schema and UTC serialization, reload with a new instance, explicit path precedence, `ALRM_STATE_FILE` override/default resolution, no leftover temp files.
- **Json store failures:** parameterized invalid JSON/schema/version/status/timezone/timestamp/duplicate cases raise `StorageError` and leave bytes unchanged; write/lock I/O failures raise `StorageError` with cleanup (use `tmp_path` permissions or controlled failure points; no fake assertions).
- **Locking:** file-based lock is exclusive and released (a subprocess non-blocking `flock` probe fails while held and succeeds after release); lock file named `<state>.lock`.
- **Architecture/quality:** `uv run pytest -v` includes `tests/test_architecture.py`; `uv run ruff format --check .`, `uv run ruff check .`, and `uv run mypy src tests` pass.

Manual verification to record in PR 2: a short `uv run python -c` script exercising `JsonAlarmStore` round-trip in a temporary path, plus the exact gate commands above.

## 9. Observability Requirements

- PR 2 adds no CLI output, logging backend, telemetry, or network calls.
- Failure observability is through `AppError` codes and messages defined in §5.2; `StorageError` messages identify the operation/path (for example "failed to read state file ...") without printing stack traces or sensitive environment data.
- Store modules must not write to stdout or stderr.

## 10. Explicit Scope and Non-Goals

**In scope for PR 2:** files and tests listed in §11, plus the `docs/architecture.md` import clarification and post-implementation `docs/traceability.md` update.

**Not in scope:** ID generation, time parsing/rollover/DST logic, service/reader/writer behavior, CLI, watch loop, notifiers/hooks, state migrations beyond rejecting unknown versions, encryption, file compression, Windows locking, background daemons, or additional dependencies.

## 11. Traceability and Approval

| Requirement | Acceptance criteria | Planned modules | Planned tests | PR |
|---|---|---|---|---|
| `FR-1`–`FR-6` (shared foundation: DTOs, errors, persistence) | `AC-001.1`–`AC-001.18` | `src/alrm/types.py`, `src/alrm/errors.py`, `src/alrm/internal/store.py` | `tests/test_store.py`, `tests/test_architecture.py`, `tests/test_smoke.py` | PR 2 |

Post-implementation requirements: update `docs/traceability.md` with exact test names/status, add a concise PR delivery report, and re-run all quality gates.

**Approval:** Implementation must not begin until the human reviewer changes this spec's Status to `Approved` (or explicitly approves it in review). If implementation reveals an ambiguity or infeasibility, stop and request a spec amendment rather than redefining behavior silently.
