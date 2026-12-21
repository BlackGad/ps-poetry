from pathlib import Path

from ..._definition import ServiceDefinition, ServiceError, ServiceStatus
from .._command import Command
from ._agent_file import AgentFile

SERVICE_NOT_FOUND = 113


class MacOSPlatform:
    def __init__(self, definition: ServiceDefinition, home: Path, uid: int) -> None:
        self._agent = AgentFile(definition, home)
        self._launchctl = Command(definition.name, "launchd", "/bin/launchctl")
        self._domain = f"gui/{uid}"
        self._target = f"{self._domain}/{definition.name}"

    def status(self) -> ServiceStatus:
        return self._agent.status()

    def install(self) -> None:
        if self._launchctl.run("print", self._domain) != 0:
            raise ServiceError("Services need a macOS desktop login session")
        self.stop()
        self._agent.write()
        self.start()

    def start(self) -> None:
        if self._launchctl.run("print", self._target) == 0:
            self._launchctl.check("kickstart", self._target, action="start")
        else:
            self._launchctl.check("enable", self._target)
            self._launchctl.check("bootstrap", self._domain, str(self._agent.path), action="load")

    def stop(self) -> None:
        exit_code = self._launchctl.run("bootout", self._target)
        if exit_code != 0 and self._launchctl.run("print", self._target) != SERVICE_NOT_FOUND:
            raise self._launchctl.error("stop", exit_code)

    def remove(self) -> None:
        # Remove the agent first so a failed stop leaves nothing to start at login.
        self._agent.remove()
        self.stop()
