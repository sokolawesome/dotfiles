"""Verify file identity and protect originals during grouped file operations."""

import os
from collections.abc import Generator, Iterable
from contextlib import contextmanager, suppress
from pathlib import Path
from stat import S_ISLNK, S_ISREG
from tempfile import mkdtemp

from rich.markup import escape

from _common import console


def fingerprint(path: Path, *, allow_link: bool = False) -> tuple[int, ...]:
    stat = path.lstat()
    if not S_ISREG(stat.st_mode) and not (allow_link and S_ISLNK(stat.st_mode)):
        raise ValueError(f"missing or linked file: {path}")
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def sync_path(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def preserve_files(paths: Iterable[Path]) -> Generator[None, None, None]:
    """Keep temporary hard links until every original name has been removed."""
    backups: dict[Path, Path] = {}
    folders: dict[Path, Path] = {}
    committed = False
    try:
        for source in paths:
            parent = source.parent
            if parent not in folders:
                folders[parent] = Path(mkdtemp(dir=parent, prefix=".recovery-"))
            backup = folders[parent] / source.name
            os.link(source, backup, follow_symlinks=False)
            backups[source] = backup
        yield
        committed = True
    finally:
        for source, backup in backups.items():
            if not committed:
                if not source.exists(follow_symlinks=False):
                    with suppress(OSError):
                        os.link(backup, source, follow_symlinks=False)
                if not source.exists(follow_symlinks=False) or not os.path.samestat(
                    source.lstat(), backup.lstat()
                ):
                    console.print(escape(f"original preserved at {backup}"))
                    continue
            backup.unlink()
        for folder in folders.values():
            with suppress(OSError):
                folder.rmdir()


@contextmanager
def publish_files(
    staged: dict[Path, tuple[Path, tuple[int, ...]]], originals: Iterable[Path] = ()
) -> Generator[None, None, None]:
    """Link verified files into one directory without replacing existing names."""
    published = []
    try:
        for target, (path, _) in staged.items():
            os.link(path, target)
            published.append(target)
        sync_path(published[0].parent)
        for target, (_, expected) in staged.items():
            if fingerprint(target) != expected:
                raise ValueError(f"published file changed: {target}")
        yield
    except BaseException:
        # Keep verified copies if restoring a removed source failed.
        if all(path.exists() for path in originals):
            for target in published:
                with suppress(FileNotFoundError):
                    info = target.lstat()
                    if (info.st_dev, info.st_ino) == staged[target][1][:2]:
                        target.unlink()
        raise
