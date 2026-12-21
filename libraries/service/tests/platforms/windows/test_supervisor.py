import subprocess

import pytest
from win32process import CREATE_NO_WINDOW

from ps.service.platforms.windows import _supervisor


@pytest.mark.parametrize(
    ("exit_codes", "run_seconds", "result", "restarts"),
    [
        ([0], 1, 0, 0),
        ([1, 15, 0], 1, 0, 2),
        ([1, 1, 1, 1, 1], 1, 1, 4),
        ([1, 1, 1, 1, 1, 1, 0], 60, 0, 6),
    ],
)
def test_restarts_crashes_until_clean_exit_or_limit(
    monkeypatch: pytest.MonkeyPatch, exit_codes: list[int], run_seconds: int, result: int, restarts: int
) -> None:
    now = 0
    codes = iter(exit_codes)
    delays: list[float] = []

    def run(args: list[str], **options: object) -> subprocess.CompletedProcess[str]:
        nonlocal now
        assert args == ["app"]
        assert options["creationflags"] == CREATE_NO_WINDOW
        now += run_seconds
        return subprocess.CompletedProcess(args, next(codes))

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(_supervisor, "monotonic", lambda: now)
    monkeypatch.setattr(_supervisor, "sleep", delays.append)
    assert _supervisor.Supervisor(["app"]).run() == result
    assert delays == [2] * restarts
