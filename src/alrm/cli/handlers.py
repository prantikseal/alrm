from __future__ import annotations

import argparse
import math
import signal
import sys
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


def _confirm_bulk_action(
    verb: str,
    count: int,
    *,
    assume_yes: bool,
    json_output: bool,
) -> bool:
    if assume_yes or count == 0:
        return True
    if json_output or not sys.stdin.isatty():
        raise InvalidAlarmError(
            "bulk actions need a terminal for confirmation; pass --yes to proceed"
        )
    noun = "alarm" if count == 1 else "alarms"
    sys.stderr.write(f"{verb} {count} {noun}? [y/N] ")
    sys.stderr.flush()
    try:
        response = sys.stdin.readline()
    except KeyboardInterrupt:
        sys.stderr.write("\nAborted.\n")
        sys.stderr.flush()
        return False
    if response.strip().lower() in {"y", "yes"}:
        return True
    sys.stderr.write("Aborted.\n")
    sys.stderr.flush()
    return False


def _execute_bulk(
    action: str,
    args: argparse.Namespace,
    service: AlarmService,
    json_output: bool,
) -> str | None:
    if action == "dismiss":
        preview_ids = service.dismissable_alarm_ids()
        if not preview_ids:
            count = 0
        else:
            if not _confirm_bulk_action(
                "Dismiss",
                len(preview_ids),
                assume_yes=bool(args.assume_yes),
                json_output=json_output,
            ):
                return None
            count = service.dismiss_alarms(preview_ids)
    else:
        preview_ids = service.cancellable_alarm_ids()
        if not preview_ids:
            count = 0
        else:
            if not _confirm_bulk_action(
                "Cancel",
                len(preview_ids),
                assume_yes=bool(args.assume_yes),
                json_output=json_output,
            ):
                return None
            count = service.cancel_alarms(preview_ids)
    return (
        presenter.bulk_result_json(action, count)
        if json_output
        else presenter.format_bulk_result(action, count)
    )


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


def execute(args: argparse.Namespace, service: AlarmService) -> str | None:
    command: str = args.command
    json_output = bool(args.json_output)

    if command == "clear":
        raise InvalidAlarmError(
            "'clear' is not supported; use 'alrm dismiss --all' or 'alrm cancel --all'"
        )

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

    if command in {"cancel", "dismiss"}:
        target = args.id
        all_alarms = bool(args.all_alarms)
        if (target is not None) == all_alarms:
            raise InvalidAlarmError("exactly one of TARGET or --all is required")
        if all_alarms:
            return _execute_bulk(command, args, service, json_output)
        if command == "cancel":
            alarm = service.cancel_alarm(str(target))
        else:
            alarm = service.dismiss_alarm(str(target))
        return presenter.alarm_json(alarm) if json_output else presenter.format_alarm_line(alarm)

    if command == "snooze":
        minutes = _parse_minutes(str(args.minutes))
        alarm = service.snooze_alarm(str(args.id), minutes=minutes)
        return presenter.alarm_json(alarm) if json_output else presenter.format_alarm_line(alarm)

    raise InvalidAlarmError(f"unknown command: {command}")
