import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable

from ._definition import ServiceError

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


def replace_file(path: Path, content: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as temporary:
            temporary.write(content)
            temporary.close()
            Path(temporary.name).replace(path)
    except OSError as error:
        raise ServiceError(f"Cannot write {path}") from error


def remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        raise ServiceError(f"Cannot remove {path}") from error
