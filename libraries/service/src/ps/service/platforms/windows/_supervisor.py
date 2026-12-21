import subprocess
import sys
from contextlib import closing
from time import monotonic
from typing import Literal, cast

import pywintypes
import win32console
import win32event
import win32process

from ..._definition import ServiceError
from ._process_group import ProcessGroup
from ._stop_request import GRACE_SECONDS, StopRequest

MAX_SHORT_RUNS = 5
SHORT_RUN_SECONDS = 60
RESTART_SECONDS = 2


class Supervisor:
    def __init__(self, command: list[str]) -> None:
        self._command = command

    def supervise(self, name: str) -> int:
        group = ProcessGroup(name)
        try:
            # Publish the stop event before the supervisor joins the job.
            with closing(StopRequest(group.identity).create()) as event:
                job = group.join()
                stop = int(event)
                result = self.run(stop)
                if StopRequest.wait(stop):
                    # End any remaining children and give Task Scheduler a successful exit.
                    group.finish(job)
                return result
        except pywintypes.error as error:
            raise ServiceError._with_code("Windows", "join", name, error.winerror) from error

    def run(self, stop: int) -> int:
        # Task Scheduler retries failed launches. The supervisor restarts a crashed program.
        short_runs = 0
        while not StopRequest.wait(stop):
            started = monotonic()
            if self._run_once(stop) == 0:
                return 0
            short_runs = short_runs + 1 if monotonic() - started < SHORT_RUN_SECONDS else 0
            if short_runs == MAX_SHORT_RUNS:
                return 1
            if StopRequest.wait(stop, RESTART_SECONDS * 1000):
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
            if StopRequest.wait_with_process(stop, process):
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
    raise SystemExit(Supervisor(sys.argv[2:]).supervise(sys.argv[1]))
