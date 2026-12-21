import json
from errno import EINVAL
from pathlib import Path

from ..._definition import ServiceDefinition, ServiceError, ServiceStatus
from .._entry_file import EntryFile


class UnitFile:
    def __init__(self, definition: ServiceDefinition, config: Path) -> None:
        self._definition = definition
        units = config / "systemd" / "user"
        self.name = f"{definition.name}.service"
        self._entry = EntryFile(units / self.name)
        self._login_link = EntryFile(units / "default.target.wants" / self.name)

    def status(self) -> ServiceStatus:
        content = self._entry.read()
        if content is None:
            return ServiceStatus.NOT_REGISTERED
        if self._is_enabled() and content == self._content():
            return ServiceStatus.REGISTERED
        return ServiceStatus.OUTDATED

    def write(self) -> None:
        self._entry.replace(self._content())
        self._login_link.remove()
        path = self._login_link.path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(self._entry.path)
        except OSError as error:
            raise ServiceError(f"Cannot write {path}") from error

    def remove(self) -> None:
        self._login_link.remove()
        self._entry.remove()

    def _is_enabled(self) -> bool:
        try:
            return self._login_link.path.readlink() == self._entry.path
        except FileNotFoundError:
            return False
        except OSError as error:
            if error.errno == EINVAL:  # An ordinary file took the place of the link.
                return False
            raise ServiceError(f"Cannot read {self._login_link.path}") from error

    def _content(self) -> bytes:
        # "%%" escapes unit specifiers. "ExecStart=:" turns off environment expansion.
        command = " ".join(json.dumps(arg.replace("%", "%%"), ensure_ascii=False) for arg in self._definition.command)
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
