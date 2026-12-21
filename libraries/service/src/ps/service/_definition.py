from abc import abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable


class ServiceError(Exception):
    pass


class ServiceStatus(Enum):
    NOT_REGISTERED = "not registered"
    REGISTERED = "registered"
    OUTDATED = "outdated"


@dataclass(frozen=True)
class ServiceDefinition:
    name: str
    command: list[str]
    description: str


@runtime_checkable
class ServiceBackend(Protocol):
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
