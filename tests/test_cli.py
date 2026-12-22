from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from alrm.cli import main
from alrm.cli.presenter import format_duration
from alrm.internal.store import JsonAlarmStore
from alrm.service import AlarmService
from alrm.types import Alarm, AlarmStatus, AlarmStore


class FakeClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


class SteppedClock:
    def __init__(self, times: list[datetime]) -> None:
        self._times = times
        self._index = 0

    def now(self) -> datetime:
        value = self._times[min(self._index, len(self._times) - 1)]
        self._index += 1
        return value


class FakeTTYStdin:
    def __init__(
        self,
        response: str = "",
        *,
        interrupt: bool = False,
        on_read: Callable[[], None] | None = None,
    ) -> None:
        self.response = response
        self.interrupt = interrupt
        self.on_read = on_read
        self.read_calls = 0

    def isatty(self) -> bool:
        return True

    def readline(self) -> str:
        self.read_calls += 1
        if self.on_read is not None:
            self.on_read()
        if self.interrupt:
            raise KeyboardInterrupt
        return self.response


class FakeNonTTYStdin:
    def __init__(self, response: str = "") -> None:
        self.response = response
        self.read_calls = 0

    def isatty(self) -> bool:
        return False

    def readline(self) -> str:
        self.read_calls += 1
        return self.response


class LockTrackingStore:
    def __init__(self, inner: AlarmStore) -> None:
        self.inner = inner
        self.lock_depth = 0
        self.lock_entries = 0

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
        self.inner.save_all(alarms)


def _clock() -> FakeClock:
    return FakeClock(datetime(2026, 12, 22, 10, 0, tzinfo=UTC))


def _alarm(
    alarm_id: str,
    status: AlarmStatus,
    trigger: datetime,
    label: str | None = None,
) -> Alarm:
    return Alarm(
        id=alarm_id,
        label=label,
        timezone="UTC",
        status=status,
        next_trigger_at=trigger,
    )


def _seed(state_path: Path, alarms: Sequence[Alarm]) -> None:
    JsonAlarmStore(state_path).save_all(alarms)


def _mixed_bulk_state() -> list[Alarm]:
    trigger = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    return [
        _alarm("11111111", AlarmStatus.SCHEDULED, trigger),
        _alarm("22222222", AlarmStatus.RINGING, trigger),
        _alarm("33333333", AlarmStatus.SNOOZED, trigger),
        _alarm("44444444", AlarmStatus.DISMISSED, trigger),
        _alarm("55555555", AlarmStatus.CANCELLED, trigger),
    ]


def _statuses(state_path: Path) -> dict[str, AlarmStatus]:
    return {alarm.id: alarm.status for alarm in JsonAlarmStore(state_path).load_all()}


def test_given_set_when_json_then_emits_alarm_envelope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state_path = tmp_path / "alarms.json"

    code = main(
        [
            "--store",
            str(state_path),
            "set",
            "07:00",
            "--label",
            "Focus",
            "--tz",
            "UTC",
            "--json",
        ],
        clock=_clock(),
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert set(payload) == {"alarm"}
    alarm = payload["alarm"]
    assert isinstance(alarm["id"], str)
    assert re.fullmatch(r"[0-9a-f]{8}", alarm["id"]) is not None
    assert {key: value for key, value in alarm.items() if key != "id"} == {
        "label": "Focus",
        "timezone": "UTC",
        "status": "scheduled",
        "next_trigger_at": "2026-12-23T07:00:00+00:00",
    }
    assert state_path.exists()


def test_given_set_when_human_then_prints_single_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state_path = tmp_path / "alarms.json"

    code = main(
        [
            "--store",
            str(state_path),
            "set",
            "12:30",
            "--label",
            "Deep work",
            "--tz",
            "Asia/Kolkata",
        ],
        clock=_clock(),
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    lines = captured.out.strip().splitlines()
    assert len(lines) == 2
    assert re.fullmatch(
        r"scheduled [0-9a-f]{8} 2026-12-23T12:30:00\+05:30 Asia/Kolkata Deep work",
        lines[0],
    )
    assert lines[1] == "Rings in 21h. alrm watch must be running to hear it."


def test_given_invalid_set_inputs_when_json_then_typed_error_envelopes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    cases = [
        (["set", "24:00", "--tz", "UTC", "--json"], "INVALID_TIME"),
        (["set", "07:00", "--tz", "Mars/Olympus", "--json"], "INVALID_TIMEZONE"),
        (["set", "07:00", "--label", "   ", "--tz", "UTC", "--json"], "INVALID_ALARM"),
        (["set", "07:00", "--label", "Bad\nLabel", "--tz", "UTC", "--json"], "INVALID_ALARM"),
    ]

    for arguments, expected_code in cases:
        code = main(["--store", str(state_path), *arguments], clock=_clock())
        captured = capsys.readouterr()
        assert code == 2
        assert captured.err == ""
        error = json.loads(captured.out)["error"]
        assert error["code"] == expected_code
        assert error["message"]
        if expected_code == "INVALID_TIME":
            assert "07:00" in error["message"]
            assert "2m" in error["message"]
            assert "1h30m" in error["message"]
    assert not state_path.exists()


def test_given_huge_duration_when_cli_set_then_invalid_time_envelope_without_state(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"

    for huge in ["999999999999999999999h", "100000000h"]:
        code = main(
            ["--store", str(state_path), "set", huge, "--tz", "UTC", "--json"],
            clock=_clock(),
        )
        captured = capsys.readouterr()
        assert code == 2
        assert captured.err == ""
        error = json.loads(captured.out)["error"]
        assert error["code"] == "INVALID_TIME"
        assert "too large" in error["message"]
    assert not state_path.exists()


def test_given_domain_error_when_human_then_prints_stderr_only(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"

    code = main(["--store", str(state_path), "set", "25:00", "--tz", "UTC"], clock=_clock())
    invalid_time = capsys.readouterr()
    assert code == 2
    assert invalid_time.out == ""
    assert invalid_time.err.startswith("error: ")

    code = main(["--store", str(state_path), "cancel", "deadbeef"], clock=_clock())
    missing = capsys.readouterr()
    assert code == 1
    assert missing.out == ""
    assert missing.err == "error: alarm not found: deadbeef\n"


def test_given_empty_list_when_human_and_json_then_expected_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "missing.json"

    human_code = main(["--store", str(state_path), "list"], clock=_clock())
    human = capsys.readouterr()
    assert human_code == 0
    assert human.out == "No alarms.\n"
    assert human.err == ""

    json_code = main(["--store", str(state_path), "list", "--json"], clock=_clock())
    json_output = capsys.readouterr()
    assert json_code == 0
    assert json.loads(json_output.out) == {"alarms": []}
    assert json_output.err == ""


def test_given_multiple_alarms_when_listing_then_sorted_rows_and_all_filter(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [
            _alarm(
                "aaaaaaaa", AlarmStatus.SCHEDULED, datetime(2026, 12, 23, 2, 0, tzinfo=UTC), "Later"
            ),
            _alarm("bbbbbbbb", AlarmStatus.SNOOZED, datetime(2026, 12, 23, 1, 0, tzinfo=UTC)),
            _alarm(
                "cccccccc",
                AlarmStatus.CANCELLED,
                datetime(2026, 12, 22, 23, 0, tzinfo=UTC),
                "Cancelled",
            ),
            _alarm("dddddddd", AlarmStatus.DISMISSED, datetime(2026, 12, 22, 22, 0, tzinfo=UTC)),
            _alarm(
                "eeeeeeee", AlarmStatus.RINGING, datetime(2026, 12, 23, 0, 30, tzinfo=UTC), "Now"
            ),
        ],
    )

    code = main(["--store", str(state_path), "list"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 0
    lines = captured.out.strip().splitlines()
    assert lines[0].split() == ["STATUS", "ID", "NEXT_TRIGGER", "TIMEZONE", "LABEL"]
    assert [line.split() for line in lines[1:]] == [
        ["ringing", "eeeeeeee", "2026-12-23T00:30:00+00:00", "UTC", "Now"],
        ["snoozed", "bbbbbbbb", "2026-12-23T01:00:00+00:00", "UTC", "-"],
        ["scheduled", "aaaaaaaa", "2026-12-23T02:00:00+00:00", "UTC", "Later"],
    ]

    assert main(["--store", str(state_path), "list", "--json"], clock=_clock()) == 0
    active = json.loads(capsys.readouterr().out)["alarms"]
    assert [alarm["id"] for alarm in active] == ["eeeeeeee", "bbbbbbbb", "aaaaaaaa"]

    assert main(["--store", str(state_path), "list", "--all", "--json"], clock=_clock()) == 0
    all_alarms = json.loads(capsys.readouterr().out)["alarms"]
    assert [alarm["id"] for alarm in all_alarms] == [
        "dddddddd",
        "cccccccc",
        "eeeeeeee",
        "bbbbbbbb",
        "aaaaaaaa",
    ]


def test_given_cancel_when_json_then_success_and_id_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    trigger = datetime(2026, 12, 23, 1, 0, tzinfo=UTC)
    _seed(
        state_path,
        [
            _alarm("abcdef01", AlarmStatus.SCHEDULED, trigger),
            _alarm("abcdef02", AlarmStatus.SCHEDULED, trigger),
        ],
    )

    code = main(["--store", str(state_path), "cancel", "abcdef", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == ""
    assert json.loads(captured.out)["error"]["code"] == "AMBIGUOUS_ALARM_ID"

    code = main(["--store", str(state_path), "cancel", "deadbeef", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 1
    assert json.loads(captured.out)["error"]["code"] == "ALARM_NOT_FOUND"

    code = main(["--store", str(state_path), "cancel", "abcdef01", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out)["alarm"]["status"] == "cancelled"


def test_given_labels_when_cli_actions_then_resolves_case_insensitive_active_alarms(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    trigger = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    _seed(
        state_path,
        [
            _alarm("aaaaaaaa", AlarmStatus.SCHEDULED, trigger, "Morning Review"),
            _alarm("bbbbbbbb", AlarmStatus.SCHEDULED, trigger, "Nap"),
            _alarm("cccccccc", AlarmStatus.RINGING, trigger, "Wake"),
            _alarm("dddddddd", AlarmStatus.CANCELLED, trigger, "Old"),
        ],
    )

    code = main(["--store", str(state_path), "cancel", "morning review", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["alarm"]["status"] == "cancelled"

    code = main(
        ["--store", str(state_path), "snooze", "nap", "--minutes", "10", "--json"],
        clock=_clock(),
    )
    captured = capsys.readouterr()
    assert code == 0
    snoozed = json.loads(captured.out)["alarm"]
    assert snoozed["status"] == "snoozed"
    assert snoozed["next_trigger_at"] == "2026-12-22T10:10:00+00:00"

    code = main(["--store", str(state_path), "dismiss", "WAKE", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["alarm"]["status"] == "dismissed"

    code = main(["--store", str(state_path), "dismiss", "Old", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == ""
    assert json.loads(captured.out)["error"]["code"] == "ALARM_NOT_FOUND"


def test_given_ambiguous_label_when_cli_action_then_error_lists_ids_and_labels(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    trigger = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    _seed(
        state_path,
        [
            _alarm("bbbbbbbb", AlarmStatus.SCHEDULED, trigger, "Dup"),
            _alarm("aaaaaaaa", AlarmStatus.SCHEDULED, trigger, "Dup"),
        ],
    )

    code = main(["--store", str(state_path), "dismiss", "dup", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == ""
    error = json.loads(captured.out)["error"]
    assert error["code"] == "AMBIGUOUS_ALARM_ID"
    assert "aaaaaaaa (Dup)" in error["message"]
    assert "bbbbbbbb (Dup)" in error["message"]
    assert all(
        alarm.status is AlarmStatus.SCHEDULED for alarm in JsonAlarmStore(state_path).load_all()
    )


def test_given_id_prefix_and_label_when_cli_action_then_id_match_wins(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    trigger = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    _seed(
        state_path,
        [
            _alarm("aaaaaaaa", AlarmStatus.SCHEDULED, trigger, "Other"),
            _alarm("bbbbbbbb", AlarmStatus.SCHEDULED, trigger, "aaaa"),
        ],
    )

    code = main(["--store", str(state_path), "cancel", "aaaa", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)["alarm"]
    assert payload["id"] == "aaaaaaaa"
    assert payload["status"] == "cancelled"
    by_id = {alarm.id: alarm for alarm in JsonAlarmStore(state_path).load_all()}
    assert by_id["bbbbbbbb"].status is AlarmStatus.SCHEDULED


def test_given_snooze_when_json_then_uses_clock_and_validates_minutes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [
            _alarm("aaaaaaaa", AlarmStatus.SCHEDULED, datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
            _alarm("bbbbbbbb", AlarmStatus.SCHEDULED, datetime(2026, 12, 22, 8, 0, tzinfo=UTC)),
            _alarm("cccccccc", AlarmStatus.CANCELLED, datetime(2026, 12, 22, 8, 0, tzinfo=UTC)),
        ],
    )

    code = main(
        ["--store", str(state_path), "snooze", "aaaaaaaa", "--minutes", "15", "--json"],
        clock=_clock(),
    )
    captured = capsys.readouterr()
    assert code == 0
    alarm = json.loads(captured.out)["alarm"]
    assert alarm["status"] == "snoozed"
    assert alarm["next_trigger_at"] == "2026-12-22T10:15:00+00:00"

    code = main(["--store", str(state_path), "snooze", "aaaaaaaa", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 0
    alarm = json.loads(captured.out)["alarm"]
    assert alarm["status"] == "snoozed"
    assert alarm["next_trigger_at"] == "2026-12-22T10:05:00+00:00"

    code = main(["--store", str(state_path), "snooze", "cccccccc", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == ""
    assert json.loads(captured.out)["error"]["code"] == "INVALID_ALARM_STATE"

    for raw_minutes in ["abc", "0", "-1", "999999999999999999999", "9" * 5000]:
        code = main(
            ["--store", str(state_path), "snooze", "bbbbbbbb", "--minutes", raw_minutes, "--json"],
            clock=_clock(),
        )
        captured = capsys.readouterr()
        assert code == 2
        assert captured.err == ""
        assert json.loads(captured.out)["error"]["code"] == "INVALID_ALARM"

    code = main(["--store", str(state_path), "snooze", "bbbbbbbb", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 0
    alarm = json.loads(captured.out)["alarm"]
    assert alarm["next_trigger_at"] == "2026-12-22T10:05:00+00:00"


def test_given_dismiss_when_json_then_state_rules_apply(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    trigger = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    _seed(
        state_path,
        [
            _alarm("11111111", AlarmStatus.RINGING, trigger),
            _alarm("22222222", AlarmStatus.SCHEDULED, trigger),
        ],
    )

    code = main(["--store", str(state_path), "dismiss", "11111111", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["alarm"]["status"] == "dismissed"

    code = main(["--store", str(state_path), "dismiss", "22222222", "--json"], clock=_clock())
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == ""
    assert json.loads(captured.out)["error"]["code"] == "INVALID_ALARM_STATE"


def test_given_bulk_dismiss_yes_human_then_dismisses_eligible_and_prints_count(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(state_path, _mixed_bulk_state())

    code = main(["--store", str(state_path), "dismiss", "--all", "--yes"], clock=_clock())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "Dismissed 2 alarms.\n"
    assert captured.err == ""
    assert _statuses(state_path) == {
        "11111111": AlarmStatus.SCHEDULED,
        "22222222": AlarmStatus.DISMISSED,
        "33333333": AlarmStatus.DISMISSED,
        "44444444": AlarmStatus.DISMISSED,
        "55555555": AlarmStatus.CANCELLED,
    }


def test_given_bulk_cancel_yes_json_then_emits_action_count_and_cancels(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(state_path, _mixed_bulk_state())

    code = main(
        ["--store", str(state_path), "cancel", "--all", "--yes", "--json"],
        clock=_clock(),
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.err == ""
    assert json.loads(captured.out) == {"action": "cancel", "count": 3}
    assert _statuses(state_path) == {
        "11111111": AlarmStatus.CANCELLED,
        "22222222": AlarmStatus.CANCELLED,
        "33333333": AlarmStatus.CANCELLED,
        "44444444": AlarmStatus.DISMISSED,
        "55555555": AlarmStatus.CANCELLED,
    }


def test_given_bulk_zero_matches_then_succeeds_without_prompt_or_yes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing_path = tmp_path / "missing.json"

    code = main(
        ["--store", str(missing_path), "dismiss", "--all", "--json"],
        clock=_clock(),
    )
    json_captured = capsys.readouterr()
    assert code == 0
    assert json_captured.err == ""
    assert json.loads(json_captured.out) == {"action": "dismiss", "count": 0}
    assert not missing_path.exists()
    assert not missing_path.with_name("missing.json.lock").exists()

    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [_alarm("44444444", AlarmStatus.DISMISSED, datetime(2026, 12, 22, 9, 0, tzinfo=UTC))],
    )
    code = main(["--store", str(state_path), "cancel", "--all"], clock=_clock())
    human_captured = capsys.readouterr()
    assert code == 0
    assert human_captured.out == "Cancelled 0 alarms.\n"
    assert human_captured.err == ""
    assert _statuses(state_path) == {"44444444": AlarmStatus.DISMISSED}


def test_given_bulk_tty_when_answer_is_yes_then_confirms_and_acts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for index, response in enumerate(["y\n", "YES\n", " y \n"]):
        state_path = tmp_path / f"alarms-{index}.json"
        _seed(
            state_path,
            [
                _alarm("22222222", AlarmStatus.RINGING, datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
                _alarm("33333333", AlarmStatus.SNOOZED, datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
            ],
        )
        fake_stdin = FakeTTYStdin(response)
        monkeypatch.setattr("sys.stdin", fake_stdin)

        code = main(["--store", str(state_path), "dismiss", "--all"], clock=_clock())

        captured = capsys.readouterr()
        assert code == 0
        assert captured.out == "Dismissed 2 alarms.\n"
        assert captured.err == "Dismiss 2 alarms? [y/N] "
        assert fake_stdin.read_calls == 1
        assert set(_statuses(state_path).values()) == {AlarmStatus.DISMISSED}


def test_given_bulk_tty_when_declined_or_eof_or_interrupted_then_aborts_no_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cases = [
        ("n\n", False, "Dismiss 2 alarms? [y/N] Aborted.\n"),
        ("\n", False, "Dismiss 2 alarms? [y/N] Aborted.\n"),
        ("maybe\n", False, "Dismiss 2 alarms? [y/N] Aborted.\n"),
        ("", False, "Dismiss 2 alarms? [y/N] Aborted.\n"),
        ("", True, "Dismiss 2 alarms? [y/N] \nAborted.\n"),
    ]
    for index, (response, interrupt, expected_err) in enumerate(cases):
        state_path = tmp_path / f"decline-{index}.json"
        _seed(
            state_path,
            [
                _alarm("22222222", AlarmStatus.RINGING, datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
                _alarm("33333333", AlarmStatus.SNOOZED, datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
                _alarm("11111111", AlarmStatus.SCHEDULED, datetime(2026, 12, 22, 9, 0, tzinfo=UTC)),
            ],
        )
        before = state_path.read_bytes()
        fake_stdin = FakeTTYStdin(response, interrupt=interrupt)
        monkeypatch.setattr("sys.stdin", fake_stdin)

        code = main(["--store", str(state_path), "dismiss", "--all"], clock=_clock())

        captured = capsys.readouterr()
        assert code == 0
        assert captured.out == ""
        assert captured.err == expected_err
        assert fake_stdin.read_calls == 1
        assert state_path.read_bytes() == before


def test_given_bulk_positive_without_yes_when_json_or_non_tty_then_fails_before_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(state_path, _mixed_bulk_state())
    before = state_path.read_bytes()

    tty_stdin = FakeTTYStdin("y\n")
    monkeypatch.setattr("sys.stdin", tty_stdin)
    code = main(
        ["--store", str(state_path), "dismiss", "--all", "--json"],
        clock=_clock(),
    )
    json_captured = capsys.readouterr()
    assert code == 2
    assert json_captured.err == ""
    error = json.loads(json_captured.out)["error"]
    assert error["code"] == "INVALID_ALARM"
    assert "--yes" in error["message"]
    assert tty_stdin.read_calls == 0
    assert state_path.read_bytes() == before

    non_tty_stdin = FakeNonTTYStdin("y\n")
    monkeypatch.setattr("sys.stdin", non_tty_stdin)
    code = main(
        ["--store", str(state_path), "cancel", "--all"],
        clock=_clock(),
    )
    human_captured = capsys.readouterr()
    assert code == 2
    assert human_captured.out == ""
    assert human_captured.err.startswith("error: ")
    assert "--yes" in human_captured.err
    assert non_tty_stdin.read_calls == 0
    assert state_path.read_bytes() == before


def test_given_cancel_or_dismiss_when_target_and_all_invalid_then_error_no_change(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(state_path, _mixed_bulk_state())
    before = state_path.read_bytes()

    for arguments in [
        ["cancel"],
        ["dismiss"],
        ["cancel", "11111111", "--all", "--yes"],
        ["dismiss", "11111111", "--all", "--yes"],
    ]:
        code = main(
            ["--store", str(state_path), *arguments, "--json"],
            clock=_clock(),
        )
        captured = capsys.readouterr()
        assert code == 2
        assert captured.err == ""
        error = json.loads(captured.out)["error"]
        assert error["code"] == "INVALID_ALARM"
        assert "exactly one" in error["message"]
        assert state_path.read_bytes() == before


def test_given_single_target_when_non_tty_then_never_prompts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    trigger = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    _seed(
        state_path,
        [
            _alarm("11111111", AlarmStatus.SCHEDULED, trigger),
            _alarm("22222222", AlarmStatus.RINGING, trigger),
        ],
    )
    fake_stdin = FakeNonTTYStdin("y\n")
    monkeypatch.setattr("sys.stdin", fake_stdin)

    assert main(["--store", str(state_path), "cancel", "11111111"], clock=_clock()) == 0
    cancel_captured = capsys.readouterr()
    assert cancel_captured.out.startswith("cancelled 11111111 ")
    assert cancel_captured.err == ""

    assert main(["--store", str(state_path), "dismiss", "22222222"], clock=_clock()) == 0
    dismiss_captured = capsys.readouterr()
    assert dismiss_captured.out.startswith("dismissed 22222222 ")
    assert dismiss_captured.err == ""
    assert fake_stdin.read_calls == 0


def test_given_bulk_prompt_when_race_changes_alarms_then_only_counted_eligible_ids_act(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    trigger = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    _seed(
        state_path,
        [
            _alarm("aaaaaaaa", AlarmStatus.RINGING, trigger),
            _alarm("bbbbbbbb", AlarmStatus.SNOOZED, trigger),
            _alarm("cccccccc", AlarmStatus.SCHEDULED, trigger),
        ],
    )
    inner = JsonAlarmStore(state_path)
    wrapped = LockTrackingStore(inner)
    service = AlarmService(wrapped, clock=_clock())
    observed_depths: list[int] = []

    def fake_create_service(*args: object, **kwargs: object) -> AlarmService:
        return service

    monkeypatch.setattr("alrm.cli.create_alarm_service", fake_create_service)

    def mutate_during_prompt() -> None:
        observed_depths.append(wrapped.lock_depth)
        alarms = inner.load_all()
        updated = [
            replace(alarm, status=AlarmStatus.DISMISSED) if alarm.id == "aaaaaaaa" else alarm
            for alarm in alarms
        ]
        updated.append(_alarm("dddddddd", AlarmStatus.RINGING, trigger, "New"))
        inner.save_all(updated)

    fake_stdin = FakeTTYStdin("y\n", on_read=mutate_during_prompt)
    monkeypatch.setattr("sys.stdin", fake_stdin)

    code = main(["--store", str(state_path), "dismiss", "--all"], clock=_clock())

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "Dismissed 1 alarm.\n"
    assert captured.err == "Dismiss 2 alarms? [y/N] "
    assert observed_depths == [0]
    assert wrapped.lock_depth == 0
    assert wrapped.lock_entries == 1
    assert _statuses(state_path) == {
        "aaaaaaaa": AlarmStatus.DISMISSED,
        "bbbbbbbb": AlarmStatus.DISMISSED,
        "cccccccc": AlarmStatus.SCHEDULED,
        "dddddddd": AlarmStatus.RINGING,
    }


def test_given_clear_when_run_then_errors_with_bulk_suggestions_and_no_change(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(state_path, _mixed_bulk_state())
    before = state_path.read_bytes()

    code = main(["--store", str(state_path), "clear"], clock=_clock())
    human = capsys.readouterr()
    assert code == 2
    assert human.out == ""
    assert human.err.startswith("error: ")
    assert "dismiss --all" in human.err
    assert "cancel --all" in human.err
    assert state_path.read_bytes() == before

    code = main(["--store", str(state_path), "clear", "--json"], clock=_clock())
    json_output = capsys.readouterr()
    assert code == 2
    assert json_output.err == ""
    error = json.loads(json_output.out)["error"]
    assert error["code"] == "INVALID_ALARM"
    assert "dismiss --all" in error["message"]
    assert "cancel --all" in error["message"]
    assert state_path.read_bytes() == before


def test_given_remaining_fraction_when_formatting_then_rounds_up_to_whole_second(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert format_duration(timedelta(microseconds=1)) == "1s"
    assert format_duration(timedelta(seconds=1)) == "1s"
    assert format_duration(timedelta(seconds=1, microseconds=1)) == "2s"
    assert format_duration(timedelta(seconds=59, microseconds=1)) == "1m"
    assert format_duration(timedelta(0)) == "0s"

    state_path = tmp_path / "alarms.json"
    start = datetime(2026, 12, 22, 10, 0, 0, tzinfo=UTC)
    clock = SteppedClock([start, start + timedelta(milliseconds=1)])

    code = main(
        ["--store", str(state_path), "set", "1s", "--tz", "UTC"],
        clock=clock,
    )

    captured = capsys.readouterr()
    assert code == 0
    lines = captured.out.strip().splitlines()
    assert len(lines) == 2
    assert lines[1] == "Rings in 1s. alrm watch must be running to hear it."
    assert "Rings in 0s" not in captured.out


def test_given_env_store_and_store_flag_when_setting_then_precedence_applies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_path = tmp_path / "env" / "alarms.json"
    explicit_path = tmp_path / "explicit.json"
    monkeypatch.setenv("ALRM_STATE_FILE", str(env_path))

    code = main(["set", "+1h", "--tz", "UTC", "--json"], clock=_clock())
    capsys.readouterr()
    assert code == 0
    assert env_path.exists()

    code = main(
        ["--store", str(explicit_path), "set", "+2h", "--tz", "UTC", "--json"], clock=_clock()
    )
    capsys.readouterr()
    assert code == 0
    assert explicit_path.exists()

    assert main(["list", "--json"], clock=_clock()) == 0
    env_alarms = json.loads(capsys.readouterr().out)["alarms"]
    assert len(env_alarms) == 1
    assert env_alarms[0]["next_trigger_at"] == "2026-12-22T11:00:00+00:00"

    assert main(["--store", str(explicit_path), "list", "--json"], clock=_clock()) == 0
    explicit_alarms = json.loads(capsys.readouterr().out)["alarms"]
    assert len(explicit_alarms) == 1
    assert explicit_alarms[0]["next_trigger_at"] == "2026-12-22T12:00:00+00:00"


def test_given_fractional_timestamp_when_displaying_then_microseconds_are_omitted(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"
    _seed(
        state_path,
        [
            _alarm(
                "aaaaaaaa",
                AlarmStatus.SCHEDULED,
                datetime(2026, 12, 23, 1, 30, 0, 123456, tzinfo=UTC),
                "Micro",
            )
        ],
    )

    assert main(["--store", str(state_path), "list"], clock=_clock()) == 0
    human = capsys.readouterr()
    rows = human.out.strip().splitlines()
    assert rows[1].split() == [
        "scheduled",
        "aaaaaaaa",
        "2026-12-23T01:30:00+00:00",
        "UTC",
        "Micro",
    ]
    assert "123456" not in human.out

    assert main(["--store", str(state_path), "list", "--json"], clock=_clock()) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["alarms"][0]["next_trigger_at"] == "2026-12-23T01:30:00+00:00"

    assert main(["--store", str(state_path), "watch", "--once"], clock=_clock()) == 0
    watch_output = capsys.readouterr()
    assert watch_output.out == (
        "Watching 1 alarm. Next trigger: 2026-12-23T01:30:00+00:00 (aaaaaaaa).\n"
    )
    assert "123456" not in watch_output.out
    persisted = JsonAlarmStore(state_path).load_all()[0]
    assert persisted.next_trigger_at.microsecond == 123456


def test_given_misspelled_command_when_running_main_then_suggests_without_running(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_path = tmp_path / "alarms.json"

    with pytest.raises(SystemExit) as exit_info:
        main(["--store", str(state_path), "dismis"], clock=_clock())

    captured = capsys.readouterr()
    assert exit_info.value.code == 2
    assert "usage:" in captured.err
    assert "Did you mean 'dismiss'?" in captured.err
    assert captured.out == ""
    assert not state_path.exists()

    with pytest.raises(SystemExit) as unknown_exit:
        main(["--store", str(state_path), "zzzzzz"], clock=_clock())
    unknown = capsys.readouterr()
    assert unknown_exit.value.code == 2
    assert "Did you mean" not in unknown.err


def test_given_missing_command_when_running_main_then_argparse_exits_2(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--store", str(tmp_path / "alarms.json")], clock=_clock())

    captured = capsys.readouterr()
    assert exit_info.value.code == 2
    assert captured.out == ""
    assert "usage:" in captured.err


def test_given_python_module_when_running_help_then_exits_zero(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alrm", "--help"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )

    assert result.returncode == 0
    assert "usage: alrm" in result.stdout
