import base64
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4
from xml.etree import ElementTree

import pytest

from ps.service import ServiceError, ServiceStatus
from ps.service import _job, _windows
from ps.service._definition import ServiceDefinition
from ps.service._windows import TaskSchedulerBackend


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    monkeypatch.setattr(_windows, "end_job", MagicMock(return_value=True))
    return MagicMock(return_value=0)


@pytest.fixture
def backend(tmp_path: Path, tool: MagicMock) -> TaskSchedulerBackend:
    (tmp_path / "pythonw.exe").touch()
    return TaskSchedulerBackend(ServiceDefinition("my-app", ["C:\\app & co\\app.exe", "two words"], "My <app> __DIGEST__"), tmp_path / "python.exe", tool)


def script(tool: MagicMock, index: int) -> str:
    return base64.b64decode(tool.call_args_list[index].args[0][-1]).decode("utf-16-le")


@pytest.mark.parametrize(
    ("code", "status"),
    [(0, ServiceStatus.REGISTERED), (3, ServiceStatus.NOT_REGISTERED), (5, ServiceStatus.OUTDATED)],
)
def test_status(tool: MagicMock, backend: TaskSchedulerBackend, code: int, status: ServiceStatus) -> None:
    tool.return_value = code
    assert backend.status() is status


def test_failure_names_the_error_code(tool: MagicMock, backend: TaskSchedulerBackend) -> None:
    tool.return_value = -2147024891
    with pytest.raises(ServiceError, match="0x80070005"):
        backend.status()


def test_install_stops_registers_and_starts(tool: MagicMock, backend: TaskSchedulerBackend) -> None:
    backend.install()
    assert "$task.Stop(0)" in script(tool, 0)
    assert "$folder.RegisterTask($name" in script(tool, 1)
    assert "$task.Run($null)" in script(tool, 2)
    xml = base64.b64decode(tool.call_args_list[1].args[1]).decode()
    task = ElementTree.fromstring(xml)  # noqa: S314
    space = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    assert task.findtext(".//t:Arguments", None, space) == '-m ps.service._supervisor my-app "C:\\app & co\\app.exe" "two words"'
    description = task.findtext(".//t:Description", "", space)
    backend.status()
    assert description.startswith("My <app> __DIGEST__ (")
    assert description.removeprefix("My <app> __DIGEST__ ") in script(tool, 3)


@pytest.mark.parametrize("argument", ["%TEMP%", "$(Arg0)"])
def test_rejects_text_that_task_scheduler_expands(tmp_path: Path, argument: str) -> None:
    with pytest.raises(ValueError, match="expands"):
        TaskSchedulerBackend(ServiceDefinition("my-app", ["C:\\app.exe", argument], ""), tmp_path / "python.exe")


@pytest.mark.parametrize("end_job", [MagicMock(return_value=False), MagicMock(side_effect=OSError)])
def test_stop_reports_processes_that_remain(monkeypatch: pytest.MonkeyPatch, backend: TaskSchedulerBackend, end_job: MagicMock) -> None:
    monkeypatch.setattr(_windows, "end_job", end_job)
    with pytest.raises(ServiceError, match="my-app"):
        backend.stop()


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows job objects")
def test_only_a_missing_job_counts_as_ended() -> None:
    assert _job.end_job(uuid4().hex)
    with pytest.raises(OSError):
        _job.end_job("name\\that\\cannot\\be\\opened")


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows job objects")
def test_ending_the_job_ends_supervisor_program_and_children(tmp_path: Path) -> None:
    name = f"ps-service-test-{uuid4().hex}"
    beat = tmp_path / "beat"
    child = f"import time\nwhile True:\n    open({str(beat)!r}, 'a').write('x')\n    time.sleep(0.05)"
    program = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {child!r}])"
    command = [sys.executable, "-c", f"{program}; import time; time.sleep(60)"]
    supervisor = subprocess.Popen([sys.executable, "-m", "ps.service._supervisor", name, *command])  # noqa: S603
    try:
        deadline = time.monotonic() + 20
        while not beat.exists():
            assert time.monotonic() < deadline, "the child of the program starts"
            time.sleep(0.05)
        assert _job.end_job(name)
        size = beat.stat().st_size
        assert supervisor.wait(timeout=5) == 1
        time.sleep(0.5)
        assert beat.stat().st_size == size
        assert _job.end_job(name)
    finally:
        supervisor.kill()
