from __future__ import annotations

import os
import re
import secrets
import time as time_module
import unicodedata
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from datetime import time as datetime_time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from alrm.errors import InvalidAlarmError, InvalidTimeError, InvalidTimezoneError

_ABSOLUTE_TIME_PATTERN = re.compile(
    r"^(?P<hour>[0-9]{1,2}):(?P<minute>[0-9]{2})(?::(?P<second>[0-9]{2}))?$"
)
_DURATION_PATTERN = re.compile(
    r"^\+?(?:(?P<hours>[0-9]+)h)?(?:(?P<minutes>[0-9]+)m)?(?:(?P<seconds>[0-9]+)s)?$"
)
_DURATION_PARTS = ("hours", "minutes", "seconds")


class _DurationOverflowError(InvalidTimeError):
    pass


def validate_label(label: str | None) -> None:
    if label is None:
        return
    if not label.strip():
        raise InvalidAlarmError("alarm label must not be blank")
    if any(unicodedata.category(character) == "Cc" for character in label):
        raise InvalidAlarmError("alarm label must not contain newlines or control characters")


def parse_absolute_time(text: str) -> datetime_time:
    match = _ABSOLUTE_TIME_PATTERN.fullmatch(text)
    if match is None:
        raise InvalidTimeError(f"invalid time: {text!r}; expected HH:MM or HH:MM:SS")
    hour = int(match.group("hour"))
    minute = int(match.group("minute"))
    second = int(match.group("second") or 0)
    if hour > 23 or minute > 59 or second > 59:
        raise InvalidTimeError(f"invalid time: {text!r}; expected 00:00 to 23:59:59")
    return datetime_time(hour, minute, second)


def parse_duration(text: str) -> timedelta:
    match = _DURATION_PATTERN.fullmatch(text)
    if match is None or all(match.group(part) is None for part in _DURATION_PARTS):
        raise InvalidTimeError(
            f"invalid duration: {text!r}; expected forms like 2m, 1h30m, +2m, +1h30m, +45s"
        )
    try:
        duration = timedelta(
            hours=int(match.group("hours") or 0),
            minutes=int(match.group("minutes") or 0),
            seconds=int(match.group("seconds") or 0),
        )
    except (OverflowError, ValueError) as error:
        raise _DurationOverflowError("duration is too large") from error
    if duration <= timedelta(0):
        raise InvalidTimeError("duration must be greater than zero")
    return duration


def parse_set_time(text: str) -> timedelta | datetime_time:
    try:
        if _DURATION_PATTERN.fullmatch(text) is not None:
            return parse_duration(text)
        return parse_absolute_time(text)
    except _DurationOverflowError:
        raise
    except InvalidTimeError as error:
        raise InvalidTimeError(
            f"invalid time: {text!r}; expected a clock time like 07:00 (HH:MM) or "
            "07:00:30 (HH:MM:SS), or a duration like 2m, 1h30m, +2m, +1h30m"
        ) from error


def _valid_timezone_name(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def local_timezone_name() -> str:
    env_tz = os.environ.get("TZ")
    if env_tz:
        candidate = env_tz.removeprefix(":")
        if not _valid_timezone_name(candidate):
            raise InvalidTimezoneError(f"unknown local timezone from TZ: {env_tz!r}")
        return candidate

    try:
        resolved_localtime = Path("/etc/localtime").resolve(strict=True)
    except OSError:
        resolved_localtime = None
    if resolved_localtime is not None:
        parts = resolved_localtime.parts
        if "zoneinfo" in parts:
            index = parts.index("zoneinfo")
            candidate = "/".join(parts[index + 1 :])
            if candidate and _valid_timezone_name(candidate):
                return candidate

    try:
        etc_timezone = Path("/etc/timezone").read_text(encoding="utf-8").strip()
    except OSError:
        etc_timezone = ""
    if etc_timezone and _valid_timezone_name(etc_timezone):
        return etc_timezone
    return "UTC"


def resolve_timezone_name(timezone_name: str | None) -> str:
    if timezone_name is None:
        return local_timezone_name()
    if not timezone_name or not _valid_timezone_name(timezone_name):
        raise InvalidTimezoneError(f"unknown timezone: {timezone_name!r}")
    return timezone_name


def next_absolute_trigger(
    wall_time: datetime_time,
    timezone_name: str,
    now_utc: datetime,
) -> datetime:
    zone = ZoneInfo(timezone_name)
    now = now_utc.astimezone(UTC)
    local_today = now.astimezone(zone).date()
    candidate = datetime.combine(local_today, wall_time, tzinfo=zone)
    if candidate.astimezone(UTC) <= now:
        candidate = datetime.combine(local_today + timedelta(days=1), wall_time, tzinfo=zone)
    return candidate.astimezone(UTC)


def generate_alarm_id(existing_ids: Collection[str]) -> str:
    while True:
        candidate = secrets.token_hex(4)
        if candidate not in existing_ids:
            return candidate


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class SystemSleeper:
    def sleep(self, seconds: float) -> None:
        time_module.sleep(seconds)
