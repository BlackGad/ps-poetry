import sys
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def fake_login_link(monkeypatch: pytest.MonkeyPatch) -> None:
    # A Windows test account may lack permission to create symlinks.
    if sys.platform == "win32":
        monkeypatch.setattr(Path, "symlink_to", lambda path, target: path.write_text(str(target), encoding="utf-8"))
        monkeypatch.setattr(Path, "readlink", lambda path: Path(path.read_text(encoding="utf-8")))
