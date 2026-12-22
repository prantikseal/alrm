from __future__ import annotations

import json
import subprocess
import sys
import threading
from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import cast

import pytest

from alrm.errors import (
    AlarmNotFoundError,
    AmbiguousAlarmIdError,
    AppError,
    InvalidAlarmError,
    InvalidAlarmStateError,
    InvalidTimeError,
    InvalidTimezoneError,
    StorageError,
)
from alrm.internal.store import InMemoryAlarmStore, JsonAlarmStore
from alrm.types import Alarm, AlarmStatus, AlarmStore, ErrorCode


def _alarm(
    alarm_id: str = "3f9a1c2b",
    *,
    label: str | None = "Morning review",
    timezone_name: str = "Asia/Kolkata",
    status: AlarmStatus = AlarmStatus.SCHEDULED,
    next_trigger_at: datetime | None = None,
) -> Alarm:
    trigger = next_trigger_at or datetime(2026, 12, 23, 1, 30, tzinfo=UTC)
    return Alarm(
        id=alarm_id,
        label=label,
        timezone=timezone_name,
        status=status,
        next_trigger_at=trigger,
    )


def _valid_record() -> dict[str, object]:
    return {
        "id": "3f9a1c2b",
        "label": "Morning review",
        "timezone": "Asia/Kolkata",
        "status": "scheduled",
        "next_trigger_at": "2026-12-23T01:30:00+00:00",
    }


def _save_and_load(store: AlarmStore, alarms: Sequence[Alarm]) -> list[Alarm]:
    with store.lock():
        store.save_all(alarms)
        return store.load_all()


def _process_can_acquire_lock(lock_path: Path) -> bool:
    probe = (
        "import fcntl, sys\n"
        "with open(sys.argv[1], 'a+', encoding='utf-8') as handle:\n"
        "    try:\n"
        "        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "    except BlockingIOError:\n"
        "        raise SystemExit(1)\n"
        "raise SystemExit(0)\n"
    )
    result = subprocess.run([sys.executable, "-c", probe, str(lock_path)], check=False)
    return result.returncode == 0


def test_given_domain_enums_when_inspecting_values_then_match_spec_contract() -> None:
    assert [status.value for status in AlarmStatus] == [
        "scheduled",
        "ringing",
        "snoozed",
        "dismissed",
        "cancelled",
    ]
    assert [code.value for code in ErrorCode] == [
        "INVALID_TIME",
        "INVALID_TIMEZONE",
        "INVALID_ALARM",
        "ALARM_NOT_FOUND",
        "AMBIGUOUS_ALARM_ID",
        "INVALID_ALARM_STATE",
        "STORAGE_ERROR",
    ]


def test_given_valid_alarm_when_constructed_then_it_is_frozen_and_preserves_fields() -> None:
    alarm = _alarm(label=None)

    assert alarm.id == "3f9a1c2b"
    assert alarm.label is None
    assert alarm.timezone == "Asia/Kolkata"
    assert alarm.status is AlarmStatus.SCHEDULED
    assert alarm.next_trigger_at == datetime(2026, 12, 23, 1, 30, tzinfo=UTC)
    attribute_name = "label"
    with pytest.raises(FrozenInstanceError):
        setattr(alarm, attribute_name, "changed")


def test_given_error_subclasses_when_instantiated_then_code_exit_code_and_message_match() -> None:
    cases: list[tuple[type[AppError], ErrorCode, int]] = [
        (InvalidTimeError, ErrorCode.INVALID_TIME, 2),
        (InvalidTimezoneError, ErrorCode.INVALID_TIMEZONE, 2),
        (InvalidAlarmError, ErrorCode.INVALID_ALARM, 2),
        (AlarmNotFoundError, ErrorCode.ALARM_NOT_FOUND, 1),
        (AmbiguousAlarmIdError, ErrorCode.AMBIGUOUS_ALARM_ID, 1),
        (InvalidAlarmStateError, ErrorCode.INVALID_ALARM_STATE, 1),
        (StorageError, ErrorCode.STORAGE_ERROR, 3),
    ]

    for error_type, expected_code, expected_exit_code in cases:
        error = error_type("failure message")
        assert error.code is expected_code
        assert error.exit_code == expected_exit_code
        assert error.message == "failure message"
        assert str(error) == "failure message"


def test_given_empty_in_memory_store_when_loading_twice_then_returns_empty_distinct_lists() -> None:
    store = InMemoryAlarmStore()

    first = store.load_all()
    second = store.load_all()

    assert first == []
    assert second == []
    assert first is not second


def test_given_valid_alarms_when_round_tripped_in_memory_then_utc_normalized_and_copied() -> None:
    plus_five_thirty = timezone(timedelta(hours=5, minutes=30))
    local_trigger = datetime(2026, 12, 23, 7, 0, tzinfo=plus_five_thirty)
    alarm = _alarm(next_trigger_at=local_trigger)
    expected_trigger = datetime(2026, 12, 23, 1, 30, tzinfo=UTC)

    store = InMemoryAlarmStore()
    loaded = _save_and_load(store, [alarm])

    assert loaded == [_alarm(next_trigger_at=expected_trigger)]
    assert loaded[0].next_trigger_at.utcoffset() == timedelta(0)
    loaded.clear()
    assert store.load_all() == [_alarm(next_trigger_at=expected_trigger)]
    assert InMemoryAlarmStore([alarm]).load_all()[0].next_trigger_at == expected_trigger


def test_given_valid_alarm_when_saved_to_json_then_writes_v1_schema_and_reloads(
    tmp_path: Path,
) -> None:
    plus_five_thirty = timezone(timedelta(hours=5, minutes=30))
    state_path = tmp_path / "nested" / "state" / "alarms.json"
    store = JsonAlarmStore(state_path)
    alarm = _alarm(
        label=None,
        next_trigger_at=datetime(2026, 12, 23, 7, 0, tzinfo=plus_five_thirty),
    )

    loaded = _save_and_load(store, [alarm])

    payload = json.loads(state_path.read_text(encoding="utf-8"))
    assert payload == {
        "version": 1,
        "alarms": [
            {
                "id": "3f9a1c2b",
                "label": None,
                "timezone": "Asia/Kolkata",
                "status": "scheduled",
                "next_trigger_at": "2026-12-23T01:30:00+00:00",
            }
        ],
    }
    assert loaded == [_alarm(label=None)]
    assert JsonAlarmStore(state_path).load_all() == [_alarm(label=None)]
    assert [entry for entry in state_path.parent.iterdir() if entry.name.endswith(".tmp")] == []


def test_given_manual_json_offsets_when_loading_then_normalizes_to_utc(tmp_path: Path) -> None:
    state_path = tmp_path / "alarms.json"
    first = _valid_record()
    first["next_trigger_at"] = "2026-12-23T07:00:00+05:30"
    second = _valid_record()
    second["id"] = "11111111"
    second["status"] = "snoozed"
    second["next_trigger_at"] = "2026-12-23T01:30:00Z"
    state_path.write_text(
        json.dumps({"version": 1, "alarms": [first, second]}),
        encoding="utf-8",
    )

    loaded = JsonAlarmStore(state_path).load_all()

    expected = datetime(2026, 12, 23, 1, 30, tzinfo=UTC)
    assert [alarm.next_trigger_at for alarm in loaded] == [expected, expected]
    assert [alarm.status for alarm in loaded] == [AlarmStatus.SCHEDULED, AlarmStatus.SNOOZED]
    assert all(alarm.next_trigger_at.utcoffset() == timedelta(0) for alarm in loaded)


def test_given_missing_json_file_when_loading_then_returns_empty_without_creating_paths(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "missing" / "alarms.json"
    store = JsonAlarmStore(state_path)

    assert store.load_all() == []
    assert not state_path.exists()
    assert not state_path.parent.exists()


def test_given_invalid_alarm_fields_when_saving_then_raises_and_preserves_existing_state(
    tmp_path: Path,
) -> None:
    valid = _alarm()
    invalid_cases = [
        _alarm(alarm_id="NOTHEX!!"),
        _alarm(label="   "),
        _alarm(label="Bad\nlabel"),
        _alarm(label="Bad\tlabel"),
        _alarm(timezone_name="Mars/Olympus"),
        _alarm(next_trigger_at=datetime(2026, 12, 23, 1, 30)),
        _alarm(status=cast(AlarmStatus, "scheduled")),
    ]

    for index, invalid in enumerate(invalid_cases):
        memory_store = InMemoryAlarmStore([valid])
        with pytest.raises(InvalidAlarmError):
            memory_store.save_all([invalid])
        assert memory_store.load_all() == [valid]

        state_path = tmp_path / f"case-{index}" / "alarms.json"
        json_store = JsonAlarmStore(state_path)
        json_store.save_all([valid])
        before = state_path.read_text(encoding="utf-8")
        with pytest.raises(InvalidAlarmError):
            json_store.save_all([invalid])
        assert state_path.read_text(encoding="utf-8") == before


def test_given_duplicate_alarm_ids_when_saving_or_initializing_then_invalid_alarm_and_unchanged(
    tmp_path: Path,
) -> None:
    first = _alarm("aaaaaaaa")
    duplicate = _alarm("aaaaaaaa", label="Other")

    with pytest.raises(InvalidAlarmError):
        InMemoryAlarmStore([first, duplicate])
    memory_store = InMemoryAlarmStore([first])
    with pytest.raises(InvalidAlarmError):
        memory_store.save_all([first, duplicate])
    assert memory_store.load_all() == [first]

    state_path = tmp_path / "alarms.json"
    json_store = JsonAlarmStore(state_path)
    json_store.save_all([first])
    before = state_path.read_text(encoding="utf-8")
    with pytest.raises(InvalidAlarmError):
        json_store.save_all([first, duplicate])
    assert state_path.read_text(encoding="utf-8") == before


def test_given_held_in_memory_lock_when_second_thread_acquires_then_blocks_until_release() -> None:
    store = InMemoryAlarmStore()
    holding = threading.Event()
    release = threading.Event()

    def hold_lock() -> None:
        with store.lock():
            holding.set()
            release.wait(timeout=5)

    holder = threading.Thread(target=hold_lock)
    holder.start()
    assert holding.wait(timeout=2)

    acquired_after_release = threading.Event()

    def acquire_lock() -> None:
        with store.lock():
            acquired_after_release.set()

    contender = threading.Thread(target=acquire_lock)
    contender.start()
    assert not acquired_after_release.wait(timeout=0.05)

    release.set()
    holder.join(timeout=2)
    contender.join(timeout=2)

    assert acquired_after_release.is_set()
    assert not holder.is_alive()
    assert not contender.is_alive()


def test_given_json_lock_when_held_then_competing_process_cannot_acquire_until_release(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "alarms.json"
    store = JsonAlarmStore(state_path)
    lock_path = state_path.with_name("alarms.json.lock")

    with store.lock():
        assert lock_path.exists()
        assert _process_can_acquire_lock(lock_path) is False

    with pytest.raises(RuntimeError), store.lock():
        raise RuntimeError("boom")

    assert _process_can_acquire_lock(lock_path) is True


def test_given_corrupt_or_invalid_json_when_loading_then_storage_error_and_file_unchanged(
    tmp_path: Path,
) -> None:
    valid_record = _valid_record()
    invalid_payloads: list[object] = [
        [],
        {"alarms": []},
        {"version": 1},
        {"version": 1, "alarms": [], "extra": True},
        {"version": True, "alarms": []},
        {"version": 2, "alarms": []},
        {"version": "1", "alarms": []},
        {"version": 1, "alarms": {}},
        {"version": 1, "alarms": ["not an object"]},
        {"version": 1, "alarms": [{**valid_record, "extra": "x"}]},
        {"version": 1, "alarms": [{**valid_record, "id": "NOTHEX!!"}]},
        {"version": 1, "alarms": [{**valid_record, "label": "   "}]},
        {"version": 1, "alarms": [{**valid_record, "label": "Bad\nLabel"}]},
        {"version": 1, "alarms": [{**valid_record, "label": "Bad\tLabel"}]},
        {"version": 1, "alarms": [{**valid_record, "label": 7}]},
        {"version": 1, "alarms": [{**valid_record, "timezone": "Mars/Olympus"}]},
        {"version": 1, "alarms": [{**valid_record, "status": "paused"}]},
        {"version": 1, "alarms": [{**valid_record, "status": 1}]},
        {
            "version": 1,
            "alarms": [{**valid_record, "next_trigger_at": "2026-12-23T01:30:00"}],
        },
        {"version": 1, "alarms": [{**valid_record, "next_trigger_at": 123}]},
        {"version": 1, "alarms": [valid_record, {**valid_record, "label": "Second"}]},
        {
            "version": 1,
            "alarms": [{key: value for key, value in valid_record.items() if key != "status"}],
        },
    ]

    state_path = tmp_path / "alarms.json"
    store = JsonAlarmStore(state_path)
    for payload in invalid_payloads:
        content = json.dumps(payload)
        state_path.write_text(content, encoding="utf-8")
        with pytest.raises(StorageError):
            store.load_all()
        assert state_path.read_text(encoding="utf-8") == content

    for content in ["not json", "", "{"]:
        state_path.write_text(content, encoding="utf-8")
        with pytest.raises(StorageError):
            store.load_all()
        assert state_path.read_text(encoding="utf-8") == content

    directory_path = tmp_path / "state_directory"
    directory_path.mkdir()
    with pytest.raises(StorageError):
        JsonAlarmStore(directory_path).load_all()


def test_given_io_failures_when_saving_or_locking_then_storage_error_and_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parent_file = tmp_path / "not-a-directory"
    parent_file.write_text("file", encoding="utf-8")
    blocked_store = JsonAlarmStore(parent_file / "alarms.json")

    with pytest.raises(StorageError):
        blocked_store.save_all([_alarm()])
    with pytest.raises(StorageError), blocked_store.lock():
        pass

    state_path = tmp_path / "alarms.json"
    store = JsonAlarmStore(state_path)
    store.save_all([_alarm()])
    before = state_path.read_text(encoding="utf-8")

    def fail_replace(source: object, destination: object) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr("alrm.internal.store.os.replace", fail_replace)
    with pytest.raises(StorageError):
        store.save_all([_alarm("bbbbbbbb")])

    assert state_path.read_text(encoding="utf-8") == before
    assert [entry for entry in tmp_path.iterdir() if entry.name.endswith(".tmp")] == []


def test_given_path_resolution_inputs_when_constructing_json_store_then_precedence_applies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("ALRM_STATE_FILE", raising=False)

    assert JsonAlarmStore().path == home / ".local" / "state" / "alrm" / "alarms.json"

    monkeypatch.setenv("ALRM_STATE_FILE", "")
    assert JsonAlarmStore().path == home / ".local" / "state" / "alrm" / "alarms.json"

    monkeypatch.setenv("ALRM_STATE_FILE", "~/custom.json")
    assert JsonAlarmStore().path == home / "custom.json"

    explicit = JsonAlarmStore(Path("~/explicit.json"))
    assert explicit.path == home / "explicit.json"
