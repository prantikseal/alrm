from __future__ import annotations

import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from typing import TextIO

_DARWIN_SOUND = "/System/Library/Sounds/Glass.aiff"
_LINUX_SOUND = "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"
_PLAYBACK_TIMEOUT_SECONDS = 10.0
_STOP_WAIT_SECONDS = 1.0


def build_sound_argv(platform_name: str, sound_path: str | None = None) -> list[str] | None:
    if platform_name == "darwin":
        player = "afplay"
        default_sound = _DARWIN_SOUND
    elif platform_name.startswith("linux"):
        player = "paplay"
        default_sound = _LINUX_SOUND
    else:
        return None

    if sound_path is None:
        return [player, default_sound]
    if not sound_path.strip():
        return None
    return [player, str(Path(sound_path).expanduser())]


class CommandSoundPlayer:
    def __init__(
        self,
        sound_path: str | None = None,
        *,
        bell_stream: TextIO | None = None,
        error_stream: TextIO | None = None,
        platform_name: str | None = None,
    ) -> None:
        self._argv = build_sound_argv(
            platform_name if platform_name is not None else sys.platform,
            sound_path,
        )
        self._bell_stream = bell_stream if bell_stream is not None else sys.stderr
        self._error_stream = error_stream if error_stream is not None else sys.stderr
        self._process: subprocess.Popen[bytes] | None = None
        self._fallback_bell = False

    def update(self, ringing: bool) -> None:
        if not ringing:
            self._stop_process()
            return
        if self._fallback_bell:
            self._ring_bell()
            return
        if self._process is not None:
            return_code = self._process.poll()
            if return_code is None:
                return
            self._process = None
            if return_code != 0:
                self._enter_bell_fallback(f"sound command exited with status {return_code}")
                self._ring_bell()
                return
        if self._argv is None:
            self._enter_bell_fallback("sound playback is not available")
            self._ring_bell()
            return
        try:
            self._process = subprocess.Popen(
                self._argv,
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as error:
            self._enter_bell_fallback(f"sound command failed: {error}")
            self._ring_bell()

    def play_once(self) -> None:
        self._stop_process()
        if self._fallback_bell:
            self._ring_bell()
            return
        if self._argv is None:
            self._enter_bell_fallback("sound playback is not available")
            self._ring_bell()
            return
        try:
            completed = subprocess.run(
                self._argv,
                shell=False,
                timeout=_PLAYBACK_TIMEOUT_SECONDS,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._enter_bell_fallback(
                f"sound command timed out after {_PLAYBACK_TIMEOUT_SECONDS:g}s"
            )
            self._ring_bell()
            return
        except OSError as error:
            self._enter_bell_fallback(f"sound command failed: {error}")
            self._ring_bell()
            return
        if completed.returncode != 0:
            self._enter_bell_fallback(f"sound command exited with status {completed.returncode}")
            self._ring_bell()

    def close(self) -> None:
        self._stop_process()

    def _stop_process(self) -> None:
        process = self._process
        if process is None:
            return
        self._process = None
        if process.poll() is not None:
            return
        with suppress(OSError):
            process.terminate()
        try:
            process.wait(timeout=_STOP_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            with suppress(OSError):
                process.kill()
            with suppress(OSError, subprocess.TimeoutExpired):
                process.wait(timeout=_STOP_WAIT_SECONDS)
        except OSError:
            pass

    def _enter_bell_fallback(self, reason: str) -> None:
        if self._fallback_bell:
            return
        self._fallback_bell = True
        self._report(f"{reason}; falling back to terminal bell")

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
