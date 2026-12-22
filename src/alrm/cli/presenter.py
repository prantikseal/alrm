from __future__ import annotations

import json
import math
from collections.abc import Sequence
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

from alrm.errors import AppError
from alrm.types import Alarm

_TABLE_HEADERS = ["STATUS", "ID", "NEXT_TRIGGER", "TIMEZONE", "LABEL"]


def format_local_time(alarm: Alarm) -> str:
    return alarm.next_trigger_at.astimezone(ZoneInfo(alarm.timezone)).isoformat(timespec="seconds")


def format_utc_time(alarm: Alarm) -> str:
    return alarm.next_trigger_at.astimezone(UTC).isoformat(timespec="seconds")


def alarm_to_dict(alarm: Alarm) -> dict[str, object]:
    return {
        "id": alarm.id,
        "label": alarm.label,
        "timezone": alarm.timezone,
        "status": alarm.status.value,
        "next_trigger_at": format_utc_time(alarm),
    }


def format_alarm_line(alarm: Alarm) -> str:
    label = alarm.label if alarm.label is not None else "-"
    return f"{alarm.status.value} {alarm.id} {format_local_time(alarm)} {alarm.timezone} {label}"


def format_duration(delta: timedelta) -> str:
    total_seconds = math.ceil(delta.total_seconds())
    if total_seconds <= 0:
        return "0s"
    days, remainder = divmod(total_seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if seconds:
        parts.append(f"{seconds}s")
    return " ".join(parts)


def format_set_feedback(remaining: timedelta) -> str:
    return f"Rings in {format_duration(remaining)}. alrm watch must be running to hear it."


def format_bulk_result(action: str, count: int) -> str:
    verb = "Dismissed" if action == "dismiss" else "Cancelled"
    noun = "alarm" if count == 1 else "alarms"
    return f"{verb} {count} {noun}."


def bulk_result_json(action: str, count: int) -> str:
    return json.dumps({"action": action, "count": count}, ensure_ascii=False)


def format_watch_header(alarms: Sequence[Alarm]) -> str:
    if not alarms:
        return "Watching 0 alarms. Next trigger: none."
    noun = "alarm" if len(alarms) == 1 else "alarms"
    first = alarms[0]
    return f"Watching {len(alarms)} {noun}. Next trigger: {format_local_time(first)} ({first.id})."


def format_alarm_list(alarms: Sequence[Alarm]) -> str:
    if not alarms:
        return "No alarms."
    rows = [
        [
            alarm.status.value,
            alarm.id,
            format_local_time(alarm),
            alarm.timezone,
            alarm.label or "-",
        ]
        for alarm in alarms
    ]
    table_rows = [_TABLE_HEADERS, *rows]
    widths = [max(len(row[column]) for row in table_rows) for column in range(len(_TABLE_HEADERS))]
    lines = [
        "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        for row in table_rows
    ]
    return "\n".join(lines)


def alarm_json(alarm: Alarm) -> str:
    return json.dumps({"alarm": alarm_to_dict(alarm)}, ensure_ascii=False)


def alarm_list_json(alarms: Sequence[Alarm]) -> str:
    return json.dumps(
        {"alarms": [alarm_to_dict(alarm) for alarm in alarms]},
        ensure_ascii=False,
    )


def watch_event_json(alarm: Alarm) -> str:
    return json.dumps({"event": "ringing", "alarm": alarm_to_dict(alarm)}, ensure_ascii=False)


def error_json(error: AppError) -> str:
    return json.dumps(
        {"error": {"code": error.code.value, "message": error.message}},
        ensure_ascii=False,
    )
