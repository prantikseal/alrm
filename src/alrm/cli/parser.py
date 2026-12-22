from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path
from typing import NoReturn

_COMMANDS = ("set", "list", "cancel", "snooze", "dismiss", "watch")
_INVALID_CHOICE_PATTERN = re.compile(r"invalid choice: '([^']+)'")


def _suggest_command(message: str) -> str | None:
    match = _INVALID_CHOICE_PATTERN.search(message)
    if match is None:
        return None
    matches = difflib.get_close_matches(match.group(1), _COMMANDS, n=1, cutoff=0.6)
    return matches[0] if matches else None


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        suggestion = _suggest_command(message)
        if suggestion is None:
            super().error(message)
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\nDid you mean '{suggestion}'?\n")


def _add_json_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit a single JSON document.",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="alrm",
        description="A dependency-free terminal alarm clock.",
    )
    parser.add_argument(
        "--store",
        type=Path,
        default=None,
        metavar="PATH",
        help="Path to the JSON state file.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    set_parser = subparsers.add_parser("set", help="Schedule an alarm.")
    set_parser.add_argument(
        "time",
        metavar="TIME",
        help="HH:MM, HH:MM:SS, or a relative duration such as +15m or +1h30m.",
    )
    set_parser.add_argument("--label", metavar="TEXT", default=None)
    set_parser.add_argument("--tz", dest="timezone_name", metavar="IANA", default=None)
    _add_json_flag(set_parser)

    list_parser = subparsers.add_parser("list", help="List alarms.")
    list_parser.add_argument(
        "--all",
        dest="include_all",
        action="store_true",
        help="Include cancelled and dismissed alarms.",
    )
    _add_json_flag(list_parser)

    target_help = (
        "Alarm ID/unique prefix, or exact label (case-insensitive, active alarms). "
        "Omit when using --all."
    )
    bulk_help = "Skip the bulk confirmation prompt."
    cancel_parser = subparsers.add_parser("cancel", help="Cancel an alarm or all active alarms.")
    cancel_parser.add_argument("id", metavar="TARGET", nargs="?", default=None, help=target_help)
    cancel_parser.add_argument(
        "--all",
        dest="all_alarms",
        action="store_true",
        help="Cancel all scheduled, snoozed, and ringing alarms.",
    )
    cancel_parser.add_argument(
        "--yes",
        dest="assume_yes",
        action="store_true",
        help=bulk_help,
    )
    _add_json_flag(cancel_parser)

    snooze_parser = subparsers.add_parser("snooze", help="Snooze an alarm.")
    snooze_parser.add_argument("id", metavar="TARGET", help=target_help)
    snooze_parser.add_argument(
        "--minutes",
        metavar="N",
        default="5",
        help="Minutes from now (default: 5).",
    )
    _add_json_flag(snooze_parser)

    dismiss_parser = subparsers.add_parser(
        "dismiss", help="Dismiss an alarm or ringing/snoozed alarms."
    )
    dismiss_parser.add_argument("id", metavar="TARGET", nargs="?", default=None, help=target_help)
    dismiss_parser.add_argument(
        "--all",
        dest="all_alarms",
        action="store_true",
        help="Dismiss all ringing and snoozed alarms.",
    )
    dismiss_parser.add_argument(
        "--yes",
        dest="assume_yes",
        action="store_true",
        help=bulk_help,
    )
    _add_json_flag(dismiss_parser)

    clear_parser = subparsers.add_parser(
        "clear",
        help=argparse.SUPPRESS,
        description="Not supported; use dismiss --all or cancel --all.",
    )
    _add_json_flag(clear_parser)

    watch_parser = subparsers.add_parser("watch", help="Watch for due alarms in the foreground.")
    watch_parser.add_argument(
        "--interval",
        metavar="S",
        default="1.0",
        help="Polling interval in seconds (default: 1.0).",
    )
    watch_parser.add_argument(
        "--notify",
        action="store_true",
        help="Send an OS desktop notification when an alarm fires.",
    )
    watch_parser.add_argument(
        "--sound",
        dest="sound_path",
        metavar="PATH",
        default=None,
        help="Sound file for the platform player while an alarm is ringing.",
    )
    watch_parser.add_argument(
        "--exec",
        dest="exec_command",
        metavar="CMD",
        default=None,
        help="Run a command when an alarm fires.",
    )
    watch_parser.add_argument(
        "--once",
        action="store_true",
        help="Poll once and exit.",
    )
    _add_json_flag(watch_parser)

    return parser
