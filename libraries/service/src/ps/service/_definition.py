from dataclasses import dataclass
from enum import Enum


class ServiceError(Exception):
    @staticmethod
    def _with_code(manager: str, action: str, name: str, code: int) -> "ServiceError":
        return ServiceError(f"{manager} could not {action} {name} (0x{code & 0xFFFFFFFF:08X})")


class ServiceStatus(Enum):
    NOT_REGISTERED = "not registered"
    REGISTERED = "registered"
    OUTDATED = "outdated"


@dataclass(frozen=True)
class ServiceDefinition:
    name: str
    command: list[str]
    description: str
