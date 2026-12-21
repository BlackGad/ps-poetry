import os
import re
import sys
from contextlib import suppress
from pathlib import Path

from ._definition import ServiceDefinition, ServiceError, ServiceStatus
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
        "".join([description, *command]).encode()  # Rejects text that no system can store.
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
        self._backend.stop()

    def unregister(self) -> bool:
        registered = self.status() is not ServiceStatus.NOT_REGISTERED
        # The program can still run after its entry was deleted by hand.
        self._backend.remove()
        return registered


def _create_backend(definition: ServiceDefinition) -> SystemdBackend | LaunchdBackend | TaskSchedulerBackend:
    if sys.platform == "win32":
        return TaskSchedulerBackend(definition, Path(sys.executable))
    if sys.platform == "darwin":
        return LaunchdBackend(definition, Path.home(), os.getuid())
    if sys.platform == "linux":
        return SystemdBackend(definition, Path.home() / ".config")
    raise ServiceError(f"Services are not supported on {sys.platform}")
