from errno import ETIMEDOUT
from pathlib import Path
from time import monotonic, sleep

from ..._definition import ServiceDefinition, ServiceError, ServiceStatus
from .._command import Command
from ._agent_file import AgentFile

SERVICE_NOT_FOUND = 113
# launchd gives a program 20 seconds to exit before it ends it.
STOP_SECONDS = 25


class MacOSPlatform:
    def __init__(self, definition: ServiceDefinition, home: Path, uid: int) -> None:
        self._agent = AgentFile(definition, home)
        self._launchctl = Command(definition.name, "launchd", "/bin/launchctl")
        self._domain = f"gui/{uid}"
        self._target = f"{self._domain}/{definition.name}"

    def status(self) -> ServiceStatus:
        self._require_session()
        return self._agent.status()

    def install(self) -> None:
        self._require_session()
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
        bootout_code = self._launchctl.run("bootout", self._target)
        deadline = monotonic() + STOP_SECONDS
        while (remaining := deadline - monotonic()) > 0:
            code = self._launchctl.run("print", self._target, timeout=remaining)
            if code == SERVICE_NOT_FOUND:
                return
            if bootout_code or code:
                raise self._launchctl.error("stop", bootout_code or code)
            sleep(0.05)
        raise self._launchctl.error("stop", ETIMEDOUT)

    def remove(self) -> None:
        # Remove the agent first so a failed stop leaves nothing to start at login.
        self._agent.remove()
        self.stop()

    def _require_session(self) -> None:
        if self._launchctl.run("print", self._domain) != 0:
            raise ServiceError("Services need a macOS desktop login session")
