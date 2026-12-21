from pathlib import Path
from unittest.mock import MagicMock

import pytest
import pywintypes
import win32event
import win32job
import winerror
from win32com import client

from ps.service._definition import ServiceDefinition
from ps.service.platforms.windows import WindowsPlatform


def test_stopping_ends_processes_on_both_sides_of_stopping_task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The scheduler can still start a supervisor between the first job pass and the task stop.
    alive = [1]
    pending_restart = [2]
    handle = MagicMock()
    handle.__int__.return_value = 20
    scheduler = MagicMock()
    folder = scheduler.GetFolder.return_value
    task = folder.GetTask.return_value
    task.GetInstances.return_value.Count = 0
    registered = True

    def open_job(_access: int, _inherit: bool, _name: str) -> MagicMock:
        if not alive:
            raise pywintypes.error(winerror.ERROR_FILE_NOT_FOUND, "OpenJobObject", "not found")
        return handle

    def open_stop_event(_access: int, _inherit: bool, _name: str) -> None:
        raise pywintypes.error(winerror.ERROR_FILE_NOT_FOUND, "OpenEvent", "legacy supervisor has no stop event")

    def stop_task(_: int) -> None:
        assert not alive
        alive.append(pending_restart.pop())

    def delete_task(_name: str, _flags: int) -> None:
        nonlocal registered
        assert not alive
        registered = False

    monkeypatch.setattr(client, "Dispatch", lambda _: scheduler)
    monkeypatch.setattr(win32job, "OpenJobObject", open_job)
    monkeypatch.setattr(win32event, "OpenEvent", open_stop_event)
    monkeypatch.setattr(win32job, "TerminateJobObject", lambda *_: alive.clear())
    monkeypatch.setattr(win32job, "QueryInformationJobObject", lambda *_: {"ActiveProcesses": len(alive)})
    task.Stop.side_effect = stop_task
    folder.DeleteTask.side_effect = delete_task

    platform = WindowsPlatform(ServiceDefinition("my-app", ["C:\\app.exe"], "My app"), tmp_path / "python.exe")
    platform.remove()
    assert not pending_restart
    assert not alive
    assert not registered
