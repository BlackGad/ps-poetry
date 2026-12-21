import base64
from pathlib import Path
from unittest.mock import MagicMock
from xml.etree import ElementTree

import psutil
import pytest

from ps.service import ServiceError, ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service._windows import TaskSchedulerBackend


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    monkeypatch.setattr(psutil, "process_iter", lambda: iter(()))
    return MagicMock(return_value=0)


@pytest.fixture
def backend(tmp_path: Path, tool: MagicMock) -> TaskSchedulerBackend:
    (tmp_path / "pythonw.exe").touch()
    return TaskSchedulerBackend(ServiceDefinition("my-app", ["C:\\app & co\\app.exe", "two words"], "My <app>"), tmp_path / "python.exe", tool)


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
    assert description.startswith("My <app> (")
    assert description.removeprefix("My <app> ") in script(tool, 3)


@pytest.mark.parametrize("argument", ["%TEMP%", "$(Arg0)"])
def test_install_refuses_text_that_task_scheduler_expands(tmp_path: Path, tool: MagicMock, backend: TaskSchedulerBackend, argument: str) -> None:
    del backend
    expanded = TaskSchedulerBackend(ServiceDefinition("my-app", ["C:\\app.exe", argument], ""), tmp_path / "python.exe", tool)
    with pytest.raises(ServiceError, match="expands"):
        expanded.install()
    tool.assert_not_called()


def test_stop_ends_only_the_process_tree_of_this_service(monkeypatch: pytest.MonkeyPatch, backend: TaskSchedulerBackend) -> None:
    owner = psutil.Process().username()
    child = MagicMock()
    own, other = MagicMock(), MagicMock()
    for process, name in ((own, "my-app"), (other, "other-app")):
        process.name.return_value = "pythonw.exe"
        process.username.return_value = owner
        process.cmdline.return_value = ["pythonw.exe", "-m", "ps.service._supervisor", name, "app.exe"]
        process.children.return_value = [child] if process is own else []
    monkeypatch.setattr(psutil, "process_iter", lambda: iter((own, other)))
    monkeypatch.setattr(psutil, "wait_procs", lambda processes, timeout: (processes, []))  # noqa: ARG005
    backend.stop()
    own.kill.assert_called()
    child.kill.assert_called()
    other.kill.assert_not_called()


def test_stop_reports_a_process_that_does_not_exit(monkeypatch: pytest.MonkeyPatch, backend: TaskSchedulerBackend) -> None:
    monkeypatch.setattr(psutil, "wait_procs", lambda processes, timeout: ([], [MagicMock()]))  # noqa: ARG005
    with pytest.raises(ServiceError, match="did not exit in time"):
        backend.stop()
