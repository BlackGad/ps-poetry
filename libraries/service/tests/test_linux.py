from pathlib import Path
from unittest.mock import MagicMock

import pytest

from ps.service import ServiceError, ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service._linux import SystemdBackend


@pytest.fixture
def tool() -> MagicMock:
    return MagicMock(return_value=0)


@pytest.fixture
def backend(tmp_path: Path, tool: MagicMock) -> SystemdBackend:
    return SystemdBackend(ServiceDefinition("my-app", ["/opt/my app/python", "100%", "$HOME"], "My app"), tmp_path, tool)


def actions(tool: MagicMock) -> list[str]:
    return [call.args[0][2] for call in tool.call_args_list]


def test_install_writes_enables_and_starts(tmp_path: Path, tool: MagicMock, backend: SystemdBackend) -> None:
    assert backend.status() is ServiceStatus.NOT_REGISTERED
    backend.install()
    unit = (tmp_path / "systemd" / "user" / "my-app.service").read_text(encoding="utf-8")
    assert 'ExecStart=:"/opt/my app/python" "100%%" "$HOME"\n' in unit
    assert "Restart=on-failure\n" in unit
    assert actions(tool) == ["show", "stop", "enable", "daemon-reload", "reset-failed", "start"]
    assert backend.status() is ServiceStatus.REGISTERED


def test_changed_or_disabled_unit_is_outdated(tmp_path: Path, tool: MagicMock, backend: SystemdBackend) -> None:
    backend.install()
    changed = SystemdBackend(ServiceDefinition("my-app", ["/opt/other"], "My app"), tmp_path, tool)
    assert changed.status() is ServiceStatus.OUTDATED
    tool.side_effect = lambda args, _: int(args[2] == "is-enabled")
    assert backend.status() is ServiceStatus.OUTDATED


def test_description_cannot_join_the_next_line(tmp_path: Path, tool: MagicMock) -> None:
    SystemdBackend(ServiceDefinition("my-app", ["/opt/app"], "Files in C:\\"), tmp_path, tool).install()
    unit = (tmp_path / "systemd" / "user" / "my-app.service").read_text(encoding="utf-8")
    assert "Description=Files in C:\nStartLimitIntervalSec=60\n" in unit


def test_missing_user_session_is_an_error(tool: MagicMock, backend: SystemdBackend) -> None:
    tool.return_value = 1
    with pytest.raises(ServiceError, match="user session"):
        backend.status()


def test_stop_keeps_unit_and_remove_deletes_it(tool: MagicMock, backend: SystemdBackend) -> None:
    backend.install()
    backend.stop()
    assert backend.status() is ServiceStatus.REGISTERED
    tool.reset_mock()
    backend.remove()
    assert actions(tool) == ["stop", "daemon-reload", "reset-failed"]
    assert backend.status() is ServiceStatus.NOT_REGISTERED


def test_stop_accepts_a_unit_that_is_not_loaded(tool: MagicMock, backend: SystemdBackend) -> None:
    tool.return_value = 5
    backend.stop()


def test_interrupted_replacement_runs_the_new_command_on_retry(tmp_path: Path, tool: MagicMock, backend: SystemdBackend) -> None:
    backend.install()
    changed = SystemdBackend(ServiceDefinition("my-app", ["/opt/other"], "My app"), tmp_path, tool)
    tool.side_effect = lambda args, _: int(args[2] == "daemon-reload")
    tool.reset_mock()
    with pytest.raises(ServiceError, match="daemon-reload"):
        changed.install()
    assert actions(tool)[0] == "stop"
    tool.side_effect = None
    tool.reset_mock()
    changed.start()
    assert actions(tool) == ["daemon-reload", "reset-failed", "start"]


def test_failed_command_is_an_error(tool: MagicMock, backend: SystemdBackend) -> None:
    tool.return_value = 1
    with pytest.raises(ServiceError, match="could not stop my-app"):
        backend.stop()
