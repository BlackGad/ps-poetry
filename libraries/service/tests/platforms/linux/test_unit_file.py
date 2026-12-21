from pathlib import Path

import pytest

from ps.service import ServiceError, ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service.platforms.linux._unit_file import UnitFile


def test_unit_records_command_and_login_link(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    unit = UnitFile(ServiceDefinition("my-app", ["/opt/my app/python", "100%", "$HOME"], "Files in C:\\"), tmp_path)
    unit.write()
    entry = tmp_path / "systemd/user/my-app.service"
    link = entry.with_name("default.target.wants") / entry.name
    content = entry.read_text(encoding="utf-8")
    assert 'ExecStart=:"/opt/my app/python" "100%%" "$HOME"\n' in content
    assert "Description=Files in C:\nStartLimitIntervalSec=60\n" in content
    assert "Restart=on-failure\n" in content
    assert link.readlink() == entry
    assert unit.status() is ServiceStatus.REGISTERED

    with monkeypatch.context() as patch:
        def denied(path: Path) -> Path:
            assert path == link
            raise PermissionError("cannot inspect login link")

        patch.setattr(Path, "readlink", denied)
        with pytest.raises(ServiceError, match=r"Cannot read.*my-app\.service"):
            unit.status()
    link.unlink()
    assert unit.status() is ServiceStatus.OUTDATED
    link.symlink_to(tmp_path / "other.service")
    assert unit.status() is ServiceStatus.OUTDATED
    link.unlink()
    link.write_text("copied unit", encoding="utf-8")
    assert unit.status() is ServiceStatus.OUTDATED
    unit.write()
    assert unit.status() is ServiceStatus.REGISTERED
