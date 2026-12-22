from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from alrm.cli import main
from alrm.internal.store import JsonAlarmStore
from alrm.types import Alarm, AlarmStatus


class FakeClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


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
