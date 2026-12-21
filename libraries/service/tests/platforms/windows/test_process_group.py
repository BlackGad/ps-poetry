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


@pytest.mark.parametrize("mode", ["clean", "ignore", "no-console"])
def test_ending_the_job_asks_before_ending_supervisor_program_and_children(tmp_path: Path, mode: str) -> None:
    name = f"ps-service-test-{uuid4().hex}"
    processes = ProcessGroup(name)
    beat = tmp_path / "beat"
    cleaned = tmp_path / "cleaned"
    asked = tmp_path / "asked"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    child = f"import time\nwhile True:\n    open({str(beat)!r}, 'a').write('x')\n    time.sleep(0.05)"
    program = f"""
import signal, subprocess, sys, time
from pathlib import Path

def stop(*_):
    Path({str(asked)!r}).touch()
    if {mode!r} == "ignore":
        return
    time.sleep(0.2)
    Path({str(cleaned)!r}).touch()
    raise SystemExit(0)

signal.signal(signal.SIGBREAK, stop)
subprocess.Popen([sys.executable, "-c", {child!r}], creationflags=subprocess.CREATE_NO_WINDOW)
deadline = time.monotonic() + 60
while time.monotonic() < deadline:
    time.sleep(0.05)
"""
    executable = pythonw if mode == "no-console" else Path(sys.executable)
    command = [str(executable), "-c", program]
    supervisor = subprocess.Popen([str(pythonw), "-m", "ps.service.platforms.windows._supervisor", name, *command])  # noqa: S603
    try:
        deadline = time.monotonic() + 20
        while not beat.exists():
            assert supervisor.poll() is None, "the supervisor exited before starting the child"
            assert time.monotonic() < deadline, "the child of the program starts"
            time.sleep(0.05)
        before = time.monotonic()
        processes.end()
        elapsed = time.monotonic() - before
        assert asked.is_file() == (mode != "no-console")
        assert cleaned.is_file() == (mode == "clean")
        assert (elapsed >= 20) == (mode == "ignore")
        size = beat.stat().st_size
        assert supervisor.wait(timeout=5) == 0
        time.sleep(0.5)
        assert beat.stat().st_size == size
        processes.end()
    finally:
        if supervisor.poll() is None:
            supervisor.kill()
            supervisor.wait(timeout=5)
