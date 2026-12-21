import subprocess
from pathlib import Path

import pytest

from ps.service import ServiceError, ServiceStatus
from ps.service._definition import ServiceDefinition
from ps.service.platforms.macos import MacOSPlatform, _macos_platform


def test_install_and_removal_through_launchd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    entry = tmp_path / "Library/LaunchAgents/my-app.plist"
    domain, target = "gui/42", "gui/42/my-app"
    logged_in = enabled = loaded = running = refuse_stop = False
    stopping = False

    def launchctl(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        nonlocal enabled, loaded, running, stopping
        assert args[0] == "/bin/launchctl"
        action, selected = args[1:3]
        code = 0
        match action:
            case "print":
                assert selected in (domain, target)
                code = (0 if logged_in else 125) if selected == domain else (0 if loaded else 113)
                if selected == target and stopping:
                    stopping = running = loaded
                    loaded = False
            case "enable":
                assert selected == target
                enabled = True
            case "bootstrap":
                assert enabled
                assert (selected, Path(args[3])) == (domain, entry)
                assert entry.is_file()
                loaded = running = True
            case "kickstart":
                assert loaded
                assert selected == target
                running = True
            case "bootout":
                assert selected == target
                if refuse_stop:
                    assert not entry.exists()
                if refuse_stop or not loaded:
                    code = 5
                else:
                    stopping = True
            case _:
                pytest.fail(f"Unexpected launchctl action {action}")
        return subprocess.CompletedProcess(args, code)

    monkeypatch.setattr(subprocess, "run", launchctl)
    monkeypatch.setattr(_macos_platform, "sleep", lambda _: None)
    platform = MacOSPlatform(ServiceDefinition("my-app", ["/opt/app"], "My app"), tmp_path, 42)
    with pytest.raises(ServiceError, match="desktop login session"):
        platform.install()
    with pytest.raises(ServiceError, match="desktop login session"):
        platform.status()
    logged_in = True
    assert platform.status() is ServiceStatus.NOT_REGISTERED
    platform.install()
    assert running
    running = False
    platform.start()
    assert running

    refuse_stop = True
    with pytest.raises(ServiceError, match="could not stop my-app"):
        platform.remove()
    assert platform.status() is ServiceStatus.NOT_REGISTERED
    assert running
    refuse_stop = False
    platform.remove()
    assert not running
