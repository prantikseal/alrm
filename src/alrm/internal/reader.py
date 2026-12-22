from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from alrm.errors import AlarmNotFoundError, AmbiguousAlarmIdError, InvalidAlarmError
from alrm.types import Alarm, AlarmStatus

ACTIVE_STATUSES = frozenset({AlarmStatus.SCHEDULED, AlarmStatus.SNOOZED, AlarmStatus.RINGING})
DUE_STATUSES = frozenset({AlarmStatus.SCHEDULED, AlarmStatus.SNOOZED})


def _sort_key(alarm: Alarm) -> tuple[datetime, str]:
    return (alarm.next_trigger_at, alarm.id)


def list_alarms(alarms: Sequence[Alarm], *, include_all: bool = False) -> list[Alarm]:
    selected = [alarm for alarm in alarms if include_all or alarm.status in ACTIVE_STATUSES]
    return sorted(selected, key=_sort_key)


def resolve_alarm(alarms: Sequence[Alarm], alarm_id: str) -> Alarm:
    if not alarm_id.strip():
        raise InvalidAlarmError("alarm id must not be empty")
    matches = [alarm for alarm in alarms if alarm.id.startswith(alarm_id)]
    if not matches:
        raise AlarmNotFoundError(f"alarm not found: {alarm_id}")
    if len(matches) > 1:
        raise AmbiguousAlarmIdError(f"ambiguous alarm id: {alarm_id}")
    return matches[0]


def find_due_alarms(alarms: Sequence[Alarm], now_utc: datetime) -> list[Alarm]:
    normalized_now = now_utc.astimezone(UTC)
    due = [
        alarm
        for alarm in alarms
        if alarm.status in DUE_STATUSES and alarm.next_trigger_at <= normalized_now
    ]
    return sorted(due, key=_sort_key)
