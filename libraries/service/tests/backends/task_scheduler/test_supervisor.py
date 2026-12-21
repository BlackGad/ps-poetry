import subprocess
from unittest.mock import MagicMock

import pytest

from ps.service.backends.task_scheduler import _supervisor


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
    sleep = MagicMock()

    def run(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        nonlocal now
        now += run_seconds
        return subprocess.CompletedProcess(args, next(codes))

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(_supervisor, "monotonic", lambda: now)
    monkeypatch.setattr(_supervisor, "sleep", sleep)
    assert _supervisor.supervise(["app"]) == result
    assert sleep.call_count == restarts
