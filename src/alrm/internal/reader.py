from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from alrm.errors import AlarmNotFoundError, AmbiguousAlarmIdError, InvalidAlarmError
from alrm.types import Alarm, AlarmStatus

ACTIVE_STATUSES = frozenset({AlarmStatus.SCHEDULED, AlarmStatus.SNOOZED, AlarmStatus.RINGING})
DUE_STATUSES = frozenset({AlarmStatus.SCHEDULED, AlarmStatus.SNOOZED})
CANCELLABLE_STATUSES = frozenset({AlarmStatus.SCHEDULED, AlarmStatus.SNOOZED, AlarmStatus.RINGING})
DISMISSABLE_STATUSES = frozenset({AlarmStatus.RINGING, AlarmStatus.SNOOZED})


def _sort_key(alarm: Alarm) -> tuple[datetime, str]:
    return (alarm.next_trigger_at, alarm.id)


def list_alarms(alarms: Sequence[Alarm], *, include_all: bool = False) -> list[Alarm]:
    selected = [alarm for alarm in alarms if include_all or alarm.status in ACTIVE_STATUSES]
    return sorted(selected, key=_sort_key)


def cancellable_alarms(alarms: Sequence[Alarm]) -> list[Alarm]:
    return [alarm for alarm in alarms if alarm.status in CANCELLABLE_STATUSES]


def dismissable_alarms(alarms: Sequence[Alarm]) -> list[Alarm]:
    return [alarm for alarm in alarms if alarm.status in DISMISSABLE_STATUSES]


def _describe_matches(matches: Sequence[Alarm]) -> str:
    ordered = sorted(matches, key=lambda alarm: alarm.id)
    return ", ".join(
        f"{alarm.id} ({alarm.label if alarm.label is not None else '-'})" for alarm in ordered
    )


def resolve_alarm(alarms: Sequence[Alarm], identifier: str) -> Alarm:
    if not identifier.strip():
        raise InvalidAlarmError("alarm id or label must not be empty")

    id_matches = [alarm for alarm in alarms if alarm.id.startswith(identifier)]
    if len(id_matches) == 1:
        return id_matches[0]
    if len(id_matches) > 1:
        raise AmbiguousAlarmIdError(
            f"ambiguous alarm identifier {identifier!r} matches: {_describe_matches(id_matches)}"
        )

    folded_label = identifier.casefold()
    label_matches = [
        alarm
        for alarm in alarms
        if alarm.status in ACTIVE_STATUSES
        and alarm.label is not None
        and alarm.label.casefold() == folded_label
    ]
    if len(label_matches) == 1:
        return label_matches[0]
    if len(label_matches) > 1:
        raise AmbiguousAlarmIdError(
            f"ambiguous alarm identifier {identifier!r} matches: {_describe_matches(label_matches)}"
        )
    raise AlarmNotFoundError(f"alarm not found: {identifier}")


def find_due_alarms(alarms: Sequence[Alarm], now_utc: datetime) -> list[Alarm]:
    normalized_now = now_utc.astimezone(UTC)
    due = [
        alarm
        for alarm in alarms
        if alarm.status in DUE_STATUSES and alarm.next_trigger_at <= normalized_now
    ]
    return sorted(due, key=_sort_key)
