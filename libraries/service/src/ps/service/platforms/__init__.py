import os
import sys
from pathlib import Path

from .._definition import ServiceDefinition, ServiceError
from .._platform import Platform


def create_platform(definition: ServiceDefinition) -> Platform:
    if sys.platform == "linux":
        from .linux import LinuxPlatform  # noqa: PLC0415
        return LinuxPlatform(definition, Path.home() / ".config")
    if sys.platform == "darwin":
        from .macos import MacOSPlatform  # noqa: PLC0415
        return MacOSPlatform(definition, Path.home(), os.getuid())
    if sys.platform == "win32":
        from .windows import WindowsPlatform  # noqa: PLC0415
        return WindowsPlatform(definition, Path(sys.executable))
    raise ServiceError(f"Services are not supported on {sys.platform}")
