import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable
from uuid import uuid4

import pytest

from ps.service import Service, ServiceStatus

CHILD = """
import sys, time
from pathlib import Path
while True:
    with Path(sys.argv[1]).open("a", encoding="utf-8") as beat:
        beat.write("x")
    time.sleep(0.1)
"""
PROGRAM = f"""
import os, signal, subprocess, sys, time
from pathlib import Path
log = Path(sys.argv[1])

def stop(*_):
    time.sleep(0.2)
    log.with_name(f"cleaned-{{os.getpid()}}").touch()
    raise SystemExit(0)

signal.signal(signal.SIGBREAK if sys.platform == "win32" else signal.SIGTERM, stop)
subprocess.Popen([sys.executable, "-c", {CHILD!r}, str(log.with_name("beat"))])
with log.open("a", encoding="utf-8") as started:
    started.write(f"{{os.getpid()}}\\n")
while True:
    time.sleep(0.1)
"""
RESTART_SECONDS = 10 if sys.platform == "darwin" else 2


def wait_until(condition: Callable[[], bool], message: str) -> None:
    deadline = time.monotonic() + 45
    while not condition():
        assert time.monotonic() < deadline, message
        time.sleep(0.1)


def started(log: Path) -> list[int]:
    return [int(line) for line in log.read_text(encoding="utf-8").split()] if log.exists() else []


def crash(pid: int) -> None:
    os.kill(pid, signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL)


def is_silent(beat: Path) -> bool:
    size = beat.stat().st_size
    time.sleep(1)
    return beat.stat().st_size == size


@pytest.mark.skipif(
    os.environ.get("GITHUB_ACTIONS") != "true",
    reason="registers a real service, so it runs only on hosted machines",
)
def test_real_service_lifecycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform == "linux":
        monkeypatch.setenv("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    folder = tmp_path / "Mon café & co"
    folder.mkdir()
    program, log = folder / "app.py", folder / "started.log"
    beat = folder / "beat"
    program.write_text(PROGRAM, encoding="utf-8")
    name = f"ps-service-test-{uuid4().hex}"
    service = Service(name, [sys.executable, str(program), str(log)], "ps-service test")
    changed = Service(name, [sys.executable, str(program), str(log), "changed"], "ps-service test")
    try:
        assert service.status() is ServiceStatus.NOT_REGISTERED
        assert service.register() is True
        wait_until(lambda: len(started(log)) == 1, "the service starts")
        assert service.status() is ServiceStatus.REGISTERED
        assert service.register() is False
        if sys.platform == "linux":
            assert subprocess.run(["systemctl", "--user", "is-enabled", f"{name}.service"], check=False).returncode == 0  # noqa: S603, S607

        crash(started(log)[0])
        wait_until(lambda: len(started(log)) == 2, "the service returns after a crash")

        crash(started(log)[1])
        service.stop()
        time.sleep(RESTART_SECONDS + 3)
        assert is_silent(beat), "a stop also ends the children of the program"
        assert len(started(log)) == 2, "a stop during the restart delay holds"
        assert service.status() is ServiceStatus.REGISTERED

        assert service.register() is False
        wait_until(lambda: len(started(log)) == 3, "register starts a stopped service")
        assert changed.status() is ServiceStatus.OUTDATED
        assert changed.register() is True
        wait_until(lambda: len(started(log)) == 4, "a changed command replaces the running one")
        previous, current = started(log)[-2:]
        assert (folder / f"cleaned-{previous}").is_file(), "the replaced program finished cleanup"

        if sys.platform != "win32":
            entries = [*Path.home().glob(f"Library/LaunchAgents/{name}.plist"), *Path.home().glob(f".config/systemd/user/{name}.service")]
            assert len(entries) == 1
            entries[0].unlink()
            assert changed.status() is ServiceStatus.NOT_REGISTERED
        changed.stop()
        assert (folder / f"cleaned-{current}").is_file(), "the program finished cleanup before stop returned"
        assert is_silent(beat), "replacing and stopping leave no program behind"
    finally:
        changed.unregister()
    assert service.status() is ServiceStatus.NOT_REGISTERED
    assert service.unregister() is False
    if sys.platform != "win32":
        assert not [path for path in (Path.home() / ".config/systemd/user/default.target.wants").glob("*") if path.name.startswith(name)]
