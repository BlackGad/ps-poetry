import plistlib
from pathlib import Path

from ..._definition import ServiceDefinition, ServiceStatus
from .._entry_file import EntryFile


class AgentFile:
    def __init__(self, definition: ServiceDefinition, home: Path) -> None:
        self._definition = definition
        self.path = home / "Library" / "LaunchAgents" / f"{definition.name}.plist"
        self._entry = EntryFile(self.path)

    def status(self) -> ServiceStatus:
        content = self._entry.read()
        if content is None:
            return ServiceStatus.NOT_REGISTERED
        return ServiceStatus.REGISTERED if content == self._content() else ServiceStatus.OUTDATED

    def write(self) -> None:
        self._entry.replace(self._content())

    def remove(self) -> None:
        self._entry.remove()

    def _content(self) -> bytes:
        return plistlib.dumps(
            {
                "Label": self._definition.name,
                "ProgramArguments": self._definition.command,
                "RunAtLoad": True,
                "KeepAlive": {"SuccessfulExit": False},
                "ThrottleInterval": 10,
            }
        )
