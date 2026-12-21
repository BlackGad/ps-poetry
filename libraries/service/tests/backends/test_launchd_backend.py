import plistlib
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from ps.service import ServiceError, ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service.backends import LaunchdBackend


@pytest.fixture
def tool() -> MagicMock:
    return MagicMock(return_value=0)


@pytest.fixture
def backend(tmp_path: Path, tool: MagicMock) -> LaunchdBackend:
    return LaunchdBackend(ServiceDefinition("my-app", ["/opt/python", "app.py"], "My app"), tmp_path, 42, tool)


def actions(tool: MagicMock) -> list[str]:
    return [call.args[0][1] for call in tool.call_args_list]


def test_install_writes_and_loads_agent(tmp_path: Path, tool: MagicMock, backend: LaunchdBackend) -> None:
    assert backend.status() is ServiceStatus.NOT_REGISTERED
    tool.side_effect = [0, 0, 113, 0, 0]
    backend.install()
    agent = plistlib.loads((tmp_path / "Library" / "LaunchAgents" / "my-app.plist").read_bytes())
    assert agent["ProgramArguments"] == ["/opt/python", "app.py"]
    assert agent["KeepAlive"] == {"SuccessfulExit": False}
    assert actions(tool) == ["print", "bootout", "print", "enable", "bootstrap"]
    assert backend.status() is ServiceStatus.REGISTERED
    assert LaunchdBackend(ServiceDefinition("my-app", ["/opt/other"], ""), tmp_path, 42, tool).status() is ServiceStatus.OUTDATED


def test_install_without_desktop_session_writes_nothing(tool: MagicMock, backend: LaunchdBackend) -> None:
    tool.return_value = 125
    with pytest.raises(ServiceError, match="desktop login session"):
        backend.install()
    assert backend.status() is ServiceStatus.NOT_REGISTERED


@pytest.mark.parametrize(("loaded", "expected"), [(0, ["kickstart"]), (113, ["enable", "bootstrap"])])
def test_start_loads_stopped_agent(tool: MagicMock, backend: LaunchdBackend, loaded: int, expected: list[str]) -> None:
    tool.side_effect = [loaded, 0, 0]
    backend.start()
    assert actions(tool) == ["print", *expected]


def test_stop_accepts_agent_that_is_not_loaded(tool: MagicMock, backend: LaunchdBackend) -> None:
    tool.side_effect = [5, 113]
    backend.stop()
    tool.side_effect = [5, 0]
    with pytest.raises(ServiceError, match="could not stop my-app"):
        backend.stop()


def test_remove_deletes_agent_even_if_stop_fails(tool: MagicMock, backend: LaunchdBackend) -> None:
    backend.install()
    tool.return_value = 1
    with pytest.raises(ServiceError, match="could not stop"):
        backend.remove()
    assert backend.status() is ServiceStatus.NOT_REGISTERED
