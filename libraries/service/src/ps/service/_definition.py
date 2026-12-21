from dataclasses import dataclass
from enum import Enum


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
