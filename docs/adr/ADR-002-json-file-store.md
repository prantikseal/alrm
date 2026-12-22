# ADR-002: Protocol-Backed JSON File Store with Locking and Atomic Replace

- **Status:** Proposed (accept on PR 1 merge)
- **Date:** 2026-12-22
- **Deciders:** Prantik Kumar Seal (project owner)
- **Related references:** FR-1–FR-6, SPEC-001, SPEC-002, SPEC-003, `src/alrm/types.py` (`AlarmStore`), `src/alrm/internal/store.py`, PR 2

## Context

`alrm` is invoked from multiple terminal commands and from a foreground `watch` loop, so alarms must persist between process invocations. The assignment explicitly forbids a database. The tool also needs fast deterministic tests and a clean seam if persistence changes later. Multiple processes may read and modify the same state file concurrently, and the machine may lose power mid-write.

## Problem

How should alarm state be persisted across CLI invocations without a database while avoiding lost updates and corrupted files?

## Considered Alternatives

### Alternative 1: SQLite database

- Summary: Use Python's built-in `sqlite3` module for ACID storage and transactions.
- Pros: Strong transactional guarantees, mature locking.
- Cons: Violates the explicit "no database" product constraint; heavier conceptual model for a small single-user alarm list; encourages SQL schema migrations out of scope for v1.

### Alternative 2: In-memory store only

- Summary: Keep alarms in a Python object for the lifetime of one process.
- Pros: Simplest possible implementation and tests.
- Cons: State disappears between `alrm set` and `alrm watch`; does not satisfy a usable CLI alarm tool.

### Alternative 3: Plain JSON file without locking or atomic writes

- Summary: Read JSON, modify, and overwrite `alarms.json` in place.
- Pros: Simple; human-readable state.
- Cons: Concurrent `set` and `watch` processes can lose updates; a crash during write can truncate the file; corrupted state can be silently overwritten.

### Alternative 4: Protocol-backed JSON file store with lock file and atomic replace (chosen)

- Summary: `AlarmStore` protocol with `InMemoryAlarmStore` for tests and `JsonAlarmStore` for production; `JsonAlarmStore` uses `fcntl.flock` on a sibling lock file, writes to a temp file in the same directory, then calls `os.replace`, and validates the schema on load.
- Pros: Satisfies no-database constraint; human-readable JSON; cross-process consistency without new dependencies; atomic replacement prevents truncated files; protocol keeps service storage-agnostic.
- Cons: POSIX-only locking in v1; JSON file is not transactional across unrelated operations beyond the lock scope; needs careful schema validation and tests.

## Decision

Adopt Alternative 4 with these rules:

- `AlarmStore` protocol is defined in `types.py`; the service depends on it, not on concrete storage.
- `InMemoryAlarmStore` is used in unit tests and any ephemeral mode required by specs.
- `JsonAlarmStore` is the CLI's persisted store. Default path: `~/.local/state/alrm/alarms.json`; override via `ALRM_STATE_FILE` environment variable or `--store` CLI option as finalized in `SPEC-001`/`SPEC-002`.
- Read-modify-write operations acquire an exclusive advisory lock via `fcntl.flock` on a sibling `<state>.lock` file for the duration of the read-modify-write, so replacing the data file does not change the locked inode.
- Writes go to a temporary file created in the same directory as the state file, are flushed, and replace the target via `os.replace`. Temporary files are cleaned up on failure.
- Loads parse JSON and validate the documented schema. Corrupt, unreadable, or invalid-schema state raises `StorageError` and is never silently overwritten.
- `watch` reloads state on every poll tick so changes from other terminal processes are observed without restart.
- The JSON schema and migration/versioning field are fixed by `SPEC-001` before PR 2 implementation.
- v1 supports macOS and Linux only; Windows file locking is a documented non-goal.

## Consequences

- **Positive:** Persistent cross-terminal state with zero external dependencies; atomic writes and locking address the main corruption/race failure modes; storage can be swapped behind the protocol without changing `service.py`.
- **Negative / trade-offs:** POSIX-only; advisory locking requires all writers to cooperate through `JsonAlarmStore`; JSON read/validate on each poll tick is negligible for small alarm counts but not designed for large scale.
- **Invariants created:** No in-place truncating writes; corrupt state produces `StorageError`; lock acquisition precedes read-modify-write; store never imports CLI or service logic.
- **Deferred / follow-up:** JSON schema versioning details and optional file-format migrations are defined in `SPEC-001`; background daemon storage is out of scope.

## Related Specifications and Implementation

- Requirements: FR-1 through FR-6
- Specifications: SPEC-001 (store schema and errors), SPEC-003 (watch reload)
- Modules: `src/alrm/types.py`, `src/alrm/internal/store.py`, `src/alrm/internal/reader.py`, `src/alrm/internal/writer.py`
- Tests: `tests/test_store.py`, `tests/test_watch.py`
