import os
import sys
import time
from pathlib import Path
from typing import Callable
from uuid import uuid4

import psutil
import pytest

from ps.service import Service, ServiceStatus

PROGRAM = """
import os, sys, time
from pathlib import Path
with Path(sys.argv[1]).open("a", encoding="utf-8") as log:
    log.write(f"{os.getpid()}\\n")
time.sleep(600)
"""
RESTART_SECONDS = 10 if sys.platform == "darwin" else 2


def wait_until(condition: Callable[[], bool], message: str) -> None:
    deadline = time.monotonic() + 45
    while not condition():
        assert time.monotonic() < deadline, message
        time.sleep(0.1)


def started(log: Path) -> list[int]:
    return [int(line) for line in log.read_text(encoding="utf-8").split()] if log.exists() else []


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

        psutil.Process(started(log)[0]).kill()
        wait_until(lambda: len(started(log)) == 2, "the service returns after a crash")

        psutil.Process(started(log)[1]).kill()
        service.stop()
        time.sleep(RESTART_SECONDS + 3)
        assert len(started(log)) == 2, "a stop during the restart delay holds"
        assert service.status() is ServiceStatus.REGISTERED

        assert service.register() is False
        wait_until(lambda: len(started(log)) == 3, "register starts a stopped service")
        assert changed.status() is ServiceStatus.OUTDATED
        assert changed.register() is True
        wait_until(lambda: len(started(log)) == 4, "a changed command replaces the running one")
        assert not psutil.pid_exists(started(log)[2])

        changed.stop()
        assert not psutil.pid_exists(started(log)[3])
    finally:
        service.unregister()
    assert service.status() is ServiceStatus.NOT_REGISTERED
    assert service.unregister() is False
