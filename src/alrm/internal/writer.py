from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import UTC, datetime

from alrm.errors import InvalidAlarmError, InvalidAlarmStateError, InvalidTimeError
from alrm.internal import reader
from alrm.internal.util import parse_duration
from alrm.types import Alarm, AlarmStatus

_SNOOZABLE_STATUSES = frozenset({AlarmStatus.SCHEDULED, AlarmStatus.RINGING, AlarmStatus.SNOOZED})


def _replace_alarm(alarms: Sequence[Alarm], updated: Alarm) -> list[Alarm]:
    return [updated if alarm.id == updated.id else alarm for alarm in alarms]


def cancel_alarm(alarms: Sequence[Alarm], alarm_id: str) -> tuple[list[Alarm], Alarm]:
    alarm = reader.resolve_alarm(alarms, alarm_id)
    if alarm.status not in reader.CANCELLABLE_STATUSES:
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
    if alarm.status not in reader.DISMISSABLE_STATUSES:
        raise InvalidAlarmStateError(
            f"cannot dismiss alarm {alarm.id} in status {alarm.status.value}"
        )
    updated = replace(alarm, status=AlarmStatus.DISMISSED)
    return _replace_alarm(alarms, updated), updated


def _bulk_transition(
    alarms: Sequence[Alarm],
    alarm_ids: Collection[str],
    eligible_statuses: frozenset[AlarmStatus],
    target_status: AlarmStatus,
) -> tuple[list[Alarm], int]:
    target_ids = set(alarm_ids)
    updated_alarms: list[Alarm] = []
    changed = 0
    for alarm in alarms:
        if alarm.id in target_ids and alarm.status in eligible_statuses:
            updated_alarms.append(replace(alarm, status=target_status))
            changed += 1
        else:
            updated_alarms.append(alarm)
    return updated_alarms, changed


def cancel_alarms(
    alarms: Sequence[Alarm],
    alarm_ids: Collection[str],
) -> tuple[list[Alarm], int]:
    return _bulk_transition(
        alarms,
        alarm_ids,
        reader.CANCELLABLE_STATUSES,
        AlarmStatus.CANCELLED,
    )


def dismiss_alarms(
    alarms: Sequence[Alarm],
    alarm_ids: Collection[str],
) -> tuple[list[Alarm], int]:
    return _bulk_transition(
        alarms,
        alarm_ids,
        reader.DISMISSABLE_STATUSES,
        AlarmStatus.DISMISSED,
    )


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
