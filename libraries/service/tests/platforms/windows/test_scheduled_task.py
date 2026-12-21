from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional
from unittest.mock import MagicMock
from xml.etree import ElementTree

import pytest
import pythoncom
import pywintypes
import win32security
import winerror
from win32com import client

from ps.service import ServiceError, ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service.platforms.windows import _scheduled_task
from ps.service.platforms.windows._scheduled_task import ScheduledTask
from ps.service.platforms.windows._task_definition import TaskDefinition

SID = "S-1-5-21-1-2-3-1001"


def scheduler_error(code: int) -> Exception:
    return pywintypes.com_error(winerror.DISP_E_EXCEPTION, "Exception occurred", (0, None, None, None, 0, code), None)


@pytest.fixture
def folder(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    folder = MagicMock()
    scheduler = MagicMock()
    scheduler.GetFolder.return_value = folder

    monkeypatch.setattr(client, "Dispatch", lambda _: scheduler)
    monkeypatch.setattr(win32security, "ConvertSidToStringSid", lambda _: SID)
    return folder


@pytest.fixture
def task(tmp_path: Path) -> "ScheduledTask":
    definition = ServiceDefinition("my-app", ["C:\\app & co\\app.exe", "two words"], "My <app>")
    return ScheduledTask(TaskDefinition(definition, tmp_path / "python.exe"))


def test_install_sets_interactive_task_and_status_checks_its_mark(folder: MagicMock, task: "ScheduledTask") -> None:
    task.install()
    name, xml, mode, sid, password, logon, security = folder.RegisterTask.call_args.args
    assert (name, mode, sid, password, logon, security) == (f"my-app.{SID}", 6, SID, None, 3, None)
    root = ElementTree.fromstring(xml)  # noqa: S314
    space = {"": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    assert root.findtext("Triggers/LogonTrigger/UserId", namespaces=space) == SID
    assert root.findtext("Principals/Principal/UserId", namespaces=space) == SID
    assert root.findtext("Principals/Principal/LogonType", namespaces=space) == "InteractiveToken"
    assert root.findtext("Principals/Principal/RunLevel", namespaces=space) == "LeastPrivilege"
    assert root.findtext("Settings/MultipleInstancesPolicy", namespaces=space) == "IgnoreNew"
    assert root.findtext("Settings/DisallowStartIfOnBatteries", namespaces=space) == "false"
    assert root.findtext("Settings/StopIfGoingOnBatteries", namespaces=space) == "false"
    assert root.findtext("Settings/ExecutionTimeLimit", namespaces=space) == "PT0S"
    assert root.findtext("Settings/RestartOnFailure/Interval", namespaces=space) == "PT1M"
    assert root.findtext("Settings/RestartOnFailure/Count", namespaces=space) == "3"
    assert Path(root.findtext("Actions/Exec/Command", "", space)).name == "pythonw.exe"
    assert root.findtext("Actions/Exec/Arguments", namespaces=space) == '-m ps.service.platforms.windows._supervisor my-app "C:\\app & co\\app.exe" "two words"'
    description = root.findtext("RegistrationInfo/Description", "", space)
    assert description.startswith("My <app> (")
    stored = folder.GetTask.return_value
    stored.Definition.RegistrationInfo.Description = description
    assert task.status() is ServiceStatus.REGISTERED
    stored.Enabled = False
    assert task.status() is ServiceStatus.OUTDATED
    stored.Enabled = True
    stored.Definition.RegistrationInfo.Description = "Different"
    assert task.status() is ServiceStatus.OUTDATED


def test_only_missing_tasks_are_treated_as_absent(folder: MagicMock, task: "ScheduledTask") -> None:
    folder.GetTask.side_effect = scheduler_error(-2147024894)
    assert task.status() is ServiceStatus.NOT_REGISTERED
    task.stop()
    task.remove()
    with pytest.raises(ServiceError, match=r"start my-app \(0x80070002\)"):
        task.start()
    folder.GetTask.side_effect = scheduler_error(-2147024891)
    with pytest.raises(ServiceError, match=r"read my-app \(0x80070005\)"):
        task.status()


def test_start_is_idempotent(folder: MagicMock, task: "ScheduledTask") -> None:
    stored = folder.GetTask.return_value
    instances = stored.GetInstances.return_value
    instances.Count = 0

    def start(_: Optional[str]) -> None:
        assert instances.Count == 0
        instances.Count = 1

    stored.Run.side_effect = start
    task.start()
    assert instances.Count == 1
    task.start()


def test_stop_accepts_a_stopped_task_and_reports_timeout(folder: MagicMock, task: "ScheduledTask", monkeypatch: pytest.MonkeyPatch) -> None:
    stored = folder.GetTask.return_value
    instances = stored.GetInstances.return_value
    stored.Stop.side_effect = scheduler_error(winerror.SCHED_E_TASK_NOT_RUNNING)
    instances.Count = 0
    task.stop()
    stored.Stop.reset_mock(side_effect=True)
    instances.Count = 1

    def exit_after_stop(_: float) -> None:
        stored.Stop.assert_called_once_with(0)
        instances.Count = 0

    monkeypatch.setattr(_scheduled_task, "sleep", exit_after_stop)
    task.stop()
    assert instances.Count == 0
    instances.Count = 1
    times = iter([0, 5])
    monkeypatch.setattr(_scheduled_task, "monotonic", lambda: next(times))
    with pytest.raises(ServiceError, match=r"stop my-app \(0x000005B4\)"):
        task.stop()


@pytest.mark.parametrize("argument", ["%TEMP%", "$(Arg0)"])
def test_rejects_text_expanded_by_scheduler(tmp_path: Path, argument: str) -> None:
    with pytest.raises(ValueError, match="expands"):
        TaskDefinition(ServiceDefinition("my-app", ["C:\\app.exe", argument], ""), tmp_path / "python.exe")


@pytest.mark.parametrize("already_initialized", [False, True])
def test_com_is_available_on_the_calling_thread(folder: MagicMock, task: "ScheduledTask", already_initialized: bool) -> None:
    def missing_task(_: str) -> None:
        pythoncom.CoGetObjectContext(pythoncom.IID_IContext)
        raise scheduler_error(-2147024894)

    folder.GetTask.side_effect = missing_task

    def read() -> ServiceStatus:
        if already_initialized:
            pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
        try:
            result = task.status()
            pythoncom.CoGetObjectContext(pythoncom.IID_IContext)
            return result
        finally:
            pythoncom.CoUninitialize()

    with ThreadPoolExecutor(max_workers=1) as worker:
        assert worker.submit(read).result(timeout=10) is ServiceStatus.NOT_REGISTERED
