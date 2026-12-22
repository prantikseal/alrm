# alrm

[![CI](https://github.com/prantikseal/alrm/actions/workflows/ci.yml/badge.svg)](https://github.com/prantikseal/alrm/actions/workflows/ci.yml)

A dependency-free Python CLI alarm clock for terminal-first workflows. Schedule alarms by wall-clock time or relative duration, list and manage them from any terminal, and run a foreground `watch` loop that rings when they are due. JSON output and deterministic exit codes make it scriptable.

## Features

- **Zero third-party runtime dependencies** — Python 3.11+ standard library only.
- **Time that behaves sensibly** — `HH:MM` / `HH:MM:SS` or durations like `2m`, `1h30m`, `+2m`, `+1h30m`; next-day rollover; IANA time zones; documented DST handling; overflow-safe domain errors.
- **Human-friendly management** — cancel/snooze/dismiss by ID prefix or exact active label (case-insensitive), confirmed bulk `dismiss --all` / `cancel --all` with `--yes` for scripts, re-snooze snoozed alarms, typo suggestions (`dismis` → `dismiss`), rounded-up time-remaining feedback, and control-character-safe labels.
- **Cross-terminal state without a database** — versioned JSON file with advisory locking and atomic replacement.
- **Scriptable** — `--json` success/error envelopes with pure JSON stdout, stable error codes, second-precision displayed times, JSON Lines events for `watch`.
- **Foreground watch** — configurable poll interval, startup summary (count + next trigger), overdue recovery, live reload from other terminals, repeating alarm sound with `--sound`, clean `Ctrl+C`/SIGTERM exit and sound cleanup.
- **Optional alerts** — terminal bell by default, repeating platform sound (`afplay` / `paplay` with bell fallback), OS desktop notifications (`--notify`), or a user hook (`--exec`) executed without a shell.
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

# Schedule relative to now (bare and leading-+ forms are equivalent)
alrm set 1h30m --label "Deep work"
alrm set +2m --label "Tea"

# List active alarms in a table
alrm list

# JSON output (single pure-JSON document)
alrm list --json

# Cancel by unique ID prefix or exact active label (case-insensitive)
alrm cancel 3f9a
alrm cancel "Morning review"

# Snooze a ringing, scheduled, or already-snoozed alarm (default 5 minutes)
alrm snooze "Deep work" --minutes 15

# Dismiss a ringing or snoozed alarm by prefix or exact label
alrm dismiss 3f9a1c2b
alrm dismiss "Deep work"

# Bulk actions (repeatable; interactive prompt on stderr unless --yes)
alrm dismiss --all
alrm cancel --all --yes --json
```

Human `set` prints the alarm line plus a reminder such as:
`Rings in 1h 30m. alrm watch must be running to hear it.` (remaining time is rounded up to the next whole second, so `set 1s` shows `1s`, never `0s`).

`alrm clear` is intentionally not supported: it exits with an error suggesting `alrm dismiss --all` or `alrm cancel --all` and changes nothing.

Watch for due alarms in one terminal while managing them from another:

```sh
alrm watch
alrm watch --once --json
alrm watch --interval 0.5 --sound /path/to/chime.wav --notify --exec "say 'alarm fired'"
```

`alrm watch` stays in the foreground. Alarms ring only while a watch process is running; background daemons are an explicit v1 non-goal.

## Command Reference

Global option: `--store PATH` (before the subcommand) overrides the state file location.

| Command | Options | Description |
|---|---|---|
| `alrm set TIME` | `--label TEXT`, `--tz IANA`, `--json` | Schedule an alarm. `TIME` is a clock time (`H:MM`, `HH:MM`, `H:MM:SS`, `HH:MM:SS`) or a duration (`2m`, `1h30m`, `+15m`, `+45s`). Human mode adds time-remaining + `watch` reminder; JSON mode outputs only `{"alarm": ...}`. |
| `alrm list` | `--all`, `--json` | List active alarms (`scheduled`, `snoozed`, `ringing`) sorted by next trigger; `--all` includes `cancelled` and `dismissed`. |
| `alrm cancel [TARGET]` | `--all`, `--yes`, `--json` | Cancel one active alarm (`scheduled`, `ringing`, `snoozed`) or, with `--all`, all of them; exactly one of `TARGET` or `--all` is required. |
| `alrm snooze TARGET` | `--minutes N`, `--json` | Snooze a `scheduled`, `ringing`, or `snoozed` alarm from now (default `5` minutes, positive integer; re-snooze allowed). |
| `alrm dismiss [TARGET]` | `--all`, `--yes`, `--json` | Dismiss one `ringing` or `snoozed` alarm or, with `--all`, all ringing/snoozed alarms; exactly one of `TARGET` or `--all` is required. |
| `alrm watch` | `--interval S`, `--notify`, `--sound PATH`, `--exec CMD`, `--once`, `--json` | Foreground poll loop (`--interval` default `1.0`s). |
| `alrm clear` | `--json` | Not supported; exits 2 with a message suggesting `dismiss --all` or `cancel --all`; changes nothing. |

`TARGET` accepts a full 8-character alarm ID, a unique ID prefix, or an exact label (case-insensitive, active alarms only). ID matches win over labels. Unknown targets raise `ALARM_NOT_FOUND`; ambiguous matches raise `AMBIGUOUS_ALARM_ID` with every matching `id (label)` listed. Typo'd commands such as `alrm dismis` print a `difflib` suggestion (`Did you mean 'dismiss'?`) and exit 2 without running anything.

### Bulk Actions and Confirmation

- `dismiss --all` dismisses all `ringing` and `snoozed` alarms; `cancel --all` cancels all `scheduled`, `snoozed`, and `ringing` alarms. Terminal alarms are untouched.
- Exactly one of `TARGET` or `--all` is required; passing neither or both is an `INVALID_ALARM` error (exit 2, JSON envelope under `--json`) with no state change. Single-target commands never prompt and need neither a TTY nor `--yes`.
- With eligible alarms, the prompt is written to stderr, for example `Dismiss 5 alarms? [y/N] ` or `Cancel 2 alarms? [y/N] `. Only `y` or `yes` (any case, surrounding whitespace ignored) proceeds. Enter/empty, other text, EOF, and `Ctrl+C` abort with no changes, no stdout, `Aborted.` on stderr, exit 0.
- `--yes` skips the question and works with `--json` and non-terminal stdin. Without `--yes`, a positive-count bulk action with `--json` or non-terminal stdin fails before prompting (`INVALID_ALARM`, exit 2) and changes nothing.
- Zero eligible alarms skip the prompt and succeed with count 0 (even without `--yes`, with `--json`, or non-terminal stdin) without acquiring a store lock or writing files.
- The store lock is not held while prompting. After acceptance, only the alarm IDs counted in the prompt that are still eligible are changed under one store lock, saved at most once, and the **actual** count is printed (it can be lower than the prompt count if another terminal changed an alarm meanwhile; newly added alarms are not touched). With count 0 after the race, nothing is saved.
- Human success prints `Dismissed <n> alarm(s).` or `Cancelled <n> alarm(s).`; under `--json` the success document is `{"action": "dismiss", "count": <n>}` or `{"action": "cancel", "count": <n>}`. See `ADR-006`.

### Time and Timezone Rules

- Absolute times are interpreted in `--tz IANA` (or the resolved local timezone when omitted). If that instant is not in the future today, the alarm is scheduled for the next calendar day in that timezone.
- Relative durations are computed from the current clock instant; the resolved timezone is recorded for display. Bare and `+`-prefixed durations use one shared parser and behave identically (`2m` = `+2m`, `1h30m` = `+1h30m`).
- Invalid time input shows examples of both clock and duration forms (`07:00 (HH:MM)`, `2m`, `1h30m`, `+2m`, `+1h30m`). Huge durations/snooze minutes return domain errors (`INVALID_TIME` / `INVALID_ALARM`) instead of tracebacks.
- Local timezone resolution order when `--tz` is omitted: non-empty `TZ` environment variable, `/etc/localtime` zoneinfo suffix, `/etc/timezone`, then `UTC`.
- DST uses Python `zoneinfo` with `fold=0`: ambiguous fall-back times use the **first** occurrence (for example `2026-11-01 01:30 America/New_York` = `05:30Z`); nonexistent spring-forward times shift forward by the gap (for example `2026-03-08 02:30 America/New_York` = `07:30Z`, i.e. 03:30 EDT).
- Snooze always computes the new trigger from the current clock, never from the old trigger; snoozed alarms can be snoozed again.
- Labels cannot contain newlines or control characters (`\n`, `\r`, `\t`, `unicodedata` category `Cc`); blank or control-containing labels are rejected.
- Displayed times (human and JSON) are second precision with no microseconds; stored state retains full precision.
- Human `set` remaining time rounds up with `math.ceil` to the next whole second: any positive fractional remainder shows `1s`, exact seconds are unchanged, and `set 1s` never shows `Rings in 0s`.

### Alarm Lifecycle

```text
set ──▶ scheduled ──(clock reaches trigger)──▶ ringing ──dismiss──▶ dismissed
             │                                  │  │
             ├──cancel──▶ cancelled             │  └──snooze──▶ snoozed
             └──snooze──▶ snoozed ──(trigger)──▶ ringing
```

Terminal states (`cancelled`, `dismissed`) cannot be cancelled, snoozed, or dismissed again. `snoozed` alarms can be snoozed again (the trigger moves forward from now). `ringing` alarms are not emitted repeatedly; `watch` reloads state every tick so an external snooze/cancel/dismiss takes effect on the next tick (including stopping the repeating sound when the last ringing alarm clears).

## JSON Contracts

`--json` writes one JSON document to stdout followed by a newline.

```json
{"alarm": {"id": "3f9a1c2b", "label": "Morning review", "timezone": "Asia/Kolkata", "status": "scheduled", "next_trigger_at": "2026-12-23T01:30:00+00:00"}}
```

- Single-target `set`, `cancel TARGET`, `snooze`, `dismiss TARGET`: `{"alarm": <alarm-object>}`
- Bulk `cancel --all` / `dismiss --all`: `{"action": "cancel"|"dismiss", "count": <actual count>}`
- `list`: `{"alarms": [<alarm-object>, ...]}`
- Domain errors: `{"error": {"code": "<ERROR_CODE>", "message": "<message>"}}` on stdout, with the process exit code from the table below and nothing on stderr.
- Argparse usage errors (missing command/flag, unknown flag) keep argparse's standard stderr output and exit code `2`; misspelled commands add a `Did you mean '<command>'?` suggestion from `difflib`.
- `--json` stdout is pure JSON: no `set` feedback line, no `watch` startup summary, and no bell/sound/notifier diagnostics (those go to stderr).
- `watch --json` emits JSON Lines events on stdout; the terminal bell and diagnostics go to stderr:

```json
{"event": "ringing", "alarm": {"id": "3f9a1c2b", "label": "Morning review", "timezone": "Asia/Kolkata", "status": "ringing", "next_trigger_at": "2026-12-23T01:30:00+00:00"}}
```

`next_trigger_at` in JSON is always UTC ISO 8601 (`+00:00`) at second precision (microseconds stripped from displayed output). Human output displays it in the alarm's recorded timezone, also at second precision. State persistence keeps fractional seconds if present.

### Error Codes and Exit Codes

| Error code | Exit | Meaning |
|---|---|---|
| `INVALID_TIME` | `2` | Malformed absolute/duration time, huge `set` duration, or invalid `--interval`. |
| `INVALID_TIMEZONE` | `2` | Unknown/empty IANA timezone or invalid local `TZ`. |
| `INVALID_ALARM` | `2` | Blank/control-containing label, empty target, invalid/huge snooze minutes, invalid `--exec` command, both/neither `TARGET` and `--all`, bulk confirmation without `--yes` on `--json`/non-TTY, or `clear`. |
| `ALARM_NOT_FOUND` | `1` | Target resolves to no alarm (ID/prefix or active label). |
| `AMBIGUOUS_ALARM_ID` | `1` | ID prefix or active label matches multiple alarms (message lists IDs and labels). |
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

- **Startup summary:** human `watch` prints the active alarm count and earliest next trigger at start, for example `Watching 1 alarm. Next trigger: 2026-12-23T07:00:00+05:30 (3f9a1c2b).` or `Watching 0 alarms. Next trigger: none.` JSON mode omits this line to keep stdout pure JSONL.
- **Polling:** `alrm watch` calls the service loop with `--interval` seconds (default `1.0`). `--once` polls one tick, emits any ringing events, plays the sound once if any alarm is ringing, and exits without sleeping. An alarm is due when `now >= next_trigger_at`, so overdue alarms after a laptop sleep still ring.
- **Repeating sound:** while any alarm is `ringing`, one `SoundPlayer` loop replays a short sound on each watch tick until none are ringing (dismiss/snooze/cancel from any terminal clears it). Defaults: `afplay /System/Library/Sounds/Glass.aiff` on macOS, `paplay /usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga` on Linux. `--sound PATH` overrides the file. Playback is non-blocking, never overlaps itself, and is closed/terminated on normal exit, `Ctrl+C`, `SIGTERM`, and generator cleanup. If the player/file is unavailable, the process fails to spawn, or it exits non-zero, `watch` reports one `alrm: ...` diagnostic on stderr and falls back to a repeating terminal bell. Several ringing alarms share the one loop; `--notify`, `--exec`, and watch events still fire once per newly ringing alarm. See `ADR-005`.
- **Terminal bell:** `AlertNotifier` writes `\a` to stderr once per newly ringing event; the sound fallback keeps writing `\a` while alarms remain ringing (all on stderr, keeping JSON stdout clean).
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
├── types.py           # Alarm DTO, AlarmStatus, ErrorCode, Clock/Sleeper/Notifier/SoundPlayer/AlarmStore
├── errors.py          # AppError + typed subclasses with codes/exit codes
├── service.py         # public AlarmService, create_alarm_service, time_remaining
├── internal/          # private: never imported by cli/
│   ├── store.py       # InMemoryAlarmStore + JsonAlarmStore (lock + atomic replace)
│   ├── reader.py      # filtering, sorting, ID/label resolution, due lookup
│   ├── writer.py      # pure state transitions (re-snooze allowed)
│   └── util.py        # shared duration/time parsing, timezone/DST, IDs, labels, clock/sleeper
└── cli/               # thin transport adapter
    ├── parser.py      # argparse subcommands/flags, typo suggestions
    ├── handlers.py    # dispatch, watch loop, signal handling, startup summary
    ├── presenter.py   # human tables/lines, shared local-time formatter, JSON envelopes
    ├── notifier.py    # bell, OS notify, --exec hook (shell=False)
    ├── sound.py       # CommandSoundPlayer: non-blocking repeating sound + bell fallback
    └── __init__.py    # main(argv, *, clock=None, sound=None) -> exit code
```

Dependency direction is enforced in CI by `tests/test_architecture.py` using stdlib `ast`: `cli/` may import only `service`, `types`, `errors`, and its own modules; `internal/` never imports `cli` or `service`; `types`/`errors` import only stdlib (plus `errors` importing `ErrorCode` from `types`); no third-party runtime imports are allowed.

More detail: [Architecture](docs/architecture.md) · [ADRs](docs/adr/) · [Engineering Plan](docs/plan.md) · [PRD](docs/prd.md).

## Engineering System

This repository is also a small, review-first software factory:

- **Spec-driven development:** every feature has an approved specification before implementation — [`SPEC-001`](docs/specs/SPEC-001-domain-and-store.md), [`SPEC-002`](docs/specs/SPEC-002-scheduling-and-cli.md), [`SPEC-003`](docs/specs/SPEC-003-watch-and-notifications.md), with [`TEMPLATE.md`](docs/specs/TEMPLATE.md).
- **Architecture governance:** architecture decisions are recorded as ADRs (`ADR-001`–`ADR-006`) and implemented as code; `ADR-005` covers the non-blocking repeating `SoundPlayer`, and `ADR-006` covers two-phase bulk actions with confirmation outside the store lock.
- **Traceability:** [`docs/traceability.md`](docs/traceability.md) maps every requirement (`FR-*`) through specs, ADRs, modules, tests, and PRs, including the usability-and-reuse fix PR.
- **Agent constitution and rules:** [`AGENTS.md`](AGENTS.md) is the canonical entry point, with thin [`CLAUDE.md`](CLAUDE.md) and [`.github/copilot-instructions.md`](.github/copilot-instructions.md) shims and modular rules in [`docs/engineering/rules/`](docs/engineering/rules/).
- **Quality gates:** `ruff format --check`, `ruff check`, `mypy --strict`, `pytest` (including AST architecture checks), required PR template sections, and human review/merge in the original workflow.
- **Delivery history:** PR 1 foundation, PR 2 domain/store, PR 3 scheduling service, PR 4 CLI commands, PR 5 watch/notifications, PR 6 docs/release, usability-and-reuse fix PR (repeating sound, duration reuse, overflow safety, label lookup, suggestions, re-snooze, feedback, output hardening).

## Development

```sh
uv sync --locked
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run pytest -v
```

Test suite (115 tests) covers store schema/locking/atomicity, shared duration/time parsing/rollover/DST, overflow and labels, state transitions including re-snooze, ID/label lookup and ambiguity messages, bulk cancel/dismiss eligibility/counts/one-lock semantics, confirmation accepted/declined/empty/EOF/`Ctrl+C`/JSON/non-TTY/`--yes`, race handling and lock-not-held-during-prompt, `clear` rejection, rounded-up remaining time, CLI human/JSON contracts, feedback and typo suggestions, watch loop live reload, injecting a fake `SoundPlayer` and testing `CommandSoundPlayer` with fake processes (no real audio), notifier safety, real signal exit, and architecture boundaries. CI runs the same gates on Python 3.11, 3.12, and 3.13.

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
- **Notifications and sound:** OS notifications and platform sound playback (`afplay`/`paplay`) cover macOS and Linux only; missing/unusable players fall back to the terminal bell; no bundled audio files.
- **No recurring weekday schedules** (`--days mon,wed,fri`) in v1.
- **Storage:** single-user JSON file; no database, cloud sync, encryption, or migrations beyond rejecting unknown schema versions.
- **Bulk confirmation:** interactive confirmation requires a terminal on stdin; scripts and JSON callers must pass `--yes`. There is no undo for bulk actions, and a concurrent change during confirmation can lower the actual count below the prompted count (the actual count is printed) while alarms change eligibility. See `ADR-006`.
- **Potential v2 ideas:** optional background daemon, recurring alarms, JSON schema migrations, Windows locking, bulk snooze, selection filters, undo, release automation/PyPI publishing.

## License

[MIT](LICENSE) © 2026 Prantik Kumar Seal
