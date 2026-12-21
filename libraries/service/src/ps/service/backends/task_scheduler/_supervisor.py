import subprocess
import sys
from time import monotonic, sleep

from ._job import join_job

MAX_SHORT_RUNS = 5
SHORT_RUN_SECONDS = 60
RESTART_SECONDS = 2


def supervise(command: list[str]) -> int:
    # Task Scheduler only retries a task that could not start. This windowless parent restarts a program that crashed.
    short_runs = 0
    while True:
        started = monotonic()
        result = subprocess.run(command, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603
        if result.returncode == 0:
            return 0
        short_runs = short_runs + 1 if monotonic() - started < SHORT_RUN_SECONDS else 0
        if short_runs == MAX_SHORT_RUNS:
            return 1
        sleep(RESTART_SECONDS)


if __name__ == "__main__":
    join_job(sys.argv[1])
    raise SystemExit(supervise(sys.argv[2:]))
