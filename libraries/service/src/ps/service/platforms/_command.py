import subprocess
from pathlib import Path

from .._definition import ServiceError


class Command:
    def __init__(self, name: str, manager: str, *program: str) -> None:
        self._name = name
        self._manager = manager
        self._program = program
        self._tool = Path(program[0]).name

    def run(self, *args: str) -> int:
        # Only exit codes are used. The output is localized and can contain private paths.
        try:
            return subprocess.run(  # noqa: S603
                [*self._program, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=False,
            ).returncode
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ServiceError(f"{self._tool} is unavailable or did not answer") from error

    def check(self, command: str, *args: str, action: str = "", absent: int = 0) -> None:
        code = self.run(command, *args)
        if code not in (0, absent):
            raise self.error(action or command, code)

    def error(self, action: str, code: int) -> ServiceError:
        return ServiceError(f"{self._manager} could not {action} {self._name} (0x{code & 0xFFFFFFFF:08X})")
