import re
from contextlib import suppress
from pathlib import Path

from ._definition import ServiceDefinition, ServiceError, ServiceStatus
from .platforms import create_platform


class Service:
    def __init__(self, name: str, command: list[str], description: str = "") -> None:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError("A service name can contain only letters, digits, dots, dashes and underscores")
        if not command or not Path(command[0]).is_absolute():
            raise ValueError("A service command must start with the absolute path of a program")
        if any(ord(character) < 32 for text in [description, *command] for character in text):
            raise ValueError("A service command and description cannot contain control characters")
        "".join([description, *command]).encode()  # Rejects text that no system can store.
        self._platform = create_platform(ServiceDefinition(name, list(command), description or name))

    def status(self) -> ServiceStatus:
        return self._platform.status()

    def register(self) -> bool:
        status = self.status()
        if status is ServiceStatus.REGISTERED:
            self._platform.start()
            return False
        try:
            self._platform.install()
        except ServiceError:
            if status is ServiceStatus.NOT_REGISTERED:
                with suppress(ServiceError):
                    self._platform.remove()
            raise
        return True

    def stop(self) -> None:
        self._platform.stop()

    def unregister(self) -> bool:
        registered = self.status() is not ServiceStatus.NOT_REGISTERED
        # The program can still run after its entry was deleted by hand.
        self._platform.remove()
        return registered
