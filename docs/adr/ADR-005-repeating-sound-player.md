# ADR-005: Repeating Alarm Sound Behind an Injectable SoundPlayer Protocol

- **Status:** Accepted (owner-approved for the usability fix PR)
- **Date:** 2026-12-22
- **Deciders:** Prantik Kumar Seal (project owner)
- **Related references:** FR-6, SPEC-003, `src/alrm/types.py` (`SoundPlayer`), `src/alrm/service.py` (`watch`), `src/alrm/cli/sound.py`, `tests/test_watch.py`

## Context

`ADR-004` covers one-shot notification and hook subprocesses executed when an alarm first rings. A real alarm clock must also keep sounding while any alarm is in the `ringing` state, including after another terminal cancels, snoozes, or dismisses it. Playback therefore has a different lifecycle from one-shot alerts: it must run concurrently with polling, must not overlap itself, must share one loop across multiple ringing alarms, and must stop when `watch` exits (including `SIGINT` and `SIGTERM`). Tests must not play real audio or sleep in wall-clock time.

## Problem

How should repeating alarm audio be played without blocking the watch loop, without overlapping processes, without outliving `watch`, and while remaining deterministic and injectable in tests?

## Considered Alternatives

### Alternative 1: Blocking playback loop inside `watch`

- Summary: Call the platform player synchronously in the watch loop while any alarm is ringing.
- Pros: Simplest control flow; no extra state.
- **Rejected because:** blocks polling and state reload while the sound plays; cannot observe external dismiss/snooze/cancel promptly; signals may wait for playback completion.

### Alternative 2: Background shell loop (`while true; do afplay ...; done`)

- Summary: Start a shell child that repeats the player command until killed.
- Pros: Repeats independently of polling.
- **Rejected because:** violates `ADR-004`'s no-`shell=True` invariant; risks orphaned/overlapping processes; difficult to stop cleanly on signals.

### Alternative 3: Tick-driven non-blocking `SoundPlayer` protocol (chosen)

- Summary: Define a small injectable `SoundPlayer` protocol (`update(ringing)`, `play_once()`, `close()`) in `types.py`; a concrete `CommandSoundPlayer` in `cli/sound.py` starts a non-blocking `subprocess.Popen` with `shell=False` and advances it on each watch tick. `watch` calls `update` on every normal tick and `play_once` for `--once`; `finally` closes the player. Missing/unusable players fall back to a repeating terminal bell.
- Pros: Never blocks polling; a single player owns at most one active process (no overlap); multiple ringing alarms share one loop; lifecycle is explicitly closed in `watch`/CLI finally blocks; fake players make tests deterministic with no real sound or sleeps; preserves `shell=False`.
- Cons: Replay cadence is tied to the watch interval; a process that outlives one interval delays the next replay only (it is never overlapped); once-mode playback is synchronous for that one command.

## Decision

Adopt Alternative 3 with these rules:

- `types.py` defines `SoundPlayer(Protocol)` with `update(ringing: bool) -> None`, `play_once() -> None`, and `close() -> None`.
- `AlarmService.__init__` and `create_alarm_service` accept an optional `sound: SoundPlayer | None = None`; `watch` uses it when supplied.
- In normal watch ticks, the service computes whether any alarm is currently `RINGING` (from the reloaded store after `poll_due_alarms`) and calls `sound.update(any_ringing)` on every tick. It does not duplicate looping logic per alarm.
- In `--once`, the service yields newly ringing alarms and, if any alarm is ringing after the tick, calls `sound.play_once()` once; no repeating loop is started.
- `watch` closes the player in `finally` (and the CLI closes the watch generator in `finally`) so playback cannot outlive the process, including `KeyboardInterrupt`/`SIGTERM`.
- `cli/sound.py` (`CommandSoundPlayer`) defaults:
  - macOS (`darwin`): `afplay /System/Library/Sounds/Glass.aiff`
  - Linux (`linux*`): `paplay /usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga`
  - Other platforms: unavailable → fallback bell.
  - `--sound PATH`: replaces the sound file path for the platform player (expanded with `expanduser()`); empty/unsupported paths are unavailable → fallback bell.
- `CommandSoundPlayer.update(True)` starts one `subprocess.Popen(argv, shell=False, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL)` only when no live playback process exists; if the previous process exited non-zero or spawning failed, it switches once to repeating terminal bell (`"\a"` to stderr) and reports one diagnostic. `update(False)` and `close()` terminate/kill and wait for any live child. `play_once()` runs the player once (or rings the bell once on fallback) and waits for that single playback before returning.
- No `shell=True` anywhere; the sound/player path is passed as a single argv element.
- The terminal bell in `AlertNotifier` remains the one-shot alert baseline; the sound player's repeating bell is an additional fallback loop while alarms remain ringing. Diagnostics and fallback bells stay on stderr so `--json` stdout remains pure JSONL.

## Consequences

- **Positive:** Realistic repeating alarm behavior with no polling blockage, no overlapping playback, shared loop across alarms, deterministic tests via fake `SoundPlayer`, and safe subprocess boundaries.
- **Negative / trade-offs:** Replay frequency is bounded by the watch interval; tests for the real adapter use fake process objects instead of actual audio; custom sound files are only as portable as the platform player.
- **Invariants created:** At most one sound process per `watch`; sound is closed in `finally`; no `shell=True`; missing/failing sound falls back to bell without stopping watch; `--json` stdout is never polluted by sound diagnostics.
- **Deferred / follow-up:** Bundled audio assets, headless audio backends, and Windows playback are out of scope for v1.

## Related Specifications and Implementation

- Requirements: FR-6
- Specifications: SPEC-003
- Modules: `src/alrm/types.py` (`SoundPlayer`), `src/alrm/service.py` (`watch`), `src/alrm/cli/sound.py` (`CommandSoundPlayer`), `src/alrm/cli/handlers.py`
- Tests: `tests/test_watch.py`
