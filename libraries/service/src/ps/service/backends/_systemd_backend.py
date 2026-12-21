import json
from pathlib import Path

from .._definition import ServiceDefinition, ServiceError, ServiceStatus
from ._base_backend import BaseBackend
from ._entry_file import remove_file, replace_file, replace_link
from ._tool import Tool, run_tool

UNIT_NOT_LOADED = 5


class SystemdBackend(BaseBackend):
    MANAGER = "systemd"

    def __init__(self, definition: ServiceDefinition, config: Path, tool: Tool = run_tool) -> None:
        super().__init__(definition, tool)
        units = config / "systemd" / "user"
        self._path = units / f"{definition.name}.service"
        # systemd starts the units linked here at login. "systemctl enable" makes the same link.
        self._login_link = units / "default.target.wants" / self._path.name

    def status(self) -> ServiceStatus:
        if self._systemctl("show", "--property=Version") != 0:
            raise ServiceError("Services need a systemd user session")
        if not self._path.is_file():
            return ServiceStatus.NOT_REGISTERED
        if self._path.read_bytes() == self._unit() and self._login_link.is_symlink():
            return ServiceStatus.REGISTERED
        return ServiceStatus.OUTDATED

    def install(self) -> None:
        self.stop()
        replace_file(self._path, self._unit())
        replace_link(self._login_link, self._path)
        self.start()

    def start(self) -> None:
        self._reload()
        self._require("start", self._systemctl("start", self._path.name))

    def stop(self) -> None:
        exit_code = self._systemctl("stop", self._path.name)
        if exit_code != UNIT_NOT_LOADED:
            self._require("stop", exit_code)

    def remove(self) -> None:
        # The files go first, so a failed stop cannot leave an entry for the next login.
        remove_file(self._login_link)
        remove_file(self._path)
        self.stop()
        self._reload()

    def _reload(self) -> None:
        # systemd keeps the definition it read before, and the start limit that repeated crashes used up.
        self._require("reload", self._systemctl("daemon-reload"))
        # This fails harmlessly for a unit that never ran.
        self._systemctl("reset-failed", self._path.name)

    def _systemctl(self, *args: str) -> int:
        return self._tool(["systemctl", "--user", *args], "")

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
