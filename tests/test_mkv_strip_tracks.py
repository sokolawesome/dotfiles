import subprocess
from pathlib import Path

import pytest

from conftest import answer, load_module
from mkv_files import make_mkv, needs_tools, stream_bytes, tracks_in

mkv = load_module("mkv_strip_tracks")


@pytest.fixture(autouse=True)
def notifications(monkeypatch):
    sent = []
    monkeypatch.setattr(mkv, "notify", lambda title, body: sent.append(body))
    return sent


@needs_tools
def test_keeps_only_the_picked_tracks(tmp_path, monkeypatch, capsys):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=["eng", "rus"])
    video = stream_bytes(movie, "0:v:0", "h264")
    answer(monkeypatch, "1 3", "y")

    code = mkv.main([str(tmp_path)])

    out = capsys.readouterr().out
    assert code == 0
    assert stream_bytes(movie, "0:v:0", "h264") == video != b""
    assert "done - 1 files stripped" in out
    assert tracks_in(movie) == [("audio", "eng", ""), ("subtitles", "eng", "")]
    assert [path.name for path in tmp_path.iterdir()] == ["a.mkv"]


@needs_tools
def test_a_kind_you_did_not_pick_is_removed(tmp_path, monkeypatch):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=["eng", "rus"])
    answer(monkeypatch, "1", "y")

    mkv.main([str(tmp_path)])

    assert tracks_in(movie) == [("audio", "eng", "")]


@needs_tools
def test_picking_every_track_of_one_kind_still_removes_the_other(tmp_path, monkeypatch):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng"], subtitles=["eng", "rus"])
    answer(monkeypatch, "1", "y")

    code = mkv.main([str(tmp_path)])

    assert code == 0
    assert tracks_in(movie) == [("audio", "eng", "")]


@needs_tools
def test_answering_none_for_a_missing_language_removes_that_kind(tmp_path, monkeypatch):
    full = make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=["eng", "rus"])
    partial = make_mkv(tmp_path / "b.mkv", audio=["eng"], subtitles=["rus"])
    answer(monkeypatch, "1 3", "none", "y")

    mkv.main([str(tmp_path)])

    assert tracks_in(full) == [("audio", "eng", ""), ("subtitles", "eng", "")]
    assert tracks_in(partial) == [("audio", "eng", "")]


@needs_tools
def test_a_replacement_track_is_kept_for_a_missing_language(tmp_path, monkeypatch):
    make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=["eng", "rus"])
    partial = make_mkv(
        tmp_path / "b.mkv", audio=["eng", "jpn"], subtitles=["rus", "spa"]
    )
    answer(monkeypatch, "1 3", "1", "y")

    mkv.main([str(tmp_path)])

    assert tracks_in(partial) == [("audio", "eng", ""), ("subtitles", "rus", "")]


@needs_tools
def test_two_tracks_in_one_language_ask_which_to_keep(tmp_path, monkeypatch):
    movie = make_mkv(
        tmp_path / "a.mkv", audio=["eng:Main", "eng:Commentary", "jpn"], subtitles=[]
    )
    answer(monkeypatch, "1", "1", "y")

    mkv.main([str(tmp_path)])

    assert tracks_in(movie) == [("audio", "eng", "Main")]


@needs_tools
def test_a_track_name_is_picked_once_for_every_file(tmp_path, monkeypatch):
    episodes = [
        make_mkv(tmp_path / f"{n}.mkv", audio=[], subtitles=["eng:Full", "eng:CC"])
        for n in (1, 2, 3)
    ]
    answer(monkeypatch, "1", "1", "y")

    mkv.main([str(tmp_path)])

    assert [tracks_in(episode) for episode in episodes] == [
        [("subtitles", "eng", "Full")]
    ] * 3


@needs_tools
def test_each_file_keeps_the_picked_name_it_has(tmp_path, monkeypatch):
    named = make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng:Full", "eng:Signs"])
    unnamed = make_mkv(tmp_path / "b.mkv", audio=[], subtitles=["eng", "eng:Signs"])
    answer(monkeypatch, "1", "1 3", "y")

    mkv.main([str(tmp_path)])

    assert tracks_in(named) == [("subtitles", "eng", "Full")]
    assert tracks_in(unnamed) == [("subtitles", "eng", "")]


@needs_tools
def test_a_file_without_the_picked_name_asks_for_a_replacement(
    tmp_path, monkeypatch, capsys
):
    full = make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng:Full"])
    other = make_mkv(tmp_path / "b.mkv", audio=[], subtitles=["eng:CC", "eng:Signs"])
    answer(monkeypatch, "1", "1", "1", "y")

    mkv.main([str(tmp_path)])

    assert "b.mkv: no Full in subtitles eng" in capsys.readouterr().out
    assert tracks_in(full) == [("subtitles", "eng", "Full")]
    assert tracks_in(other) == [("subtitles", "eng", "CC")]


@needs_tools
def test_answering_none_for_a_missing_name_drops_that_language(
    tmp_path, monkeypatch, capsys
):
    make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng:Full"])
    signs_only = make_mkv(tmp_path / "b.mkv", audio=[], subtitles=["eng:Signs"])
    answer(monkeypatch, "1", "1", "none", "y")

    mkv.main([str(tmp_path)])

    assert "missing: sub eng" in capsys.readouterr().out
    assert tracks_in(signs_only) == []


@needs_tools
def test_a_file_that_already_has_only_the_picked_tracks_is_not_remuxed(
    tmp_path, monkeypatch, capsys
):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng"], subtitles=["eng"])
    before = movie.stat().st_mtime_ns
    answer(monkeypatch, "all")

    code = mkv.main([str(tmp_path)])

    assert code == 0
    assert "nothing to strip" in capsys.readouterr().out
    assert movie.stat().st_mtime_ns == before


@needs_tools
def test_declining_changes_nothing(tmp_path, monkeypatch, capsys):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=[])
    answer(monkeypatch, "1", "n")

    code = mkv.main([str(tmp_path)])

    assert code == 1
    assert "cancelled" in capsys.readouterr().out
    assert len(tracks_in(movie)) == 2


@needs_tools
def test_an_unreadable_file_is_reported_and_the_rest_are_stripped(
    tmp_path, monkeypatch, capsys
):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=[])
    (tmp_path / "broken.mkv").write_text("not a video")
    answer(monkeypatch, "1", "y")

    code = mkv.main([str(tmp_path)])

    out = capsys.readouterr().out
    assert code == 0
    assert "unreadable" in out
    assert "not a recognized media file" in out
    assert tracks_in(movie) == [("audio", "eng", "")]
    assert (tmp_path / "broken.mkv").read_text() == "not a video"


@needs_tools
def test_mkvmerge_warnings_still_replace_the_file(tmp_path):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=[])
    missing_track = mkv.Track(mkv.AUDIO, 9, "eng", "en", "", "A_AAC")

    ok, _ = mkv.strip_one(mkv.FilePlan(movie, (missing_track,), ()), "mkvmerge")

    assert ok
    assert tracks_in(movie) == []
    assert stream_bytes(movie, "0:v:0", "h264")
    assert [path.name for path in tmp_path.iterdir()] == ["a.mkv"]


@needs_tools
def test_a_mkvmerge_error_shows_its_message_and_keeps_the_original(tmp_path):
    broken = tmp_path / "a.mkv"
    broken.write_text("not a video")

    ok, detail = mkv.strip_one(mkv.FilePlan(broken, (), ()), "mkvmerge")

    assert not ok
    assert detail.startswith("Error:")
    assert broken.read_text() == "not a video"
    assert [path.name for path in tmp_path.iterdir()] == ["a.mkv"]


def test_ctrl_c_during_a_mux_removes_the_half_written_file(tmp_path, monkeypatch):
    source = tmp_path / "a.mkv"
    source.write_text("original")
    killed = []

    class Interrupted:
        def __init__(self, command, **kwargs):
            Path(command[command.index("-o") + 1]).write_text("half")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        @property
        def stdout(self):
            raise KeyboardInterrupt

        def kill(self):
            killed.append(True)

        def wait(self):
            return -2

    monkeypatch.setattr("subprocess.Popen", Interrupted)

    with pytest.raises(KeyboardInterrupt):
        mkv.strip_one(mkv.FilePlan(source, (), ()), "mkvmerge")

    assert killed == [True]
    assert [path.name for path in tmp_path.iterdir()] == ["a.mkv"]
    assert source.read_text() == "original"


def test_missing_mkvmerge_is_reported(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.mkv").write_text("x")
    monkeypatch.setattr("shutil.which", lambda name: None)

    code = mkv.main([str(tmp_path)])

    assert code == 1
    assert "mkvmerge not found" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("names", "message"),
    [
        ((), "no .mkv files"),
        (("a.mp4",), "no .mkv files"),
    ],
)
def test_nothing_to_work_with_is_an_error(tmp_path, capsys, names, message):
    for name in names:
        (tmp_path / name).write_text("x")

    code = mkv.main([str(tmp_path)])

    assert code == 1
    assert message in capsys.readouterr().out


def test_a_missing_path_is_an_error(tmp_path, capsys):
    code = mkv.main([str(tmp_path / "nope")])

    assert code == 1
    assert "no such file or directory" in capsys.readouterr().out


def test_a_file_that_is_not_an_mkv_is_an_error(tmp_path, capsys):
    notes = tmp_path / "notes.txt"
    notes.write_text("hi")

    code = mkv.main([str(notes)])

    assert code == 1
    assert "not an mkv file or directory" in capsys.readouterr().out


@needs_tools
def test_only_the_passed_files_are_stripped(tmp_path, monkeypatch):
    picked = make_mkv(tmp_path / "a.mkv", audio=["eng"], subtitles=["eng"])
    other = make_mkv(tmp_path / "b.mkv", audio=["eng"], subtitles=["eng"])
    answer(monkeypatch, "1", "y")

    code = mkv.main([str(picked)])

    assert code == 0
    assert tracks_in(picked) == [("audio", "eng", "")]
    assert tracks_in(other) == [("audio", "eng", ""), ("subtitles", "eng", "")]


@needs_tools
def test_the_result_lists_every_file_with_a_total(
    tmp_path, monkeypatch, capsys, notifications
):
    make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=[])
    make_mkv(tmp_path / "b.mkv", audio=["eng", "jpn"], subtitles=[])
    answer(monkeypatch, "1", "y")

    mkv.main([str(tmp_path)])

    first_cells = [
        line.strip("│ ").split(" ")[0] for line in capsys.readouterr().out.splitlines()
    ]
    assert {"a.mkv", "b.mkv", "total"} <= set(first_cells)
    assert len(notifications) == 1
    assert notifications[0].startswith("done - 2 files stripped, saved ")


def test_the_result_table_marks_a_failed_file(capsys):
    results = [
        mkv.StripResult(mkv.Path("a.mkv"), 3 * 1024**2, 1024**2),
        mkv.StripResult(mkv.Path("b.mkv"), 1024**2, 1024**2, "disk full"),
    ]

    mkv.console.print(mkv.build_result_table(results))

    rows = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]
    assert "a.mkv 3.00 MiB 1.00 MiB 2.00 MiB" in rows
    assert "b.mkv 1.00 MiB failed" in rows
    assert "total 4.00 MiB 2.00 MiB 2.00 MiB" in rows


@needs_tools
def test_stripping_preserves_an_existing_file_with_the_old_temp_name(
    tmp_path, monkeypatch
):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng", "jpn"], subtitles=[])
    other = tmp_path / "a.stripping.mkv"
    other.write_bytes(b"keep")
    answer(monkeypatch, "1", "y")

    code = mkv.main([str(movie)])

    assert code == 0
    assert other.read_bytes() == b"keep"
    assert tracks_in(movie) == [("audio", "eng", "")]


@pytest.mark.parametrize(
    ("action", "reason"),
    [
        ('printf partial > "$2"; kill -TERM $$', "signal"),
        ("exit 0", "output"),
        ('touch "$2"', "output"),
    ],
)
def test_a_killed_mux_or_missing_output_keeps_the_original(tmp_path, action, reason):
    movie = tmp_path / "a.mkv"
    movie.write_bytes(b"original")
    tool = tmp_path / "mkvmerge"
    tool.write_text(f"#!/bin/sh\n{action}\n")
    tool.chmod(0o700)

    ok, error = mkv.strip_one(mkv.FilePlan(movie, (), ()), str(tool))

    assert not ok
    assert reason in error
    assert movie.read_bytes() == b"original"
    assert set(tmp_path.iterdir()) == {movie, tool}


@needs_tools
@pytest.mark.parametrize("apply", ["y", "n"])
def test_all_shown_reports_filtered_subtitles_before_replacement(
    tmp_path, monkeypatch, capsys, apply
):
    movie = make_mkv(tmp_path / "a.mkv", ["fre"], ["eng", "fre"])
    original = movie.read_bytes()
    answer(monkeypatch, "all", apply)

    mkv.main([str(movie)])

    out = capsys.readouterr().out
    assert "all shown" in out
    assert "1 filtered subtitle" in out
    assert "replace" in out
    if apply == "y":
        assert tracks_in(movie) == [("audio", "fre", ""), ("subtitles", "eng", "")]
    else:
        assert movie.read_bytes() == original


@needs_tools
def test_one_empty_replacement_answer_skips_both_episodes(
    tmp_path, monkeypatch, capsys
):
    first = make_mkv(tmp_path / "1.mkv", ["rus", "eng"], [])
    others = [make_mkv(tmp_path / f"{i}.mkv", ["eng"], ["fre:Hidden"]) for i in (2, 3)]
    originals = [path.read_bytes() for path in others]
    answer(monkeypatch, "1", "", "y")

    mkv.main([str(tmp_path)])

    assert [path.read_bytes() for path in others] == originals
    assert tracks_in(first) == [("audio", "rus", "")]
    assert capsys.readouterr().out.count("no rus audio") == 1


@needs_tools
def test_filtered_subtitles_are_never_replacements(tmp_path, monkeypatch, capsys):
    make_mkv(tmp_path / "1.mkv", ["eng"], ["eng"])
    other = make_mkv(tmp_path / "2.mkv", ["eng"], ["fre:Hidden"])
    before = other.read_bytes()
    answer(monkeypatch, "all", "", "y")

    mkv.main([str(tmp_path)])

    assert "Hidden" not in capsys.readouterr().out
    assert other.read_bytes() == before


@needs_tools
def test_last_audio_removal_is_explicit_in_review(tmp_path, monkeypatch, capsys):
    movie = make_mkv(tmp_path / "a.mkv", ["rus"], ["eng"])
    answer(monkeypatch, "2", "y")

    mkv.main([str(movie)])

    assert "remove all audio" in capsys.readouterr().out
    assert tracks_in(movie) == [("subtitles", "eng", "")]


@needs_tools
def test_a_title_only_edit_preserves_other_titles_and_streams(
    tmp_path, monkeypatch, capsys
):
    movie = make_mkv(tmp_path / "a.mkv", ["rus:Wrong"], ["eng:Good|Signs"])
    before = stream_bytes(movie, "0:a:0", "adts")
    (tmp_path / ".source").write_text(
        '[torrent]\nname="Release"\ncomment="Studio A https://tracker.invalid magnet:?secret"\n'
    )
    answer(monkeypatch, "all", "e", "1", "Studio A", "y")

    mkv.main([str(movie)])

    assert tracks_in(movie) == [
        ("audio", "rus", "Studio A"),
        ("subtitles", "eng", "Good|Signs"),
    ]
    assert stream_bytes(movie, "0:a:0", "adts") == before
    out = capsys.readouterr().out
    assert "Release" in out and "tracker.invalid" not in out and "magnet:" not in out


@needs_tools
def test_reversed_unnamed_dubs_are_chosen_and_credited_locally(tmp_path, monkeypatch):
    first = make_mkv(tmp_path / "1.mkv", ["rus", "rus"], [])
    second = tmp_path / "2.mkv"
    subprocess.run(
        ["mkvmerge", "-o", str(second), "--track-order", "0:0,0:2,0:1", str(first)],
        check=True,
    )
    dub = stream_bytes(first, "0:a:0", "adts")
    assert (
        stream_bytes(second, "0:a:0", "adts")
        != dub
        == stream_bytes(second, "0:a:1", "adts")
    )
    answer(monkeypatch, "1", "1", "2", "e", "1 2", "Studio", "Studio", "y")

    mkv.main([str(tmp_path)])

    for movie in (first, second):
        assert tracks_in(movie) == [("audio", "rus", "Studio")]
        assert stream_bytes(movie, "0:a:0", "adts") == dub


@needs_tools
def test_standalone_strip_rejects_wrong_streams_before_replacing(tmp_path, monkeypatch):
    movie = make_mkv(tmp_path / "A.mkv", ["rus", "jpn"], [])
    before = movie.read_bytes()

    def bad_output(command, report):
        Path(command[command.index("-o") + 1]).write_bytes(before)
        return ""

    monkeypatch.setattr(mkv, "run_with_progress", bad_output)
    answer(monkeypatch, "1", "y")

    code = mkv.main([str(movie)])

    assert code == 1
    assert movie.read_bytes() == before
    assert list(tmp_path.iterdir()) == [movie]


@needs_tools
def test_standalone_strip_never_overwrites_a_replaced_source(tmp_path, monkeypatch):
    movie = make_mkv(tmp_path / "A.mkv", ["rus", "eng"], [])
    remux = mkv.run_with_progress

    def replace_during_remux(command, report):
        result = remux(command, report)
        replacement = tmp_path / "replacement"
        replacement.write_bytes(b"new download")
        replacement.replace(movie)
        return result

    monkeypatch.setattr(mkv, "run_with_progress", replace_during_remux)
    answer(monkeypatch, "1", "y")

    code = mkv.main([str(movie)])

    assert code == 1
    assert movie.read_bytes() == b"new download"
    assert list(tmp_path.iterdir()) == [movie]


@needs_tools
def test_a_source_changed_during_review_is_never_stripped(tmp_path, monkeypatch):
    movie = make_mkv(tmp_path / "movie.mkv", ["eng", "jpn"], [])
    newer = movie.read_bytes() + b"more data after scan"
    ask = mkv.ask_text

    def change_during_review(*args, **kwargs):
        movie.write_bytes(newer)
        return ask(*args, **kwargs)

    monkeypatch.setattr(mkv, "ask_text", change_during_review)
    answer(monkeypatch, "1", "y")

    code = mkv.main([str(movie)])

    assert code == 1
    assert movie.read_bytes() == newer


@needs_tools
def test_a_missing_second_selected_dub_is_reviewed_once(tmp_path, monkeypatch, capsys):
    complete = make_mkv(tmp_path / "1.mkv", ["rus:Main", "rus:Second", "eng"], [])
    others = [
        make_mkv(tmp_path / f"{number}.mkv", ["rus:Main", "rus:Other", "eng"], [])
        for number in (2, 3)
    ]
    before = [p.read_bytes() for p in others]
    answer(monkeypatch, "1", "1 2", "", "y")

    code = mkv.main([str(tmp_path)])

    assert code == 0
    assert tracks_in(complete) == [("audio", "rus", "Main"), ("audio", "rus", "Second")]
    assert [p.read_bytes() for p in others] == before
    assert capsys.readouterr().out.count("no Second in audio rus") == 1
