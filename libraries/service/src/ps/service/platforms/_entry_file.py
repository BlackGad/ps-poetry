from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Optional

from .._definition import ServiceError


class EntryFile:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> Optional[bytes]:
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise ServiceError(f"Cannot read {self.path}") from error

    def replace(self, content: bytes) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=self.path.parent, delete_on_close=False) as temporary:
                temporary.write(content)
                temporary.close()
                Path(temporary.name).replace(self.path)
        except OSError as error:
            raise ServiceError(f"Cannot write {self.path}") from error

    def remove(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError as error:
            raise ServiceError(f"Cannot remove {self.path}") from error
