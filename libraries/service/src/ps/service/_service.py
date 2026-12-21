import os
import re
import sys
from contextlib import suppress
from pathlib import Path

from ._definition import (
    ServiceBackend,
    ServiceDefinition,
    ServiceError,
    ServiceStatus,
)
from ._linux import SystemdBackend
from ._macos import LaunchdBackend
from ._windows import TaskSchedulerBackend


class Service:
    def __init__(self, name: str, command: list[str], description: str = "") -> None:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError("A service name can contain only letters, digits, dots, dashes and underscores")
        if not command or not Path(command[0]).is_absolute():
            raise ValueError("A service command must start with the absolute path of a program")
        if any(ord(character) < 32 for text in [description, *command] for character in text):
            raise ValueError("A service command and description cannot contain control characters")
        self._backend = _create_backend(ServiceDefinition(name, list(command), description or name))

    def status(self) -> ServiceStatus:
        return self._backend.status()

    def register(self) -> bool:
        status = self.status()
        if status is ServiceStatus.REGISTERED:
            self._backend.start()
            return False
        try:
            self._backend.install()
        except ServiceError:
            if status is ServiceStatus.NOT_REGISTERED:
                with suppress(ServiceError):
                    self._backend.remove()
            raise
        return True

    def stop(self) -> None:
        if self.status() is not ServiceStatus.NOT_REGISTERED:
            self._backend.stop()

    def unregister(self) -> bool:
        if self.status() is ServiceStatus.NOT_REGISTERED:
            return False
        self._backend.remove()
        return True


def _create_backend(definition: ServiceDefinition) -> ServiceBackend:
    if sys.platform == "win32":
        return TaskSchedulerBackend(definition, Path(sys.executable))
    if sys.platform == "darwin":
        return LaunchdBackend(definition, Path.home(), os.getuid())
    if sys.platform == "linux":
        config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
        return SystemdBackend(definition, config if config.is_absolute() else Path.home() / ".config")
    raise ServiceError(f"Services are not supported on {sys.platform}")
