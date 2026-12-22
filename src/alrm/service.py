from __future__ import annotations

import math
import threading
from collections.abc import Generator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from alrm.errors import InvalidTimeError
from alrm.internal import reader, writer
from alrm.internal.store import JsonAlarmStore
from alrm.internal.util import (
    SystemClock,
    SystemSleeper,
    generate_alarm_id,
    next_absolute_trigger,
    parse_set_time,
    resolve_timezone_name,
    validate_label,
)
from alrm.types import Alarm, AlarmStatus, AlarmStore, Clock, Notifier, Sleeper, SoundPlayer


class AlarmService:
    def __init__(
        self,
        store: AlarmStore,
        *,
        clock: Clock | None = None,
        sleeper: Sleeper | None = None,
        notifier: Notifier | None = None,
        sound: SoundPlayer | None = None,
    ) -> None:
        self._store = store
        self._clock = clock if clock is not None else SystemClock()
        self._sleeper = sleeper if sleeper is not None else SystemSleeper()
        self._notifier = notifier
        self._sound = sound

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
        validate_label(label)
        resolved_timezone = resolve_timezone_name(timezone_name)
        now_utc = self._now_utc()
        scheduled = parse_set_time(time_text)
        if isinstance(scheduled, timedelta):
            try:
                trigger = now_utc + scheduled
            except OverflowError as error:
                raise InvalidTimeError("duration is too large") from error
        else:
            trigger = next_absolute_trigger(scheduled, resolved_timezone, now_utc)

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

    def dismissable_alarm_ids(self) -> list[str]:
        return [alarm.id for alarm in reader.dismissable_alarms(self._store.load_all())]

    def cancellable_alarm_ids(self) -> list[str]:
        return [alarm.id for alarm in reader.cancellable_alarms(self._store.load_all())]

    def dismiss_alarms(self, alarm_ids: Sequence[str]) -> int:
        with self._store.lock():
            alarms, count = writer.dismiss_alarms(self._store.load_all(), alarm_ids)
            if count:
                self._store.save_all(alarms)
        return count

    def cancel_alarms(self, alarm_ids: Sequence[str]) -> int:
        with self._store.lock():
            alarms, count = writer.cancel_alarms(self._store.load_all(), alarm_ids)
            if count:
                self._store.save_all(alarms)
        return count

    def poll_due_alarms(self) -> list[Alarm]:
        now_utc = self._now_utc()
        with self._store.lock():
            alarms, newly_ringing = writer.mark_due_alarms_ringing(self._store.load_all(), now_utc)
            if newly_ringing:
                self._store.save_all(alarms)
        return newly_ringing

    def time_remaining(self, alarm: Alarm) -> timedelta:
        remaining = alarm.next_trigger_at - self._now_utc()
        return remaining if remaining > timedelta(0) else timedelta(0)

    def watch(
        self,
        *,
        interval: float = 1.0,
        once: bool = False,
        stop_event: threading.Event | None = None,
    ) -> Generator[Alarm, None, None]:
        if not math.isfinite(interval) or interval <= 0:
            raise InvalidTimeError("interval must be a positive number")
        stop = stop_event if stop_event is not None else threading.Event()
        try:
            while not stop.is_set():
                due_alarms = self.poll_due_alarms()
                any_ringing = any(
                    alarm.status is AlarmStatus.RINGING for alarm in self._store.load_all()
                )
                if not once and self._sound is not None:
                    self._sound.update(any_ringing)
                for alarm in due_alarms:
                    if self._notifier is not None:
                        self._notifier.notify(alarm)
                    yield alarm
                if once:
                    if any_ringing and self._sound is not None:
                        self._sound.play_once()
                    return
                if stop.is_set():
                    return
                self._sleeper.sleep(interval)
        finally:
            if self._sound is not None:
                self._sound.close()


def create_alarm_service(
    store_path: Path | None = None,
    *,
    clock: Clock | None = None,
    sleeper: Sleeper | None = None,
    notifier: Notifier | None = None,
    sound: SoundPlayer | None = None,
) -> AlarmService:
    return AlarmService(
        JsonAlarmStore(store_path),
        clock=clock,
        sleeper=sleeper,
        notifier=notifier,
        sound=sound,
    )
