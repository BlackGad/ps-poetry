import sys
from unittest.mock import MagicMock

import pytest

from ps.service import Service, ServiceError, ServiceStatus
from ps.service import _service


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(_service, "_create_backend", lambda _: mock)
    return mock


@pytest.mark.parametrize("name", ["", "two words", "../up", "it's", ".hidden"])
def test_rejects_unsafe_name(name: str) -> None:
    with pytest.raises(ValueError, match="name"):
        Service(name, [sys.executable])


@pytest.mark.parametrize("command", [[], ["python"], [sys.executable, "two\nlines"], [sys.executable, "\ud800"]])
def test_rejects_unusable_command(command: list[str]) -> None:
    with pytest.raises(ValueError):
        Service("my-app", command)


def test_register_installs_new_service(backend: MagicMock) -> None:
    backend.status.return_value = ServiceStatus.NOT_REGISTERED
    assert Service("my-app", [sys.executable]).register() is True
    backend.install.assert_called_once_with()


def test_register_replaces_outdated_service(backend: MagicMock) -> None:
    backend.status.return_value = ServiceStatus.OUTDATED
    assert Service("my-app", [sys.executable]).register() is True
    backend.install.assert_called_once_with()


def test_register_only_starts_current_service(backend: MagicMock) -> None:
    backend.status.return_value = ServiceStatus.REGISTERED
    assert Service("my-app", [sys.executable]).register() is False
    backend.start.assert_called_once_with()
    backend.install.assert_not_called()


@pytest.mark.parametrize(("status", "removals"), [(ServiceStatus.NOT_REGISTERED, 1), (ServiceStatus.OUTDATED, 0)])
def test_failed_registration_removes_only_new_entry(backend: MagicMock, status: ServiceStatus, removals: int) -> None:
    backend.status.return_value = status
    backend.install.side_effect = ServiceError("first")
    backend.remove.side_effect = ServiceError("second")
    with pytest.raises(ServiceError, match="first"):
        Service("my-app", [sys.executable]).register()
    assert backend.remove.call_count == removals


def test_stop_and_unregister_skip_missing_service(backend: MagicMock) -> None:
    backend.status.return_value = ServiceStatus.NOT_REGISTERED
    service = Service("my-app", [sys.executable])
    service.stop()
    assert service.unregister() is False
    backend.stop.assert_not_called()
    backend.remove.assert_not_called()


def test_stop_and_unregister_reach_registered_service(backend: MagicMock) -> None:
    backend.status.return_value = ServiceStatus.REGISTERED
    service = Service("my-app", [sys.executable])
    service.stop()
    assert service.unregister() is True
    backend.stop.assert_called_once_with()
    backend.remove.assert_called_once_with()
