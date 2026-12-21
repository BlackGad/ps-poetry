import plistlib
from pathlib import Path

from ._definition import ServiceDefinition, ServiceError, ServiceStatus
from ._tool import Tool, remove_file, replace_file, run_tool

SERVICE_NOT_FOUND = 113


class LaunchdBackend:
    def __init__(self, definition: ServiceDefinition, home: Path, uid: int, tool: Tool = run_tool) -> None:
        self._definition = definition
        self._path = home / "Library" / "LaunchAgents" / f"{definition.name}.plist"
        self._domain = f"gui/{uid}"
        self._target = f"{self._domain}/{definition.name}"
        self._tool = tool

    def status(self) -> ServiceStatus:
        if not self._path.is_file():
            return ServiceStatus.NOT_REGISTERED
        if self._path.read_bytes() == self._agent():
            return ServiceStatus.REGISTERED
        return ServiceStatus.OUTDATED

    def install(self) -> None:
        if self._call("print", self._domain) != 0:
            raise ServiceError("Services need a macOS desktop login session")
        self.stop()
        replace_file(self._path, self._agent())
        self._load()

    def start(self) -> None:
        if self._call("print", self._target) == 0:
            self._require("kickstart", self._target)
        else:
            self._load()

    def stop(self) -> None:
        if self._call("bootout", self._target) != 0 and self._call("print", self._target) != SERVICE_NOT_FOUND:
            raise ServiceError(f"launchd could not stop {self._definition.name}")

    def remove(self) -> None:
        # The file goes first, so a failed stop cannot leave an entry for the next login.
        remove_file(self._path)
        self.stop()

    def _load(self) -> None:
        self._require("enable", self._target)
        self._require("bootstrap", self._domain, str(self._path))

    def _call(self, *args: str) -> int:
        return self._tool(["/bin/launchctl", *args], "")

    def _require(self, *args: str) -> None:
        if self._call(*args) != 0:
            raise ServiceError(f"launchd could not {args[0]} {self._definition.name}")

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
