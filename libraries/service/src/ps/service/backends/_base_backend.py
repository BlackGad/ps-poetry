from abc import ABC, abstractmethod
from typing import ClassVar

from .._definition import ServiceDefinition, ServiceError, ServiceStatus
from ._tool import Tool, run_tool


class BaseBackend(ABC):
    MANAGER: ClassVar[str]

    def __init__(self, definition: ServiceDefinition, tool: Tool = run_tool) -> None:
        self._definition = definition
        self._tool = tool

    @abstractmethod
    def status(self) -> ServiceStatus: ...

    @abstractmethod
    def install(self) -> None: ...

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def remove(self) -> None: ...

    def _require(self, action: str, exit_code: int) -> None:
        if exit_code != 0:
            raise ServiceError(f"{self.MANAGER} could not {action} {self._definition.name} (0x{exit_code & 0xFFFFFFFF:08X})")
