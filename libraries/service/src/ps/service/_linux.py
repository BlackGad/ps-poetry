import json
from pathlib import Path

from ._definition import ServiceDefinition, ServiceError, ServiceStatus
from ._tool import Tool, remove_file, replace_file, run_tool

UNIT_NOT_LOADED = 5


class SystemdBackend:
    def __init__(self, definition: ServiceDefinition, config: Path, tool: Tool = run_tool) -> None:
        self._definition = definition
        self._path = config / "systemd" / "user" / f"{definition.name}.service"
        # This link is all that "systemctl enable" makes.
        self._login_link = self._path.parent / "default.target.wants" / self._path.name
        self._tool = tool

    def status(self) -> ServiceStatus:
        if self._call("show", "--property=Version") != 0:
            raise ServiceError("Services need a systemd user session")
        if not self._path.is_file():
            return ServiceStatus.NOT_REGISTERED
        if self._path.read_bytes() == self._unit() and self._login_link.is_symlink():
            return ServiceStatus.REGISTERED
        return ServiceStatus.OUTDATED

    def install(self) -> None:
        self.stop()
        replace_file(self._path, self._unit())
        self._require("enable", self._path.name)
        self.start()

    def start(self) -> None:
        # Without a reload, systemd can start the definition it read before the file changed.
        self._require("daemon-reload")
        # Clears the start limit after repeated crashes. It fails harmlessly for a unit that never ran.
        self._call("reset-failed", self._path.name)
        self._require("start", self._path.name)

    def stop(self) -> None:
        if self._call("stop", self._path.name) not in (0, UNIT_NOT_LOADED):
            raise ServiceError(f"systemd could not stop {self._definition.name}")

    def remove(self) -> None:
        # The files go first, so a failed stop cannot leave an entry for the next login.
        remove_file(self._login_link)
        remove_file(self._path)
        self.stop()
        self._require("daemon-reload")
        self._call("reset-failed", self._path.name)

    def _call(self, *args: str) -> int:
        return self._tool(["systemctl", "--user", *args], "")

    def _require(self, *args: str) -> None:
        if self._call(*args) != 0:
            raise ServiceError(f"systemd could not {args[0]} {self._definition.name}")

    def _unit(self) -> bytes:
        # "%%" escapes unit specifiers. "ExecStart=:" turns off environment expansion.
        command = " ".join(json.dumps(arg.replace("%", "%%"), ensure_ascii=False) for arg in self._definition.command)
        # A backslash at the end would join the next line.
        description = self._definition.description.replace("%", "%%").rstrip("\\")
        return f"""[Unit]
Description={description}
StartLimitIntervalSec=60
StartLimitBurst=5

[Service]
Type=exec
ExecStart=:{command}
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
""".encode()
