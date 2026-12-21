import subprocess
import sys
from contextlib import closing
from time import monotonic
from typing import Literal, cast

import pywintypes
import win32console
import win32event
import win32process

from ._process_group import GRACE_SECONDS, ProcessGroup

MAX_SHORT_RUNS = 5
SHORT_RUN_SECONDS = 60
RESTART_SECONDS = 2


class Supervisor:
    def __init__(self, command: list[str]) -> None:
        self._command = command

    def run(self, stop: int) -> int:
        # Task Scheduler retries failed launches. The supervisor restarts a crashed program.
        short_runs = 0
        while win32event.WaitForSingleObject(stop, 0) == win32event.WAIT_TIMEOUT:
            started = monotonic()
            if self._run_once(stop) == 0:
                return 0
            short_runs = short_runs + 1 if monotonic() - started < SHORT_RUN_SECONDS else 0
            if short_runs == MAX_SHORT_RUNS:
                return 1
            if win32event.WaitForSingleObject(stop, RESTART_SECONDS * 1000) == win32event.WAIT_OBJECT_0:
                return 0
        return 0

    def _run_once(self, stop: int) -> int:
        process, thread, pid, _ = win32process.CreateProcess(
            None,
            subprocess.list2cmdline(self._command),
            None,
            None,
            False,
            win32process.CREATE_NO_WINDOW | win32process.CREATE_NEW_PROCESS_GROUP,
            None,
            None,
            win32process.STARTUPINFO(),
        )
        with closing(cast(pywintypes.HANDLEType, process)):
            cast(pywintypes.HANDLEType, thread).Close()
            if win32event.WaitForMultipleObjects([stop, process], False, win32event.INFINITE) == win32event.WAIT_OBJECT_0:
                self._ask_to_exit(process, pid)
                return 0
            return win32process.GetExitCodeProcess(process)

    @staticmethod
    def _ask_to_exit(process: int, pid: int) -> None:
        try:
            # The supervisor starts without a console. Signal only the new process group.
            win32console.AttachConsole(pid)
            try:
                win32console.GenerateConsoleCtrlEvent(cast(Literal[1], win32console.CTRL_BREAK_EVENT), pid)
                win32event.WaitForSingleObject(process, GRACE_SECONDS * 1000)
            finally:
                win32console.FreeConsole()
        except pywintypes.error:
            # A process with no console, or one that has already exited, cannot be asked.
            pass


if __name__ == "__main__":
    raise SystemExit(ProcessGroup(sys.argv[1]).supervise(Supervisor(sys.argv[2:]).run))
