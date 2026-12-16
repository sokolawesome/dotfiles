"""Match external tracks to selected videos and keep VobSub pairs together."""

import re
from dataclasses import dataclass, replace
from pathlib import Path

from rich.markup import escape

from _common import console, plural
from _episodes import (
    AUDIO_SUFFIXES,
    TrackGroup,
    ask_tags,
    match_number,
    split_track_stem,
)
from _mkv import AUDIO, SUBTITLES, credit_problem, show_clues
from _prompts import Option, ask_text, choose_many, choose_one
from _renaming import track_sets


@dataclass(frozen=True)
class Companion:
    files: tuple[Path, ...]
    video: Path
    tags: str


def matching_video(path: Path, videos: dict[Path, str], season: str) -> Path | None:
    stem, _ = split_track_stem(path.stem)
    stem = stem.casefold()
    exact = [v for v in videos if v.stem.casefold() == stem]
    if len(exact) == 1:
        return exact[0]
    if not season or not re.fullmatch(
        r"(?:s[0-9]+\.?e|[0-9]+x|ep(?:isode)?[ .]?)?[0-9]+", stem
    ):
        return None
    if (parsed := match_number(path.name)) and parsed[0] in (None, season):
        matches = [
            v
            for v in videos
            if (number := match_number(v.name)) and number[1] == parsed[1]
        ]
        if len(matches) == 1:
            return matches[0]
    return None


def assign(path: Path, videos: dict[Path, str]) -> Path:
    return choose_one(
        f"assign {path.name} to",
        [Option(p, (p.name, stem)) for p, stem in videos.items()],
    )


def companions(
    paths: list[Path],
    videos: dict[Path, str],
    season: str,
    root: Path,
    previous: list[Companion] | None = None,
) -> list[Companion]:
    if not paths:
        return []
    existing = {c.files: c for c in previous or [] if c.video in videos}
    matches = {
        files: existing[files].video
        if files in existing
        else matching_video(files[0], videos, season)
        for files in track_sets(paths)
    }
    options = [
        Option(
            files,
            (
                ", ".join(str(p.relative_to(root)) for p in files),
                "→",
                videos[v] if v else "unmatched",
            ),
        )
        for files, v in matches.items()
    ]
    selected = choose_many(
        "external tracks, select unmatched files to assign manually",
        options,
        checked=list(existing)
        if previous is not None
        else [files for files, v in matches.items() if v],
    )
    tags: dict[TrackGroup, str] = {}
    result = []
    for files in selected:
        if files in existing:
            result.append(existing[files])
            continue
        path = files[0]
        video = matches[files] or assign(path, videos)
        _, label = split_track_stem(path.stem)
        if not label:
            group = TrackGroup(
                path.parent,
                AUDIO if path.suffix.lower() in AUDIO_SUFFIXES else SUBTITLES,
            )
            if group not in tags:
                console.print(escape(str(path)))
                show_clues([root, path.parent])
                tags[group] = ask_tags(group, root)
            label = tags[group]
        result.append(Companion(files, video, label))
    return result


def edit_matches(sidecars: list[Companion], videos: dict[Path, str]) -> list[Companion]:
    choices = [Option(c, (str(c.files[0]), "→", videos[c.video])) for c in sidecars]
    selected = choose_many("reassign which tracks?", choices)
    return [
        replace(c, video=assign(c.files[0], videos)) if c in selected else c
        for c in sidecars
    ]


def edit_external(sidecars: list[Companion]) -> list[Companion]:
    groups: dict[tuple, list[Companion]] = {}
    for c in sidecars:
        path = c.files[0]
        groups.setdefault((path.parent, path.suffix, c.tags), []).append(c)
    show_clues(c.files[0].parent for c in sidecars)
    options = [
        Option(
            group, (str(group[0].files[0]), group[0].tags), plural(len(group), "video")
        )
        for group in groups.values()
    ]
    changes = {}
    for group in choose_many("edit external credits", options):
        parts = group[0].tags[1:].split(".")
        suffix = parts.pop() if len(parts) > 1 and parts[-1].isdigit() else ""
        name = ask_text(
            "credit", ".".join(parts[1:]), required=False, check=credit_problem
        )
        for c in group:
            changes[c] = "".join(
                "." + part for part in (parts[0], name, suffix) if part
            )
    return [replace(c, tags=changes.get(c, c.tags)) for c in sidecars]
