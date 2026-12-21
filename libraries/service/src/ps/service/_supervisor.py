import subprocess
import sys
from time import monotonic, sleep

MAX_SHORT_RUNS = 5
SHORT_RUN_SECONDS = 60
RESTART_SECONDS = 2


def supervise(command: list[str]) -> int:
    # Task Scheduler does not restart a program that crashed, so this windowless parent does.
    short_runs = 0
    while True:
        started = monotonic()
        result = subprocess.run(command, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # noqa: S603
        if result.returncode == 0:
            return 0
        short_runs = short_runs + 1 if monotonic() - started < SHORT_RUN_SECONDS else 1
        if short_runs == MAX_SHORT_RUNS:
            return 1
        sleep(RESTART_SECONDS)


if __name__ == "__main__":
    # The first argument is the service name, which identifies this process.
    raise SystemExit(supervise(sys.argv[2:]))
