from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime

from alrm.errors import InvalidAlarmError, InvalidAlarmStateError, InvalidTimeError
from alrm.internal import reader
from alrm.internal.util import parse_duration
from alrm.types import Alarm, AlarmStatus

_CANCELLABLE_STATUSES = frozenset({AlarmStatus.SCHEDULED, AlarmStatus.RINGING, AlarmStatus.SNOOZED})
_SNOOZABLE_STATUSES = frozenset({AlarmStatus.SCHEDULED, AlarmStatus.RINGING, AlarmStatus.SNOOZED})
_DISMISSABLE_STATUSES = frozenset({AlarmStatus.RINGING, AlarmStatus.SNOOZED})


def _replace_alarm(alarms: Sequence[Alarm], updated: Alarm) -> list[Alarm]:
    return [updated if alarm.id == updated.id else alarm for alarm in alarms]


def cancel_alarm(alarms: Sequence[Alarm], alarm_id: str) -> tuple[list[Alarm], Alarm]:
    alarm = reader.resolve_alarm(alarms, alarm_id)
    if alarm.status not in _CANCELLABLE_STATUSES:
        raise InvalidAlarmStateError(
            f"cannot cancel alarm {alarm.id} in status {alarm.status.value}"
        )
    updated = replace(alarm, status=AlarmStatus.CANCELLED)
    return _replace_alarm(alarms, updated), updated


def snooze_alarm(
    alarms: Sequence[Alarm],
    alarm_id: str,
    minutes: int,
    now_utc: datetime,
) -> tuple[list[Alarm], Alarm]:
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes <= 0:
        raise InvalidAlarmError("snooze minutes must be a positive integer")
    try:
        duration = parse_duration(f"{minutes}m")
    except InvalidTimeError as error:
        raise InvalidAlarmError("snooze minutes are too large") from error
    alarm = reader.resolve_alarm(alarms, alarm_id)
    if alarm.status not in _SNOOZABLE_STATUSES:
        raise InvalidAlarmStateError(
            f"cannot snooze alarm {alarm.id} in status {alarm.status.value}"
        )
    try:
        next_trigger = now_utc.astimezone(UTC) + duration
    except OverflowError as error:
        raise InvalidAlarmError("snooze minutes are too large") from error
    updated = replace(alarm, status=AlarmStatus.SNOOZED, next_trigger_at=next_trigger)
    return _replace_alarm(alarms, updated), updated


def dismiss_alarm(alarms: Sequence[Alarm], alarm_id: str) -> tuple[list[Alarm], Alarm]:
    alarm = reader.resolve_alarm(alarms, alarm_id)
    if alarm.status not in _DISMISSABLE_STATUSES:
        raise InvalidAlarmStateError(
            f"cannot dismiss alarm {alarm.id} in status {alarm.status.value}"
        )
    updated = replace(alarm, status=AlarmStatus.DISMISSED)
    return _replace_alarm(alarms, updated), updated


def mark_due_alarms_ringing(
    alarms: Sequence[Alarm],
    now_utc: datetime,
) -> tuple[list[Alarm], list[Alarm]]:
    due = reader.find_due_alarms(alarms, now_utc)
    if not due:
        return list(alarms), []
    ringing_by_id = {alarm.id: replace(alarm, status=AlarmStatus.RINGING) for alarm in due}
    updated_alarms = [ringing_by_id.get(alarm.id, alarm) for alarm in alarms]
    newly_ringing = [ringing_by_id[alarm.id] for alarm in due]
    return updated_alarms, newly_ringing
