from __future__ import annotations

import sys
from collections.abc import Sequence

from alrm.cli.handlers import execute
from alrm.cli.parser import build_parser
from alrm.cli.presenter import error_json
from alrm.errors import AppError
from alrm.service import create_alarm_service
from alrm.types import Clock


def main(argv: Sequence[str] | None = None, *, clock: Clock | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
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
