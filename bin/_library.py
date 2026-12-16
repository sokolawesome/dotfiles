"""Validate and plan TVDB library directories."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from _prompts import ask_text

SEASON_WIDTH = 2
SEASON_SPEC = re.compile(r"(?P<start>[0-9]+)(?:-(?P<end>[0-9]+))?")
MAIN_FOLDER = re.compile(
    r"^(?P<name>.+) \((?P<year>[^)]+)\) \[tvdbid-(?P<id>[^\]]+)\]$"
)
SEASON_FOLDER = re.compile(r"^Season (?P<number>[0-9]+) \[tvdbid-(?P<id>[^\]]+)\]$")
YEAR = re.compile(r"[0-9]{4}")
YEAR_IN_TITLE = re.compile(r"\(\s*[0-9]{4}\s*\)$")
TVDB_ID = re.compile(r"[0-9]+")
EARLIEST_YEAR = 1870
YEARS_AHEAD = 5
UNSAFE_TITLE_CHARACTERS = '/\\:*?"<>|'

MOVIE = "movie"
SHOW = "show"
ADD_SEASON = "add season"
CONTENT_TYPES = (MOVIE, SHOW)
MODES = (MOVIE, SHOW, ADD_SEASON)
MENU_LIMIT = 10


class OrganizeMediaError(Exception):
    pass


class ShowFolder(NamedTuple):
    path: Path
    name: str
    year: str
    tvdb_id: str


class SeasonFolder(NamedTuple):
    path: Path
    number: str
    tvdb_id: str


@dataclass(frozen=True)
class ShowPlan:
    main_directory: Path
    seasons: tuple[Path, ...] = ()


def pad_season(value: int) -> str:
    return f"{value:0{SEASON_WIDTH}d}"


def parse_season_range(spec: str) -> list[str]:
    if not spec:
        raise OrganizeMediaError("season range is empty")
    match = SEASON_SPEC.fullmatch(spec)
    if not match:
        raise OrganizeMediaError(
            f"invalid season format '{spec}', use a single number or a range like '1' or '0-3'"
        )
    start = int(match["start"])
    end = int(match["end"] or start)
    if start > end:
        raise OrganizeMediaError(f"invalid season range '{spec}', start must be <= end")
    return [pad_season(number) for number in range(start, end + 1)]


def check_stem(title: str) -> None:
    if (
        not title.strip()
        or title.startswith(".")
        or title.endswith((".", " "))
        or not title.isprintable()
    ):
        raise OrganizeMediaError(
            "use a visible filename without trailing dots or spaces"
        )
    unsafe = sorted(
        {character for character in title if character in UNSAFE_TITLE_CHARACTERS}
    )
    if unsafe:
        raise OrganizeMediaError(
            f"title can't contain {' '.join(unsafe)}, the folder name breaks on windows and samba shares"
        )


def check_title(title: str) -> None:
    check_stem(title)
    if YEAR_IN_TITLE.search(title):
        raise OrganizeMediaError(
            "leave the year out of the title, it has its own field"
        )


def check_year(year: str) -> None:
    if not YEAR.fullmatch(year):
        raise OrganizeMediaError(f"year must be 4 digits like 2024, got '{year}'")
    latest = datetime.now(UTC).year + YEARS_AHEAD
    if not EARLIEST_YEAR <= int(year) <= latest:
        raise OrganizeMediaError(f"year must be between {EARLIEST_YEAR} and {latest}")


def id_taken(tvdb_id: str, taken: list[str]) -> bool:
    number = tvdb_id.lstrip("0")
    return any(number == other.lstrip("0") for other in taken)


def check_tvdb_id(tvdb_id: str, taken: list[str]) -> None:
    if not TVDB_ID.fullmatch(tvdb_id):
        raise OrganizeMediaError(f"tvdb id must be a number, got '{tvdb_id}'")
    if id_taken(tvdb_id, taken):
        raise OrganizeMediaError(f"tvdb id {tvdb_id} is already used")


def problem_from(check: Callable[[str], object]) -> Callable[[str], str | None]:
    def problem(answer: str) -> str | None:
        try:
            check(answer)
        except OrganizeMediaError as error:
            return str(error)
        return None

    return problem


def parse_ids(id_string: str) -> list[str]:
    if not id_string.strip():
        return []
    ids: list[str] = []
    for tvdb_id in (part.strip() for part in id_string.split(",")):
        if not tvdb_id:
            raise OrganizeMediaError(f"empty tvdb id in '{id_string}'")
        check_tvdb_id(tvdb_id, ids)
        ids.append(tvdb_id)
    return ids


def main_directory_for(root: Path, title: str, year: str, tvdb_id: str) -> Path:
    return root / f"{title} ({year}) [tvdbid-{tvdb_id}]"


def existing_seasons(main_directory: Path) -> list[SeasonFolder]:
    found = []
    if main_directory.is_dir():
        for child in sorted(main_directory.iterdir()):
            match = SEASON_FOLDER.match(child.name)
            if match and not child.is_symlink() and child.is_dir():
                number = pad_season(int(match["number"]))
                found.append(SeasonFolder(child, number, match["id"]))
    return found


def check_season_number(
    existing: list[SeasonFolder], number: str, target: Path | None = None
) -> None:
    for folder in existing:
        if folder.number == number and folder.path != target:
            raise OrganizeMediaError(
                f"season {number} already exists as '{folder.path.name}'"
            )


def check_season_target(
    existing: list[SeasonFolder], number: str, tvdb_id: str, target: Path
) -> None:
    check_season_number(existing, number, target)
    check_tvdb_id(
        tvdb_id, [folder.tvdb_id for folder in existing if folder.path != target]
    )


def plan_seasons(
    main_directory: Path, seasons: list[str], season_ids: list[str]
) -> ShowPlan:
    if len(season_ids) != len(seasons):
        raise OrganizeMediaError(
            f"{len(season_ids)} season ids given but {len(seasons)} seasons requested, "
            "every season needs its own tvdb id"
        )
    existing = existing_seasons(main_directory)
    folders = []
    for number, tvdb_id in zip(seasons, season_ids):
        target = main_directory / f"Season {number} [tvdbid-{tvdb_id}]"
        check_season_target(existing, number, tvdb_id, target)
        folders.append(target)
    return ShowPlan(main_directory, tuple(folders))


def check_no_twin(root: Path, title: str, year: str, tvdb_id: str) -> None:
    for folder in find_show_directories(root):
        same_title = folder.name.casefold() == title.casefold() and folder.year == year
        if id_taken(tvdb_id, [folder.tvdb_id]) and folder.path != main_directory_for(
            root, title, year, tvdb_id
        ):
            raise OrganizeMediaError(
                f"tvdb id {tvdb_id} is already used by '{folder.path.name}'"
            )
        if same_title and folder.tvdb_id != tvdb_id:
            raise OrganizeMediaError(
                f"'{folder.path.name}' already exists with another tvdb id"
            )


def build_show_plan(
    root: Path,
    content_type: str,
    title: str,
    year: str,
    id_string: str,
    season_spec: str,
) -> ShowPlan:
    if content_type not in CONTENT_TYPES:
        raise OrganizeMediaError(f"type must be one of {', '.join(CONTENT_TYPES)}")
    if not title:
        raise OrganizeMediaError("name is required")
    if not year:
        raise OrganizeMediaError("year is required")
    if content_type == SHOW and not season_spec:
        raise OrganizeMediaError("seasons are required for a tv show")
    if content_type == MOVIE and season_spec:
        raise OrganizeMediaError("seasons only apply to shows")
    check_title(title)
    check_year(year)

    ids = parse_ids(id_string)
    if not ids:
        raise OrganizeMediaError("tvdb id is empty")
    if content_type == MOVIE and len(ids) != 1:
        raise OrganizeMediaError(f"a movie takes one tvdb id, got {len(ids)}")
    show_id, *season_ids = ids
    check_no_twin(root, title, year, show_id)
    main_directory = main_directory_for(root, title, year, show_id)
    if content_type == MOVIE:
        return ShowPlan(main_directory)
    return plan_seasons(main_directory, parse_season_range(season_spec), season_ids)


def show_folder_at(path: Path) -> ShowFolder | None:
    match = MAIN_FOLDER.match(path.name)
    if not match:
        return None
    return ShowFolder(path, match["name"], match["year"], match["id"])


def find_show_directories(root: Path) -> list[ShowFolder]:
    folders = (
        show_folder_at(candidate)
        for candidate in sorted(root.iterdir())
        if not candidate.is_symlink() and candidate.is_dir()
    )
    return [folder for folder in folders if folder]


def ask_title_id(root: Path, title: str, year: str) -> str:
    def check(answer: str) -> None:
        check_tvdb_id(answer, [])
        check_no_twin(root, title, year, answer)

    return ask_text("tvdb id for the title", check=problem_from(check))
