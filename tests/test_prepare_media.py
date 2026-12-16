import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import answer, load_module
from mkv_files import make_mkv, needs_tools, stream_bytes, tracks_in

prepare = load_module("prepare_media")
ROOTS = {
    "anime movies": "anime/movies",
    "animated movies": "animation/movie",
    "movies": "movies",
    "anime series": "anime/series",
    "animated series": "animation/series",
    "tv shows": "tv shows",
}
TITLE = "Example (2024) [tvdbid-123]"
SEASON = "Season 01 [tvdbid-456]"
MOVIE = ("movies", "Example", "2024", "123", "")
SHOW = ("tv shows", "Example", "2024", "123", "", "456")


def put(path, content=b"original"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def contents(folder):
    return {
        str(p.relative_to(folder)): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file()
    }


@pytest.fixture
def media(tmp_path, monkeypatch):
    inbox = tmp_path / "inbox"
    mount = tmp_path / "hdd"
    inbox.mkdir()
    config = tmp_path / ".config/prepare_media.toml"
    config.parent.mkdir()
    lines = [f'inbox = "{inbox}"', f'mount = "{mount}"']
    for section, labels in (("movies", list(ROOTS)[:3]), ("series", list(ROOTS)[3:])):
        lines.append(f"[{section}]")
        for label in labels:
            root = mount / ROOTS[label]
            root.mkdir(parents=True)
            lines.append(f'"{label}" = "{root}"')
    config.write_text("\n".join(lines))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("pathlib.Path.is_mount", lambda self: self == mount)
    which = shutil.which
    monkeypatch.setattr(
        "shutil.which", lambda name: None if name == "mkvextract" else which(name)
    )
    return inbox, mount


def test_default_library_paths(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))

    inbox, libs = prepare.settings()

    assert inbox == tmp_path / "media"
    assert {lib.label: lib.root for lib in libs} == {
        name: Path("/mnt/hdd") / path for name, path in ROOTS.items()
    }


@pytest.mark.parametrize("label", ROOTS)
def test_only_the_selected_library_receives_the_download(label, media, monkeypatch):
    inbox, mount = media
    video = put(inbox / "Example 01.avi")
    put(inbox / "Example 01.eng.srt", b"subs")
    put(inbox / "unrelated.mp4", b"other")
    put(inbox / "other.eng.srt", b"other subs")
    movie = "movies" in label
    details = [""] if movie else ["", "456", ""]
    answer(monkeypatch, label, "Example", "2024", "123", *details, "", "y")
    monkeypatch.chdir(inbox)

    code = prepare.main([video.name])

    assert code == 0
    stem = f"{ROOTS[label]}/{TITLE}/" + (
        "Example (2024)" if movie else f"{SEASON}/S01E01"
    )
    assert contents(mount) == {stem + ".avi": b"original", stem + ".eng.srt": b"subs"}
    assert contents(inbox) == {
        "unrelated.mp4": b"other",
        "other.eng.srt": b"other subs",
    }


@needs_tools
def test_movie_feature_and_manually_assigned_subtitle(media, monkeypatch, capsys):
    inbox, mount = media
    release = inbox / "Movie with spaces"
    put(release / "trailer.mp4", b"trailer")
    movie = make_mkv(release / "1917.1080p.mkv", ["fre"], ["eng", "fre"])
    audio = stream_bytes(movie, "0:a:0", "adts")
    put(release / "subs/team b/english.ass", b"subtitle")
    put(release / ".source", b"bad metadata")
    put(inbox / "Other.mp4")
    monkeypatch.chdir(release)
    answer(
        monkeypatch,
        "",
        "movies",
        "1917",
        "2019",
        "12",
        "1",
        "",
        "all",
        "1",
        "",
        "eng",
        "",
        "y",
    )

    code = prepare.main([])

    out = capsys.readouterr().out
    assert code == 0
    assert (
        "season tvdb" not in out
        and "episode number" not in out
        and "extract" not in out
    )
    assert "1 filtered subtitle" in out
    folder = mount / "movies/1917 (2019) [tvdbid-12]"
    feature = folder / "1917 (2019).mkv"
    assert tracks_in(feature) == [("audio", "fre", ""), ("subtitles", "eng", "")]
    assert stream_bytes(feature, "0:a:0", "adts") == audio
    assert (folder / "1917 (2019).eng.team b.ass").read_bytes() == b"subtitle"
    assert contents(release) == {"trailer.mp4": b"trailer", ".source": b"bad metadata"}
    assert (inbox / "Other.mp4").read_bytes() == b"original"


@needs_tools
def test_new_show_preserves_gaps_and_batches_credits(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Show season 1"
    put(release / "notes.txt", b"notes")
    audio = {}
    for n in (101, 103):
        video = make_mkv(release / f"Episode {n}.mkv", ["rus", "jpn"], ["eng", "fre"])
        audio[n] = stream_bytes(video, "0:a:0", "adts")
        put(release / f"subs/team b/{n}.ass", str(n).encode())
    put(release / "subs/team b/105.ass", b"extra")
    (release / "linked").symlink_to(inbox)
    answer(
        monkeypatch,
        *SHOW,
        "",
        "1",
        "all",
        "",
        "rus",
        "",
        "e",
        "credits",
        "1",
        "Studio",
        "y",
    )

    code = prepare.main([str(release)])

    assert code == 0
    folder = mount / "tv shows" / TITLE / SEASON
    for n in (101, 103):
        video = folder / f"S01E0{n - 100}.mkv"
        assert tracks_in(video) == [
            ("audio", "rus", "Studio"),
            ("audio", "jpn", ""),
            ("subtitles", "eng", ""),
        ]
        assert stream_bytes(video, "0:a:0", "adts") == audio[n]
        assert video.with_suffix(".rus.team b.ass").read_bytes() == str(n).encode()
    assert contents(inbox) == {
        "Show season 1/notes.txt": b"notes",
        "Show season 1/subs/team b/105.ass": b"extra",
    }


def test_existing_anime_rejects_reused_ids_then_accepts_later_episode(
    media, monkeypatch, capsys
):
    inbox, mount = media
    show = mount / "anime/series" / TITLE
    put(show / "Season 00 [tvdbid-99]/special.avi", b"special")
    put(show / SEASON / "S01E04.mp4", b"old")
    first = put(inbox / "Show 01.mp4")
    answer(monkeypatch, "anime series", "Example", "", "0456", "123", "789", "", "y")

    assert prepare.main([str(first)]) == 0
    assert capsys.readouterr().out.count("already used") == 2
    later = put(inbox / "Show 06.mp4", b"later")
    answer(monkeypatch, "anime series", "Example", "2", "", "y")
    assert prepare.main([str(later)]) == 0

    assert "tvdb id" not in capsys.readouterr().out
    assert contents(show) == {
        "Season 00 [tvdbid-99]/special.avi": b"special",
        f"{SEASON}/S01E04.mp4": b"old",
        "Season 02 [tvdbid-789]/S02E01.mp4": b"original",
        "Season 02 [tvdbid-789]/S02E06.mp4": b"later",
    }
    assert not contents(inbox)


@pytest.mark.parametrize(
    "problem", ["offline", "missing", "readonly", "removed before apply"]
)
def test_drive_is_checked_before_planning_and_again_before_writing(
    media, monkeypatch, problem
):
    inbox, mount = media
    movie = put(inbox / "Movie.mp4")
    if problem == "missing":
        (mount / "movies").rmdir()
    elif problem == "readonly":
        monkeypatch.setattr("os.access", lambda *args: False)
    else:
        checks = iter([True, True] if problem == "removed before apply" else [])
        monkeypatch.setattr("pathlib.Path.is_mount", lambda self: next(checks, False))
    before = set(mount.rglob("*"))
    answer(monkeypatch, *MOVIE, "y")

    assert prepare.main([str(movie)]) == 1

    assert set(mount.rglob("*")) == before
    assert movie.read_bytes() == b"original"


@pytest.mark.parametrize("apply", ["y", ""])
def test_edit_recomputes_companion_names_and_cancel_writes_nothing(
    media, monkeypatch, apply
):
    inbox, mount = media
    video = put(inbox / "A.mp4")
    put(inbox / "A.eng.srt", b"subs")
    answer(monkeypatch, *MOVIE, "", "e", "names", "../unsafe", "Edited", apply)

    prepare.main([str(video)])

    if apply:
        assert contents(mount / "movies" / TITLE) == {
            "Edited.mp4": b"original",
            "Edited.eng.srt": b"subs",
        }
        assert not contents(inbox)
    else:
        assert not list((mount / "movies").iterdir())
        assert contents(inbox) == {"A.mp4": b"original", "A.eng.srt": b"subs"}


@pytest.mark.parametrize("failure", ["interrupt", "full", "corrupt", "race"])
def test_failure_in_second_group_keeps_that_group_and_retry_is_safe(
    media, monkeypatch, failure, capsys
):
    inbox, mount = media
    release = inbox / "release"
    for n in ("01", "02"):
        put(release / f"{n}.mp4", n.encode())
        put(release / f"{n}.eng.srt", b"sub" + n.encode())
    put(inbox / "other.avi", b"other")
    folder = mount / "tv shows" / TITLE / SEASON
    copy = shutil.copyfile

    def fail(source, target):
        if source.name == "02.eng.srt":
            assert target.is_relative_to(folder) and target.suffix == ".part"
            assert not (folder / "S01E02.mp4").exists()
            target.write_bytes(b"wrong")
            if failure == "interrupt":
                raise KeyboardInterrupt
            if failure == "full":
                raise OSError("disk full")
            if failure == "race":
                put(folder / "S01E02.mp4", b"other process")
                copy(source, target)
            return
        copy(source, target)

    monkeypatch.setattr("shutil.copyfile", fail)
    answer(monkeypatch, *SHOW, "", "", "", "y")

    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            prepare.main([str(release)])
    else:
        assert prepare.main([str(release)]) == 1

    out = capsys.readouterr().out
    assert "completed" in out and "remaining" in out
    assert contents(inbox) == {
        "release/02.mp4": b"02",
        "release/02.eng.srt": b"sub02",
        "other.avi": b"other",
    }
    expected = {"S01E01.mp4": b"01", "S01E01.eng.srt": b"sub01"}
    if failure == "race":
        expected["S01E02.mp4"] = b"other process"
    assert contents(folder) == expected
    assert not list(folder.glob(".preparing-*"))
    monkeypatch.setattr("shutil.copyfile", copy)
    answer(monkeypatch, "tv shows", "Example", "1", "", "", "y")

    code = prepare.main([str(release)])

    if failure == "race":
        assert code == 1
        assert (release / "02.mp4").read_bytes() == b"02"
    else:
        assert code == 0
        expected.update({"S01E02.mp4": b"02", "S01E02.eng.srt": b"sub02"})
        assert contents(inbox) == {"other.avi": b"other"}
    assert contents(folder) == expected


@needs_tools
@pytest.mark.parametrize("failure", ["error", "wrong tracks"])
def test_bad_remux_is_never_published(media, monkeypatch, failure):
    inbox, mount = media
    movie = make_mkv(inbox / "A.mkv", ["eng", "jpn"], [])
    before = movie.read_bytes()
    seen = []

    def remux(command):
        path = Path(command[command.index("-o") + 1])
        assert path.is_relative_to(mount) and path.suffix == ".part"
        assert movie.read_bytes() == before and not list(mount.rglob("*.mkv"))
        path.write_bytes(before)
        seen.append(path)
        return "failed" if failure == "error" else ""

    monkeypatch.setattr("_media_move.run_with_progress", remux)
    answer(monkeypatch, *MOVIE, "1", "y")

    code = prepare.main([str(movie)])

    assert code == 1 and len(seen) == 1
    assert movie.read_bytes() == before
    assert not list((mount / "movies").iterdir())


def test_dangling_target_is_a_conflict(media, monkeypatch):
    inbox, mount = media
    original = put(inbox / "A.mp4")
    target = mount / "movies" / TITLE / "Example (2024).mp4"
    target.parent.mkdir()
    target.symlink_to("missing")
    answer(monkeypatch, "movies", "Example", "", "y")

    assert prepare.main([str(original)]) == 1

    assert target.readlink() == Path("missing")
    assert original.read_bytes() == b"original"


def test_single_file_does_not_select_another_features_subtitles(media, monkeypatch):
    inbox, mount = media
    movie = put(inbox / "Film.mp4")
    put(inbox / "Film.eng.srt", b"selected")
    put(inbox / "Film.extra.mp4", b"other")
    put(inbox / "Film.extra.eng.srt", b"other subs")
    answer(monkeypatch, *MOVIE, "", "y")

    assert prepare.main([str(movie)]) == 0

    assert contents(inbox) == {
        "Film.extra.mp4": b"other",
        "Film.extra.eng.srt": b"other subs",
    }
    assert contents(mount / "movies" / TITLE) == {
        "Example (2024).mp4": b"original",
        "Example (2024).eng.srt": b"selected",
    }


def test_an_empty_unselected_file_cannot_block_a_completed_feature(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Film"
    put(release / "Film.mp4")
    put(release / "trailer.mp4", b"")
    answer(monkeypatch, *MOVIE[:-1], "1", "", "y")

    assert prepare.main([str(release)]) == 0

    assert contents(release) == {"trailer.mp4": b""}
    assert contents(mount / "movies" / TITLE) == {"Example (2024).mp4": b"original"}


def test_linked_release_parent_is_never_followed(media, monkeypatch):
    inbox, mount = media
    video = put(inbox / "Release/Film.mp4")
    (inbox / "Linked").symlink_to(video.parent)
    answer(monkeypatch, *MOVIE, "y")

    assert prepare.main([str(inbox / "Linked/Film.mp4")]) == 1

    assert video.read_bytes() == b"original"
    assert not contents(mount)


def test_separate_folder_pairs_subtitles_and_allows_correcting_matches_and_credits(
    media, monkeypatch
):
    inbox, mount = media
    release = inbox / "Season 1"
    put(release / "01.mp4", b"one")
    put(release / "02.mp4", b"two")
    tracks = inbox / "Other release"
    put(tracks / "01.eng.Old.idx", b"index")
    put(tracks / "01.eng.Old.sub", b"subtitle")
    put(tracks / "01.rus.1.opus", b"audio1")
    put(tracks / "01.rus.2.opus", b"audio2")
    put(tracks / "03.rus.sup", b"unmatched")
    put(tracks / "01.mkv", b"donor")
    answer(
        monkeypatch,
        *SHOW,
        "",
        "",
        "e",
        "add",
        str(tracks),
        "",
        "e",
        "matches",
        "1",
        "2",
        "e",
        "external",
        "1",
        "Correct",
        "y",
    )

    assert prepare.main([str(release)]) == 0

    assert contents(mount / "tv shows" / TITLE / SEASON) == {
        "S01E01.mp4": b"one",
        "S01E02.mp4": b"two",
        "S01E02.eng.Correct.idx": b"index",
        "S01E02.eng.Correct.sub": b"subtitle",
        "S01E01.rus.1.opus": b"audio1",
        "S01E01.rus.2.opus": b"audio2",
    }
    assert contents(tracks) == {"03.rus.sup": b"unmatched", "01.mkv": b"donor"}
    assert not contents(release)


def test_separate_movie_tracks_keep_numeric_suffixes(media, monkeypatch):
    inbox, mount = media
    feature = put(inbox / "Film 123.mp4")
    donor = inbox / "Other"
    put(donor / "Other.rus.1.dts", b"dub1")
    put(donor / "Other.rus.2.dts", b"dub2")
    answer(monkeypatch, *MOVIE, "e", "add", str(donor), "all", "", "", "y")

    assert prepare.main([str(feature)]) == 0

    assert contents(mount / "movies" / TITLE) == {
        "Example (2024).mp4": b"original",
        "Example (2024).rus.1.dts": b"dub1",
        "Example (2024).rus.2.dts": b"dub2",
    }
    assert not contents(inbox)


@needs_tools
def test_changing_destination_preserves_reviewed_tracks_and_credits(media, monkeypatch):
    inbox, mount = media
    movie = make_mkv(inbox / "Example.mkv", ["rus"], [])
    put(inbox / "Example.eng.srt", b"sub")
    answer(
        monkeypatch,
        *MOVIE,
        "all",
        "",
        "e",
        "credits",
        "1",
        "Group",
        "e",
        "destination",
        "animated movies",
        "Other",
        "2024",
        "123",
        "",
        "y",
    )

    code = prepare.main([str(movie)])

    assert code == 0
    folder = mount / "animation/movie/Other (2024) [tvdbid-123]"
    assert tracks_in(folder / "Other (2024).mkv") == [("audio", "rus", "Group")]
    assert (folder / "Other (2024).eng.srt").read_bytes() == b"sub"
    assert not contents(inbox) and not contents(mount / "movies")


def test_movie_trailer_tracks_are_never_checked_by_default(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Film"
    put(release / "Film.mp4")
    put(release / "Film.trailer.mp4", b"trailer")
    put(release / "Film.trailer.eng.srt", b"other subs")
    answer(monkeypatch, *MOVIE[:-1], "1", "", "", "y")

    assert prepare.main([str(release)]) == 0

    assert contents(release) == {
        "Film.trailer.mp4": b"trailer",
        "Film.trailer.eng.srt": b"other subs",
    }
    assert contents(mount / "movies" / TITLE) == {"Example (2024).mp4": b"original"}


def test_hidden_partial_files_are_not_downloads(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Movie"
    put(release / "Feature.mp4")
    put(release / ".cache/unused.part", b"hidden")
    answer(monkeypatch, *MOVIE, "y")

    assert prepare.main([str(release)]) == 0

    assert contents(release) == {".cache/unused.part": b"hidden"}
    assert contents(mount / "movies" / TITLE) == {"Example (2024).mp4": b"original"}


@needs_tools
def test_one_episode_can_have_a_different_credit_after_inspection(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Show"
    release.mkdir()
    first = make_mkv(release / "01.mkv", ["jpn"], [])
    before = first.read_bytes()
    make_mkv(release / "02.mkv", ["jpn"], [])
    answer(
        monkeypatch,
        *SHOW,
        "",
        "",
        "all",
        "d",
        "2",
        "e",
        "episode",
        "2",
        "1",
        "Special",
        "y",
    )

    code = prepare.main([str(release)])

    folder = mount / "tv shows" / TITLE / SEASON
    assert code == 0
    assert (folder / "S01E01.mkv").read_bytes() == before
    assert tracks_in(folder / "S01E02.mkv") == [("audio", "jpn", "Special")]
    assert not contents(release)


def test_duplicate_episode_targets_block_all_writes(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Season"
    put(release / "A - 01.mp4", b"A")
    put(release / "B - 01.mp4", b"B")
    answer(monkeypatch, *SHOW, "", "", "y")

    assert prepare.main([str(release)]) == 1

    assert not list((mount / "tv shows").iterdir())
    assert contents(release) == {"A - 01.mp4": b"A", "B - 01.mp4": b"B"}


def test_missing_inbox_falls_back_to_entered_path_and_search_finds_a_remake(
    media, monkeypatch
):
    inbox, mount = media
    inbox.rmdir()
    video = put(inbox.parent / "Other/Release 1.mp4")
    put(mount / "movies/Example (2010) [tvdbid-2]/old.mp4", b"old")
    (mount / "movies" / TITLE).mkdir()
    answer(monkeypatch, str(video), "movies", "search", "2024", "", "", "y")

    assert prepare.main([]) == 0

    assert contents(mount / "movies") == {
        "Example (2010) [tvdbid-2]/old.mp4": b"old",
        f"{TITLE}/Example (2024).mp4": b"original",
    }
    assert not video.exists()


@pytest.mark.parametrize("path", ["unfinished", "inbox", "overlap"])
def test_incomplete_and_overlapping_downloads_stay_intact(media, monkeypatch, path):
    inbox, mount = media
    movie = put(inbox / "Release/A.mp4")
    put(inbox / "Release/unfinished.mkv.!qB")
    existing = put(mount / "movies" / TITLE / "Original.mp4")
    source = {"unfinished": movie.parent, "inbox": inbox, "overlap": existing}[path]
    answer(monkeypatch, "movies")

    assert prepare.main([str(source)]) == 1

    assert contents(inbox) == {
        "Release/A.mp4": b"original",
        "Release/unfinished.mkv.!qB": b"original",
    }
    assert contents(mount) == {f"movies/{TITLE}/Original.mp4": b"original"}


@pytest.mark.parametrize("fault", ["flush", "unlink", "interrupt"])
def test_late_failure_leaves_the_group_retryable(media, monkeypatch, fault):
    inbox, mount = media
    video = put(inbox / "Film.mp4")
    sub = put(inbox / "Film.eng.srt", b"sub")
    put(inbox / "other.txt", b"other")
    before = contents(inbox)
    unlink = Path.unlink

    def fail_unlink(path, *args, **kwargs):
        if path == sub:
            if fault == "interrupt":
                raise KeyboardInterrupt
            raise PermissionError("cannot remove subtitle")
        return unlink(path, *args, **kwargs)

    def fail_flush(fd):
        raise OSError("writeback failed")

    if fault == "flush":
        monkeypatch.setattr("os.fsync", fail_flush)
    else:
        monkeypatch.setattr("pathlib.Path.unlink", fail_unlink)
    answer(monkeypatch, *MOVIE, "", "y")

    if fault == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            prepare.main([str(video)])
    else:
        assert prepare.main([str(video)]) == 1

    assert contents(inbox) == before
    assert set(inbox.iterdir()) == {video, sub, inbox / "other.txt"}
    assert not list((mount / "movies").iterdir())


@needs_tools
@pytest.mark.parametrize("fault", ["truncated", "wrong dub"])
def test_remux_with_correct_labels_but_wrong_media_is_rejected(
    media, monkeypatch, fault
):
    inbox, mount = media
    movie = make_mkv(inbox / "A.mkv", ["rus", "rus"], [])
    before = movie.read_bytes()
    assert stream_bytes(movie, "0:a:0", "adts") != stream_bytes(movie, "0:a:1", "adts")

    def remux(command):
        output = Path(command[command.index("-o") + 1])
        audio = "2" if fault == "wrong dub" else "1"
        subprocess.run(
            ["mkvmerge", "-q", "-o", str(output), "-a", audio, str(movie)], check=True
        )
        if fault == "truncated":
            output.write_bytes(output.read_bytes()[:-1500])
        assert tracks_in(output) == [("audio", "rus", "")]
        return ""

    monkeypatch.setattr("_media_move.run_with_progress", remux)
    answer(monkeypatch, *MOVIE, "1", "1", "y")

    code = prepare.main([str(movie)])

    assert code == 1
    assert movie.read_bytes() == before
    assert not list((mount / "movies").iterdir())


def test_subtitles_for_another_show_are_not_preselected_by_number(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Show"
    put(release / "Show - 01.mp4")
    put(release / "Other - 01.eng.srt", b"other")
    put(release / "subs/01.rus.srt", b"right")
    answer(monkeypatch, *SHOW, "", "", "y")

    assert prepare.main([str(release)]) == 0

    assert contents(release) == {"Other - 01.eng.srt": b"other"}
    assert contents(mount / "tv shows" / TITLE / SEASON) == {
        "S01E01.mp4": b"original",
        "S01E01.rus.srt": b"right",
    }


def test_uppercase_language_is_attached_to_the_original_episode(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Show"
    put(release / "Show.01.mp4", b"one")
    put(release / "Show.03.mp4", b"three")
    put(release / "Show.03.RUS.1.aac", b"third dub")
    answer(monkeypatch, *SHOW, "", "", "", "y")

    assert prepare.main([str(release)]) == 0

    assert contents(mount / "tv shows" / TITLE / SEASON) == {
        "S01E01.mp4": b"one",
        "S01E03.mp4": b"three",
        "S01E03.rus.1.aac": b"third dub",
    }
    assert not contents(release)


def test_edit_names_keeps_the_selected_episodes_and_first_number(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Show"
    put(release / "101.mp4", b"one")
    put(release / "103.mp4", b"three")
    put(release / "104.mp4", b"skip")
    answer(monkeypatch, *SHOW, "1 2", "1", "e", "names", "", "", "y")

    assert prepare.main([str(release)]) == 0

    assert contents(mount / "tv shows" / TITLE / SEASON) == {
        "S01E01.mp4": b"one",
        "S01E03.mp4": b"three",
    }
    assert contents(release) == {"104.mp4": b"skip"}


@needs_tools
def test_reselecting_tracks_preserves_independent_credits_and_sidecars(
    media, monkeypatch
):
    inbox, mount = media
    movie = make_mkv(inbox / "Example.mkv", ["rus", "jpn"], [])
    put(inbox / "Example.eng.Old.srt", b"sub")
    answer(
        monkeypatch,
        *MOVIE,
        "all",
        "",
        "e",
        "credits",
        "1",
        "Studio",
        "e",
        "external",
        "1",
        "Team",
        "e",
        "tracks",
        "1",
        "y",
    )

    assert prepare.main([str(movie)]) == 0

    folder = mount / "movies" / TITLE
    assert tracks_in(folder / "Example (2024).mkv") == [("audio", "rus", "Studio")]
    assert (folder / "Example (2024).eng.Team.srt").read_bytes() == b"sub"
    assert not contents(inbox)


def test_a_conflicting_season_can_be_corrected_before_asking_for_an_id(
    media, monkeypatch
):
    inbox, mount = media
    video = put(inbox / "Show.S02E03.mp4")
    answer(monkeypatch, *SHOW[:4], "1", "2", "456", "", "y")

    assert prepare.main([str(video)]) == 0

    assert contents(mount / "tv shows" / TITLE) == {
        "Season 02 [tvdbid-456]/S02E03.mp4": b"original"
    }
    assert not video.exists()


def test_a_new_title_cannot_bypass_existing_id_conflicts(media, monkeypatch):
    inbox, mount = media
    video = put(inbox / "Feature.mp4")
    put(mount / "movies" / TITLE / "original.mp4")
    put(mount / "movies/Twin (2021) [tvdbid-123]/other.mp4", b"other")
    before = contents(mount)
    answer(monkeypatch, "movies", "create", "Example", "2024", "", "y")

    assert prepare.main([str(video)]) == 1

    assert contents(mount) == before
    assert video.read_bytes() == b"original"


def test_a_numeric_trailer_is_never_a_default_episode(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Show"
    put(release / "Show - 01.mp4")
    put(release / "Trailer - 02.mp4", b"trailer")
    answer(monkeypatch, *SHOW, "", "", "y")

    assert prepare.main([str(release)]) == 0

    assert contents(release) == {"Trailer - 02.mp4": b"trailer"}
    assert contents(mount / "tv shows" / TITLE / SEASON) == {"S01E01.mp4": b"original"}


def test_an_extra_track_folder_cannot_be_the_whole_inbox(media, monkeypatch):
    inbox, mount = media
    video = put(inbox / "Film.mp4")
    put(inbox / "other/Film.eng.srt", b"unrelated")
    answer(monkeypatch, *MOVIE, "e", "add", str(inbox), "y")

    assert prepare.main([str(video)]) == 0

    assert contents(mount / "movies" / TITLE) == {"Example (2024).mp4": b"original"}
    assert contents(inbox) == {"other/Film.eng.srt": b"unrelated"}


def test_revisiting_companions_preserves_explicit_exclusions_and_edits(
    media, monkeypatch
):
    inbox, mount = media
    video = put(inbox / "Film.mp4")
    put(inbox / "Film.eng.srt", b"keep")
    put(inbox / "Film.rus.srt", b"leave")
    answer(
        monkeypatch,
        *MOVIE,
        "1",
        "e",
        "external",
        "1",
        "Team",
        "e",
        "companions",
        "",
        "y",
    )

    assert prepare.main([str(video)]) == 0

    assert contents(mount / "movies" / TITLE) == {
        "Example (2024).mp4": b"original",
        "Example (2024).eng.Team.srt": b"keep",
    }
    assert contents(inbox) == {"Film.rus.srt": b"leave"}


def test_conflicting_season_created_during_transfer_stops_publication(
    media, monkeypatch
):
    inbox, mount = media
    video = put(inbox / "Episode 1.mp4")
    copy = shutil.copyfile
    show = mount / "tv shows" / TITLE

    def concurrent_season(source, target):
        put(show / "Season 01 [tvdbid-777]/existing.mp4", b"other")
        return copy(source, target)

    monkeypatch.setattr("shutil.copyfile", concurrent_season)
    answer(monkeypatch, *SHOW, "", "y")

    assert prepare.main([str(video)]) == 1

    assert video.read_bytes() == b"original"
    assert contents(show) == {"Season 01 [tvdbid-777]/existing.mp4": b"other"}
    assert not (show / SEASON).exists()


def test_a_directory_marked_incomplete_is_never_moved(media, monkeypatch):
    inbox, mount = media
    release = inbox / "Film.!qB"
    movie = put(release / "Film.mp4")
    answer(monkeypatch, *MOVIE, "y")

    assert prepare.main([str(release)]) == 1

    assert movie.read_bytes() == b"original"
    assert not contents(mount)


def test_a_previous_season_in_another_library_is_not_a_download(media, monkeypatch):
    _, mount = media
    previous = mount / "anime/series" / TITLE / SEASON
    video = put(previous / "S01E02.mp4", b"existing")
    answer(monkeypatch, *SHOW, "", "y")

    assert prepare.main([str(video)]) == 1

    assert video.read_bytes() == b"existing"
    assert not contents(mount / "tv shows")


def test_partial_tracks_in_a_second_release_are_not_moved(media, monkeypatch):
    inbox, mount = media
    video = put(inbox / "Example.mp4")
    donor = inbox / "Donor"
    put(donor / "Example.eng.srt", b"sub")
    put(donor / "Example.mkv.!qB", b"partial")
    answer(monkeypatch, *MOVIE, "e", "add", str(donor), "y")

    assert prepare.main([str(video)]) == 0

    assert contents(donor) == {"Example.eng.srt": b"sub", "Example.mkv.!qB": b"partial"}
    assert contents(mount / "movies" / TITLE) == {"Example (2024).mp4": b"original"}
