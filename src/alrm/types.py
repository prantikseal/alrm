from collections.abc import Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol


class AlarmStatus(StrEnum):
    SCHEDULED = "scheduled"
    RINGING = "ringing"
    SNOOZED = "snoozed"
    DISMISSED = "dismissed"
    CANCELLED = "cancelled"


class ErrorCode(StrEnum):
    INVALID_TIME = "INVALID_TIME"
    INVALID_TIMEZONE = "INVALID_TIMEZONE"
    INVALID_ALARM = "INVALID_ALARM"
    ALARM_NOT_FOUND = "ALARM_NOT_FOUND"
    AMBIGUOUS_ALARM_ID = "AMBIGUOUS_ALARM_ID"
    INVALID_ALARM_STATE = "INVALID_ALARM_STATE"
    STORAGE_ERROR = "STORAGE_ERROR"


@dataclass(frozen=True)
class Alarm:
    id: str
    label: str | None
    timezone: str
    status: AlarmStatus
    next_trigger_at: datetime


class Clock(Protocol):
    def now(self) -> datetime: ...


class Sleeper(Protocol):
    def sleep(self, seconds: float) -> None: ...


class Notifier(Protocol):
    def notify(self, alarm: Alarm) -> None: ...


class SoundPlayer(Protocol):
    def update(self, ringing: bool) -> None: ...

    def play_once(self) -> None: ...

    def close(self) -> None: ...


class AlarmStore(Protocol):
    def lock(self) -> AbstractContextManager[None]: ...

    def load_all(self) -> list[Alarm]: ...

    def save_all(self, alarms: Sequence[Alarm]) -> None: ...
