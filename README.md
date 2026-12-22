# alrm

[![CI](https://github.com/prantikseal/alrm/actions/workflows/ci.yml/badge.svg)](https://github.com/prantikseal/alrm/actions/workflows/ci.yml)

A dependency-free Python CLI alarm clock for terminal-first workflows. Schedule alarms by wall-clock time or relative duration, list and manage them from any terminal, and run a foreground `watch` loop that rings when they are due. JSON output and deterministic exit codes make it scriptable.

## Features

- **Zero third-party runtime dependencies** — Python 3.11+ standard library only.
- **Time that behaves sensibly** — `HH:MM` / `HH:MM:SS` or relative `+1h30m` / `+45s`; next-day rollover; IANA time zones; documented DST handling.
- **Cross-terminal state without a database** — versioned JSON file with advisory locking and atomic replacement.
- **Scriptable** — `--json` success/error envelopes, stable error codes, JSON Lines events for `watch`.
- **Foreground watch** — configurable poll interval, overdue recovery, live reload from other terminals, clean `Ctrl+C`/SIGTERM exit.
- **Optional alerts** — terminal bell by default, OS desktop notifications (`--notify`), or a user hook (`--exec`) executed without a shell.
- **Engineering system** — approved feature specs, ADRs, traceability matrix, AST-enforced architecture boundaries, and CI quality gates.

## Requirements

- Python **3.11 or newer**
- macOS or Linux (POSIX `fcntl` locking; `zoneinfo` uses the OS tz database)
- No web UI, no React, and no database

## Installation

Install the CLI as an isolated tool from a local checkout:

```sh
git clone https://github.com/prantikseal/alrm.git
cd alrm
uv tool install .
alrm --help
```

Or run it from a development checkout without installing:

```sh
uv sync --locked
uv run alrm --help
```

## Quick Start

```sh
# Schedule an alarm for 07:00 tomorrow if it is already past 07:00 today
alrm set 07:00 --label "Morning review" --tz Asia/Kolkata

# Schedule relative to now
alrm set +1h30m --label "Deep work"

# List active alarms in a table
alrm list

# JSON output (single document)
alrm list --json

# Cancel using an unambiguous ID prefix
alrm cancel 3f9a

# Snooze a ringing or scheduled alarm (default 5 minutes)
alrm snooze 3f9a1c2b --minutes 15

# Dismiss a ringing or snoozed alarm
alrm dismiss 3f9a1c2b
```

Watch for due alarms in one terminal while managing them from another:

```sh
alrm watch
alrm watch --once --json
alrm watch --interval 0.5 --notify --exec "say 'alarm fired'"
```

`alrm watch` stays in the foreground. Alarms ring only while a watch process is running; background daemons are an explicit v1 non-goal.

## Command Reference

Global option: `--store PATH` (before the subcommand) overrides the state file location.

| Command | Options | Description |
|---|---|---|
| `alrm set TIME` | `--label TEXT`, `--tz IANA`, `--json` | Schedule an alarm. `TIME` is `H:MM`, `HH:MM`, `H:MM:SS`, `HH:MM:SS`, or `+1h30m` / `+15m` / `+45s`. |
| `alrm list` | `--all`, `--json` | List active alarms (`scheduled`, `snoozed`, `ringing`) sorted by next trigger; `--all` includes `cancelled` and `dismissed`. |
| `alrm cancel ID` | `--json` | Cancel an active alarm (`scheduled`, `ringing`, `snoozed`). |
| `alrm snooze ID` | `--minutes N`, `--json` | Snooze a `scheduled` or `ringing` alarm from now (default `5` minutes, positive integer). |
| `alrm dismiss ID` | `--json` | Dismiss a `ringing` or `snoozed` alarm. |
| `alrm watch` | `--interval S`, `--notify`, `--exec CMD`, `--once`, `--json` | Foreground poll loop (`--interval` default `1.0`s). |

`ID` accepts a full 8-character alarm ID or any unique prefix. Unknown IDs raise `ALARM_NOT_FOUND`; ambiguous prefixes raise `AMBIGUOUS_ALARM_ID`.

### Time and Timezone Rules

- Absolute times are interpreted in `--tz IANA` (or the resolved local timezone when omitted). If that instant is not in the future today, the alarm is scheduled for the next calendar day in that timezone.
- Relative durations are computed from the current clock instant; the resolved timezone is recorded for display.
- Local timezone resolution order when `--tz` is omitted: non-empty `TZ` environment variable, `/etc/localtime` zoneinfo suffix, `/etc/timezone`, then `UTC`.
- DST uses Python `zoneinfo` with `fold=0`: ambiguous fall-back times use the **first** occurrence (for example `2026-11-01 01:30 America/New_York` = `05:30Z`); nonexistent spring-forward times shift forward by the gap (for example `2026-03-08 02:30 America/New_York` = `07:30Z`, i.e. 03:30 EDT).
- Snooze always computes the new trigger from the current clock, never from the old trigger.

### Alarm Lifecycle

```text
set ──▶ scheduled ──(clock reaches trigger)──▶ ringing ──dismiss──▶ dismissed
             │                                  │  │
             ├──cancel──▶ cancelled             │  └──snooze──▶ snoozed
             └──snooze──▶ snoozed ──(trigger)──▶ ringing
```

Terminal states (`cancelled`, `dismissed`) cannot be cancelled, snoozed, or dismissed again. `ringing` alarms are not emitted repeatedly; `watch` reloads state every tick so an external snooze/cancel/dismiss takes effect on the next tick.

## JSON Contracts

`--json` writes one JSON document to stdout followed by a newline.

```json
{"alarm": {"id": "3f9a1c2b", "label": "Morning review", "timezone": "Asia/Kolkata", "status": "scheduled", "next_trigger_at": "2026-12-23T01:30:00+00:00"}}
```

- `set`, `cancel`, `snooze`, `dismiss`: `{"alarm": <alarm-object>}`
- `list`: `{"alarms": [<alarm-object>, ...]}`
- Domain errors: `{"error": {"code": "<ERROR_CODE>", "message": "<message>"}}` on stdout, with the process exit code from the table below and nothing on stderr.
- Argparse usage errors (missing command/flag, unknown flag) keep argparse's standard stderr output and exit code `2`.
- `watch --json` emits JSON Lines events on stdout; the terminal bell and diagnostics go to stderr:

```json
{"event": "ringing", "alarm": {"id": "3f9a1c2b", "label": "Morning review", "timezone": "Asia/Kolkata", "status": "ringing", "next_trigger_at": "2026-12-23T01:30:00+00:00"}}
```

`next_trigger_at` in JSON is always UTC ISO 8601 (`+00:00`). Human output displays it in the alarm's recorded timezone.

### Error Codes and Exit Codes

| Error code | Exit | Meaning |
|---|---|---|
| `INVALID_TIME` | `2` | Malformed absolute/relative time or invalid `--interval`. |
| `INVALID_TIMEZONE` | `2` | Unknown/empty IANA timezone or invalid local `TZ`. |
| `INVALID_ALARM` | `2` | Blank label, empty ID, invalid snooze minutes, or invalid `--exec` command. |
| `ALARM_NOT_FOUND` | `1` | ID resolves to no alarm. |
| `AMBIGUOUS_ALARM_ID` | `1` | ID prefix matches multiple alarms. |
| `INVALID_ALARM_STATE` | `1` | Disallowed state transition. |
| `STORAGE_ERROR` | `3` | State file read/write/lock, JSON, schema, or version failure. |

Human-mode errors print `error: <message>` to stderr with empty stdout.

## Storage and Concurrency

- Default state file: `~/.local/state/alrm/alarms.json`.
- Override with `ALRM_STATE_FILE` (for example `ALRM_STATE_FILE=~/alarms.json`) or the global `--store PATH` option (explicit path wins).
- The file is a strict version-1 JSON document with `version` and `alarms` keys. Corrupt, unsupported-version, or invalid-schema state raises `STORAGE_ERROR` and is never silently overwritten; a missing file is treated as an empty alarm list.
- Read-modify-write operations acquire an exclusive advisory lock on sibling `<state>.lock` via `fcntl.flock`; writes go to a temporary file in the same directory and replace the state file atomically with `os.replace`. Failed writes clean up temporary files and leave the prior state intact.
- Alarms are immutable frozen records; stores return defensive list copies and normalize triggers to UTC.

## Watch and Notifications

- **Polling:** `alrm watch` calls the service loop with `--interval` seconds (default `1.0`). `--once` polls one tick, emits any ringing events, and exits without sleeping. An alarm is due when `now >= next_trigger_at`, so overdue alarms after a laptop sleep still ring.
- **Terminal bell:** every ringing event writes `\a` to stderr (keeping JSON stdout clean).
- **OS notification (`--notify`):**
  - macOS: `osascript` with static AppleScript that reads the message/title from `argv`.
  - Linux: `notify-send` with static title and message argv.
  - Other platforms: one `alrm: OS notifications are not supported on this platform` diagnostic on stderr; the terminal bell still rings.
- **Hook (`--exec CMD`):** parsed once with `shlex.split`; empty/whitespace or unbalanced quoting fails with `INVALID_ALARM` before the loop starts. Hooks run as argv with `shell=False`, a 10-second timeout, and captured output; shell features such as pipes require explicitly invoking a shell (`sh -c '...'`).
- **Failure isolation:** missing binaries, timeouts, non-zero hook exits, and notifier failures produce `alrm: ...` diagnostics on stderr but never raise out of `notify`, never corrupt alarm state, and never stop the watch loop; the alarm stays `ringing` until you cancel, snooze, or dismiss it.
- **Signals:** `SIGINT` (`Ctrl+C`) and `SIGTERM` exit cleanly with code `0`; the previous `SIGTERM` handler is restored.

## Architecture

`alrm` mirrors Better's backend module pattern in a small CLI package:

```text
src/alrm/
├── __init__.py        # public exports
├── __main__.py        # python -m alrm
├── types.py           # Alarm DTO, AlarmStatus, ErrorCode, protocols
├── errors.py          # AppError + typed subclasses with codes/exit codes
├── service.py         # public AlarmService, create_alarm_service
├── internal/          # private: never imported by cli/
│   ├── store.py       # InMemoryAlarmStore + JsonAlarmStore (lock + atomic replace)
│   ├── reader.py      # filtering, sorting, ID resolution, due lookup
│   ├── writer.py      # pure state transitions
│   └── util.py        # time parsing, timezone/DST, IDs, system clock/sleeper
└── cli/               # thin transport adapter
    ├── parser.py      # argparse subcommands/flags
    ├── handlers.py    # dispatch, watch loop, signal handling
    ├── presenter.py   # human tables/lines + JSON envelopes
    ├── notifier.py    # bell, OS notify, --exec hook (shell=False)
    └── __init__.py    # main(argv, *, clock=None) -> exit code
```

Dependency direction is enforced in CI by `tests/test_architecture.py` using stdlib `ast`: `cli/` may import only `service`, `types`, `errors`, and its own modules; `internal/` never imports `cli` or `service`; `types`/`errors` import only stdlib (plus `errors` importing `ErrorCode` from `types`); no third-party runtime imports are allowed.

More detail: [Architecture](docs/architecture.md) · [ADRs](docs/adr/) · [Engineering Plan](docs/plan.md) · [PRD](docs/prd.md).

## Engineering System

This repository is also a small, review-first software factory:

- **Spec-driven development:** every feature has an approved specification before implementation — [`SPEC-001`](docs/specs/SPEC-001-domain-and-store.md), [`SPEC-002`](docs/specs/SPEC-002-scheduling-and-cli.md), [`SPEC-003`](docs/specs/SPEC-003-watch-and-notifications.md), with [`TEMPLATE.md`](docs/specs/TEMPLATE.md).
- **Architecture governance:** architecture decisions are recorded as ADRs (`ADR-001`–`ADR-004`) and implemented as code.
- **Traceability:** [`docs/traceability.md`](docs/traceability.md) maps every requirement (`FR-*`) through specs, ADRs, modules, tests, and PRs.
- **Agent constitution and rules:** [`AGENTS.md`](AGENTS.md) is the canonical entry point, with thin [`CLAUDE.md`](CLAUDE.md) and [`.github/copilot-instructions.md`](.github/copilot-instructions.md) shims and modular rules in [`docs/engineering/rules/`](docs/engineering/rules/).
- **Quality gates:** `ruff format --check`, `ruff check`, `mypy --strict`, `pytest` (including AST architecture checks), required PR template sections, and human review/merge in the original workflow.
- **Delivery history:** PR 1 foundation, PR 2 domain/store, PR 3 scheduling service, PR 4 CLI commands, PR 5 watch/notifications, PR 6 docs/release.

## Development

```sh
uv sync --locked
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run pytest -v
```

Test suite covers store schema/locking/atomicity, time parsing/rollover/DST, state transitions, CLI human/JSON contracts, watch loop live reload, notifier safety, real signal exit, and architecture boundaries. CI runs the same gates on Python 3.11, 3.12, and 3.13.

Manual end-to-end check in a temporary store:

```sh
STATE="$(mktemp -d)/alarms.json"
uv run alrm --store "$STATE" set +1s --label "Smoke" --tz UTC --json
sleep 1.2
uv run alrm --store "$STATE" watch --once --json
uv run alrm --store "$STATE" list --all
```

## Known Limitations and Roadmap

- **Foreground only:** alarms ring only while `alrm watch` runs; there is no background daemon or missed-alarm catch-up when watch is not running.
- **POSIX-only v1:** macOS/Linux locking via `fcntl`; Windows is out of scope.
- **OS notifications:** macOS and Linux only; no bundled audio playback backend.
- **No recurring weekday schedules** (`--days mon,wed,fri`) in v1.
- **Storage:** single-user JSON file; no database, cloud sync, encryption, or migrations beyond rejecting unknown schema versions.
- **Potential v2 ideas:** optional background daemon, recurring alarms, JSON schema migrations, Windows locking, release automation/PyPI publishing.

## License

[MIT](LICENSE) © 2026 Prantik Kumar Seal
