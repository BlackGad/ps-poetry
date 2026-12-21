import base64
from pathlib import Path
from unittest.mock import MagicMock
from xml.etree import ElementTree

import pytest

from ps.service import ServiceError, ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service.backends import TaskSchedulerBackend
from ps.service.backends.task_scheduler import _task_scheduler_backend


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    monkeypatch.setattr(_task_scheduler_backend, "end_job", MagicMock())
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


def test_stored_task_holds_the_command_and_the_mark_that_status_looks_for(tool: MagicMock, backend: TaskSchedulerBackend) -> None:
    backend.install()
    xml = base64.b64decode(tool.call_args_list[1].args[1]).decode()
    task = ElementTree.fromstring(xml)  # noqa: S314
    space = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    assert task.findtext(".//t:Arguments", None, space) == '-m ps.service.backends.task_scheduler._supervisor my-app "C:\\app & co\\app.exe" "two words"'
    description = task.findtext(".//t:Description", "", space)
    backend.status()
    assert description.startswith("My <app> __DIGEST__ (")
    assert description.removeprefix("My <app> __DIGEST__ ") in script(tool, 3)


@pytest.mark.parametrize("argument", ["%TEMP%", "$(Arg0)"])
def test_rejects_text_that_task_scheduler_expands(tmp_path: Path, argument: str) -> None:
    with pytest.raises(ValueError, match="expands"):
        TaskSchedulerBackend(ServiceDefinition("my-app", ["C:\\app.exe", argument], ""), tmp_path / "python.exe")


@pytest.mark.parametrize("error", [TimeoutError, PermissionError])
def test_stop_reports_processes_that_remain(monkeypatch: pytest.MonkeyPatch, backend: TaskSchedulerBackend, error: type[OSError]) -> None:
    monkeypatch.setattr(_task_scheduler_backend, "end_job", MagicMock(side_effect=error))
    with pytest.raises(ServiceError, match="my-app"):
        backend.stop()
