"""Stage one video and its companions on the library drive before removing sources."""

import os
import shutil
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from rich.markup import escape

from _common import console
from _library import (
    SEASON_FOLDER,
    check_no_twin,
    check_season_target,
    existing_seasons,
    pad_season,
    show_folder_at,
)
from _media_files import fingerprint, preserve_files, publish_files, sync_path
from _mkv import (
    StripPlan,
    run_with_progress,
    strip_command,
    verify_streams,
)


@dataclass(frozen=True)
class Library:
    label: str
    mode: str
    root: Path
    mount: Path

    def check(self) -> None:
        if not self.mount.is_mount():
            raise ValueError(f"drive is not mounted: {self.mount}")
        if not self.root.is_relative_to(self.mount) or self.root.resolve() != self.root:
            raise ValueError(
                f"library must be on {self.mount} without linked folders: {self.root}"
            )
        if not self.root.is_dir() or not os.access(self.root, os.W_OK | os.X_OK):
            raise ValueError(f"missing or unwritable library: {self.root}")
        if self.root.stat().st_dev != self.mount.stat().st_dev:
            raise ValueError(f"library is on a different drive: {self.root}")


@dataclass(frozen=True)
class Move:
    source: Path
    target: Path
    original: tuple[int, ...]
    tracks: StripPlan | None = None

    def check_source(self) -> None:
        if not self.original[2]:
            raise ValueError(f"empty source: {self.source}")
        if (
            self.source.resolve() != self.source
            or fingerprint(self.source) != self.original
        ):
            raise ValueError(f"source changed: {self.source}")


@dataclass(frozen=True)
class Batch:
    library: Library
    directories: tuple[Path, ...]
    groups: list[list[Move]]

    def check(self, groups: Iterable[list[Move]]) -> None:
        self.library.check()
        parent = self.library.root
        for folder in self.directories:
            if (
                folder.parent != parent
                or folder.is_symlink()
                or (folder.exists() and not folder.is_dir())
            ):
                raise ValueError(f"invalid destination: {folder}")
            if folder.exists() and (
                folder.stat().st_dev != parent.stat().st_dev
                or not os.access(folder, os.W_OK | os.X_OK)
            ):
                raise ValueError(f"unavailable destination: {folder}")
            parent = folder
        title = self.directories[0]
        if show := show_folder_at(title):
            check_no_twin(self.library.root, show.name, show.year, show.tvdb_id)
        if len(self.directories) > 1 and (
            match := SEASON_FOLDER.fullmatch(parent.name)
        ):
            check_season_target(
                existing_seasons(title),
                pad_season(int(match["number"])),
                match["id"],
                parent,
            )
        sources = set()
        targets = set()
        for group in groups:
            for move in group:
                move.check_source()
                if (
                    move.source.is_relative_to(self.library.root)
                    or move.source in sources
                ):
                    raise ValueError(f"overlapping source: {move.source}")
                if move.target.parent != parent or move.target in targets:
                    raise ValueError(f"duplicate or invalid target: {move.target}")
                if move.target.exists(follow_symlinks=False):
                    raise FileExistsError(f"already exists: {move.target}")
                sources.add(move.source)
                targets.add(move.target)


def same_bytes(source: Path, target: Path) -> bool:
    with source.open("rb") as left, target.open("rb") as right:
        while chunk := left.read(1024**2):
            if chunk != right.read(len(chunk)):
                return False
        return not right.read(1)


def verify(move: Move, path: Path, mkvmerge: str) -> None:
    fingerprint(path)
    plan = move.tracks
    if (not plan or not plan.changes_file) and not same_bytes(move.source, path):
        raise ValueError(f"copy verification failed: {move.source}")
    if plan:
        verify_streams(plan, path, mkvmerge)


def move_group(batch: Batch, group: list[Move], mkvmerge: str) -> None:
    destination = batch.directories[-1]
    with TemporaryDirectory(prefix=".preparing-", dir=destination) as temporary:
        staged: dict[Path, tuple[Path, tuple[int, ...]]] = {}
        # Stage companions first and publish the video last for the library scanner.
        for index, move in enumerate(reversed(group)):
            path = Path(temporary) / f"{index}.part"
            if move.tracks and move.tracks.changes_file:
                error = run_with_progress(strip_command(move.tracks, mkvmerge, path))
                if error:
                    raise ValueError(error)
            else:
                shutil.copyfile(move.source, path)
            sync_path(path)
            verify(move, path, mkvmerge)
            staged[move.target] = path, fingerprint(path)
        batch.check([group])
        sources = [move.source for move in group]
        with (
            publish_files(staged, sources),
            preserve_files(sources),
        ):
            for move in group:
                move.check_source()
                move.source.unlink()


def apply(batch: Batch, mkvmerge: str) -> None:
    batch.check(batch.groups)
    created = []
    try:
        for folder in batch.directories:
            if not folder.is_dir():
                folder.mkdir()
                created.append(folder)
                sync_path(folder.parent)
        for group in batch.groups:
            batch.check([group])
            move_group(batch, group, mkvmerge)
            for move in group:
                console.print(escape(f"completed {move.target}"))
    except BaseException:
        for folder in reversed(created):
            with suppress(OSError):
                folder.rmdir()
        for group in batch.groups:
            for move in group:
                if move.source.exists():
                    console.print(escape(f"remaining {move.source}"))
        raise
