import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest

from ps.service import ServiceError
from ps.service.platforms.windows._process_group import ProcessGroup


def test_only_a_missing_job_counts_as_ended() -> None:
    ProcessGroup(uuid4().hex).end()
    with pytest.raises(ServiceError, match=r"cannot.be.opened \(0x[0-9A-F]{8}\)"):
        ProcessGroup("cannot\\be\\opened").end()


def test_ending_the_job_ends_supervisor_program_and_children(tmp_path: Path) -> None:
    name = f"ps-service-test-{uuid4().hex}"
    processes = ProcessGroup(name)
    beat = tmp_path / "beat"
    child = f"import time\nwhile True:\n    open({str(beat)!r}, 'a').write('x')\n    time.sleep(0.05)"
    program = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(60)"
    command = [sys.executable, "-c", program]
    supervisor = subprocess.Popen([sys.executable, "-m", "ps.service.platforms.windows._supervisor", name, *command])  # noqa: S603
    try:
        deadline = time.monotonic() + 20
        while not beat.exists():
            assert supervisor.poll() is None, "the supervisor exited before starting the child"
            assert time.monotonic() < deadline, "the child of the program starts"
            time.sleep(0.05)
        processes.end()
        size = beat.stat().st_size
        assert supervisor.wait(timeout=5) == 1
        time.sleep(0.5)
        assert beat.stat().st_size == size
        processes.end()
    finally:
        if supervisor.poll() is None:
            supervisor.kill()
            supervisor.wait(timeout=5)
