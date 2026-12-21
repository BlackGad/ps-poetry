import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest

from ps.service.backends.task_scheduler._job import end_job

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="requires Windows job objects")


def test_only_a_missing_job_counts_as_ended() -> None:
    end_job(uuid4().hex)
    with pytest.raises(OSError):
        end_job("name\\that\\cannot\\be\\opened")


def test_ending_the_job_ends_supervisor_program_and_children(tmp_path: Path) -> None:
    name = f"ps-service-test-{uuid4().hex}"
    beat = tmp_path / "beat"
    child = f"import time\nwhile True:\n    open({str(beat)!r}, 'a').write('x')\n    time.sleep(0.05)"
    program = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {child!r}])"
    command = [sys.executable, "-c", f"{program}; import time; time.sleep(60)"]
    supervisor = subprocess.Popen([sys.executable, "-m", "ps.service.backends.task_scheduler._supervisor", name, *command])  # noqa: S603
    try:
        deadline = time.monotonic() + 20
        while not beat.exists():
            assert time.monotonic() < deadline, "the child of the program starts"
            time.sleep(0.05)
        end_job(name)
        size = beat.stat().st_size
        assert supervisor.wait(timeout=5) == 1
        time.sleep(0.5)
        assert beat.stat().st_size == size
        end_job(name)
    finally:
        supervisor.kill()
