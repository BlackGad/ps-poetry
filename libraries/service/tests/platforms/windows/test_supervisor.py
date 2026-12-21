import subprocess
from unittest.mock import MagicMock

import pytest
import win32event
import win32process

from ps.service.platforms.windows import _supervisor


@pytest.mark.parametrize(
    ("exit_codes", "run_seconds", "stop_during_delay", "result", "delays"),
    [
        ([0], 1, False, 0, 0),
        ([1, 15, 0], 1, False, 0, 2),
        ([1, 1, 1, 1, 1], 1, False, 1, 4),
        ([1, 1, 1, 1, 1, 1, 0], 60, False, 0, 6),
        ([1], 1, True, 0, 1),
    ],
)
def test_restarts_crashes_until_clean_exit_limit_or_stop(
    monkeypatch: pytest.MonkeyPatch, exit_codes: list[int], run_seconds: int, stop_during_delay: bool, result: int, delays: int
) -> None:
    now = 0
    codes = iter(exit_codes)
    waits: list[int] = []

    def wait_for_exit(*_: object) -> int:
        nonlocal now
        now += run_seconds
        return win32event.WAIT_OBJECT_0 + 1

    def wait_for_stop(_: int, milliseconds: int) -> int:
        if milliseconds:
            waits.append(milliseconds)
            if stop_during_delay:
                return win32event.WAIT_OBJECT_0
        return win32event.WAIT_TIMEOUT

    create = MagicMock(return_value=(MagicMock(), MagicMock(), 2, 3))
    monkeypatch.setattr(win32process, "CreateProcess", create)
    monkeypatch.setattr(win32process, "GetExitCodeProcess", lambda _: next(codes))
    monkeypatch.setattr(win32event, "WaitForMultipleObjects", wait_for_exit)
    monkeypatch.setattr(win32event, "WaitForSingleObject", wait_for_stop)
    monkeypatch.setattr(_supervisor, "monotonic", lambda: now)
    assert _supervisor.Supervisor(["app", "two words"]).run(1) == result
    assert waits == [2000] * delays
    assert create.call_count == len(exit_codes)
    assert create.call_args.args[1] == subprocess.list2cmdline(["app", "two words"])
    assert create.call_args.args[5] == win32process.CREATE_NO_WINDOW | win32process.CREATE_NEW_PROCESS_GROUP
