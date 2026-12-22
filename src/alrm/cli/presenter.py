from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC
from zoneinfo import ZoneInfo

from alrm.errors import AppError
from alrm.types import Alarm

_TABLE_HEADERS = ["STATUS", "ID", "NEXT_TRIGGER", "TIMEZONE", "LABEL"]


def alarm_to_dict(alarm: Alarm) -> dict[str, object]:
    return {
        "id": alarm.id,
        "label": alarm.label,
        "timezone": alarm.timezone,
        "status": alarm.status.value,
        "next_trigger_at": alarm.next_trigger_at.astimezone(UTC).isoformat(),
    }


def _local_iso(alarm: Alarm) -> str:
    return alarm.next_trigger_at.astimezone(ZoneInfo(alarm.timezone)).isoformat()


def format_alarm_line(alarm: Alarm) -> str:
    label = alarm.label if alarm.label is not None else "-"
    return f"{alarm.status.value} {alarm.id} {_local_iso(alarm)} {alarm.timezone} {label}"


def format_alarm_list(alarms: Sequence[Alarm]) -> str:
    if not alarms:
        return "No alarms."
    rows = [
        [alarm.status.value, alarm.id, _local_iso(alarm), alarm.timezone, alarm.label or "-"]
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
