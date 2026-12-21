from pathlib import Path

import pytest

from ps.service import ServiceError
from ps.service.platforms._entry_file import EntryFile


def test_replace_leaves_only_the_entry(tmp_path: Path) -> None:
    entry = EntryFile(tmp_path / "folder" / "entry")
    assert entry.read() is None
    entry.replace(b"old")
    entry.replace(b"new")
    assert entry.read() == b"new"
    assert list(entry.path.parent.iterdir()) == [entry.path]


def test_file_errors_are_service_errors_and_leave_no_temporary_file(tmp_path: Path) -> None:
    folder = tmp_path / "entry"
    folder.mkdir()
    neighbour = tmp_path / "entry.tmp"
    neighbour.touch()
    with pytest.raises(ServiceError, match="Cannot read"):
        EntryFile(folder).read()
    with pytest.raises(ServiceError, match="Cannot write"):
        EntryFile(folder).replace(b"new")
    with pytest.raises(ServiceError, match="Cannot remove"):
        EntryFile(folder).remove()
    assert sorted(tmp_path.iterdir()) == [folder, neighbour]
