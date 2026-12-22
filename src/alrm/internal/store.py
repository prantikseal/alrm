from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from alrm.errors import InvalidAlarmError, StorageError
from alrm.internal.util import validate_label
from alrm.types import Alarm, AlarmStatus

_ALARM_ID_PATTERN = re.compile(r"^[0-9a-f]{8}$")
_SCHEMA_VERSION = 1
_DEFAULT_STATE_PATH = Path(".local") / "state" / "alrm" / "alarms.json"
_RECORD_KEYS = frozenset({"id", "label", "timezone", "status", "next_trigger_at"})
_ROOT_KEYS = frozenset({"version", "alarms"})


def _validate_alarm(alarm: Alarm) -> Alarm:
    if not isinstance(alarm.id, str) or _ALARM_ID_PATTERN.fullmatch(alarm.id) is None:
        raise InvalidAlarmError(f"alarm id must be 8 lowercase hex characters: {alarm.id!r}")
    if alarm.label is not None and not isinstance(alarm.label, str):
        raise InvalidAlarmError("alarm label must be None or contain non-whitespace text")
    validate_label(alarm.label)
    if not isinstance(alarm.timezone, str) or not alarm.timezone:
        raise InvalidAlarmError("alarm timezone must be a valid IANA name")
    try:
        ZoneInfo(alarm.timezone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise InvalidAlarmError(f"unknown alarm timezone: {alarm.timezone!r}") from error
    if not isinstance(alarm.status, AlarmStatus):
        raise InvalidAlarmError(f"invalid alarm status: {alarm.status!r}")
    if (
        not isinstance(alarm.next_trigger_at, datetime)
        or alarm.next_trigger_at.tzinfo is None
        or alarm.next_trigger_at.utcoffset() is None
    ):
        raise InvalidAlarmError("next_trigger_at must be a timezone-aware datetime")
    return replace(alarm, next_trigger_at=alarm.next_trigger_at.astimezone(UTC))


def _validate_collection(alarms: Sequence[Alarm]) -> list[Alarm]:
    validated: list[Alarm] = []
    seen_ids: set[str] = set()
    for alarm in alarms:
        canonical = _validate_alarm(alarm)
        if canonical.id in seen_ids:
            raise InvalidAlarmError(f"duplicate alarm id: {canonical.id}")
        seen_ids.add(canonical.id)
        validated.append(canonical)
    return validated


def _resolve_state_path(path: Path | None) -> Path:
    if path is not None:
        return path.expanduser()
    env_path = os.environ.get("ALRM_STATE_FILE")
    if env_path:
        return Path(env_path).expanduser()
    return Path.home() / _DEFAULT_STATE_PATH


def _alarm_from_record(record: object, index: int, path: Path) -> Alarm:
    if not isinstance(record, dict) or set(record.keys()) != _RECORD_KEYS:
        raise StorageError(f"invalid state file {path}: alarm at index {index} has invalid keys")

    raw_id = record["id"]
    if not isinstance(raw_id, str):
        raise StorageError(f"invalid state file {path}: alarm at index {index} has invalid id")

    raw_label = record["label"]
    label: str | None
    if raw_label is None:
        label = None
    elif isinstance(raw_label, str):
        label = raw_label
    else:
        raise StorageError(f"invalid state file {path}: alarm at index {index} has invalid label")

    raw_timezone = record["timezone"]
    if not isinstance(raw_timezone, str):
        raise StorageError(
            f"invalid state file {path}: alarm at index {index} has invalid timezone"
        )

    raw_status = record["status"]
    if not isinstance(raw_status, str):
        raise StorageError(f"invalid state file {path}: alarm at index {index} has invalid status")
    try:
        status = AlarmStatus(raw_status)
    except ValueError as error:
        raise StorageError(
            f"invalid state file {path}: alarm at index {index} has unknown status {raw_status!r}"
        ) from error

    raw_next_trigger = record["next_trigger_at"]
    if not isinstance(raw_next_trigger, str):
        raise StorageError(
            f"invalid state file {path}: alarm at index {index} has invalid next_trigger_at"
        )
    try:
        next_trigger_at = datetime.fromisoformat(raw_next_trigger)
    except ValueError as error:
        raise StorageError(
            f"invalid state file {path}: alarm at index {index} has invalid next_trigger_at"
        ) from error
    if next_trigger_at.tzinfo is None or next_trigger_at.utcoffset() is None:
        raise StorageError(
            f"invalid state file {path}: alarm at index {index} has naive next_trigger_at"
        )

    alarm = Alarm(
        id=raw_id,
        label=label,
        timezone=raw_timezone,
        status=status,
        next_trigger_at=next_trigger_at,
    )
    try:
        return _validate_alarm(alarm)
    except InvalidAlarmError as error:
        raise StorageError(
            f"invalid state file {path}: alarm at index {index}: {error.message}"
        ) from error


def _alarms_from_payload(payload: object, path: Path) -> list[Alarm]:
    if not isinstance(payload, dict) or set(payload.keys()) != _ROOT_KEYS:
        raise StorageError(f"invalid state file {path}: root must have version and alarms keys")

    version = payload["version"]
    if isinstance(version, bool) or not isinstance(version, int) or version != _SCHEMA_VERSION:
        raise StorageError(f"unsupported state file version in {path}: {version!r}")

    records = payload["alarms"]
    if not isinstance(records, list):
        raise StorageError(f"invalid state file {path}: alarms must be a list")

    alarms: list[Alarm] = []
    seen_ids: set[str] = set()
    for index, record in enumerate(records):
        alarm = _alarm_from_record(record, index, path)
        if alarm.id in seen_ids:
            raise StorageError(f"invalid state file {path}: duplicate alarm id {alarm.id!r}")
        seen_ids.add(alarm.id)
        alarms.append(alarm)
    return alarms


def _encode_alarms(alarms: Sequence[Alarm]) -> str:
    payload = {
        "version": _SCHEMA_VERSION,
        "alarms": [
            {
                "id": alarm.id,
                "label": alarm.label,
                "timezone": alarm.timezone,
                "status": alarm.status.value,
                "next_trigger_at": alarm.next_trigger_at.astimezone(UTC).isoformat(),
            }
            for alarm in alarms
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


class InMemoryAlarmStore:
    def __init__(self, initial: Sequence[Alarm] | None = None) -> None:
        self._lock = threading.Lock()
        self._alarms = _validate_collection(initial) if initial is not None else []

    @contextmanager
    def lock(self) -> Iterator[None]:
        with self._lock:
            yield

    def load_all(self) -> list[Alarm]:
        return list(self._alarms)

    def save_all(self, alarms: Sequence[Alarm]) -> None:
        self._alarms = _validate_collection(alarms)


class JsonAlarmStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = _resolve_state_path(path)

    @property
    def path(self) -> Path:
        return self._path

    @property
    def _lock_path(self) -> Path:
        return self._path.with_name(f"{self._path.name}.lock")

    @contextmanager
    def lock(self) -> Iterator[None]:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            lock_file = self._lock_path.open("a+", encoding="utf-8")
        except OSError as error:
            raise StorageError(f"failed to open lock file {self._lock_path}: {error}") from error

        try:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            except OSError as error:
                raise StorageError(f"failed to acquire lock {self._lock_path}: {error}") from error
            yield
        finally:
            with suppress(OSError):
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            with suppress(OSError):
                lock_file.close()

    def load_all(self) -> list[Alarm]:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except (OSError, UnicodeDecodeError) as error:
            raise StorageError(f"failed to read state file {self._path}: {error}") from error

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            raise StorageError(f"invalid JSON in state file {self._path}: {error.msg}") from error
        return _alarms_from_payload(payload, self._path)

    def save_all(self, alarms: Sequence[Alarm]) -> None:
        validated = _validate_collection(alarms)
        try:
            content = _encode_alarms(validated)
        except (TypeError, ValueError) as error:
            raise StorageError(f"failed to serialize state for {self._path}: {error}") from error

        temp_path: Path | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._path.parent,
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                temp_file.write(content)
                temp_file.flush()
            os.replace(temp_path, self._path)
        except OSError as error:
            if temp_path is not None:
                with suppress(OSError):
                    temp_path.unlink(missing_ok=True)
            raise StorageError(f"failed to write state file {self._path}: {error}") from error
