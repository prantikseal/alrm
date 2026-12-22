from typing import ClassVar

from alrm.types import ErrorCode


class AppError(Exception):
    code: ClassVar[ErrorCode]
    exit_code: ClassVar[int]
    message: str

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidTimeError(AppError):
    code = ErrorCode.INVALID_TIME
    exit_code = 2


class InvalidTimezoneError(AppError):
    code = ErrorCode.INVALID_TIMEZONE
    exit_code = 2


class InvalidAlarmError(AppError):
    code = ErrorCode.INVALID_ALARM
    exit_code = 2


class AlarmNotFoundError(AppError):
    code = ErrorCode.ALARM_NOT_FOUND
    exit_code = 1


class AmbiguousAlarmIdError(AppError):
    code = ErrorCode.AMBIGUOUS_ALARM_ID
    exit_code = 1


class InvalidAlarmStateError(AppError):
    code = ErrorCode.INVALID_ALARM_STATE
    exit_code = 1


class StorageError(AppError):
    code = ErrorCode.STORAGE_ERROR
    exit_code = 3
