from pathlib import Path

from ..._definition import ServiceDefinition, ServiceError, ServiceStatus
from .._command import Command
from ._unit_file import UnitFile

UNIT_NOT_LOADED = 5


class LinuxPlatform:
    def __init__(self, definition: ServiceDefinition, config: Path) -> None:
        self._unit = UnitFile(definition, config)
        self._systemctl = Command(definition.name, "systemd", "systemctl", "--user")

    def status(self) -> ServiceStatus:
        if self._systemctl.run("show", "--property=Version") != 0:
            raise ServiceError("Services need a systemd user session")
        return self._unit.status()

    def install(self) -> None:
        self.stop()
        self._unit.write()
        self.start()

    def start(self) -> None:
        # Reload before every start so systemd sees the current unit on disk.
        self._reload()
        self._systemctl.check("start", self._unit.name)

    def stop(self) -> None:
        self._systemctl.check("stop", self._unit.name, absent=UNIT_NOT_LOADED)

    def remove(self) -> None:
        # Remove the unit and link first so a failed stop leaves nothing to start at login.
        self._unit.remove()
        self.stop()
        self._reload()

    def _reload(self) -> None:
        self._systemctl.check("daemon-reload", action="reload")
        # Reset the start limit. This fails harmlessly for a unit that never ran.
        self._systemctl.run("reset-failed", self._unit.name)
