# `alrm` Product Requirements Document

> **Status:** Draft for PR 1 review  
> **Owner:** Prantik Kumar Seal  
> **Related documents:** [Architecture](architecture.md) · [Engineering Plan](plan.md) · [Traceability](traceability.md)  
> **Specifications:** `SPEC-001` (domain and store), `SPEC-002` (scheduling and CLI), `SPEC-003` (watch and notifications) — authored incrementally before their implementation PRs.

---

## 1. Introduction

`alrm` is a dependency-free Python CLI alarm clock for terminal-first workflows. It lets a developer schedule an alarm, list active timers, cancel or snooze them, and run a foreground watch loop that rings when an alarm is due.

There is no web UI, no React app, and no database. State is stored as a single JSON file behind a storage protocol so that the domain service is unaware of persistence details. The product exists to reduce the context-switching cost of leaving the terminal to use a phone or desktop clock, while remaining scriptable through JSON output and predictable exit codes.

## 2. Objectives

- **Objective 1 — Fast, local scheduling:** Set, list, cancel, snooze, and dismiss alarms from one CLI without runtime dependencies.
- **Objective 2 — Time correctness:** Handle next-day rollover, IANA time zones, DST transitions, and overdue alarms without silently skipping them.
- **Objective 3 — Scriptable and observable:** Provide deterministic error codes, stable `--json` envelopes, and a foreground `watch` loop with optional notification hooks.
- **Objective 4 — Reviewable engineering:** Ship through small, reviewed PRs backed by approved specifications, ADRs, and CI-enforced architecture checks.

### Success Indicators (local, privacy-preserving)

Because `alrm` has no telemetry or network calls, success is measured through repository and release evidence:

- 100% of documented v1 CLI flows have automated tests and recorded manual verification in their PR.
- Zero third-party runtime dependencies (verified by `tests/test_architecture.py`).
- Scheduling and watch logic are deterministic under injected `Clock` and `Sleeper` test doubles.
- A new user can install the tool and set a first alarm in under 30 seconds once `README.md` ships.

## 3. Assumptions

- **User behavior:** Users are comfortable in a terminal and may keep `alrm watch` running in one terminal while issuing `alrm` commands in another.
- **Technical infrastructure:** Python 3.11+ on macOS or Linux (POSIX file locking via `fcntl`); `uv` is the development and packaging tool.
- **System dependencies:** Only the Python standard library at runtime; `zoneinfo` requires the system/OS tz database.
- **Platform requirements:** Foreground process only. There is no background daemon or login item.
- **User understanding:** Users understand that alarms only ring while `alrm watch` is running.
- **Technical capabilities:** Terminal bell (`\a`) is the baseline audible/visible alert; OS desktop notifications and user-supplied hooks are optional adapters.

## 4. Persona

- **Persona 1 — Terminal-first developer (Key Persona):** Works in a terminal for long stretches, wants a quick timebox or reminder without switching devices, and values keyboard-only flows.
- **Persona 2 — Multi-timezone / remote developer:** Schedules reminders for a specific IANA timezone and expects rollover and DST behaviour to be correct.
- **Persona 3 — Automation user:** Consumes `--json` output and exit codes from scripts or editor tasks.

## 5. Use Cases

### Scenario 1 — Setting a time that already passed today

- **Persona:** Terminal-first developer
- **Context:** It is 10:36 locally and the user wants an alarm at 07:00 tomorrow.
- **Steps:** Run `alrm set 07:00 --label "Morning review"`.
- **Expected Outcome:** The alarm is scheduled for 07:00 the next day in the user's local timezone and its ID and trigger time are printed.

### Scenario 2 — Snoozing from a second terminal

- **Persona:** Terminal-first developer
- **Context:** An alarm is ringing in a `watch` terminal while another terminal is open.
- **Steps:** Run `alrm snooze <id>` in the second terminal.
- **Expected Outcome:** The alarm becomes `SNOOZED` with a trigger of now + 5 minutes (or `--minutes N`), and the running `watch` loop reloads state and respects the new trigger.

### Scenario 3 — Cancelling a scheduled alarm before it rings

- **Persona:** Automation user
- **Context:** A script scheduled an alarm with `--json` and later needs to cancel it with a short ID prefix.
- **Steps:** Run `alrm cancel <prefix> --json`.
- **Expected Outcome:** The matching alarm becomes `CANCELLED`, a structured JSON response is returned, and an ambiguous prefix fails with a distinct error code.

### Scenario 4 — Catching up after a laptop sleep

- **Persona:** Multi-timezone / remote developer
- **Context:** The machine sleeps through an alarm's trigger time and `watch` resumes later.
- **Steps:** `alrm watch` resumes polling.
- **Expected Outcome:** The overdue alarm still fires because due-ness is `now >= trigger_at`, not exact-second equality.

## 6. Functional Requirements

### FR-1: Schedule an alarm (`alrm set`)

- **Description:** Create a scheduled alarm from an absolute wall-clock time or a relative duration.
- **User Flow:** Run `alrm set <time>` with optional label and timezone; receive the created alarm ID and next trigger time.
- **Options and Sub-features:**
  - Accept `HH:MM` or `HH:MM:SS` in 24-hour local time for the selected timezone.
  - Accept relative durations such as `+15m`, `+1h30m`, and `+45s`.
  - `--label TEXT`: optional human-readable label; empty or whitespace-only labels are rejected when supplied.
  - `--tz IANA`: optional IANA timezone such as `Asia/Kolkata`; defaults to the system local timezone.
  - Rollover: an absolute time that is not in the future today schedules for the next day in that timezone.
  - `--json`: emit a structured representation of the created alarm.
- **Acceptance Criteria:**
  - AC-FR-1.1: Given an absolute time earlier than now, when setting it, then the next trigger is that time on the next calendar day in the alarm's timezone.
  - AC-FR-1.2: Given a relative duration like `+1h30m`, when setting it, then the next trigger is now plus that duration.
  - AC-FR-1.3: Given malformed time text, an invalid timezone, a non-positive relative duration, or an empty `--label`, when setting an alarm, then a typed `AppError` is raised and the CLI exits non-zero.
  - AC-FR-1.4: Given `--json`, when setting succeeds or fails, then output is a valid JSON success or error envelope.
  - AC-FR-1.5: Given DST spring-forward or fall-back in the selected timezone, when resolving a wall-clock time, then the documented DST rule from `SPEC-002` is applied and tested.
- **Technical Considerations:** All instants are timezone-aware; naive datetimes are rejected internally. Time is obtained through the injected `Clock` protocol. Parsing and rollover live in `internal/util.py`.

### FR-2: List alarms (`alrm list`)

- **Description:** Show alarms ordered by next trigger time.
- **User Flow:** Run `alrm list`; by default show active alarms (`SCHEDULED`, `SNOOZED`, `RINGING`). Use `--all` to include terminal alarms (`CANCELLED`, `DISMISSED`).
- **Options and Sub-features:**
  - Sorting ascending by next trigger time.
  - `--all`: include cancelled and dismissed alarms.
  - `--json`: emit a JSON array of alarm objects.
- **Acceptance Criteria:**
  - AC-FR-2.1: Given alarms in several states, when listing without `--all`, then only active states are returned in ascending trigger order.
  - AC-FR-2.2: Given `--all`, when listing, then terminal alarms are included.
  - AC-FR-2.3: Given no alarms, when listing in human or JSON mode, then the command succeeds with an empty result.
- **Technical Considerations:** Read-only path goes through `internal/reader.py`; CLI formatting is a thin presenter.

### FR-3: Cancel an alarm (`alrm cancel <id>`)

- **Description:** Cancel an active alarm using its full ID or an unambiguous prefix.
- **User Flow:** Run `alrm cancel <id>`; receive confirmation of the `CANCELLED` state.
- **Options and Sub-features:**
  - Unique short-ID prefix matching.
  - `--json`: structured alarm response or error envelope.
- **Acceptance Criteria:**
  - AC-FR-3.1: Given an active alarm and a unique ID prefix, when cancelling, then its status becomes `CANCELLED`.
  - AC-FR-3.2: Given an unknown ID, when cancelling, then `AlarmNotFoundError` is raised.
  - AC-FR-3.3: Given a prefix matching multiple alarms, when cancelling, then `AmbiguousAlarmIdError` is raised.
  - AC-FR-3.4: Given an already terminal alarm, when cancelling, then `InvalidAlarmStateError` is raised.
- **Technical Considerations:** Resolved inside the service/writer without exposing store internals to the CLI.

### FR-4: Snooze an alarm (`alrm snooze <id>`)

- **Description:** Move a ringing or scheduled alarm to a future trigger from now.
- **User Flow:** Run `alrm snooze <id> [--minutes N]`; the alarm becomes `SNOOZED` with a new trigger of now + N minutes.
- **Options and Sub-features:**
  - Default snooze duration is 5 minutes.
  - `--minutes N`: positive integer minutes.
  - `--json`: structured alarm response or error envelope.
- **Acceptance Criteria:**
  - AC-FR-4.1: Given a ringing or scheduled alarm, when snoozing with default options, then status is `SNOOZED` and next trigger is now + 5 minutes.
  - AC-FR-4.2: Given `--minutes 15`, when snoozing, then next trigger is now + 15 minutes.
  - AC-FR-4.3: Given zero, negative, or non-integer minutes, or a terminal alarm, when snoozing, then a typed `AppError` is raised.
- **Technical Considerations:** New trigger computed from the injected `Clock`, not the previous trigger time.

### FR-5: Dismiss an alarm (`alrm dismiss <id>`)

- **Description:** Dismiss a ringing or snoozed alarm.
- **User Flow:** Run `alrm dismiss <id>`; the alarm becomes `DISMISSED`.
- **Options and Sub-features:**
  - Full ID or unambiguous prefix.
  - `--json`: structured alarm response or error envelope.
- **Acceptance Criteria:**
  - AC-FR-5.1: Given a ringing or snoozed alarm, when dismissing, then its status becomes `DISMISSED`.
  - AC-FR-5.2: Given a scheduled, cancelled, or already dismissed alarm, when dismissing, then `InvalidAlarmStateError` is raised.
  - AC-FR-5.3: Given an unknown or ambiguous ID, when dismissing, then the corresponding ID error is raised.
- **Technical Considerations:** Dismiss is an explicit user action; `watch` never auto-dismisses an alarm.

### FR-6: Watch for due alarms (`alrm watch`)

- **Description:** Run a foreground loop that transitions due alarms to `RINGING` and alerts the user.
- **User Flow:** Run `alrm watch`; the process polls the store, fires overdue alarms, and exits cleanly on `Ctrl+C` / `SIGTERM`.
- **Options and Sub-features:**
  - `--interval S`: polling interval; must be positive (default finalized in `SPEC-003`).
  - Terminal bell by default; `--notify` opts into OS desktop notification.
  - `--exec CMD`: optional hook executed when an alarm fires.
  - `--once`: evaluate due alarms once and exit.
  - `--json`: emit structured JSON Lines event records.
  - Reload persisted state every poll tick so changes from other terminals take effect without restart.
- **Acceptance Criteria:**
  - AC-FR-6.1: Given an alarm whose trigger is at or before now, when `watch` polls, then the alarm transitions to `RINGING` and an alert event is emitted once per ringing episode.
  - AC-FR-6.2: Given an overdue alarm after a sleep/delay, when `watch` resumes, then the alarm fires rather than being skipped.
  - AC-FR-6.3: Given another terminal cancels or snoozes a ringing/scheduled alarm, when the next poll occurs, then `watch` reflects the updated state without firing stale alarms.
  - AC-FR-6.4: Given `SIGINT` or `SIGTERM`, when `watch` is running, then it stops promptly with a clean exit and without corrupting state.
  - AC-FR-6.5: Given `--exec CMD` or `--notify`, when an alarm fires, then subprocess invocation uses argv with `shell=False` and a failing notifier/hook does not crash the watch loop or corrupt alarm state.
  - AC-FR-6.6: Given `--once`, when no alarm is due, then `watch` completes successfully after one evaluation.
- **Technical Considerations:** Loop timing uses injected `Sleeper` and `Clock`; state transitions are persisted via the writer with file locking; subprocess boundaries follow `ADR-004`.

## 7. Non-Functional Requirements

- **Dependencies:** Zero third-party runtime dependencies; dev tooling is limited to `pytest`, `ruff`, and `mypy`.
- **Type safety:** `mypy --strict` passes on `src` and `tests`.
- **Reliability:** State writes are atomic and lock-protected; a crash mid-write must not leave a truncated JSON file.
- **Portability:** macOS and Linux (POSIX); `zoneinfo` timezone data must be available from the OS or `tzdata` package.
- **Performance:** CLI commands complete without network calls; polling interval responsiveness is bounded by `--interval`.
- **Privacy:** No analytics, telemetry, or outbound network requests.

## 8. Scope and Non-Goals

### In scope for v1

- CLI commands `set`, `list`, `cancel`, `snooze`, `dismiss`, and `watch` with the options above.
- JSON output mode across commands and structured error envelopes.
- JSON file persistence with atomic writes and cross-process locking.
- Terminal bell, optional OS notification, and optional `--exec` hook.

### Explicit non-goals (deferred)

- **No database:** Persistence stays behind the `AlarmStore` protocol.
- **No web UI, React, or HTTP server.**
- **No background OS daemon** (`launchd` / `systemd`) — users run `alrm watch` in the foreground; missed alarms while no watch process runs are reported honestly as a v1 limitation.
- **No recurring weekday schedules** (`--days mon,wed,fri`).
- **No bundled audio playback backend.**
- **No cloud sync, accounts, or multi-user state.**
- **No Windows-specific locking implementation in v1.**
