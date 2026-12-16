"""Probe MKV files, pick their audio and subtitle tracks by language, run mkvtoolnix."""

import argparse
import json
import re
import shutil
import subprocess
import tomllib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from rich.markup import escape
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn
from rich.table import Table
from rich_argparse import RichHelpFormatter

from _common import console, plain_table, plural, show_panel
from _media_files import fingerprint
from _prompts import Option, ask_text, choose_many, choose_one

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
    channels: int = 0
    # A UID identifies a retained stream within one file, never across episodes.
    uid: int | None = field(default=None, compare=False)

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


MKVMERGE_FLAGS = {AUDIO: "--audio-tracks", SUBTITLES: "--subtitle-tracks"}
MKVMERGE_DROP_FLAGS = {AUDIO: "--no-audio", SUBTITLES: "--no-subtitles"}


@dataclass(frozen=True)
class StripPlan:
    path: Path
    keep: tuple[Track, ...]
    missing: tuple[Selection, ...]
    tracks: tuple[Track, ...] = ()
    original: tuple[int, ...] = ()

    def ids_for(self, kind: str) -> list[int]:
        return [track.track_id for track in self.keep if track.kind == kind]

    @property
    def changes_file(self) -> bool:
        return self.keep != tuple(t for t in self.tracks if t.kind in SELECTABLE_TYPES)

    def retained(self, original: Track) -> Track | None:
        return next((t for t in self.keep if t.track_id == original.track_id), None)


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
                name=properties.get("track_name") or "",
                channels=properties.get("audio_channels", 0),
                uid=properties.get("uid"),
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
        if selectable(track)
        and track.kind == selection.kind
        and track.speaks(selection.language)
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
    show_evidence(scans)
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
    selections = []
    for choice in choose_many(title, options):
        selection = narrowed_by_name(title, choice, scans)
        names = selection.names
        # Names which never occur together can be alternative labels for one stream.
        if (
            names
            and len(names) > 1
            and any(
                names.issubset(t.name for t in matches_for(choice, scan))
                for scan in scans
            )
        ):
            selections.extend(
                replace(choice, names=frozenset([name])) for name in sorted(names)
            )
        else:
            selections.append(selection)
    return selections


def select_tracks(paths: list[Path], mkvmerge: str, title: str) -> list[StripPlan]:
    movies = scan_files(paths)
    if not movies:
        raise MkvError("no .mkv files found")
    originals = {path: fingerprint(path) for path in movies}
    scans = probe_all(movies, mkvmerge)
    report_unreadable(scans)
    readable = [scan for scan in scans if scan.readable]
    if not readable:
        raise MkvError("no readable .mkv files found")
    return [
        replace(plan, original=originals[plan.path])
        for plan in pick_tracks(readable, title)
    ]


def stream_info(track: Track) -> tuple:
    return track.kind, track.language, track.codec, track.channels, track.name


def pick_tracks(readable: list[FileScan], title: str) -> list[StripPlan]:
    union = union_of(readable)
    if not union:
        raise MkvError("no audio or supported subtitle tracks found")
    selections = choose_interactively(title, readable, union)
    if not selections:
        console.print("[warning]nothing selected[/]")
        return []
    chosen: dict[Path, set[Track]] = {scan.path: set() for scan in readable}
    missing: dict[Path, list[Selection]] = {scan.path: [] for scan in readable}
    for selection in selections:
        groups: dict[tuple, list[tuple[FileScan, list[Track]]]] = {}
        for scan in readable:
            if scan.path not in chosen:
                continue
            matches = matches_for(selection, scan)
            picked = [
                t
                for t in matches
                if selection.names is None or t.name in selection.names
            ]
            if picked:
                counts = Counter(t.name for t in picked)
                for name, count in counts.items():
                    same = [t for t in picked if t.name == name]
                    if count > 1:
                        same = choose_many(
                            f"{scan.path}: ambiguous, choose local tracks",
                            [Option(t, (track_description(t),)) for t in same],
                            checked=same,
                            required=True,
                        )
                    chosen[scan.path].update(same)
                continue
            missing[scan.path].append(selection)
            alternatives = matches or [
                t for t in scan.tracks if selectable(t) and t.kind == selection.kind
            ]
            alternatives = [t for t in alternatives if t not in chosen[scan.path]]
            keys = [stream_info(t) for t in alternatives]
            ambiguous = len(set(keys)) != len(keys)
            key = (tuple(sorted(keys)), scan.path if ambiguous else None)
            groups.setdefault(key, []).append((scan, alternatives))
        for members in groups.values():
            scans = [scan for scan, _ in members]
            replacement = pick_replacement(selection, scans, members[0][1])
            for scan, available in members:
                if replacement == "skip":
                    del chosen[scan.path]
                    console.print(f"skip {escape(str(scan.path))}")
                elif isinstance(replacement, Track):
                    local = replacement
                    if len(members) > 1:
                        local = next(
                            t
                            for t in available
                            if stream_info(t) == stream_info(replacement)
                        )
                    chosen[scan.path].add(local)
    return [
        StripPlan(
            scan.path,
            tuple(t for t in scan.tracks if t in chosen[scan.path]),
            tuple(missing[scan.path]),
            scan.tracks,
        )
        for scan in readable
        if scan.path in chosen
    ]


def pick_replacement(
    selection: Selection, scans: list[FileScan], alternatives: list[Track]
) -> Track | str:
    names = ", ".join(sorted(name or "unnamed" for name in selection.names or ()))
    wanted = (
        f"{names} in {selection.kind} {selection.language}"
        if names
        else f"{selection.language} {selection.kind}"
    )
    files = ", ".join(scan.path.name for scan in scans)
    options: list[Option[Track | str]] = [
        Option(track, (track_description(track),)) for track in alternatives
    ]
    options.extend(
        [
            Option("skip", ("skip these files",)),
            Option("none", ("none - drop missing selection",)),
        ]
    )
    return choose_one(
        f"{files}: no {wanted}, pick a replacement", options, default=len(alternatives)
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


def check_segment_size(output: Path) -> None:
    # mkvmerge writes a finite EBML Segment size on a seekable output. Its
    # identification JSON can still list every stream after the file is cut short.
    with output.open("rb") as stream:
        header = stream.read(4096)
    start = header.find(b"\x18\x53\x80\x67")
    offset = start + 4
    if start < 0 or offset >= len(header) or not header[offset]:
        raise MkvError("missing matroska segment")
    width = 9 - header[offset].bit_length()
    end = offset + width
    size = int.from_bytes(header[offset:end], "big") ^ (1 << (7 * width))
    if end + size != output.stat().st_size:
        raise MkvError(f"incomplete matroska segment: {output}")


def verify_streams(plan: StripPlan, output: Path, mkvmerge: str) -> None:
    expected = []
    for original in plan.tracks:
        track = (
            plan.retained(original) if original.kind in SELECTABLE_TYPES else original
        )
        if track:
            expected.append((track.uid, stream_info(track)))
    scan = probe(output, mkvmerge)
    if scan.error or [(t.uid, stream_info(t)) for t in scan.tracks] != expected:
        raise MkvError(f"stream or title verification failed: {plan.path} {scan.error}")
    if plan.changes_file:
        check_segment_size(output)


def strip_command(plan: StripPlan, mkvmerge: str, output: Path) -> list[str]:
    command = [mkvmerge, "-o", str(output)]
    for kind in SELECTABLE_TYPES:
        ids = plan.ids_for(kind)
        if ids:
            command += [MKVMERGE_FLAGS[kind], ",".join(str(i) for i in ids)]
        else:
            command.append(MKVMERGE_DROP_FLAGS[kind])
    for original in plan.tracks:
        kept = plan.retained(original)
        if kept and kept.name != original.name:
            command.extend(["--track-name", f"{kept.track_id}:{kept.name}"])
    command.append(str(plan.path))
    return command


def track_description(track: Track) -> str:
    channels = f" {track.channels}ch" if track.channels else ""
    return f"{track.kind} #{track.track_id} {track.language} {track.format}{channels} {track.label}"


def track_changes(plan: StripPlan) -> list[str]:
    lines = []
    filtered = 0
    for track in plan.tracks:
        if track.kind not in SELECTABLE_TYPES:
            continue
        if not selectable(track):
            filtered += 1
            continue
        kept = plan.retained(track)
        action = "keep" if kept else "remove"
        change = f" → {kept.label}" if kept and kept.name != track.name else ""
        lines.append(f"{action} {track_description(track)}{change}")
    if filtered:
        lines.append(f"remove {plural(filtered, 'filtered subtitle')}")
    if not plan.ids_for(AUDIO) and any(t.kind == AUDIO for t in plan.tracks):
        lines.append("remove all audio")
    if plan.missing:
        lines.append(f"missing: {describe_missing(plan.missing)}")
    return lines


def grouped_plans(plans: Iterable[StripPlan]) -> Iterator[tuple[StripPlan, list[Path]]]:
    groups: dict[tuple, list[StripPlan]] = {}
    for plan in plans:
        groups.setdefault((plan.tracks, plan.keep, plan.missing), []).append(plan)
    for members in groups.values():
        yield members[0], [p.path for p in members]


def build_plan_table(plans: list[StripPlan]) -> Table:
    table = plain_table()
    for first, paths in grouped_plans(plans):
        table.add_row(
            escape(", ".join(map(str, paths))),
            escape("\n".join(track_changes(first))),
            "replace originals" if first.changes_file else "nothing to strip",
        )
    return table


def show_evidence(scans: list[FileScan]) -> None:
    layouts: dict[tuple[Track, ...], list[Path]] = {}
    for scan in scans:
        layout = tuple(t for t in scan.tracks if selectable(t))
        layouts.setdefault(layout, []).append(scan.path)
    for layout, paths in layouts.items():
        console.print(escape(f"{paths[0]} · {plural(len(paths), 'file')}"))
        for track in layout:
            console.print(escape(track_description(track)))


def source_clues(folder: Path) -> str:
    path = folder / ".source"
    if path.is_symlink() or not path.is_file():
        return ""
    try:
        torrent = tomllib.loads(path.read_text(encoding="utf-8")).get("torrent")
    except (OSError, ValueError):
        return ""
    if not isinstance(torrent, dict):
        return ""
    text = " ".join(
        str(torrent[k]) for k in ("name", "comment") if isinstance(torrent.get(k), str)
    )
    return re.sub(r"(?i)(?:magnet:|[a-z]+://|www\.)\S+", "", text).strip()


def show_clues(folders: Iterable[Path]) -> None:
    for folder in dict.fromkeys(folders):
        if clue := source_clues(folder):
            console.print(escape(f"source clue · {folder} · {clue}"))


def credit_problem(name: str) -> str | None:
    return "a name can't contain '/'" if "/" in name or "\0" in name else None


def edit_credits(plans: list[StripPlan]) -> list[StripPlan]:
    show_clues(p.path.parent for p in plans)
    groups: dict[tuple, list[tuple[Path, Track]]] = {}
    for plan in plans:
        layout = tuple(t for t in plan.tracks if t.kind in SELECTABLE_TYPES)
        counts = Counter((t.kind, t.language, t.name) for t in layout)
        for original in layout:
            if kept := plan.retained(original):
                ambiguous = counts[original.kind, original.language, original.name] > 1
                key = (layout, original, kept.name, plan.path if ambiguous else None)
                groups.setdefault(key, []).append((plan.path, kept))
    if not groups:
        return plans
    options = []
    for members in groups.values():
        path, track = members[0]
        options.append(
            Option(
                members,
                (track_description(track), str(path)),
                plural(len(members), "file"),
            )
        )
    edits: dict[tuple[Path, int], str] = {}
    for members in choose_many("rename which tracks", options):
        example = members[0][1]
        console.print(escape(", ".join(str(path) for path, _ in members)))
        name = ask_text(
            f"new name for {track_description(example)}",
            example.name,
            check=credit_problem,
            required=False,
        )
        for path, track in members:
            edits[path, track.track_id] = name
    return [
        replace(
            plan,
            keep=tuple(
                replace(t, name=edits.get((plan.path, t.track_id), t.name))
                for t in plan.keep
            ),
        )
        for plan in plans
    ]
