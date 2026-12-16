"""Shared repo paths, directory locks and atomic writes for dotfiles commands."""

import argparse
import fcntl
import os
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path


def add_dotfiles_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--dotfiles",
        type=Path,
        default=Path(
            os.environ.get("DOTFILES_PATH", Path(__file__).resolve().parents[1])
        ),
        help="dotfiles repo root, defaults to DOTFILES_PATH or the parent of this script",
    )


@contextmanager
def locked_directory(
    path: Path, *, shared: bool = False
) -> Generator[None, None, None]:
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        yield
    finally:
        os.close(directory)


def write_atomically(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(content)
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
