import sys

import pytest

from ps.service import Service, ServiceError, ServiceStatus
from ps.service import _service
from ps.service.platforms._command import Command


def test_public_api_selects_platform_without_loading_others() -> None:
    code = """
import sys
from inspect import signature
import ps.service as service

assert set(service.__all__) == {"Service", "ServiceError", "ServiceStatus"}
assert not any(name.startswith("ps.service.platforms.") for name in sys.modules)
assert set(signature(service.Service).parameters) == {"name", "command", "description"}
expected = {"win32": "windows", "darwin": "macos", "linux": "linux"}[sys.platform]
service.Service("my-app", [sys.executable])
loaded = {name.split(".")[3] for name in sys.modules if name.startswith("ps.service.platforms.") and not name.split(".")[3].startswith("_")}
assert loaded == {expected}, loaded
sys.platform = "unsupported"
try:
    service.Service("my-app", [sys.executable])
except service.ServiceError as error:
    assert "unsupported" in str(error)
else:
    raise AssertionError("Service accepted an unsupported system")
"""
    assert Command("my-app", "Python", sys.executable).run("-c", code) == 0


class ServicePlatform:
    def __init__(self) -> None:
        self.entry = ServiceStatus.NOT_REGISTERED
        self.running = False

    def status(self) -> ServiceStatus:
        return self.entry

    def install(self) -> None:
        self.entry = ServiceStatus.REGISTERED
        self.start()
        raise ServiceError("first")

    def start(self) -> None:
        self.running = True

    def stop(self) -> None:
        self.running = False

    def remove(self) -> None:
        self.stop()
        self.entry = ServiceStatus.NOT_REGISTERED


@pytest.fixture
def platform(monkeypatch: pytest.MonkeyPatch) -> ServicePlatform:
    platform = ServicePlatform()
    monkeypatch.setattr(_service, "create_platform", lambda _: platform)
    return platform


@pytest.mark.parametrize("name", ["", "two words", "../up", "it's", ".hidden"])
def test_rejects_unsafe_name(name: str) -> None:
    with pytest.raises(ValueError, match="name"):
        Service(name, [sys.executable])


@pytest.mark.parametrize("command", [[], ["python"], [sys.executable, "two\nlines"], [sys.executable, "\ud800"]])
def test_rejects_unusable_command(command: list[str]) -> None:
    with pytest.raises(ValueError):
        Service("my-app", command)


@pytest.mark.parametrize("status", [ServiceStatus.NOT_REGISTERED, ServiceStatus.OUTDATED])
def test_failed_registration_removes_only_new_entry(
    platform: ServicePlatform, status: ServiceStatus, monkeypatch: pytest.MonkeyPatch
) -> None:
    remove = platform.remove

    def failed_cleanup() -> None:
        remove()
        raise ServiceError("second")

    monkeypatch.setattr(platform, "remove", failed_cleanup)
    platform.entry = status
    service = Service("my-app", [sys.executable])
    with pytest.raises(ServiceError, match="first"):
        service.register()
    assert service.status() is (ServiceStatus.NOT_REGISTERED if status is ServiceStatus.NOT_REGISTERED else ServiceStatus.REGISTERED)
    assert platform.running is (status is ServiceStatus.OUTDATED)


def test_stop_and_unregister_reach_the_program_without_an_entry(platform: ServicePlatform) -> None:
    platform.running = True
    service = Service("my-app", [sys.executable])
    service.stop()
    assert not platform.running
    platform.running = True
    assert service.unregister() is False
    assert not platform.running
