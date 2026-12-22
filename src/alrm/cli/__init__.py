from __future__ import annotations

import sys
from collections.abc import Sequence

from alrm.cli.handlers import execute, run_watch
from alrm.cli.notifier import AlertNotifier
from alrm.cli.parser import build_parser
from alrm.cli.presenter import error_json
from alrm.errors import AppError
from alrm.service import create_alarm_service
from alrm.types import Clock


def main(argv: Sequence[str] | None = None, *, clock: Clock | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "watch":
            notifier = AlertNotifier(
                notify=bool(args.notify),
                exec_command=args.exec_command,
            )
            service = create_alarm_service(args.store, clock=clock, notifier=notifier)
            return run_watch(args, service)
        service = create_alarm_service(args.store, clock=clock)
        output = execute(args, service)
    except AppError as error:
        if args.json_output:
            print(error_json(error))
        else:
            print(f"error: {error.message}", file=sys.stderr)
        return error.exit_code
    print(output)
    return 0
