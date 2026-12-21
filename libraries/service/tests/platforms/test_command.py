import sys
from pathlib import Path

import pytest

from ps.service import ServiceError
from ps.service.platforms._command import Command


def test_command_returns_exit_code_and_reports_unavailable_tools(tmp_path: Path) -> None:
    assert Command("my-app", "Python", sys.executable).run("-c", "raise SystemExit(5)") == 5
    with pytest.raises(ServiceError, match="missing-tool"):
        Command("my-app", "test manager", str(tmp_path / "missing-tool")).run()
