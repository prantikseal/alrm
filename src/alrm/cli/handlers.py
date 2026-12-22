from __future__ import annotations

import argparse
import math
import signal
import threading
from types import FrameType

from alrm.cli import presenter
from alrm.errors import InvalidAlarmError, InvalidTimeError
from alrm.service import AlarmService


def _parse_minutes(raw: str) -> int:
    try:
        minutes = int(raw)
    except ValueError as error:
        raise InvalidAlarmError("snooze minutes must be a positive integer") from error
    if minutes <= 0:
        raise InvalidAlarmError("snooze minutes must be a positive integer")
    return minutes


def _parse_interval(raw: str) -> float:
    try:
        interval = float(raw)
    except ValueError as error:
        raise InvalidTimeError("interval must be a positive number") from error
    if not math.isfinite(interval) or interval <= 0:
        raise InvalidTimeError("interval must be a positive number")
    return interval


def run_watch(args: argparse.Namespace, service: AlarmService) -> int:
    interval = _parse_interval(str(args.interval))
    stop_event = threading.Event()

    def handle_sigterm(_signum: int, _frame: FrameType | None) -> None:
        stop_event.set()

    previous_handler = signal.signal(signal.SIGTERM, handle_sigterm)
    json_output = bool(args.json_output)
    watch_events = service.watch(
        interval=interval,
        once=bool(args.once),
        stop_event=stop_event,
    )
    try:
        if not json_output:
            print(presenter.format_watch_header(service.list_alarms()), flush=True)
        for alarm in watch_events:
            if json_output:
                print(presenter.watch_event_json(alarm), flush=True)
            else:
                print(presenter.format_alarm_line(alarm), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        watch_events.close()
        signal.signal(signal.SIGTERM, previous_handler)
    return 0


def execute(args: argparse.Namespace, service: AlarmService) -> str:
    command: str = args.command
    json_output = bool(args.json_output)

    if command == "set":
        alarm = service.set_alarm(
            str(args.time),
            label=args.label,
            timezone_name=args.timezone_name,
        )
        if json_output:
            return presenter.alarm_json(alarm)
        feedback = presenter.format_set_feedback(service.time_remaining(alarm))
        return f"{presenter.format_alarm_line(alarm)}\n{feedback}"

    if command == "list":
        alarms = service.list_alarms(include_all=bool(args.include_all))
        return (
            presenter.alarm_list_json(alarms)
            if json_output
            else presenter.format_alarm_list(alarms)
        )

    if command == "cancel":
        alarm = service.cancel_alarm(str(args.id))
        return presenter.alarm_json(alarm) if json_output else presenter.format_alarm_line(alarm)

    if command == "snooze":
        minutes = _parse_minutes(str(args.minutes))
        alarm = service.snooze_alarm(str(args.id), minutes=minutes)
        return presenter.alarm_json(alarm) if json_output else presenter.format_alarm_line(alarm)

    if command == "dismiss":
        alarm = service.dismiss_alarm(str(args.id))
        return presenter.alarm_json(alarm) if json_output else presenter.format_alarm_line(alarm)

    raise InvalidAlarmError(f"unknown command: {command}")
