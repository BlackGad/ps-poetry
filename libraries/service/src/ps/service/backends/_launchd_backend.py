import plistlib
from pathlib import Path

from .._definition import ServiceDefinition, ServiceError, ServiceStatus
from ._base_backend import BaseBackend
from ._entry_file import remove_file, replace_file
from ._tool import Tool, run_tool

SERVICE_NOT_FOUND = 113


class LaunchdBackend(BaseBackend):
    MANAGER = "launchd"

    def __init__(self, definition: ServiceDefinition, home: Path, uid: int, tool: Tool = run_tool) -> None:
        super().__init__(definition, tool)
        self._path = home / "Library" / "LaunchAgents" / f"{definition.name}.plist"
        self._domain = f"gui/{uid}"
        self._target = f"{self._domain}/{definition.name}"

    def status(self) -> ServiceStatus:
        if not self._path.is_file():
            return ServiceStatus.NOT_REGISTERED
        if self._path.read_bytes() == self._agent():
            return ServiceStatus.REGISTERED
        return ServiceStatus.OUTDATED

    def install(self) -> None:
        if self._launchctl("print", self._domain) != 0:
            raise ServiceError("Services need a macOS desktop login session")
        self.stop()
        replace_file(self._path, self._agent())
        self.start()

    def start(self) -> None:
        if self._launchctl("print", self._target) == 0:
            self._require("start", self._launchctl("kickstart", self._target))
        else:
            self._require("enable", self._launchctl("enable", self._target))
            self._require("load", self._launchctl("bootstrap", self._domain, str(self._path)))

    def stop(self) -> None:
        exit_code = self._launchctl("bootout", self._target)
        if exit_code != 0 and self._launchctl("print", self._target) != SERVICE_NOT_FOUND:
            self._require("stop", exit_code)

    def remove(self) -> None:
        # The file goes first, so a failed stop cannot leave an entry for the next login.
        remove_file(self._path)
        self.stop()

    def _launchctl(self, *args: str) -> int:
        return self._tool(["/bin/launchctl", *args], "")

    def _agent(self) -> bytes:
        return plistlib.dumps(
            {
                "Label": self._definition.name,
                "ProgramArguments": self._definition.command,
                "RunAtLoad": True,
                "KeepAlive": {"SuccessfulExit": False},
                "ThrottleInterval": 10,
            }
        )
