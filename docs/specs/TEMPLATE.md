# SPEC-NNN: <Feature or Layer Name>

> **Status:** Draft | Approved | Implemented  
> **Author:** <name>  
> **Reviewer / Approver:** <name>  
> **Approval date:** YYYY-MM-DD (required before implementation begins)  
> **Related requirements:** `FR-N`  
> **Related ADRs:** `ADR-NNN`  
> **Target PR(s):** PR N (`<branch>`)

## 1. Scope and Purpose

Describe the single feature/layer this specification defines, why it exists, and which PR(s) it governs. State explicitly what this spec does **not** cover.

## 2. Functional Requirements

List concrete behaviors as bullets or sub-sections, each traced to `FR-*` in `docs/prd.md`. Specify exact names, command syntax, defaults, sorting rules, and state transitions rather than paraphrasing the PRD.

## 3. Non-Functional Requirements

State measurable or checkable constraints, for example:

- zero third-party runtime dependencies;
- atomic state writes and cross-process locking;
- deterministic behavior under injected `Clock`/`Sleeper`;
- response/polling expectations and supported platforms (macOS/Linux, Python 3.11+);
- no network calls or telemetry.

## 4. Acceptance Criteria

Number every criterion as `AC-NNN.1`, `AC-NNN.2`, etc. Each must be verifiable and phrased as a Given/When/Then outcome, for example:

- `AC-NNN.1`: Given ..., when ..., then ...
- `AC-NNN.2`: Given ..., when ..., then ...

Every criterion must map to at least one automated test (or explain why only manual verification is possible, with exact steps).

## 5. Input and Output Contracts

Document the public contract precisely:

- **Python API:** module, class/function signatures, parameter types, return types, raised `AppError` subclasses.
- **CLI syntax:** subcommands, positional arguments, options, defaults, validation rules.
- **Human output:** stable layout or key labels where tests/verification depend on it.
- **JSON schemas:** exact field names, types, and example objects for success and error responses.
- **Error codes and exit codes:** table mapping each failure condition to `ErrorCode`, human message intent, and process exit code.

## 6. State Transitions and Invariants

- List states and allowed transitions (`SCHEDULED`, `RINGING`, `SNOOZED`, `DISMISSED`, `CANCELLED`, or layer-specific states).
- Define invariants: timezone-aware datetimes only, unique IDs, terminal states immutable, ringing fires once per episode, state persisted before success is reported, etc.
- Specify behavior on invalid transitions with the exact error class/code.

## 7. Edge Cases and Failure Scenarios

Cover at minimum, where applicable:

- day rollover for absolute times;
- IANA timezone validation and DST spring-forward gaps / fall-back `fold=0`;
- malformed or non-positive relative durations and snooze minutes;
- empty/whitespace labels;
- short-ID prefix not found and ambiguous prefix;
- missing, unreadable, corrupted, or invalid-schema state file;
- lock contention and atomic write failure;
- overdue alarm after sleep/delay;
- cancellation/snooze from another process while `watch` runs;
- `SIGINT`/`SIGTERM` cleanup;
- missing/failing OS notifier or `--exec` hook, invalid `shlex` input;
- empty list and persistence round-trip.

## 8. Testing Requirements

- **Unit tests:** required scenarios, fake `Clock`/`Sleeper` behavior, exact Given/When/Then names where useful.
- **Store tests:** round-trip, schema validation, atomic write, concurrent access assumptions.
- **CLI tests:** stdout/stderr, `--json` envelopes, exit codes, human output.
- **Watch tests:** due firing, no duplicate alerts, overdue recovery, live reload, signal shutdown, notifier failure isolation.
- **Architecture check:** confirm no boundary or dependency violation.
- **Manual verification:** exact commands to run and expected observable output.

## 9. Observability Requirements

Describe CLI-scoped observability:

- deterministic `ErrorCode` values and exit codes;
- stdout vs stderr separation;
- exact `--json` success/error envelope and `watch --json` JSONL event shapes;
- diagnostics for notifier/hook failures;
- no telemetry, analytics, or outbound network calls.

## 10. Explicit Scope and Non-Goals

List what is included in this spec and what is deliberately deferred to a later PR or v2, so implementation does not expand beyond approved requirements.

## 11. Traceability and Approval

| Requirement | Acceptance criteria | Planned modules | Planned tests | PR |
|---|---|---|---|---|
| `FR-N` | `AC-NNN.1`, ... | | | |

**Approval:** Implementation must not begin until the human reviewer changes Status to `Approved` (or explicitly approves the spec in review).
