import json
from pathlib import Path

from ._definition import (
    ServiceBackend,
    ServiceDefinition,
    ServiceError,
    ServiceStatus,
)
from ._tool import Tool, replace_file, run_tool


class SystemdBackend(ServiceBackend):
    def __init__(self, definition: ServiceDefinition, config: Path, tool: Tool = run_tool) -> None:
        self._definition = definition
        self._path = config / "systemd" / "user" / f"{definition.name}.service"
        self._tool = tool

    def status(self) -> ServiceStatus:
        if self._call("show", "--property=Version") != 0:
            raise ServiceError("Services need a systemd user session")
        if not self._path.is_file():
            return ServiceStatus.NOT_REGISTERED
        if self._path.read_bytes() == self._unit() and self._call("is-enabled", self._path.name) == 0:
            return ServiceStatus.REGISTERED
        return ServiceStatus.OUTDATED

    def install(self) -> None:
        replace_file(self._path, self._unit())
        self._require("daemon-reload")
        self._require("enable", self._path.name)
        self._start("restart")

    def start(self) -> None:
        self._start("start")

    def stop(self) -> None:
        self._require("stop", self._path.name)

    def remove(self) -> None:
        self._require("disable", "--now", self._path.name)
        self._path.unlink(missing_ok=True)
        self._require("daemon-reload")
        self._call("reset-failed", self._path.name)

    def _start(self, action: str) -> None:
        # Clears the start limit after repeated crashes. It fails harmlessly for a unit that never ran.
        self._call("reset-failed", self._path.name)
        self._require(action, self._path.name)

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
