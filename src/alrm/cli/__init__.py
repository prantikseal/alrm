from __future__ import annotations

import sys
from collections.abc import Sequence

from alrm.cli.handlers import execute, run_watch
from alrm.cli.notifier import AlertNotifier
from alrm.cli.parser import build_parser
from alrm.cli.presenter import error_json
from alrm.cli.sound import CommandSoundPlayer
from alrm.errors import AppError
from alrm.service import create_alarm_service
from alrm.types import Clock, SoundPlayer


def main(
    argv: Sequence[str] | None = None,
    *,
    clock: Clock | None = None,
    sound: SoundPlayer | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "watch":
            notifier = AlertNotifier(
                notify=bool(args.notify),
                exec_command=args.exec_command,
            )
            sound_player = (
                sound if sound is not None else CommandSoundPlayer(sound_path=args.sound_path)
            )
            service = create_alarm_service(
                args.store,
                clock=clock,
                notifier=notifier,
                sound=sound_player,
            )
            return run_watch(args, service)
        service = create_alarm_service(args.store, clock=clock)
        output = execute(args, service)
    except AppError as error:
        if args.json_output:
            print(error_json(error))
        else:
            print(f"error: {error.message}", file=sys.stderr)
        return error.exit_code
    if output is not None:
        print(output)
    return 0
