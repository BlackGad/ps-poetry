import sys
from pathlib import Path

import pytest

from ps.service import ServiceError
from ps.service._tool import remove_file, replace_file, run_tool


def test_missing_tool_is_a_service_error(tmp_path: Path) -> None:
    assert run_tool([sys.executable, "-c", "raise SystemExit(5)"]) == 5
    with pytest.raises(ServiceError, match="missing-tool"):
        run_tool([str(tmp_path / "missing-tool")])


def test_file_errors_are_service_errors_and_leave_no_temporary_file(tmp_path: Path) -> None:
    folder = tmp_path / "entry"
    folder.mkdir()
    neighbour = tmp_path / "entry.tmp"
    neighbour.touch()
    with pytest.raises(ServiceError, match="Cannot write"):
        replace_file(folder, b"new")
    with pytest.raises(ServiceError, match="Cannot remove"):
        remove_file(folder)
    assert sorted(tmp_path.iterdir()) == [folder, neighbour]
