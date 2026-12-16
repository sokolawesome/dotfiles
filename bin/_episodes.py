"""Parse episode numbers and plan matching video and companion names."""

import re
from dataclasses import dataclass, replace
from pathlib import Path

from _mkv import EXTENSIONS
from _prompts import ask_text
from _renaming import Rename, pad

SEASON_WIDTH = 2
EPISODE_WIDTH = 2

VIDEO_SUFFIXES = (".mkv", ".mp4", ".avi")
AUDIO_SUFFIXES = (
    ".mka",
    *dict.fromkeys("." + ext for codec, ext in EXTENSIONS if codec.startswith("A_")),
)
SUBTITLE_SUFFIXES = (
    ".idx",
    *dict.fromkeys("." + ext for codec, ext in EXTENSIONS if codec.startswith("S_")),
)
TRACK_SUFFIXES = AUDIO_SUFFIXES + SUBTITLE_SUFFIXES
AUDIO = "audio"
SUBTITLES = "subtitles"
MEDIA_SUFFIXES = VIDEO_SUFFIXES + TRACK_SUFFIXES

LANGUAGE_CODES = (
    "en",
    "eng",
    "ru",
    "rus",
    "es",
    "spa",
    "ja",
    "jpn",
)

LANGUAGE_WORDS = {
    "ru": "rus",
    "rus": "rus",
    "russian": "rus",
    "рус": "rus",
    "русская": "rus",
    "русские": "rus",
    "русский": "rus",
    "en": "eng",
    "eng": "eng",
    "english": "eng",
    "англ": "eng",
    "английская": "eng",
    "английские": "eng",
    "английский": "eng",
    "es": "spa",
    "spa": "spa",
    "spanish": "spa",
    "ja": "jpn",
    "jp": "jpn",
    "jap": "jpn",
    "jpn": "jpn",
    "japanese": "jpn",
}
TRACK_FOLDER_WORDS = (
    "audio",
    "dub",
    "dubs",
    "sound",
    "sounds",
    "voice",
    "voices",
    "sub",
    "subs",
    "subtitles",
    "track",
    "tracks",
    "звук",
    "озвучка",
    "сабы",
    "субтитры",
)

QUALITY_WORDS = (
    "bdrip",
    "webrip",
    "web.dl",
    "bluray",
    "x264",
    "x265",
    "hevc",
    "avc",
    "flac",
    "aac",
    "ac3",
    "eac3",
    "dts",
    "opus",
    "10bit",
    "8bit",
)
RESOLUTION_WORDS = (r"[0-9]{3,4}p", r"[0-9]{4}x[0-9]{3,4}")
QUALITY_ALTERNATION = "|".join(QUALITY_WORDS + RESOLUTION_WORDS)

BRACKETED_TAG = re.compile(
    rf"\[([^\]]*(?:{QUALITY_ALTERNATION})[^\]]*)\]", re.IGNORECASE
)
PAREN_TAG = re.compile(rf"\(([^)]*(?:{QUALITY_ALTERNATION})[^)]*)\)", re.IGNORECASE)
BARE_TAG = re.compile(rf"\b(?:{QUALITY_ALTERNATION})\b", re.IGNORECASE)

SEASON_EPISODE = re.compile(r"S([0-9]{1,2})\.?E([0-9]+)", re.IGNORECASE)
SEASON_EPISODE_X = re.compile(r"(?<![0-9])([0-9]{1,2})x([0-9]+)")
EP_NUMBER = re.compile(r"\bEp(?:isode)?[ .]?([0-9]+)", re.IGNORECASE)
BRACKETED_NUMBER = re.compile(r"\[([0-9]{1,3})\]")
DASHED_NUMBER = re.compile(r" - ([0-9]{1,3})[ .]")
TRAILING_NUMBER = re.compile(r"[ -]([0-9]{1,3})$")
LEADING_NUMBER = re.compile(r"^([0-9]{1,3})[\. ]")
MIDDLE_NUMBER = re.compile(r" ([0-9]{1,3}) ")

NAME_SEGMENT = re.compile(r"^[^\W\d_]+(?:[ '&-]+[^\W\d_]+)*$")
FOLDER_WORD = re.compile(r"[^\W_]+")

SEASON_IN_NAME = re.compile(
    r"season[\s._-]*([0-9]+)|(?<![a-z0-9])s([0-9]{1,2})(?![0-9])", re.IGNORECASE
)


@dataclass(frozen=True, order=True)
class TrackGroup:
    folder: Path
    kind: str


@dataclass(frozen=True)
class Episode:
    path: Path
    season: str | None
    number: int
    suffix: str

    @property
    def group(self) -> TrackGroup | None:
        if self.suffix in AUDIO_SUFFIXES:
            return TrackGroup(self.path.parent, AUDIO)
        if self.suffix in SUBTITLE_SUFFIXES:
            return TrackGroup(self.path.parent, SUBTITLES)
        return None


EPISODE_PATTERNS = (
    EP_NUMBER,
    BRACKETED_NUMBER,
    DASHED_NUMBER,
    TRAILING_NUMBER,
    LEADING_NUMBER,
    MIDDLE_NUMBER,
)


def strip_quality_tags(name: str) -> str:
    without_brackets = BRACKETED_TAG.sub("", name)
    without_parens = PAREN_TAG.sub("", without_brackets)
    return BARE_TAG.sub("", without_parens).strip()


def match_number(name: str) -> tuple[str | None, str] | None:
    stem = Path(name).stem
    if Path(name).suffix.lower() in TRACK_SUFFIXES:
        stem, _ = split_track_stem(stem)
    if stem.isascii() and stem.isdigit():
        return None, pad(stem, EPISODE_WIDTH)
    match = SEASON_EPISODE.search(stem)
    if match:
        return pad(match[1], SEASON_WIDTH), pad(match[2], EPISODE_WIDTH)

    if " " not in stem:
        stem = stem.replace(".", " ")
    normalized = strip_quality_tags(stem.replace("_", " "))
    match = SEASON_EPISODE_X.search(normalized)
    if match:
        return pad(match[1], SEASON_WIDTH), pad(match[2], EPISODE_WIDTH)
    for pattern in EPISODE_PATTERNS:
        if match := pattern.search(normalized):
            return None, pad(match[1], EPISODE_WIDTH)
    return None


def split_track_stem(stem: str) -> tuple[str, str]:
    """Separate the original video stem before normalizing the language tag."""
    parts = stem.split(".")
    for i in range(1, len(parts)):
        code = parts[i].lower()
        if code not in LANGUAGE_CODES:
            # Extraction can also produce other ISO 639-2 audio codes.
            if not re.fullmatch("[a-z]{3}", code) or BARE_TAG.fullmatch(code):
                continue
            prefix = ".".join(parts[:i])
            if not any(c.isdigit() for c in prefix) and any(c.isdigit() for c in stem):
                continue
        tags = [code]
        for part in parts[i + 1 :]:
            if BARE_TAG.fullmatch(part):
                break
            tags.append(part)
        return ".".join(parts[:i]), "." + ".".join(tags)
    return stem, ""


def target_suffix(name: str) -> str:
    path = Path(name)
    suffix = path.suffix.lower()
    if suffix not in MEDIA_SUFFIXES:
        return ""
    if suffix in VIDEO_SUFFIXES:
        return suffix
    return split_track_stem(path.stem)[1] + suffix


def language_problem(language: str) -> str | None:
    if language.lower() in LANGUAGE_CODES:
        return None
    return f"use one of {', '.join(LANGUAGE_CODES)}"


def name_problem(name: str) -> str | None:
    if all(NAME_SEGMENT.match(segment) for segment in name.split(".")):
        return None
    return "use letters, spaces and - ' & between dots"


def folder_words(folder: str) -> list[str]:
    return FOLDER_WORD.findall(folder)


def guess_language(folders: tuple[str, ...]) -> str:
    for folder in reversed(folders):
        for word in reversed(folder_words(folder)):
            if word.lower() in LANGUAGE_WORDS:
                return LANGUAGE_WORDS[word.lower()]
    return ""


def guess_name(folders: tuple[str, ...]) -> str:
    for folder in reversed(folders):
        words = [
            word
            for word in folder_words(folder)
            if word.lower() not in LANGUAGE_WORDS
            and word.lower() not in TRACK_FOLDER_WORDS
        ]
        if words:
            return " ".join(words)
    return ""


def detect_season(directory_name: str) -> str | None:
    match = SEASON_IN_NAME.search(directory_name)
    if not match:
        return None
    return pad(match.group(1) or match.group(2), SEASON_WIDTH)


def scan_media_files(directory: Path) -> list[Path]:
    paths = []
    for folder, subfolders, names in directory.walk(follow_symlinks=False):
        subfolders[:] = [name for name in subfolders if not name.startswith(".")]
        suffixes = MEDIA_SUFFIXES if folder == directory else TRACK_SUFFIXES
        for name in names:
            if name.startswith("."):
                continue
            path = folder / name
            if (
                name.lower().endswith(suffixes)
                and not path.is_symlink()
                and path.is_file()
            ):
                paths.append(path)
    return sorted(paths, key=lambda path: (path.parent != directory, path))


def folder_label(folder: Path, directory: Path) -> str:
    if folder == directory:
        return directory.resolve().name
    return str(folder.relative_to(directory))


def ask_tags(group: TrackGroup, directory: Path) -> str:
    folders = group.folder.relative_to(directory).parts
    label = f"{group.kind} in {folder_label(group.folder, directory)}"
    language = ask_text(
        f"language for {label}",
        guess_language(folders),
        LANGUAGE_CODES,
        language_problem,
    ).lower()
    name = ask_text(
        f"name for {label}",
        guess_name(folders),
        check=name_problem,
        required=False,
    )
    return "".join(f".{tag}" for tag in (language, name) if tag)


def resolve_season(argument: int | None, directory: Path) -> str | None:
    if argument is not None:
        return pad(argument, SEASON_WIDTH)
    return detect_season(directory.resolve().name)


def classify(paths: list[Path], offset: int) -> tuple[list[Episode], list[Path]]:
    episodes = []
    skipped = []
    for path in paths:
        parsed = match_number(path.name)
        if parsed is None:
            skipped.append(path)
            continue
        season, digits = parsed
        number = int(digits) + offset
        if number < 1:
            skipped.append(path)
            continue
        episodes.append(Episode(path, season, number, target_suffix(path.name)))
    return episodes, skipped


def plan_renames(
    episodes: list[Episode], directory: Path, season: str | None
) -> list[Rename]:
    groups = {group for episode in episodes if (group := episode.group) is not None}
    tags = {group: ask_tags(group, directory) for group in sorted(groups)}
    renames = []
    for episode in episodes:
        stem = episode_stem(episode.season or season, episode.number)
        group = episode.group
        tag = tags[group] if group else ""
        target = f"{stem}{tag}{episode.suffix}"
        renames.append(Rename(episode.path, target, directory))
    return renames


def episode_stem(season: str | None, number: int) -> str:
    if season is None:
        raise ValueError("missing season")
    return f"S{season}E{pad(number, EPISODE_WIDTH)}"


def number_problem(value: str) -> str | None:
    return None if value.isascii() and value.isdigit() else "enter a number"


def ask_first(episodes: list[Episode], default: int | None = None) -> list[Episode]:
    first = min(ep.number for ep in episodes)
    start = ask_text(
        f"first episode number for {first}",
        str(default or first),
        check=lambda v: (
            number_problem(v) or ("start at 1 or higher" if int(v) < 1 else None)
        ),
    )
    return [replace(ep, number=ep.number - first + int(start)) for ep in episodes]


def matching_episodes(
    episodes: list[Episode], skipped: list[Path], season: str | None
) -> list[Episode]:
    videos = {
        (e.season or season, e.number)
        for e in episodes
        if e.path.suffix.lower() in VIDEO_SUFFIXES
    }
    if not videos:
        return (
            [] if any(p.suffix.lower() in VIDEO_SUFFIXES for p in skipped) else episodes
        )
    matched = []
    for ep in episodes:
        if (ep.season or season, ep.number) in videos:
            matched.append(ep)
        else:
            skipped.append(ep.path)
    return matched
