from pathlib import Path
from tempfile import NamedTemporaryFile

from .._definition import ServiceError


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


def replace_link(path: Path, target: Path) -> None:
    remove_file(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)
    except OSError as error:
        raise ServiceError(f"Cannot write {path}") from error
