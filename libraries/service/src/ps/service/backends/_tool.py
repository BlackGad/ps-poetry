import subprocess
from pathlib import Path
from typing import Callable

from .._definition import ServiceError

Tool = Callable[[list[str], str], int]


def run_tool(args: list[str], input_text: str = "") -> int:
    # Only exit codes are used. The output is localized and can contain private paths.
    try:
        result = subprocess.run(  # noqa: S603
            args,
            input=input_text,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ServiceError(f"{Path(args[0]).name} is unavailable or did not answer") from error
    return result.returncode
