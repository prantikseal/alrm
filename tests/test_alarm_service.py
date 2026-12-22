from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime, timedelta
from datetime import time as datetime_time
from pathlib import Path
from typing import cast

import pytest

from alrm import Alarm, AlarmService, AlarmStatus, create_alarm_service
from alrm.errors import (
    AlarmNotFoundError,
    AmbiguousAlarmIdError,
    InvalidAlarmError,
    InvalidAlarmStateError,
    InvalidTimeError,
    InvalidTimezoneError,
)
from alrm.internal.store import InMemoryAlarmStore
from alrm.internal.util import (
    local_timezone_name,
    parse_absolute_time,
    parse_duration,
    resolve_timezone_name,
)
from alrm.types import AlarmStore


class FakeClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


class NaiveClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 22, 10, 0)


class TrackingStore:
    def __init__(self, inner: AlarmStore) -> None:
        self.inner = inner
        self.lock_depth = 0
        self.lock_entries = 0
        self.save_calls = 0
        self.unlocked_saves = 0

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.lock_depth += 1
        self.lock_entries += 1
        try:
            with self.inner.lock():
                yield
        finally:
            self.lock_depth -= 1

    def lock(self) -> AbstractContextManager[None]:
        return self._locked()

    def load_all(self) -> list[Alarm]:
        return self.inner.load_all()

    def save_all(self, alarms: Sequence[Alarm]) -> None:
        self.save_calls += 1
        if self.lock_depth == 0:
            self.unlocked_saves += 1
        self.inner.save_all(alarms)


def _alarm(
    alarm_id: str,
    status: AlarmStatus = AlarmStatus.SCHEDULED,
    trigger: datetime | None = None,
    label: str | None = None,
) -> Alarm:
    return Alarm(
        id=alarm_id,
        label=label,
        timezone="UTC",
        status=status,
        next_trigger_at=trigger or datetime(2026, 12, 23, 1, 30, tzinfo=UTC),
    )


def _service(
    initial: Sequence[Alarm] | None = None,
    now: datetime | None = None,
) -> tuple[AlarmService, InMemoryAlarmStore, FakeClock]:
    clock = FakeClock(now or datetime(2026, 12, 22, 10, 36, tzinfo=UTC))
    store = InMemoryAlarmStore(initial)
    return AlarmService(store, clock=clock), store, clock


def test_given_absolute_time_when_parsing_then_valid_forms_parse_and_invalid_raise() -> None:
    assert parse_absolute_time("7:05") == datetime_time(7, 5)
    assert parse_absolute_time("07:05") == datetime_time(7, 5)
    assert parse_absolute_time("23:59:59") == datetime_time(23, 59, 59)

    for invalid in ["24:00", "12:60", "7:5", "07:00:60", "abc", "", "07:00 ", "-01:00"]:
        with pytest.raises(InvalidTimeError):
            parse_absolute_time(invalid)


def test_given_duration_when_parsing_then_bare_and_plus_forms_parse_and_invalid_raise() -> None:
    assert parse_duration("+15m") == timedelta(minutes=15)
    assert parse_duration("+1h30m") == timedelta(hours=1, minutes=30)
    assert parse_duration("+45s") == timedelta(seconds=45)
    assert parse_duration("+1h5s") == timedelta(hours=1, seconds=5)
    assert parse_duration("2m") == timedelta(minutes=2)
    assert parse_duration("1h30m") == timedelta(hours=1, minutes=30)

    for invalid in ["", "+", "0m", "+0m", "+0h0s", "1d", "+1d", "30m1h", "+30m1h", "-1m", "+-1m"]:
        with pytest.raises(InvalidTimeError):
            parse_duration(invalid)


def test_given_huge_duration_when_setting_then_invalid_time_error_without_saving() -> None:
    inner = InMemoryAlarmStore()
    tracking = TrackingStore(inner)
    service = AlarmService(tracking, clock=FakeClock(datetime(2026, 12, 22, 10, 36, tzinfo=UTC)))

    for huge in ["999999999999999999999h", "100000000h", "9" * 5000 + "s"]:
        with pytest.raises(InvalidTimeError) as error_info:
            service.set_alarm(huge, timezone_name="UTC")
        assert "too large" in error_info.value.message

    assert inner.load_all() == []
    assert tracking.save_calls == 0


def test_given_huge_minutes_when_snoozing_then_invalid_alarm_error_and_state_unchanged() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    initial = [_alarm("11111111", AlarmStatus.SCHEDULED)]
    service, store, _clock = _service(initial, now=now)

    for huge in [10**20, 10**10]:
        with pytest.raises(InvalidAlarmError) as error_info:
            service.snooze_alarm("11111111", huge)
        assert "too large" in error_info.value.message

    assert store.load_all() == initial


def test_given_bare_and_plus_durations_when_setting_then_triggers_are_equivalent() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    bare_service, _store, _clock = _service(now=now)
    plus_service, _store, _clock = _service(now=now)

    bare_minutes = bare_service.set_alarm("2m", timezone_name="UTC")
    plus_minutes = plus_service.set_alarm("+2m", timezone_name="UTC")
    bare_hours = bare_service.set_alarm("1h30m", timezone_name="UTC")
    plus_hours = plus_service.set_alarm("+1h30m", timezone_name="UTC")

    assert bare_minutes.next_trigger_at == plus_minutes.next_trigger_at
    assert bare_minutes.next_trigger_at == datetime(2026, 12, 22, 10, 2, tzinfo=UTC)
    assert bare_hours.next_trigger_at == plus_hours.next_trigger_at
    assert bare_hours.next_trigger_at == datetime(2026, 12, 22, 11, 30, tzinfo=UTC)


def test_given_invalid_set_time_when_setting_then_message_shows_clock_and_duration_examples() -> (
    None
):
    service, _store, _clock = _service()

    for invalid in ["banana", "7:5", "25:00", "0m"]:
        with pytest.raises(InvalidTimeError) as error_info:
            service.set_alarm(invalid, timezone_name="UTC")
        message = error_info.value.message
        assert "07:00" in message
        assert "2m" in message
        assert "1h30m" in message
        assert "+2m" in message
        assert "+1h30m" in message


def test_given_timezone_inputs_when_resolving_then_env_explicit_and_invalid_are_handled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TZ", "UTC")
    assert local_timezone_name() == "UTC"
    assert resolve_timezone_name(None) == "UTC"

    monkeypatch.setenv("TZ", ":Asia/Kolkata")
    assert local_timezone_name() == "Asia/Kolkata"
    assert resolve_timezone_name("America/New_York") == "America/New_York"

    monkeypatch.setenv("TZ", "Mars/Olympus")
    with pytest.raises(InvalidTimezoneError):
        local_timezone_name()
    with pytest.raises(InvalidTimezoneError):
        resolve_timezone_name("Mars/Olympus")
    with pytest.raises(InvalidTimezoneError):
        resolve_timezone_name("")


def test_given_past_and_future_absolute_times_when_setting_then_rollover_rules_apply() -> None:
    now = datetime(2026, 12, 22, 5, 0, tzinfo=UTC)
    service, store, _clock = _service(now=now)

    rolled_over = service.set_alarm("07:00", label="Morning review", timezone_name="Asia/Kolkata")
    assert rolled_over.next_trigger_at == datetime(2026, 12, 23, 1, 30, tzinfo=UTC)
    assert rolled_over.timezone == "Asia/Kolkata"
    assert rolled_over.label == "Morning review"
    assert rolled_over.status is AlarmStatus.SCHEDULED
    assert re.fullmatch(r"[0-9a-f]{8}", rolled_over.id) is not None
    assert store.load_all() == [rolled_over]

    future_today, _store, _clock = _service(now=datetime(2026, 12, 22, 6, 0, tzinfo=UTC))
    same_day = future_today.set_alarm("12:00", timezone_name="Asia/Kolkata")
    assert same_day.next_trigger_at == datetime(2026, 12, 22, 6, 30, tzinfo=UTC)

    equal_time, _store, _clock = _service(now=datetime(2026, 12, 22, 7, 0, tzinfo=UTC))
    next_day = equal_time.set_alarm("07:00", timezone_name="UTC")
    assert next_day.next_trigger_at == datetime(2026, 12, 23, 7, 0, tzinfo=UTC)


def test_given_relative_time_when_setting_then_uses_clock_now_and_records_timezone() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    service, store, _clock = _service(now=now)

    first = service.set_alarm("+1h30m", timezone_name="UTC")
    second = service.set_alarm("+45s", label="Quick", timezone_name="Asia/Kolkata")

    assert first.next_trigger_at == datetime(2026, 12, 22, 11, 30, tzinfo=UTC)
    assert first.label is None
    assert first.timezone == "UTC"
    assert second.next_trigger_at == datetime(2026, 12, 22, 10, 0, 45, tzinfo=UTC)
    assert second.label == "Quick"
    assert second.timezone == "Asia/Kolkata"
    assert first.id != second.id
    assert len(store.load_all()) == 2


def test_given_dst_transitions_when_setting_wall_time_then_fold_zero_rules_apply() -> None:
    fall_back, _store, _clock = _service(now=datetime(2026, 10, 31, 12, 0, tzinfo=UTC))
    ambiguous = fall_back.set_alarm("01:30", timezone_name="America/New_York")
    assert ambiguous.next_trigger_at == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)

    spring_forward, _store, _clock = _service(now=datetime(2026, 3, 7, 12, 0, tzinfo=UTC))
    gap = spring_forward.set_alarm("02:30", timezone_name="America/New_York")
    assert gap.next_trigger_at == datetime(2026, 3, 8, 7, 30, tzinfo=UTC)


def test_given_invalid_set_inputs_when_setting_then_typed_errors_raise_without_saving() -> None:
    inner = InMemoryAlarmStore()
    tracking = TrackingStore(inner)
    service = AlarmService(tracking, clock=FakeClock(datetime(2026, 12, 22, 10, 36, tzinfo=UTC)))

    with pytest.raises(InvalidTimeError):
        service.set_alarm("24:00", timezone_name="UTC")
    with pytest.raises(InvalidAlarmError):
        service.set_alarm("07:00", label="   ", timezone_name="UTC")
    with pytest.raises(InvalidTimezoneError):
        service.set_alarm("07:00", timezone_name="Mars/Olympus")

    assert inner.load_all() == []
    assert tracking.save_calls == 0


def test_given_control_characters_in_label_when_setting_then_invalid_alarm_without_saving() -> None:
    inner = InMemoryAlarmStore()
    tracking = TrackingStore(inner)
    service = AlarmService(tracking, clock=FakeClock(datetime(2026, 12, 22, 10, 36, tzinfo=UTC)))

    for invalid_label in ["Bad\nlabel", "Bad\rlabel", "Bad\tlabel", "\x1b[31mred"]:
        with pytest.raises(InvalidAlarmError) as error_info:
            service.set_alarm("+1m", label=invalid_label, timezone_name="UTC")
        assert "control characters" in error_info.value.message

    assert inner.load_all() == []
    assert tracking.save_calls == 0


def test_given_mixed_statuses_when_listing_then_filters_sorts_and_includes_all() -> None:
    early = datetime(2026, 12, 23, 0, 30, tzinfo=UTC)
    initial = [
        _alarm("aaaaaaaa", AlarmStatus.SCHEDULED, datetime(2026, 12, 23, 3, 0, tzinfo=UTC)),
        _alarm("bbbbbbbb", AlarmStatus.RINGING, datetime(2026, 12, 23, 1, 0, tzinfo=UTC)),
        _alarm("00000000", AlarmStatus.SCHEDULED, datetime(2026, 12, 23, 1, 0, tzinfo=UTC)),
        _alarm("cccccccc", AlarmStatus.SNOOZED, datetime(2026, 12, 23, 2, 0, tzinfo=UTC)),
        _alarm("dddddddd", AlarmStatus.DISMISSED, early),
        _alarm("eeeeeeee", AlarmStatus.CANCELLED, early + timedelta(minutes=15)),
    ]
    service, _store, _clock = _service(initial)

    assert [alarm.id for alarm in service.list_alarms()] == [
        "00000000",
        "bbbbbbbb",
        "cccccccc",
        "aaaaaaaa",
    ]
    assert [alarm.id for alarm in service.list_alarms(include_all=True)] == [
        "dddddddd",
        "eeeeeeee",
        "00000000",
        "bbbbbbbb",
        "cccccccc",
        "aaaaaaaa",
    ]


def test_given_id_prefixes_when_getting_alarm_then_resolves_or_raises_specific_errors() -> None:
    initial = [
        _alarm("abcdef01"),
        _alarm("abcdef02"),
        _alarm("12345678"),
    ]
    service, _store, _clock = _service(initial)

    assert service.get_alarm("12345678").id == "12345678"
    assert service.get_alarm("123").id == "12345678"
    assert service.get_alarm("abcdef01").id == "abcdef01"
    with pytest.raises(AmbiguousAlarmIdError):
        service.get_alarm("abcdef")
    with pytest.raises(AlarmNotFoundError):
        service.get_alarm("deadbeef")
    with pytest.raises(InvalidAlarmError):
        service.get_alarm("")
    with pytest.raises(InvalidAlarmError):
        service.get_alarm("   ")


def test_given_exact_label_when_resolving_then_case_insensitive_active_only_and_id_wins() -> None:
    trigger = datetime(2026, 12, 23, 1, 0, tzinfo=UTC)
    initial = [
        _alarm("aaaaaaaa", AlarmStatus.SCHEDULED, trigger, "Standup"),
        _alarm("bbbbbbbb", AlarmStatus.CANCELLED, trigger, "Standup"),
        _alarm("cccccccc", AlarmStatus.SCHEDULED, trigger, "aaaa"),
    ]
    service, _store, _clock = _service(initial)

    assert service.get_alarm("standup").id == "aaaaaaaa"
    assert service.get_alarm("aaaa").id == "aaaaaaaa"

    cancelled = service.cancel_alarm("STANDUP")
    assert cancelled.id == "aaaaaaaa"
    assert cancelled.status is AlarmStatus.CANCELLED
    with pytest.raises(AlarmNotFoundError):
        service.get_alarm("standup")


def test_given_ambiguous_identifier_when_resolving_then_message_lists_ids_and_labels() -> None:
    trigger = datetime(2026, 12, 23, 1, 0, tzinfo=UTC)
    initial = [
        _alarm("abcdef01", AlarmStatus.SCHEDULED, trigger, "First"),
        _alarm("abcdef02", AlarmStatus.SCHEDULED, trigger, "Second"),
        _alarm("11111111", AlarmStatus.SCHEDULED, trigger, "Dup"),
        _alarm("22222222", AlarmStatus.SCHEDULED, trigger, "dup"),
        _alarm("33333333", AlarmStatus.CANCELLED, trigger, "dup"),
    ]
    service, _store, _clock = _service(initial)

    with pytest.raises(AmbiguousAlarmIdError) as id_error:
        service.get_alarm("abcdef")
    id_message = id_error.value.message
    assert "abcdef01 (First)" in id_message
    assert "abcdef02 (Second)" in id_message

    with pytest.raises(AmbiguousAlarmIdError) as label_error:
        service.get_alarm("DUP")
    label_message = label_error.value.message
    assert "11111111 (Dup)" in label_message
    assert "22222222 (dup)" in label_message
    assert "33333333" not in label_message


def test_given_labels_when_mutating_then_resolves_case_insensitively_for_actions() -> None:
    trigger = datetime(2026, 12, 23, 1, 0, tzinfo=UTC)
    initial = [
        _alarm("11111111", AlarmStatus.SCHEDULED, trigger, "Cancel Me"),
        _alarm("22222222", AlarmStatus.SCHEDULED, trigger, "Snooze Me"),
        _alarm("33333333", AlarmStatus.RINGING, trigger, "Dismiss Me"),
        _alarm("44444444", AlarmStatus.CANCELLED, trigger, "Old"),
    ]
    service, _store, _clock = _service(initial, now=datetime(2026, 12, 22, 10, 0, tzinfo=UTC))

    assert service.cancel_alarm("cancel me").id == "11111111"
    snoozed = service.snooze_alarm("snooze me", 2)
    assert snoozed.id == "22222222"
    assert snoozed.status is AlarmStatus.SNOOZED
    assert service.dismiss_alarm("DISMISS ME").id == "33333333"
    with pytest.raises(AlarmNotFoundError):
        service.cancel_alarm("old")


def test_given_alarms_when_cancelling_then_state_rules_and_persistence_apply() -> None:
    initial = [
        _alarm("11111111", AlarmStatus.SCHEDULED),
        _alarm("22222222", AlarmStatus.RINGING),
        _alarm("33333333", AlarmStatus.SNOOZED),
        _alarm("44444444", AlarmStatus.CANCELLED),
        _alarm("55555555", AlarmStatus.DISMISSED),
    ]
    service, store, _clock = _service(initial)

    for alarm_id in ["11111111", "22222222", "33333333"]:
        updated = service.cancel_alarm(alarm_id)
        assert updated.status is AlarmStatus.CANCELLED
        persisted = next(alarm for alarm in store.load_all() if alarm.id == alarm_id)
        assert persisted.status is AlarmStatus.CANCELLED

    for alarm_id in ["44444444", "55555555"]:
        before = store.load_all()
        with pytest.raises(InvalidAlarmStateError):
            service.cancel_alarm(alarm_id)
        assert store.load_all() == before


def test_given_snoozable_alarms_when_snoozing_then_uses_now_plus_minutes_and_validates() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    initial = [
        _alarm("11111111", AlarmStatus.SCHEDULED, datetime(2026, 12, 22, 8, 0, tzinfo=UTC)),
        _alarm("22222222", AlarmStatus.RINGING, datetime(2026, 12, 22, 7, 0, tzinfo=UTC)),
        _alarm("33333333", AlarmStatus.SNOOZED, datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
        _alarm("44444444", AlarmStatus.CANCELLED, datetime(2026, 12, 22, 7, 0, tzinfo=UTC)),
    ]

    default_service, store, _clock = _service(initial, now=now)
    defaulted = default_service.snooze_alarm("11111111")
    assert defaulted.status is AlarmStatus.SNOOZED
    assert defaulted.next_trigger_at == datetime(2026, 12, 22, 10, 5, tzinfo=UTC)
    assert store.load_all()[0].status is AlarmStatus.SNOOZED

    custom_service, _store, _clock = _service(initial, now=now)
    custom = custom_service.snooze_alarm("22222222", 15)
    assert custom.status is AlarmStatus.SNOOZED
    assert custom.next_trigger_at == datetime(2026, 12, 22, 10, 15, tzinfo=UTC)

    resnoozed = default_service.snooze_alarm("33333333", 10)
    assert resnoozed.status is AlarmStatus.SNOOZED
    assert resnoozed.next_trigger_at == datetime(2026, 12, 22, 10, 10, tzinfo=UTC)

    with pytest.raises(InvalidAlarmStateError):
        default_service.snooze_alarm("44444444")
    for invalid_minutes in [0, -1, True]:
        with pytest.raises(InvalidAlarmError):
            default_service.snooze_alarm("33333333", invalid_minutes)
    with pytest.raises(InvalidAlarmError):
        default_service.snooze_alarm("33333333", cast(int, 1.5))


def test_given_ringing_or_snoozed_alarms_when_dismissing_then_state_rules_apply() -> None:
    initial = [
        _alarm("11111111", AlarmStatus.RINGING),
        _alarm("22222222", AlarmStatus.SNOOZED),
        _alarm("33333333", AlarmStatus.SCHEDULED),
        _alarm("44444444", AlarmStatus.CANCELLED),
        _alarm("55555555", AlarmStatus.DISMISSED),
    ]
    service, store, _clock = _service(initial)

    for index, alarm_id in [(0, "11111111"), (1, "22222222")]:
        updated = service.dismiss_alarm(alarm_id)
        assert updated.status is AlarmStatus.DISMISSED
        assert store.load_all()[index].status is AlarmStatus.DISMISSED

    for alarm_id in ["33333333", "44444444", "55555555"]:
        before = store.load_all()
        with pytest.raises(InvalidAlarmStateError):
            service.dismiss_alarm(alarm_id)
        assert store.load_all() == before


def test_given_mixed_alarms_when_bulk_dismissing_then_eligible_change_under_one_lock() -> None:
    initial = [
        _alarm("11111111", AlarmStatus.SCHEDULED),
        _alarm("22222222", AlarmStatus.RINGING),
        _alarm("33333333", AlarmStatus.SNOOZED),
        _alarm("44444444", AlarmStatus.DISMISSED),
        _alarm("55555555", AlarmStatus.CANCELLED),
    ]
    inner = InMemoryAlarmStore(initial)
    tracking = TrackingStore(inner)
    service = AlarmService(
        tracking,
        clock=FakeClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
    )

    preview_ids = service.dismissable_alarm_ids()
    assert preview_ids == ["22222222", "33333333"]
    assert tracking.lock_entries == 0

    count = service.dismiss_alarms(preview_ids)

    assert count == 2
    assert tracking.lock_entries == 1
    assert tracking.save_calls == 1
    assert tracking.unlocked_saves == 0
    statuses = {alarm.id: alarm.status for alarm in inner.load_all()}
    assert statuses == {
        "11111111": AlarmStatus.SCHEDULED,
        "22222222": AlarmStatus.DISMISSED,
        "33333333": AlarmStatus.DISMISSED,
        "44444444": AlarmStatus.DISMISSED,
        "55555555": AlarmStatus.CANCELLED,
    }


def test_given_mixed_alarms_when_bulk_cancelling_then_active_change_under_one_lock() -> None:
    initial = [
        _alarm("11111111", AlarmStatus.SCHEDULED),
        _alarm("22222222", AlarmStatus.RINGING),
        _alarm("33333333", AlarmStatus.SNOOZED),
        _alarm("44444444", AlarmStatus.DISMISSED),
        _alarm("55555555", AlarmStatus.CANCELLED),
    ]
    inner = InMemoryAlarmStore(initial)
    tracking = TrackingStore(inner)
    service = AlarmService(
        tracking,
        clock=FakeClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
    )

    preview_ids = service.cancellable_alarm_ids()
    assert preview_ids == ["11111111", "22222222", "33333333"]
    assert tracking.lock_entries == 0

    count = service.cancel_alarms(preview_ids)

    assert count == 3
    assert tracking.lock_entries == 1
    assert tracking.save_calls == 1
    assert tracking.unlocked_saves == 0
    statuses = {alarm.id: alarm.status for alarm in inner.load_all()}
    assert statuses == {
        "11111111": AlarmStatus.CANCELLED,
        "22222222": AlarmStatus.CANCELLED,
        "33333333": AlarmStatus.CANCELLED,
        "44444444": AlarmStatus.DISMISSED,
        "55555555": AlarmStatus.CANCELLED,
    }


def test_given_ineligible_or_unknown_ids_when_bulk_acting_then_skips_and_skips_empty_save() -> None:
    initial = [
        _alarm("11111111", AlarmStatus.SCHEDULED),
        _alarm("22222222", AlarmStatus.RINGING),
        _alarm("33333333", AlarmStatus.SNOOZED),
        _alarm("44444444", AlarmStatus.CANCELLED),
    ]
    inner = InMemoryAlarmStore(initial)
    tracking = TrackingStore(inner)
    service = AlarmService(tracking, clock=FakeClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)))

    count = service.dismiss_alarms(["22222222", "11111111", "33333333", "ffffffff"])

    assert count == 2
    assert tracking.lock_entries == 1
    assert tracking.save_calls == 1
    statuses = {alarm.id: alarm.status for alarm in inner.load_all()}
    assert statuses["11111111"] is AlarmStatus.SCHEDULED
    assert statuses["22222222"] is AlarmStatus.DISMISSED
    assert statuses["33333333"] is AlarmStatus.DISMISSED
    assert statuses["44444444"] is AlarmStatus.CANCELLED

    inner_empty = InMemoryAlarmStore(
        [
            _alarm("11111111", AlarmStatus.SCHEDULED),
            _alarm("44444444", AlarmStatus.CANCELLED),
        ]
    )
    tracking_empty = TrackingStore(inner_empty)
    service_empty = AlarmService(
        tracking_empty,
        clock=FakeClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
    )

    assert service_empty.dismiss_alarms(["11111111", "44444444", "ffffffff"]) == 0
    assert tracking_empty.lock_entries == 1
    assert tracking_empty.save_calls == 0
    assert [alarm.status for alarm in inner_empty.load_all()] == [
        AlarmStatus.SCHEDULED,
        AlarmStatus.CANCELLED,
    ]


def test_given_due_alarms_when_polling_then_rings_once_in_order_and_persists() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    initial = [
        _alarm("aaaaaaaa", AlarmStatus.SCHEDULED, datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
        _alarm("bbbbbbbb", AlarmStatus.SNOOZED, now),
        _alarm("cccccccc", AlarmStatus.SCHEDULED, datetime(2026, 12, 22, 11, 0, tzinfo=UTC)),
        _alarm("dddddddd", AlarmStatus.SCHEDULED, datetime(2026, 12, 22, 8, 0, tzinfo=UTC)),
        _alarm("eeeeeeee", AlarmStatus.RINGING, datetime(2026, 12, 22, 7, 0, tzinfo=UTC)),
        _alarm("ffffffff", AlarmStatus.CANCELLED, datetime(2026, 12, 22, 7, 0, tzinfo=UTC)),
        _alarm("11111111", AlarmStatus.DISMISSED, datetime(2026, 12, 22, 7, 0, tzinfo=UTC)),
    ]
    service, store, _clock = _service(initial, now=now)

    newly_ringing = service.poll_due_alarms()

    assert [alarm.id for alarm in newly_ringing] == ["dddddddd", "aaaaaaaa", "bbbbbbbb"]
    assert all(alarm.status is AlarmStatus.RINGING for alarm in newly_ringing)
    by_id = {alarm.id: alarm for alarm in store.load_all()}
    assert by_id["dddddddd"].status is AlarmStatus.RINGING
    assert by_id["aaaaaaaa"].status is AlarmStatus.RINGING
    assert by_id["bbbbbbbb"].status is AlarmStatus.RINGING
    assert by_id["cccccccc"].status is AlarmStatus.SCHEDULED
    assert by_id["eeeeeeee"].status is AlarmStatus.RINGING
    assert by_id["ffffffff"].status is AlarmStatus.CANCELLED
    assert by_id["11111111"].status is AlarmStatus.DISMISSED
    assert service.poll_due_alarms() == []


def test_given_no_due_alarms_when_polling_then_no_save_is_performed() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    inner = InMemoryAlarmStore(
        [_alarm("aaaaaaaa", AlarmStatus.SCHEDULED, datetime(2026, 12, 22, 11, 0, tzinfo=UTC))]
    )
    tracking = TrackingStore(inner)
    service = AlarmService(tracking, clock=FakeClock(now))

    assert service.poll_due_alarms() == []
    assert tracking.save_calls == 0


def test_given_mutating_operations_when_called_then_every_save_happens_under_lock() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    inner = InMemoryAlarmStore()
    tracking = TrackingStore(inner)
    service = AlarmService(tracking, clock=FakeClock(now))

    created = service.set_alarm("+1m", timezone_name="UTC")
    snoozed = service.snooze_alarm(created.id, 2)
    assert snoozed.status is AlarmStatus.SNOOZED
    cancelled = service.cancel_alarm(created.id)
    assert cancelled.status is AlarmStatus.CANCELLED
    assert service.poll_due_alarms() == []
    assert tracking.save_calls == 3
    assert tracking.unlocked_saves == 0


def test_given_naive_clock_when_calling_service_then_invalid_time_error_is_raised() -> None:
    service = AlarmService(InMemoryAlarmStore(), clock=NaiveClock())

    with pytest.raises(InvalidTimeError):
        service.set_alarm("07:00", timezone_name="UTC")
    with pytest.raises(InvalidTimeError):
        service.poll_due_alarms()


def test_given_alarm_when_asking_time_remaining_then_uses_injected_clock_and_clamps() -> None:
    now = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
    service, _store, _clock = _service(now=now)
    future = _alarm("aaaaaaaa", trigger=datetime(2026, 12, 22, 11, 30, tzinfo=UTC))
    past = _alarm("bbbbbbbb", trigger=datetime(2026, 12, 22, 9, 0, tzinfo=UTC))

    assert service.time_remaining(future) == timedelta(hours=1, minutes=30)
    assert service.time_remaining(past) == timedelta(0)


def test_given_explicit_store_path_when_creating_service_then_json_state_persists(
    tmp_path: Path,
) -> None:
    clock = FakeClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
    state_path = tmp_path / "state" / "alarms.json"

    first = create_alarm_service(state_path, clock=clock)
    alarm = first.set_alarm("+30m", timezone_name="UTC")

    second = create_alarm_service(state_path, clock=clock)
    assert second.list_alarms() == [alarm]
    assert second.get_alarm(alarm.id[:4]) == alarm
    assert state_path.exists()
