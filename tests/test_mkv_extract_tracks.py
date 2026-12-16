from pathlib import Path

import pytest

from conftest import answer, load_module
from mkv_files import make_mkv, needs, stream_bytes

mkv = load_module("mkv_extract_tracks")
needs_tools = needs("mkvmerge", "mkvextract", "ffmpeg")


@pytest.fixture(autouse=True)
def notifications(monkeypatch):
    sent = []
    monkeypatch.setattr(mkv, "notify", lambda title, body: sent.append(body))
    return sent


def names_in(directory):
    return sorted(path.name for path in directory.iterdir())


def track(kind="subtitles", track_id=3, language="rus", name="", codec="S_TEXT/ASS"):
    return mkv.Track(kind, track_id, language, language, name, codec)


@needs_tools
def test_extracts_picked_tracks_next_to_the_mkv(
    tmp_path, monkeypatch, capsys, notifications
):
    movie = make_mkv(
        tmp_path / "Show 01.mkv",
        audio=["rus:AniLibria", "jpn"],
        subtitles=["rus:Crunchyroll", "eng"],
    )
    audio = stream_bytes(movie, "0:a:0", "adts")
    answer(monkeypatch, "1 3", "", "y")

    code = mkv.main([str(tmp_path)])

    assert code == 0
    assert names_in(tmp_path) == [
        "Show 01.mkv",
        "Show 01.rus.AniLibria.aac",
        "Show 01.rus.Crunchyroll.srt",
    ]
    assert (tmp_path / "Show 01.rus.AniLibria.aac").read_bytes() == audio != b""
    assert (tmp_path / "Show 01.rus.Crunchyroll.srt").read_text().strip().endswith("hi")
    assert "done - 2 tracks extracted" in capsys.readouterr().out
    assert notifications[0].startswith("done - 2 tracks extracted, wrote ")


@needs_tools
def test_the_mkv_stays_untouched(tmp_path, monkeypatch):
    movie = make_mkv(tmp_path / "a.mkv", audio=["eng"], subtitles=["eng"])
    before = movie.read_bytes()
    answer(monkeypatch, "all", "", "y")

    mkv.main([str(tmp_path)])

    assert movie.read_bytes() == before
    assert names_in(tmp_path) == ["a.eng.aac", "a.eng.srt", "a.mkv"]


@needs_tools
def test_existing_files_can_be_skipped(tmp_path, monkeypatch, capsys):
    make_mkv(tmp_path / "a.mkv", audio=["eng"], subtitles=["eng"])
    (tmp_path / "a.eng.srt").write_text("mine")
    answer(monkeypatch, "all", "", "1", "y")

    code = mkv.main([str(tmp_path)])

    assert code == 0
    assert "already there" in capsys.readouterr().out
    assert (tmp_path / "a.eng.srt").read_text() == "mine"
    assert names_in(tmp_path) == ["a.eng.aac", "a.eng.srt", "a.mkv"]


@needs_tools
def test_existing_files_can_be_overwritten(tmp_path, monkeypatch):
    make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng"])
    (tmp_path / "a.eng.srt").write_text("mine")
    answer(monkeypatch, "1", "", "2", "y")

    mkv.main([str(tmp_path)])

    assert (tmp_path / "a.eng.srt").read_text() != "mine"


@needs_tools
def test_cancelling_on_existing_files_writes_nothing(tmp_path, monkeypatch, capsys):
    make_mkv(tmp_path / "a.mkv", audio=["eng"], subtitles=["eng"])
    (tmp_path / "a.eng.srt").write_text("mine")
    answer(monkeypatch, "all", "", "3")

    code = mkv.main([str(tmp_path)])

    assert code == 1
    assert "cancelled" in capsys.readouterr().out
    assert names_in(tmp_path) == ["a.eng.srt", "a.mkv"]


@needs_tools
def test_skipping_every_track_has_nothing_to_extract(tmp_path, monkeypatch, capsys):
    make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng"])
    (tmp_path / "a.eng.srt").write_text("mine")
    answer(monkeypatch, "1", "", "1")

    code = mkv.main([str(tmp_path)])

    assert code == 0
    assert "nothing to extract" in capsys.readouterr().out


@needs_tools
def test_two_unnamed_tracks_in_one_language_get_their_ids(tmp_path, monkeypatch):
    make_mkv(tmp_path / "a.mkv", audio=["rus", "rus"], subtitles=[])
    answer(monkeypatch, "1", "", "y")

    mkv.main([str(tmp_path)])

    assert names_in(tmp_path) == ["a.mkv", "a.rus.1.aac", "a.rus.2.aac"]


@needs_tools
def test_a_renamed_track_is_named_the_same_in_every_file(tmp_path, monkeypatch):
    make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["rus:Full"])
    make_mkv(tmp_path / "b.mkv", audio=[], subtitles=["rus:Full"])
    answer(monkeypatch, "1", "1", "AniLibria", "y")

    mkv.main([str(tmp_path)])

    assert names_in(tmp_path) == [
        "a.mkv",
        "a.rus.AniLibria.srt",
        "b.mkv",
        "b.rus.AniLibria.srt",
    ]


@needs_tools
def test_an_unnamed_track_can_get_a_name(tmp_path, monkeypatch):
    make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng"])
    answer(monkeypatch, "1", "1", "Signs", "y")

    mkv.main([str(tmp_path)])

    assert names_in(tmp_path) == ["a.eng.Signs.srt", "a.mkv"]


@needs_tools
def test_a_new_name_with_a_slash_is_asked_again(tmp_path, monkeypatch, capsys):
    make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng"])
    answer(monkeypatch, "1", "1", "Dub/Sub", "Signs", "y")

    mkv.main([str(tmp_path)])

    assert "can't contain '/'" in capsys.readouterr().out
    assert names_in(tmp_path) == ["a.eng.Signs.srt", "a.mkv"]


@needs_tools
def test_declining_writes_nothing(tmp_path, monkeypatch, capsys):
    make_mkv(tmp_path / "a.mkv", audio=["eng"], subtitles=[])
    answer(monkeypatch, "1", "", "n")

    code = mkv.main([str(tmp_path)])

    assert code == 1
    assert "cancelled" in capsys.readouterr().out
    assert names_in(tmp_path) == ["a.mkv"]


@needs_tools
def test_a_mkvextract_error_leaves_no_files_behind(tmp_path):
    broken = tmp_path / "a.mkv"
    broken.write_text("not a video")
    plan = mkv.FilePlan(broken, (mkv.Output(track(), tmp_path / "a.rus.ass"),))

    result = mkv.extract_one(plan, "mkvextract")

    assert result.error
    assert names_in(tmp_path) == ["a.mkv"]


def test_ctrl_c_during_extraction_removes_the_half_written_files(tmp_path, monkeypatch):
    movie = tmp_path / "a.mkv"
    movie.write_text("original")
    plan = mkv.FilePlan(movie, (mkv.Output(track(), tmp_path / "a.rus.ass"),))

    class Interrupted:
        def __init__(self, command, **kwargs):
            Path(command[-1].split(":", 1)[1]).write_text("half")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        @property
        def stdout(self):
            raise KeyboardInterrupt

        def kill(self):
            pass

        def wait(self):
            return -2

    monkeypatch.setattr("subprocess.Popen", Interrupted)

    with pytest.raises(KeyboardInterrupt):
        mkv.extract_one(plan, "mkvextract")

    assert names_in(tmp_path) == ["a.mkv"]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("AniLibria", "Show.rus.AniLibria.ass"),
        ("", "Show.rus.ass"),
        ("Dub/Sub", "Show.rus.Dub-Sub.ass"),
    ],
)
def test_the_output_name(name, expected):
    (output,) = mkv.outputs_for(mkv.Path("Show.mkv"), [track(name=name)], {})

    assert output.path.name == expected


def test_dots_in_the_mkv_name_survive():
    (output,) = mkv.outputs_for(mkv.Path("Show.S01E01.mkv"), [track(name="Group")], {})

    assert output.path.name == "Show.S01E01.rus.Group.ass"


def test_a_new_name_replaces_the_track_name():
    original = track(name="Full")

    (output,) = mkv.outputs_for(
        mkv.Path("Show.mkv"), [original], {mkv.key_of(original): "AniLibria"}
    )

    assert output.path.name == "Show.rus.AniLibria.ass"


def test_missing_mkvextract_is_reported(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.mkv").write_text("x")
    monkeypatch.setattr(
        "shutil.which", lambda name: None if name == "mkvextract" else name
    )

    code = mkv.main([str(tmp_path)])

    assert code == 1
    assert "mkvextract not found" in capsys.readouterr().out


def test_the_result_table_marks_a_failed_file(tmp_path, capsys):
    written = tmp_path / "a.rus.ass"
    written.write_bytes(b"x" * 1024**2)
    results = [
        mkv.ExtractResult(tmp_path / "a.mkv", (written,)),
        mkv.ExtractResult(tmp_path / "b.mkv", (), "disk full"),
    ]

    mkv.console.print(mkv.build_result_table(results))

    rows = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]
    assert "a.mkv 1 1.00 MiB" in rows
    assert "b.mkv failed" in rows
    assert "total 1 1.00 MiB" in rows


@needs_tools
def test_extraction_preserves_an_existing_folder_with_the_old_temp_name(
    tmp_path, monkeypatch
):
    movie = make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng"])
    other = tmp_path / ".a.extracting" / "notes.txt"
    other.parent.mkdir()
    other.write_text("keep")
    answer(monkeypatch, "1", "", "y")

    code = mkv.main([str(movie)])

    assert code == 0
    assert other.read_text() == "keep"
    assert (tmp_path / "a.eng.srt").read_text().strip().endswith("hi")


@pytest.fixture
def vobsub_extractor(tmp_path):
    tool = tmp_path / "mkvextract"
    tool.write_text(
        '#!/bin/sh\nsub=${3#*:}\nprintf new > "$sub"\nprintf index > "${sub%.sub}.idx"\n'
    )
    tool.chmod(0o700)
    return tool


@pytest.mark.parametrize("name", ["a.rus.sub", "a.rus.idx"])
def test_extraction_never_overwrites_unapproved_outputs(
    tmp_path, name, vobsub_extractor
):
    movie = tmp_path / "a.mkv"
    movie.write_bytes(b"movie")
    subtitle = track(codec="S_VOBSUB")
    plan = mkv.FilePlan(movie, (mkv.Output(subtitle, tmp_path / "a.rus.sub"),))
    other = tmp_path / name
    other.write_text("keep")

    result = mkv.extract_one(plan, str(vobsub_extractor))

    assert other.read_text() == "keep"
    assert name in result.error
    assert movie.read_bytes() == b"movie"
    assert set(tmp_path.iterdir()) == {movie, vobsub_extractor, other}


@needs_tools
def test_skipping_an_existing_dangling_symlink_preserves_it(tmp_path, monkeypatch):
    movie = make_mkv(tmp_path / "a.mkv", audio=[], subtitles=["eng"])
    target = tmp_path / "a.eng.srt"
    target.symlink_to("missing.srt")
    answer(monkeypatch, "1", "", "1", "y")

    code = mkv.main([str(movie)])

    assert code == 0
    assert target.readlink() == Path("missing.srt")


@pytest.mark.parametrize("choice", ["skip", "overwrite"])
def test_an_existing_vobsub_index_is_part_of_the_overwrite_decision(
    tmp_path, monkeypatch, choice, vobsub_extractor
):
    movie = tmp_path / "a.mkv"
    movie.write_bytes(b"movie")
    index = tmp_path / "a.rus.idx"
    index.write_bytes(b"old")
    probe = tmp_path / "mkvmerge"
    probe.write_text(
        """#!/bin/sh
echo '{"container":{"recognized":true},"tracks":[{"type":"subtitles","id":3,
"properties":{"codec_id":"S_VOBSUB","language":"rus"}}]}'
"""
    )
    probe.chmod(0o700)
    monkeypatch.setenv("PATH", str(vobsub_extractor.parent))
    answer(monkeypatch, "1", "", choice, "y")

    code = mkv.main([str(movie)])

    assert code == 0
    assert movie.read_bytes() == b"movie"
    subtitle = tmp_path / "a.rus.sub"
    if choice == "skip":
        assert not subtitle.exists()
        assert index.read_bytes() == b"old"
    else:
        assert subtitle.read_bytes() == b"new"
        assert index.read_bytes() == b"index"
