from __future__ import annotations

import io
import json
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from alrm.cli import main
from alrm.cli.notifier import AlertNotifier, build_os_notify_argv, parse_exec_command
from alrm.cli.sound import CommandSoundPlayer, build_sound_argv
from alrm.errors import InvalidAlarmError, InvalidTimeError
from alrm.internal.store import InMemoryAlarmStore, JsonAlarmStore
from alrm.service import AlarmService, create_alarm_service
from alrm.types import Alarm, AlarmStatus


class MutableClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


class FakeSleeper:
    def __init__(self, on_sleep: Callable[[float], None] | None = None) -> None:
        self.calls: list[float] = []
        self.on_sleep = on_sleep

    def sleep(self, seconds: float) -> None:
        self.calls.append(seconds)
        if self.on_sleep is not None:
            self.on_sleep(seconds)


class RecordingNotifier:
    def __init__(self) -> None:
        self.alarms: list[Alarm] = []

    def notify(self, alarm: Alarm) -> None:
        self.alarms.append(alarm)


class FakeSound:
    def __init__(self) -> None:
        self.updates: list[bool] = []
        self.play_once_calls = 0
        self.close_calls = 0

    def update(self, ringing: bool) -> None:
        self.updates.append(ringing)

    def play_once(self) -> None:
        self.play_once_calls += 1

    def close(self) -> None:
        self.close_calls += 1


class FakeProcess:
    def __init__(self, argv: list[str], *, returncode: int | None = None) -> None:
        self.argv = argv
        self.returncode = returncode
        self.terminated = False
        self.killed = False
        self.wait_calls = 0

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        if self.returncode is None:
            self.returncode = -15

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls += 1
        if self.returncode is None:
            raise subprocess.TimeoutExpired(self.argv, timeout or 0)
        return self.returncode


def _alarm(
    alarm_id: str,
    status: AlarmStatus = AlarmStatus.SCHEDULED,
    trigger: datetime | None = None,
    label: str | None = None,
) -> Alarm:
    return Alarm(
        id=alarm_id,
        label=label,
        timezone="UTC",
        status=status,
        next_trigger_at=trigger or datetime(2026, 12, 22, 10, 0, tzinfo=UTC),
    )


def _seed(state_path: Path, alarms: Sequence[Alarm]) -> None:
    JsonAlarmStore(state_path).save_all(alarms)


def _service(
    initial: Sequence[Alarm] | None = None,
    now: datetime | None = None,
    *,
    sleeper: FakeSleeper | None = None,
    notifier: RecordingNotifier | None = None,
    sound: FakeSound | None = None,
) -> tuple[AlarmService, InMemoryAlarmStore, MutableClock]:
    clock = MutableClock(now or datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    store = InMemoryAlarmStore(initial)
    return (
        AlarmService(
            store,
            clock=clock,
            sleeper=sleeper,
            notifier=notifier,
            sound=sound,
        ),
        store,
        clock,
    )


def test_given_due_and_future_alarms_when_watch_once_then_rings_once_without_sleeping() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    sleeper = FakeSleeper()
    notifier = RecordingNotifier()
    sound = FakeSound()
    service, store, _clock = _service(
        [
            _alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
            _alarm(
                "bbbbbbbb",
                AlarmStatus.SNOOZED,
                datetime(2026, 12, 22, 7, 0, tzinfo=UTC),
            ),
            _alarm("cccccccc", trigger=datetime(2026, 12, 22, 11, 0, tzinfo=UTC)),
        ],
        now,
        sleeper=sleeper,
        notifier=notifier,
        sound=sound,
    )

    events = list(service.watch(once=True))

    assert [alarm.id for alarm in events] == ["bbbbbbbb", "aaaaaaaa"]
    assert all(alarm.status is AlarmStatus.RINGING for alarm in events)
    assert notifier.alarms == events
    assert sound.updates == []
    assert sound.play_once_calls == 1
    assert sound.close_calls == 1
    assert sleeper.calls == []
    by_id = {alarm.id: alarm for alarm in store.load_all()}
    assert by_id["aaaaaaaa"].status is AlarmStatus.RINGING
    assert by_id["bbbbbbbb"].status is AlarmStatus.RINGING
    assert by_id["cccccccc"].status is AlarmStatus.SCHEDULED


def test_given_no_due_alarms_when_watch_once_then_no_save_sleep_or_notify(tmp_path: Path) -> None:
    state_path = tmp_path / "alarms.json"
    store = JsonAlarmStore(state_path)
    sleeper = FakeSleeper()
    notifier = RecordingNotifier()
    sound = FakeSound()
    service = AlarmService(
        store,
        clock=MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
        sleeper=sleeper,
        notifier=notifier,
        sound=sound,
    )

    assert list(service.watch(once=True)) == []
    assert sleeper.calls == []
    assert notifier.alarms == []
    assert sound.updates == []
    assert sound.play_once_calls == 0
    assert sound.close_calls == 1
    assert not state_path.exists()


def test_given_invalid_interval_when_watching_then_invalid_time_error() -> None:
    for invalid_interval in [0.0, -1.0, float("nan"), float("inf")]:
        service, _store, _clock = _service()

        with pytest.raises(InvalidTimeError):
            list(service.watch(interval=invalid_interval, once=True))


def test_given_clock_advance_and_stop_during_sleep_when_watching_then_alarm_fires_once() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    clock = MutableClock(now)
    stop_event = threading.Event()
    notifier = RecordingNotifier()
    sound = FakeSound()
    sleep_count = 0
    sleeper = FakeSleeper()

    def on_sleep(seconds: float) -> None:
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count == 1:
            clock.current = datetime(2026, 12, 22, 10, 5, tzinfo=UTC)
        else:
            stop_event.set()

    sleeper.on_sleep = on_sleep
    alarm = _alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 10, 5, tzinfo=UTC))
    service = AlarmService(
        InMemoryAlarmStore([alarm]),
        clock=clock,
        sleeper=sleeper,
        notifier=notifier,
        sound=sound,
    )

    events = list(service.watch(interval=0.5, stop_event=stop_event))

    assert [event.id for event in events] == ["aaaaaaaa"]
    assert notifier.alarms == events
    assert sound.updates == [False, True]
    assert sound.play_once_calls == 0
    assert sound.close_calls == 1
    assert sleeper.calls == [0.5, 0.5]
    assert stop_event.is_set()


def test_given_stop_event_already_set_when_watching_then_no_tick_or_sleep() -> None:
    stop_event = threading.Event()
    stop_event.set()
    sleeper = FakeSleeper()
    notifier = RecordingNotifier()
    alarm = _alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC))
    sound = FakeSound()
    service, store, _clock = _service(
        [alarm],
        sleeper=sleeper,
        notifier=notifier,
        sound=sound,
    )

    assert list(service.watch(stop_event=stop_event)) == []
    assert sleeper.calls == []
    assert notifier.alarms == []
    assert sound.updates == []
    assert sound.close_calls == 1
    assert store.load_all() == [alarm]


def test_given_already_ringing_alarm_when_watching_then_not_emitted_again() -> None:
    alarm = _alarm(
        "aaaaaaaa",
        AlarmStatus.RINGING,
        datetime(2026, 12, 22, 9, 0, tzinfo=UTC),
    )
    notifier = RecordingNotifier()
    sound = FakeSound()
    service, _store, _clock = _service([alarm], notifier=notifier, sound=sound)

    assert list(service.watch(once=True)) == []
    assert notifier.alarms == []
    assert sound.updates == []
    assert sound.play_once_calls == 1
    assert sound.close_calls == 1


def test_given_ringing_alarm_when_external_cancel_during_sleep_then_sound_stops(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(state_path, [_alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC))])
    clock = MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    stop_event = threading.Event()
    notifier = RecordingNotifier()
    sound = FakeSound()
    sleep_count = 0
    sleeper = FakeSleeper()

    def on_sleep(seconds: float) -> None:
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count == 1:
            create_alarm_service(state_path, clock=clock).cancel_alarm("aaaaaaaa")
        else:
            stop_event.set()

    sleeper.on_sleep = on_sleep
    service = create_alarm_service(
        state_path,
        clock=clock,
        sleeper=sleeper,
        notifier=notifier,
        sound=sound,
    )

    events = list(service.watch(interval=0.25, stop_event=stop_event))

    assert [alarm.id for alarm in events] == ["aaaaaaaa"]
    assert len(notifier.alarms) == 1
    assert sound.updates == [True, False]
    assert sound.close_calls == 1
    assert sleeper.calls == [0.25, 0.25]
    assert JsonAlarmStore(state_path).load_all()[0].status is AlarmStatus.CANCELLED


def test_given_multiple_ringing_alarms_when_ticking_then_sound_updates_once_per_tick() -> None:
    stop_event = threading.Event()
    sleeper = FakeSleeper()
    sleeper.on_sleep = lambda _seconds: stop_event.set()
    notifier = RecordingNotifier()
    sound = FakeSound()
    service, _store, _clock = _service(
        [
            _alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
            _alarm("bbbbbbbb", trigger=datetime(2026, 12, 22, 9, 5, tzinfo=UTC)),
        ],
        sleeper=sleeper,
        notifier=notifier,
        sound=sound,
    )

    events = list(service.watch(interval=0.5, stop_event=stop_event))

    assert [alarm.id for alarm in events] == ["aaaaaaaa", "bbbbbbbb"]
    assert len(notifier.alarms) == 2
    assert sound.updates == [True]
    assert sound.play_once_calls == 0
    assert sound.close_calls == 1
    assert sleeper.calls == [0.5]


def test_given_generator_closed_while_ringing_when_watching_then_sound_closes() -> None:
    notifier = RecordingNotifier()
    sound = FakeSound()
    service, _store, _clock = _service(
        [_alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC))],
        notifier=notifier,
        sound=sound,
    )
    watch_events = service.watch(interval=1.0)

    first = next(watch_events)
    assert first.id == "aaaaaaaa"
    assert sound.updates == [True]
    assert sound.close_calls == 0

    watch_events.close()
    assert sound.close_calls == 1


def test_given_external_cancel_during_sleep_when_watching_then_state_reload_prevents_firing(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [_alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 10, 5, tzinfo=UTC))],
    )
    clock = MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    stop_event = threading.Event()
    notifier = RecordingNotifier()
    sleep_count = 0
    sleeper = FakeSleeper()

    def on_sleep(seconds: float) -> None:
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count == 1:
            clock.current = datetime(2026, 12, 22, 10, 5, tzinfo=UTC)
            other_service = create_alarm_service(state_path, clock=clock)
            other_service.cancel_alarm("aaaaaaaa")
        else:
            stop_event.set()

    sleeper.on_sleep = on_sleep
    service = create_alarm_service(
        state_path,
        clock=clock,
        sleeper=sleeper,
        notifier=notifier,
    )

    events = list(service.watch(interval=0.25, stop_event=stop_event))

    assert events == []
    assert notifier.alarms == []
    assert sleeper.calls == [0.25, 0.25]
    persisted = JsonAlarmStore(state_path).load_all()[0]
    assert persisted.status is AlarmStatus.CANCELLED


def test_given_platform_and_alarm_when_building_notify_argv_then_uses_fixed_argv() -> None:
    label = 'Focus; $(rm -rf /) "quoted"'
    alarm = _alarm(
        "aaaaaaaa",
        trigger=datetime(2026, 12, 23, 1, 30, tzinfo=UTC),
        label=label,
    )
    message = f"{label} (aaaaaaaa) at 2026-12-23T01:30:00+00:00"

    darwin = build_os_notify_argv("darwin", alarm)
    assert darwin is not None
    assert darwin[0] == "osascript"
    assert darwin[1] == "-e"
    assert "on run argv" in darwin[2]
    assert darwin[3:] == [message, "alrm"]

    linux = build_os_notify_argv("linux", alarm)
    assert linux == ["notify-send", "alrm", message]

    assert build_os_notify_argv("win32", alarm) is None


def test_given_fractional_timestamp_when_building_notify_argv_then_omits_microseconds() -> None:
    alarm = _alarm(
        "aaaaaaaa",
        trigger=datetime(2026, 12, 23, 1, 30, 0, 654321, tzinfo=UTC),
        label="Focus",
    )

    argv = build_os_notify_argv("linux", alarm)

    assert argv is not None
    assert argv[2] == "Focus (aaaaaaaa) at 2026-12-23T01:30:00+00:00"
    assert "654321" not in argv[2]


def test_given_exec_command_when_parsing_then_splits_or_raises() -> None:
    assert parse_exec_command("echo 'hello world' --flag") == ["echo", "hello world", "--flag"]

    for invalid in ["", "   ", 'echo "unclosed']:
        with pytest.raises(InvalidAlarmError):
            parse_exec_command(invalid)


def test_given_alert_notifier_when_notifying_then_bell_and_commands_use_safe_subprocess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bell_stream = io.StringIO()
    error_stream = io.StringIO()
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr("alrm.cli.notifier.subprocess.run", fake_run)
    notifier = AlertNotifier(
        notify=True,
        exec_command="echo 'hello world'",
        bell_stream=bell_stream,
        error_stream=error_stream,
        platform_name="linux",
    )
    alarm = _alarm(
        "aaaaaaaa",
        trigger=datetime(2026, 12, 23, 1, 30, tzinfo=UTC),
        label="Focus",
    )

    notifier.notify(alarm)

    assert bell_stream.getvalue() == "\a"
    assert error_stream.getvalue() == ""
    assert len(calls) == 2
    first_argv, first_kwargs = calls[0]
    assert first_argv == [
        "notify-send",
        "alrm",
        "Focus (aaaaaaaa) at 2026-12-23T01:30:00+00:00",
    ]
    assert first_kwargs == {
        "shell": False,
        "timeout": 10.0,
        "capture_output": True,
        "text": True,
        "check": False,
    }
    second_argv, second_kwargs = calls[1]
    assert second_argv == ["echo", "hello world"]
    assert second_kwargs == first_kwargs


def test_given_subprocess_failures_when_notifying_then_diagnostics_without_raising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bell_stream = io.StringIO()
    error_stream = io.StringIO()
    outcomes: list[BaseException | subprocess.CompletedProcess[str]] = [
        OSError("missing executable"),
        subprocess.TimeoutExpired(["missing-cmd"], 10),
        subprocess.CompletedProcess(["missing-cmd"], 2, "", "error"),
    ]

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        outcome = outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr("alrm.cli.notifier.subprocess.run", fake_run)
    notifier = AlertNotifier(
        exec_command="missing-cmd",
        bell_stream=bell_stream,
        error_stream=error_stream,
        platform_name="linux",
    )
    alarm = _alarm("aaaaaaaa")

    for _ in range(3):
        notifier.notify(alarm)

    assert bell_stream.getvalue() == "\a\a\a"
    assert "exec hook command failed: missing executable" in error_stream.getvalue()
    assert "exec hook command timed out after 10s" in error_stream.getvalue()
    assert "exec hook command exited with status 2" in error_stream.getvalue()


def test_given_failing_os_notify_when_exec_hook_succeeds_then_hook_still_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error_stream = io.StringIO()
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        if len(calls) == 1:
            raise OSError("notify-send missing")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr("alrm.cli.notifier.subprocess.run", fake_run)
    notifier = AlertNotifier(
        notify=True,
        exec_command="echo ok",
        bell_stream=io.StringIO(),
        error_stream=error_stream,
        platform_name="linux",
    )

    notifier.notify(_alarm("aaaaaaaa"))

    assert len(calls) == 2
    assert calls[1] == ["echo", "ok"]
    assert "notification command failed: notify-send missing" in error_stream.getvalue()


def test_given_unsupported_platform_when_notifying_twice_then_one_diagnostic_and_bell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr("alrm.cli.notifier.subprocess.run", fake_run)
    bell_stream = io.StringIO()
    error_stream = io.StringIO()
    notifier = AlertNotifier(
        notify=True,
        bell_stream=bell_stream,
        error_stream=error_stream,
        platform_name="win32",
    )

    notifier.notify(_alarm("aaaaaaaa"))
    notifier.notify(_alarm("aaaaaaaa"))

    assert calls == []
    assert bell_stream.getvalue() == "\a\a"
    assert error_stream.getvalue().count("not supported") == 1


def test_given_platform_and_sound_path_when_building_sound_argv_then_uses_platform_players() -> (
    None
):
    assert build_sound_argv("darwin") == ["afplay", "/System/Library/Sounds/Glass.aiff"]
    assert build_sound_argv("linux") == [
        "paplay",
        "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga",
    ]
    assert build_sound_argv("win32") is None
    assert build_sound_argv("darwin", "/tmp/chime.wav") == ["afplay", "/tmp/chime.wav"]
    assert build_sound_argv("linux", "   ") is None


def test_given_command_sound_player_when_ringing_then_repeats_without_overlap_and_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bell_stream = io.StringIO()
    error_stream = io.StringIO()
    processes: list[FakeProcess] = []
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_popen(argv: list[str], **kwargs: object) -> FakeProcess:
        calls.append((argv, kwargs))
        process = FakeProcess(argv)
        processes.append(process)
        return process

    monkeypatch.setattr("alrm.cli.sound.subprocess.Popen", fake_popen)
    player = CommandSoundPlayer(
        bell_stream=bell_stream,
        error_stream=error_stream,
        platform_name="linux",
    )

    player.update(True)
    assert len(calls) == 1
    assert calls[0][0] == [
        "paplay",
        "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga",
    ]
    assert calls[0][1] == {
        "shell": False,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }

    player.update(True)
    assert len(calls) == 1
    assert processes[0].terminated is False

    processes[0].returncode = 0
    player.update(True)
    assert len(calls) == 2

    player.update(False)
    assert processes[1].terminated is True
    assert processes[1].wait_calls == 1

    player.update(True)
    assert len(calls) == 3
    player.close()
    assert processes[2].terminated is True
    assert processes[2].wait_calls == 1
    assert bell_stream.getvalue() == ""
    assert error_stream.getvalue() == ""


def test_given_spawn_failure_when_updating_sound_then_repeating_bell_fallback_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bell_stream = io.StringIO()
    error_stream = io.StringIO()
    spawn_count = 0

    def failing_popen(argv: list[str], **kwargs: object) -> FakeProcess:
        nonlocal spawn_count
        spawn_count += 1
        raise OSError("afplay missing")

    monkeypatch.setattr("alrm.cli.sound.subprocess.Popen", failing_popen)
    player = CommandSoundPlayer(
        bell_stream=bell_stream,
        error_stream=error_stream,
        platform_name="darwin",
    )

    player.update(True)
    player.update(True)
    player.update(False)
    player.close()

    assert spawn_count == 1
    assert bell_stream.getvalue() == "\a\a"
    assert error_stream.getvalue().count("falling back to terminal bell") == 1
    assert "afplay missing" in error_stream.getvalue()


def test_given_sound_exits_nonzero_when_updating_then_falls_back_without_respawn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bell_stream = io.StringIO()
    error_stream = io.StringIO()
    processes: list[FakeProcess] = []

    def fake_popen(argv: list[str], **kwargs: object) -> FakeProcess:
        process = FakeProcess(argv, returncode=2)
        processes.append(process)
        return process

    monkeypatch.setattr("alrm.cli.sound.subprocess.Popen", fake_popen)
    player = CommandSoundPlayer(
        bell_stream=bell_stream,
        error_stream=error_stream,
        platform_name="linux",
    )

    player.update(True)
    player.update(True)
    player.update(True)

    assert len(processes) == 1
    assert bell_stream.getvalue() == "\a\a"
    assert "exited with status 2" in error_stream.getvalue()


def test_given_play_once_when_sound_succeeds_or_fails_then_runs_once_or_bells_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []

    def successful_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr("alrm.cli.sound.subprocess.run", successful_run)
    bell_stream = io.StringIO()
    error_stream = io.StringIO()
    player = CommandSoundPlayer(
        bell_stream=bell_stream,
        error_stream=error_stream,
        platform_name="darwin",
    )

    player.play_once()

    assert calls == [
        (
            ["afplay", "/System/Library/Sounds/Glass.aiff"],
            {
                "shell": False,
                "timeout": 10.0,
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "check": False,
            },
        )
    ]
    assert bell_stream.getvalue() == ""
    assert error_stream.getvalue() == ""

    def failing_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise OSError("player missing")

    monkeypatch.setattr("alrm.cli.sound.subprocess.run", failing_run)
    failing_bell = io.StringIO()
    failing_errors = io.StringIO()
    failing_player = CommandSoundPlayer(
        bell_stream=failing_bell,
        error_stream=failing_errors,
        platform_name="linux",
    )

    failing_player.play_once()

    assert failing_bell.getvalue() == "\a"
    assert "falling back to terminal bell" in failing_errors.getvalue()

    unsupported_bell = io.StringIO()
    unsupported_errors = io.StringIO()
    unsupported = CommandSoundPlayer(
        bell_stream=unsupported_bell,
        error_stream=unsupported_errors,
        platform_name="win32",
    )
    unsupported.play_once()
    unsupported.close()

    assert unsupported_bell.getvalue() == "\a"
    assert "not available" in unsupported_errors.getvalue()


def test_given_missing_sound_when_cli_watch_once_json_then_pure_json_and_bell_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [_alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC))],
    )
    calls: list[list[str]] = []

    def failing_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        raise OSError("sound file missing")

    monkeypatch.setattr("alrm.cli.sound.subprocess.run", failing_run)

    code = main(
        [
            "--store",
            str(state_path),
            "watch",
            "--once",
            "--sound",
            "/missing/sound.wav",
            "--json",
        ],
        clock=MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
    )

    captured = capsys.readouterr()
    assert code == 0
    lines = captured.out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["event"] == "ringing"
    assert "\a" in captured.err
    assert "falling back to terminal bell" in captured.err
    assert len(calls) == 1
    assert calls[0][1] == "/missing/sound.wav"
    assert JsonAlarmStore(state_path).load_all()[0].status is AlarmStatus.RINGING


def test_given_due_alarm_when_cli_watch_once_json_then_emits_jsonl_and_persists_ringing(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [
            _alarm(
                "aaaaaaaa",
                trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC),
                label="Morning",
            )
        ],
    )
    clock = MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    sound = FakeSound()

    code = main(
        ["--store", str(state_path), "watch", "--once", "--json"],
        clock=clock,
        sound=sound,
    )

    captured = capsys.readouterr()
    assert code == 0
    lines = captured.out.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "event": "ringing",
        "alarm": {
            "id": "aaaaaaaa",
            "label": "Morning",
            "timezone": "UTC",
            "status": "ringing",
            "next_trigger_at": "2026-12-22T09:00:00+00:00",
        },
    }
    assert "\a" in captured.err
    assert sound.updates == []
    assert sound.play_once_calls == 1
    assert sound.close_calls == 1
    assert JsonAlarmStore(state_path).load_all()[0].status is AlarmStatus.RINGING


def test_given_no_due_alarm_when_cli_watch_once_json_then_no_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "missing" / "alarms.json"
    clock = MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    sound = FakeSound()

    code = main(
        ["--store", str(state_path), "watch", "--once", "--json"],
        clock=clock,
        sound=sound,
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == ""
    assert captured.err == ""
    assert sound.updates == []
    assert sound.play_once_calls == 0
    assert sound.close_calls == 1
    assert not state_path.exists()


def test_given_due_alarm_when_cli_watch_once_human_then_prints_line_and_bell(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [_alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC), label="Morning")],
    )
    sound = FakeSound()

    code = main(
        ["--store", str(state_path), "watch", "--once"],
        clock=MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
        sound=sound,
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == (
        "Watching 1 alarm. Next trigger: 2026-12-22T09:00:00+00:00 (aaaaaaaa).\n"
        "ringing aaaaaaaa 2026-12-22T09:00:00+00:00 UTC Morning\n"
    )
    assert "\a" in captured.err
    assert sound.play_once_calls == 1
    assert sound.close_calls == 1


def test_given_no_alarms_when_cli_watch_once_human_then_prints_empty_summary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "missing" / "alarms.json"
    sound = FakeSound()

    code = main(
        ["--store", str(state_path), "watch", "--once"],
        clock=MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
        sound=sound,
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "Watching 0 alarms. Next trigger: none.\n"
    assert captured.err == ""
    assert sound.play_once_calls == 0
    assert sound.close_calls == 1


def test_given_invalid_interval_when_cli_watch_then_typed_error_envelope(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [_alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 11, 0, tzinfo=UTC))],
    )
    clock = MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC))

    for raw_interval in ["abc", "0", "-1", "nan", "inf"]:
        code = main(
            ["--store", str(state_path), "watch", "--interval", raw_interval, "--json"],
            clock=clock,
        )
        captured = capsys.readouterr()
        assert code == 2
        assert captured.err == ""
        assert json.loads(captured.out)["error"]["code"] == "INVALID_TIME"

    code = main(
        ["--store", str(state_path), "watch", "--interval", "0"],
        clock=clock,
    )
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert JsonAlarmStore(state_path).load_all()[0].status is AlarmStatus.SCHEDULED


def test_given_invalid_exec_when_cli_watch_then_invalid_alarm_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    clock = MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC))

    for command in ['echo "unclosed', "   "]:
        code = main(
            [
                "--store",
                str(state_path),
                "watch",
                "--once",
                "--exec",
                command,
                "--json",
            ],
            clock=clock,
        )
        captured = capsys.readouterr()
        assert code == 2
        assert captured.err == ""
        assert json.loads(captured.out)["error"]["code"] == "INVALID_ALARM"


def test_given_exec_and_notify_when_cli_watch_once_then_commands_run_without_shell(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    label = "Focus; echo bad"
    _seed(
        state_path,
        [_alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC), label=label)],
    )
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr("alrm.cli.notifier.subprocess.run", fake_run)
    sound = FakeSound()
    code = main(
        [
            "--store",
            str(state_path),
            "watch",
            "--once",
            "--notify",
            "--exec",
            "echo 'hello world'",
            "--json",
        ],
        clock=MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
        sound=sound,
    )

    captured = capsys.readouterr()
    assert code == 0
    lines = captured.out.splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["event"] == "ringing"
    assert event["alarm"]["id"] == "aaaaaaaa"
    assert len(calls) == 2
    assert calls[0][0][0] in {"osascript", "notify-send"}
    assert f"{label} (aaaaaaaa) at 2026-12-22T09:00:00+00:00" in calls[0][0]
    assert calls[1][0] == ["echo", "hello world"]
    assert all(kwargs["shell"] is False for _argv, kwargs in calls)
    assert sound.play_once_calls == 1
    assert sound.close_calls == 1


def test_given_failing_exec_when_cli_watch_once_then_event_still_emitted_and_exit_zero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [_alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC))],
    )

    def failing_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise OSError("missing command")

    monkeypatch.setattr("alrm.cli.notifier.subprocess.run", failing_run)
    sound = FakeSound()
    code = main(
        [
            "--store",
            str(state_path),
            "watch",
            "--once",
            "--exec",
            "missing-cmd",
            "--json",
        ],
        clock=MutableClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
        sound=sound,
    )

    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["event"] == "ringing"
    assert "\a" in captured.err
    assert "exec hook command failed: missing command" in captured.err
    assert sound.play_once_calls == 1
    assert sound.close_calls == 1
    assert JsonAlarmStore(state_path).load_all()[0].status is AlarmStatus.RINGING


def test_given_watch_signals_when_real_process_runs_then_exits_zero_with_valid_state(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "alarms.json"

    for sig in [signal.SIGINT, signal.SIGTERM]:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "alrm",
                "--store",
                str(state_path),
                "watch",
                "--interval",
                "0.05",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.3)
            assert process.poll() is None
            process.send_signal(sig)
            process.communicate(timeout=5)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

        assert process.returncode == 0
        if state_path.exists():
            assert JsonAlarmStore(state_path).load_all() == []
