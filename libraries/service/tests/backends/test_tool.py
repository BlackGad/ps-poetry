import sys
from pathlib import Path

import pytest

from ps.service import ServiceError
from ps.service.backends._tool import run_tool


def test_missing_tool_is_a_service_error(tmp_path: Path) -> None:
    assert run_tool([sys.executable, "-c", "raise SystemExit(5)"]) == 5
    with pytest.raises(ServiceError, match="missing-tool"):
        run_tool([str(tmp_path / "missing-tool")])
