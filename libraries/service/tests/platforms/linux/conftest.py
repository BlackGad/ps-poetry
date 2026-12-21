import os
import stat
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def fake_login_link(monkeypatch: pytest.MonkeyPatch) -> None:
    # A Windows test account may lack permission to create symlinks.
    lstat = Path.lstat

    def link_stat(path: Path) -> os.stat_result:
        result = lstat(path)
        if path.parent.name == "default.target.wants" and stat.S_ISREG(result.st_mode):
            return os.stat_result((stat.S_IFLNK, *result[1:]))
        return result

    monkeypatch.setattr(Path, "symlink_to", lambda path, target: path.write_text(str(target), encoding="utf-8"))
    monkeypatch.setattr(Path, "lstat", link_stat)
