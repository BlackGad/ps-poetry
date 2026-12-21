from pathlib import Path

import pytest

from ps.service import ServiceError
from ps.service.backends._entry_file import remove_file, replace_file, replace_link


def test_file_errors_are_service_errors_and_leave_no_temporary_file(tmp_path: Path) -> None:
    folder = tmp_path / "entry"
    folder.mkdir()
    neighbour = tmp_path / "entry.tmp"
    neighbour.touch()
    with pytest.raises(ServiceError, match="Cannot write"):
        replace_file(folder, b"new")
    with pytest.raises(ServiceError, match="Cannot remove"):
        remove_file(folder)
    with pytest.raises(ServiceError, match="Cannot remove"):
        replace_link(folder, neighbour)
    assert sorted(tmp_path.iterdir()) == [folder, neighbour]
