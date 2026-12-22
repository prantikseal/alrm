from __future__ import annotations

import argparse

from alrm.cli import presenter
from alrm.errors import InvalidAlarmError
from alrm.service import AlarmService


def _parse_minutes(raw: str) -> int:
    try:
        minutes = int(raw)
    except ValueError as error:
        raise InvalidAlarmError("snooze minutes must be a positive integer") from error
    if minutes <= 0:
        raise InvalidAlarmError("snooze minutes must be a positive integer")
    return minutes


def execute(args: argparse.Namespace, service: AlarmService) -> str:
    command: str = args.command
    json_output = bool(args.json_output)

    if command == "set":
        alarm = service.set_alarm(
            str(args.time),
            label=args.label,
            timezone_name=args.timezone_name,
        )
        return presenter.alarm_json(alarm) if json_output else presenter.format_alarm_line(alarm)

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
