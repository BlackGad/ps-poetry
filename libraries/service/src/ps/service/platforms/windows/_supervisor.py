import subprocess
import sys
from time import monotonic, sleep

from win32process import CREATE_NO_WINDOW

from ._process_group import ProcessGroup

MAX_SHORT_RUNS = 5
SHORT_RUN_SECONDS = 60
RESTART_SECONDS = 2


class Supervisor:
    def __init__(self, command: list[str]) -> None:
        self._command = command

    def run(self) -> int:
        # Task Scheduler retries failed launches. The supervisor restarts a crashed program.
        short_runs = 0
        while True:
            started = monotonic()
            result = subprocess.run(self._command, check=False, creationflags=CREATE_NO_WINDOW)  # noqa: S603
            if result.returncode == 0:
                return 0
            short_runs = short_runs + 1 if monotonic() - started < SHORT_RUN_SECONDS else 0
            if short_runs == MAX_SHORT_RUNS:
                return 1
            sleep(RESTART_SECONDS)


if __name__ == "__main__":
    ProcessGroup(sys.argv[1]).join()
    raise SystemExit(Supervisor(sys.argv[2:]).run())
