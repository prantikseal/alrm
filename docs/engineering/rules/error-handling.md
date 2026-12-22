# Error Handling Rules

**Loading:** Conditional — load when adding domain errors, CLI error output, exit codes, or storage/IO failure handling.  
**Enforcement:** Review-enforced; type checking covers signatures but not error semantics.

## Domain Errors

- All expected domain and storage failures derive from `AppError` in `src/alrm/errors.py`.
- Each `AppError` carries a stable internal `code` (from `ErrorCode`), a process `exit_code`, and a user-facing `message`.
- Use specific subclasses (`InvalidTimeError`, `InvalidTimezoneError`, `InvalidAlarmError`, `AlarmNotFoundError`, `AmbiguousAlarmIdError`, `InvalidAlarmStateError`, `StorageError`) rather than generic exceptions.
- Do not raise `ValueError` or `KeyError` across module boundaries as expected user errors; convert them at the boundary where they originate.
- Never swallow exceptions silently. If an operation is best-effort (such as an OS notification), report the failure without corrupting state or crashing the watch loop.

## CLI Boundary

- `cli/handlers.py` catches `AppError`, maps it to `exit_code`, and formats output. `service` and `internal` never print or call `sys.exit`.
- Human mode writes a concise diagnostic to stderr and exits non-zero.
- With `--json`, emit a structured envelope: `{"error": {"code": "<ErrorCode>", "message": "<message>"}}` with a non-zero exit code.
- Argument parsing errors handled by argparse may use argparse's usage exit behavior; all domain failures use `AppError` codes defined in the relevant spec.

## Message Quality

- Messages state what went wrong and what the user can do next, without exposing stack traces or internal implementation paths.
- Keep error codes stable; changing a public code is a contract change and requires a spec update.

## Testing

- Assert the specific error subclass and `code` for every documented failure path.
- Test that corrupted or unreadable state raises `StorageError` and is not silently replaced.
- Test CLI JSON error envelopes and non-zero exit codes.
