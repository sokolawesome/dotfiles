"""Probe MKV files, pick their audio and subtitle tracks by language, run mkvtoolnix."""

import argparse
import json
import re
import shutil
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from rich.markup import escape
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn
from rich.table import Table
from rich_argparse import RichHelpFormatter

from _common import console, plain_table, plural, show_panel
from _prompts import Option, choose_many

MKV_SUFFIX = ".mkv"
PROGRESS_LINE = re.compile(r"Progress:\s*(\d+)%")
AUDIO = "audio"
SUBTITLES = "subtitles"
SELECTABLE_TYPES = (AUDIO, SUBTITLES)
TOOL_WARNING = 1
MEBIBYTE = 1024**2
GIBIBYTE = 1024**3
SUPPORTED_SUBTITLE_LANGUAGES = (
    "en",
    "eng",
    "ja",
    "jpn",
    "ru",
    "rus",
    "es",
    "spa",
)
EXTENSIONS = (
    ("A_AAC", "aac"),
    ("A_AC3", "ac3"),
    ("A_EAC3", "eac3"),
    ("A_DTS", "dts"),
    ("A_FLAC", "flac"),
    ("A_MPEG/L2", "mp2"),
    ("A_MPEG/L3", "mp3"),
    ("A_OPUS", "opus"),
    ("A_VORBIS", "ogg"),
    ("A_PCM", "wav"),
    ("A_TRUEHD", "thd"),
    ("A_MLP", "mlp"),
    ("A_ALAC", "caf"),
    ("A_TTA1", "tta"),
    ("A_WAVPACK4", "wv"),
    ("S_TEXT/UTF8", "srt"),
    ("S_TEXT/ASCII", "srt"),
    ("S_TEXT/ASS", "ass"),
    ("S_ASS", "ass"),
    ("S_TEXT/SSA", "ssa"),
    ("S_SSA", "ssa"),
    ("S_TEXT/WEBVTT", "vtt"),
    ("S_TEXT/USF", "usf"),
    ("S_HDMV/PGS", "sup"),
    ("S_HDMV/TEXTST", "textst"),
    ("S_VOBSUB", "sub"),
    ("S_KATE", "ogg"),
)
FALLBACK_EXTENSION = "bin"
FORMAT_NAMES = {
    "sup": "pgs",
    "sub": "vobsub",
    "thd": "truehd",
    "caf": "alac",
    "wav": "pcm",
}


def extension_for(codec: str) -> str:
    for prefix, extension in EXTENSIONS:
        if codec.startswith(prefix):
            return extension
    return FALLBACK_EXTENSION


class MkvError(Exception):
    pass


@dataclass(frozen=True)
class Track:
    kind: str
    track_id: int
    language: str
    alias: str
    name: str
    codec: str

    @property
    def label(self) -> str:
        return self.name or "unnamed"

    @property
    def extension(self) -> str:
        return extension_for(self.codec)

    @property
    def format(self) -> str:
        return FORMAT_NAMES.get(self.extension, self.extension)

    def speaks(self, wanted: str) -> bool:
        return wanted in (self.language, self.alias)


@dataclass(frozen=True)
class FileScan:
    path: Path
    tracks: tuple[Track, ...]
    error: str = ""

    @property
    def readable(self) -> bool:
        return not self.error


@dataclass(frozen=True)
class Selection:
    kind: str
    language: str
    names: frozenset[str] | None = None


@dataclass(frozen=True)
class TrackPicks:
    scan: FileScan
    tracks: tuple[Track, ...]
    missing: tuple[Selection, ...]


def mkv_parser(prog: str, description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog,
        formatter_class=RichHelpFormatter,
        description=description,
        epilog="pass mkv files or directories to scan, defaults to the current directory",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        default=[Path(".")],
        help="mkv files or directories to scan",
    )
    return parser


def find_tool(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise MkvError(
            f"{name} not found, install with 'sudo pacman -S mkvtoolnix-cli'"
        )
    return found


def language_of(properties: dict) -> tuple[str, str]:
    ietf = (properties.get("language_ietf") or "").strip()
    full = (properties.get("language") or "").strip()
    return (full or ietf or "und").lower(), (ietf or full or "und").lower()


def parse_tracks(payload: str) -> tuple[Track, ...]:
    document = json.loads(payload)
    errors = document.get("errors") or []
    if errors:
        raise ValueError(errors[0].strip())
    if not document.get("container", {}).get("recognized"):
        raise ValueError("not a recognized media file")
    tracks = []
    for entry in document.get("tracks", []):
        properties = entry.get("properties", {})
        language, alias = language_of(properties)
        tracks.append(
            Track(
                kind=entry.get("type", ""),
                track_id=int(entry.get("id", -1)),
                language=language,
                alias=alias,
                name=(properties.get("track_name") or "").replace("|", "/"),
                codec=properties.get("codec_id", ""),
            )
        )
    return tuple(tracks)


def probe(path: Path, mkvmerge: str) -> FileScan:
    finished = subprocess.run(
        [mkvmerge, "-J", str(path)], capture_output=True, text=True, check=False
    )
    try:
        return FileScan(path, parse_tracks(finished.stdout))
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        return FileScan(
            path, (), str(error) or f"mkvmerge exited {finished.returncode}"
        )


def probe_all(paths: list[Path], mkvmerge: str) -> list[FileScan]:
    scans = []
    with console.status("probing") as status:
        for index, path in enumerate(paths, start=1):
            status.update(f"probing {index}/{len(paths)} [dim]{escape(path.name)}[/]")
            scans.append(probe(path, mkvmerge))
    return scans


def is_mkv(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() == MKV_SUFFIX


def scan_files(paths: list[Path]) -> list[Path]:
    found: dict[Path, None] = {}
    for path in paths:
        if path.is_dir():
            found.update(dict.fromkeys(p for p in sorted(path.iterdir()) if is_mkv(p)))
        elif is_mkv(path):
            found[path] = None
        elif path.exists():
            raise MkvError(f"not an mkv file or directory: {path}")
        else:
            raise MkvError(f"no such file or directory: {path}")
    return list(found)


def supported_subtitle(track: Track) -> bool:
    return (
        track.language in SUPPORTED_SUBTITLE_LANGUAGES
        or track.alias in SUPPORTED_SUBTITLE_LANGUAGES
    )


def selectable(track: Track) -> bool:
    if track.kind == AUDIO:
        return True
    return track.kind == SUBTITLES and supported_subtitle(track)


def union_of(scans: list[FileScan]) -> list[Selection]:
    keys: dict[tuple[str, str], None] = {}
    for scan in scans:
        for track in scan.tracks:
            if selectable(track):
                keys.setdefault((track.kind, track.language), None)
    return [Selection(*key) for key in keys]


def matches_for(selection: Selection, scan: FileScan) -> list[Track]:
    return [
        track
        for track in scan.tracks
        if track.kind == selection.kind and track.speaks(selection.language)
    ]


def presence_of(selection: Selection, scans: list[FileScan]) -> int:
    return sum(1 for scan in scans if matches_for(selection, scan))


def files_per_name(selection: Selection, scans: list[FileScan]) -> Counter[str]:
    return Counter(
        name
        for scan in scans
        for name in dict.fromkeys(track.name for track in matches_for(selection, scan))
    )


def formats_of(name: str, selection: Selection, scans: list[FileScan]) -> str:
    return "/".join(
        dict.fromkeys(
            track.format
            for scan in scans
            for track in matches_for(selection, scan)
            if track.name == name
        )
    )


def labels_for(selection: Selection, scans: list[FileScan]) -> list[str]:
    return [
        f"{name or 'unnamed'} ({formats_of(name, selection, scans)})"
        for name in files_per_name(selection, scans)
    ]


def narrowed_by_name(
    title: str, selection: Selection, scans: list[FileScan]
) -> Selection:
    counts = files_per_name(selection, scans)
    if len(counts) < 2:
        return selection
    options = [
        Option(
            name,
            (name or "unnamed", formats_of(name, selection, scans)),
            plural(count, "file"),
        )
        for name, count in counts.items()
    ]
    names = choose_many(
        f"{title}: {selection.kind} {selection.language}",
        options,
        required=True,
    )
    return replace(selection, names=frozenset(names))


def choose_interactively(
    title: str, scans: list[FileScan], union: list[Selection]
) -> list[Selection]:
    options = [
        Option(
            selection,
            (
                selection.kind,
                selection.language,
                ", ".join(labels_for(selection, scans)),
            ),
            plural(presence_of(selection, scans), "file"),
        )
        for selection in union
    ]
    return [
        narrowed_by_name(title, selection, scans)
        for selection in choose_many(title, options)
    ]


def select_tracks(paths: list[Path], mkvmerge: str, title: str) -> list[TrackPicks]:
    movies = scan_files(paths)
    if not movies:
        raise MkvError("no .mkv files found")
    scans = probe_all(movies, mkvmerge)
    report_unreadable(scans)
    readable = [scan for scan in scans if scan.readable]
    if not readable:
        raise MkvError("no readable .mkv files found")
    union = union_of(readable)
    if not union:
        raise MkvError("no audio or supported subtitle tracks found")
    selections = choose_interactively(title, readable, union)
    if not selections:
        console.print("[warning]nothing selected[/]")
        return []
    return [resolve_picks(selections, scan) for scan in readable]


def resolve_picks(selections: list[Selection], scan: FileScan) -> TrackPicks:
    chosen: dict[int, Track] = {}
    missing = []
    for selection in selections:
        matches = matches_for(selection, scan)
        picked = [
            track
            for track in matches
            if selection.names is None or track.name in selection.names
        ]
        if not picked:
            missing.append(selection)
            if matches:
                picked = pick_other_name(selection, scan, matches)
            else:
                picked = pick_from_available(selection, scan)
        for track in picked:
            chosen[track.track_id] = track
    return TrackPicks(scan, tuple(chosen.values()), tuple(missing))


def pick_other_name(
    selection: Selection, scan: FileScan, matches: list[Track]
) -> list[Track]:
    names = ", ".join(sorted(name or "unnamed" for name in selection.names or ()))
    options = [Option(track, (track.label, track.format)) for track in matches]
    return choose_many(
        f"{scan.path.name}: no {names} in {selection.kind} {selection.language}, "
        "pick a replacement",
        options,
        border="failure",
    )


def pick_from_available(selection: Selection, scan: FileScan) -> list[Track]:
    available = [track for track in scan.tracks if track.kind == selection.kind]
    if not available:
        return []
    options = [
        Option(track, (track.language, track.label, track.format))
        for track in available
    ]
    return choose_many(
        f"{scan.path.name}: no {selection.language} {selection.kind}, pick a replacement",
        options,
        border="failure",
    )


def line_buffered(command: list[str]) -> list[str]:
    if shutil.which("stdbuf"):
        return ["stdbuf", "-oL", *command]
    return command


def read_progress(stream: Iterable[str], report: Callable[[int], object]) -> list[str]:
    messages = []
    for line in stream:
        for chunk in line.replace("\r", "\n").split("\n"):
            match = PROGRESS_LINE.search(chunk)
            if match:
                report(int(match.group(1)))
            elif chunk.strip():
                messages.append(chunk.strip())
    return messages


def failure_reason(messages: list[str], code: int, program: str) -> str:
    errors = [message for message in messages if message.startswith("Error")]
    if errors:
        return errors[0]
    if messages:
        return messages[-1]
    return f"{program} exited {code}"


def run_with_progress(
    command: list[str], report: Callable[[int], object] | None = None
) -> str:
    process = subprocess.Popen(
        line_buffered(command),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    with process:
        try:
            messages = read_progress(
                process.stdout or [], report or (lambda percent: None)
            )
            code = process.wait()
        except BaseException:
            process.kill()
            process.wait()
            raise
    if code < 0:
        return f"{Path(command[0]).name} killed by signal {-code}"
    if code > TOOL_WARNING:
        return failure_reason(messages, code, Path(command[0]).name)
    return ""


def progress_bars() -> Progress:
    return Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(complete_style="success", style="dim", finished_style="success"),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    )


class HasPath(Protocol):
    @property
    def path(self) -> Path: ...


def files_with_progress[T: HasPath](
    plans: list[T], action: str
) -> Iterator[tuple[T, Callable[[int], None]]]:
    with progress_bars() as progress:
        total = len(plans)
        overall = progress.add_task(action, total=total) if total > 1 else None
        for index, plan in enumerate(plans):
            if overall is not None:
                progress.update(overall, description=f"{index}/{total}")
            task = progress.add_task(escape(plan.path.name), total=100)
            yield (
                plan,
                lambda percent, task=task: progress.update(task, completed=percent),
            )
            progress.remove_task(task)
            if overall is not None:
                progress.advance(overall)


def size_of(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def format_size(value: int) -> str:
    if value < 0:
        return f"-{format_size(-value)}"
    if value >= GIBIBYTE:
        return f"{value / GIBIBYTE:.2f} GiB"
    if value >= MEBIBYTE:
        return f"{value / MEBIBYTE:.2f} MiB"
    return f"{value} B"


def describe_missing(selections: Iterable[Selection]) -> str:
    return ", ".join(f"{s.kind[:3]} {s.language}" for s in selections)


def build_problem_table(scans: list[FileScan]) -> Table:
    table = plain_table()
    table.add_column(overflow="ellipsis")
    table.add_column(overflow="fold")
    for scan in scans:
        if scan.error:
            table.add_row(escape(scan.path.name), f"[failure]{escape(scan.error)}[/]")
    return table


def report_unreadable(scans: list[FileScan]) -> None:
    if any(not scan.readable for scan in scans):
        show_panel(build_problem_table(scans), "unreadable", "failure")
