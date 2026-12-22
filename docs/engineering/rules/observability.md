# Observability Rules

**Loading:** Conditional — load when changing CLI output, JSON schemas, watch events, exit codes, or long-running loop behavior.  
**Enforcement:** Review-enforced; CLI tests verify output envelopes and exit codes.

## Scope

`alrm` is a local CLI with no telemetry, metrics backend, or network calls. Observability means deterministic, inspectable behavior for users and scripts.

## Output Contracts

- Keep stdout for successful command output and JSON envelopes; write human diagnostics and errors to stderr.
- With `--json`, every command emits one valid JSON document on success and one structured error envelope on failure: `{"error": {"code": "<ErrorCode>", "message": "<message>"}}`.
- With `watch --json`, emit JSON Lines (one JSON object per event/line) so streams can be consumed incrementally.
- Field names, event types, and exit codes are public contracts; define them in the relevant `SPEC-NNN` before implementation and never change them silently.
- Human-readable tables/banners should remain concise and stable enough for manual verification.

## Watch Loop Behavior

- Emit a firing event once per ringing episode; do not spam duplicate alerts on every poll tick.
- Report notifier/hook failures clearly without crashing or losing alarm state.
- Handle `SIGINT`/`SIGTERM` with a clean exit; do not leave partial state writes.
- Do not print debug traces or raw stack traces to users.

## What Not to Do

- No analytics, crash reporting, update checks, or outbound requests.
- No logging of full environment contents or user home paths unless needed in an error message.
- No unstructured JSON pretty-printing mixed with machine-readable mode output.

## Testing

- Assert exact JSON keys and exit codes for success and error paths.
- Assert `watch --json` emits parseable JSONL events and no duplicate firing events.
- Assert clean shutdown behavior under simulated interrupt.
