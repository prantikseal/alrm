from __future__ import annotations

import shlex
import subprocess
import sys
from typing import TextIO
from zoneinfo import ZoneInfo

from alrm.errors import InvalidAlarmError
from alrm.types import Alarm

_COMMAND_TIMEOUT_SECONDS = 10.0


def _local_iso(alarm: Alarm) -> str:
    return alarm.next_trigger_at.astimezone(ZoneInfo(alarm.timezone)).isoformat()


def _alert_message(alarm: Alarm) -> str:
    label = alarm.label if alarm.label is not None else "Alarm"
    return f"{label} ({alarm.id}) at {_local_iso(alarm)}"


def build_os_notify_argv(platform_name: str, alarm: Alarm) -> list[str] | None:
    message = _alert_message(alarm)
    if platform_name == "darwin":
        script = (
            "on run argv\n"
            "display notification (item 1 of argv) with title (item 2 of argv)\n"
            "end run"
        )
        return ["osascript", "-e", script, message, "alrm"]
    if platform_name.startswith("linux"):
        return ["notify-send", "alrm", message]
    return None


def parse_exec_command(command: str) -> list[str]:
    try:
        argv = shlex.split(command)
    except ValueError as error:
        raise InvalidAlarmError(f"invalid --exec command: {command!r}") from error
    if not argv:
        raise InvalidAlarmError("--exec command must not be empty")
    return argv


class AlertNotifier:
    def __init__(
        self,
        notify: bool = False,
        exec_command: str | None = None,
        *,
        bell_stream: TextIO | None = None,
        error_stream: TextIO | None = None,
        platform_name: str | None = None,
    ) -> None:
        self._notify = notify
        self._exec_argv = parse_exec_command(exec_command) if exec_command is not None else None
        self._bell_stream = bell_stream if bell_stream is not None else sys.stderr
        self._error_stream = error_stream if error_stream is not None else sys.stderr
        self._platform_name = platform_name if platform_name is not None else sys.platform
        self._reported_unsupported_platform = False

    def notify(self, alarm: Alarm) -> None:
        self._ring_bell()
        if self._notify:
            argv = build_os_notify_argv(self._platform_name, alarm)
            if argv is None:
                if not self._reported_unsupported_platform:
                    self._report("OS notifications are not supported on this platform")
                    self._reported_unsupported_platform = True
            else:
                self._run_command(argv, "notification")
        if self._exec_argv is not None:
            self._run_command(self._exec_argv, "exec hook")

    def _ring_bell(self) -> None:
        try:
            self._bell_stream.write("\a")
            self._bell_stream.flush()
        except OSError:
            pass

    def _report(self, message: str) -> None:
        try:
            self._error_stream.write(f"alrm: {message}\n")
            self._error_stream.flush()
        except OSError:
            pass

    def _run_command(self, argv: list[str], description: str) -> None:
        try:
            completed = subprocess.run(
                argv,
                shell=False,
                timeout=_COMMAND_TIMEOUT_SECONDS,
                capture_output=True,
                text=True,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._report(f"{description} command timed out after {_COMMAND_TIMEOUT_SECONDS:g}s")
            return
        except OSError as error:
            self._report(f"{description} command failed: {error}")
            return
        if completed.returncode != 0:
            self._report(f"{description} command exited with status {completed.returncode}")
