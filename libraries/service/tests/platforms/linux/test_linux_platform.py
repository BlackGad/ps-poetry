import subprocess
from pathlib import Path

import pytest

from ps.service import ServiceError, ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service.platforms.linux import LinuxPlatform


def test_install_and_removal_through_systemd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    entry = tmp_path / "systemd/user/my-app.service"
    link = entry.with_name("default.target.wants") / entry.name
    loaded = running = ""
    refused = {"show"}

    def systemctl(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        nonlocal loaded, running
        assert args[:2] == ["systemctl", "--user"]
        action = args[2]
        if action in refused:
            if action == "stop":
                assert not entry.exists()
                assert not link.exists()
            return subprocess.CompletedProcess(args, 1)
        code = 0
        if action == "daemon-reload":
            loaded = entry.read_text(encoding="utf-8") if entry.is_file() else ""
        elif action == "start":
            assert args[3] == entry.name
            running = loaded
        elif action == "stop":
            assert args[3] == entry.name
            if running and "/opt/old" in running:
                assert "/opt/old" in entry.read_text(encoding="utf-8")
            code = 0 if running else 5
            running = ""
        return subprocess.CompletedProcess(args, code)

    monkeypatch.setattr(subprocess, "run", systemctl)
    platform = LinuxPlatform(ServiceDefinition("my-app", ["/opt/old"], "My app"), tmp_path)
    with pytest.raises(ServiceError, match="user session"):
        platform.status()
    refused.clear()
    platform.install()
    assert "/opt/old" in running
    changed = LinuxPlatform(ServiceDefinition("my-app", ["/opt/new"], "My app"), tmp_path)
    assert changed.status() is ServiceStatus.OUTDATED
    refused.add("daemon-reload")
    with pytest.raises(ServiceError, match="could not reload my-app"):
        changed.install()
    assert not running
    refused.clear()
    changed.start()
    assert "/opt/new" in running
    refused.add("stop")
    with pytest.raises(ServiceError, match="could not stop my-app"):
        changed.remove()
    assert running
    refused.clear()
    changed.remove()
    assert not running
