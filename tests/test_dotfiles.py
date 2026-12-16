import fcntl
import os
from pathlib import Path

import pytest

from _dotfiles import locked_directory, write_atomically


def test_failed_replace_preserves_previous_contents_and_cleans_up(
    tmp_path, monkeypatch
):
    target = tmp_path / "state"
    target.write_text("old")

    def disk_full(source, destination):
        assert Path(source).read_text() == "new"
        assert destination == target
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", disk_full)

    with pytest.raises(OSError, match="disk full"):
        write_atomically(target, "new")

    assert target.read_text() == "old"
    assert list(tmp_path.iterdir()) == [target]


def test_replacing_a_file_leaves_its_other_links_alone(tmp_path):
    target = tmp_path / "state"
    target.write_text("old")
    original = tmp_path / "original"
    original.hardlink_to(target)

    write_atomically(target, "new")

    assert target.read_text() == "new"
    assert original.read_text() == "old"


@pytest.mark.parametrize("shared", [True, False])
def test_directory_lock_blocks_writers_and_releases_after_failure(tmp_path, shared):
    other = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)

    try:
        with (
            pytest.raises(RuntimeError, match="aborted"),
            locked_directory(tmp_path, shared=shared),
        ):
            if shared:
                fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
                fcntl.flock(other, fcntl.LOCK_UN)
            with pytest.raises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            raise RuntimeError("aborted")

        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(other)
