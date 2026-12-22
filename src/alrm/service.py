from __future__ import annotations

import math
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from alrm.errors import InvalidAlarmError, InvalidTimeError
from alrm.internal import reader, writer
from alrm.internal.store import JsonAlarmStore
from alrm.internal.util import (
    SystemClock,
    SystemSleeper,
    generate_alarm_id,
    next_absolute_trigger,
    parse_absolute_time,
    parse_relative_duration,
    resolve_timezone_name,
)
from alrm.types import Alarm, AlarmStatus, AlarmStore, Clock, Notifier, Sleeper


class AlarmService:
    def __init__(
        self,
        store: AlarmStore,
        *,
        clock: Clock | None = None,
        sleeper: Sleeper | None = None,
        notifier: Notifier | None = None,
    ) -> None:
        self._store = store
        self._clock = clock if clock is not None else SystemClock()
        self._sleeper = sleeper if sleeper is not None else SystemSleeper()
        self._notifier = notifier

    def _now_utc(self) -> datetime:
        now = self._clock.now()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidTimeError("clock must return a timezone-aware datetime")
        return now.astimezone(UTC)

    def set_alarm(
        self,
        time_text: str,
        *,
        label: str | None = None,
        timezone_name: str | None = None,
    ) -> Alarm:
        if label is not None and not label.strip():
            raise InvalidAlarmError("alarm label must not be blank")
        resolved_timezone = resolve_timezone_name(timezone_name)
        now_utc = self._now_utc()
        if time_text.startswith("+"):
            trigger = now_utc + parse_relative_duration(time_text)
        else:
            wall_time = parse_absolute_time(time_text)
            trigger = next_absolute_trigger(wall_time, resolved_timezone, now_utc)

        with self._store.lock():
            alarms = self._store.load_all()
            alarm = Alarm(
                id=generate_alarm_id({existing.id for existing in alarms}),
                label=label,
                timezone=resolved_timezone,
                status=AlarmStatus.SCHEDULED,
                next_trigger_at=trigger,
            )
            self._store.save_all([*alarms, alarm])
        return alarm

    def list_alarms(self, *, include_all: bool = False) -> list[Alarm]:
        return reader.list_alarms(self._store.load_all(), include_all=include_all)

    def get_alarm(self, alarm_id: str) -> Alarm:
        return reader.resolve_alarm(self._store.load_all(), alarm_id)

    def cancel_alarm(self, alarm_id: str) -> Alarm:
        with self._store.lock():
            alarms, updated = writer.cancel_alarm(self._store.load_all(), alarm_id)
            self._store.save_all(alarms)
        return updated

    def snooze_alarm(self, alarm_id: str, minutes: int = 5) -> Alarm:
        now_utc = self._now_utc()
        with self._store.lock():
            alarms, updated = writer.snooze_alarm(
                self._store.load_all(), alarm_id, minutes, now_utc
            )
            self._store.save_all(alarms)
        return updated

    def dismiss_alarm(self, alarm_id: str) -> Alarm:
        with self._store.lock():
            alarms, updated = writer.dismiss_alarm(self._store.load_all(), alarm_id)
            self._store.save_all(alarms)
        return updated

    def poll_due_alarms(self) -> list[Alarm]:
        now_utc = self._now_utc()
        with self._store.lock():
            alarms, newly_ringing = writer.mark_due_alarms_ringing(self._store.load_all(), now_utc)
            if newly_ringing:
                self._store.save_all(alarms)
        return newly_ringing

    def watch(
        self,
        *,
        interval: float = 1.0,
        once: bool = False,
        stop_event: threading.Event | None = None,
    ) -> Iterator[Alarm]:
        if not math.isfinite(interval) or interval <= 0:
            raise InvalidTimeError("interval must be a positive number")
        stop = stop_event if stop_event is not None else threading.Event()
        while not stop.is_set():
            due_alarms = self.poll_due_alarms()
            for alarm in due_alarms:
                if self._notifier is not None:
                    self._notifier.notify(alarm)
                yield alarm
            if once or stop.is_set():
                return
            self._sleeper.sleep(interval)


def create_alarm_service(
    store_path: Path | None = None,
    *,
    clock: Clock | None = None,
    sleeper: Sleeper | None = None,
    notifier: Notifier | None = None,
) -> AlarmService:
    return AlarmService(
        JsonAlarmStore(store_path),
        clock=clock,
        sleeper=sleeper,
        notifier=notifier,
    )
