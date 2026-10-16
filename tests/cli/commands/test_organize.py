# tests/cli/commands/test_organize.py
"""Tests for the `rapt organize` command.

Organize runs the layout half and then align-tags. The operations under
each have their own tests, so these check the wiring: that the layout
half's five steps run in order against each other's output, that a whole
shelf is walked, that its guards skip an artist whole, and that the tag
half sees the folders the layout half just settled -- all in one pass,
under one confirmation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from typer.testing import CliRunner

from discography_toolkit.cli.main import app
from discography_toolkit.core import metadata
from discography_toolkit.core.metadata import Tag

import pytest
from tests.helpers import silence, subfolders

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

runner = CliRunner()


# ==================================================================================== #
#                                       FIXTURES                                       #
# ==================================================================================== #
@pytest.fixture()
def fresh_shelf(tmp_path: Path) -> Callable[[], Path]:
    """Return a factory building a fresh, unlabelled shelf of two artists.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        A callable returning the shelf folder.
    """

    def build() -> Path:
        def album(artist: str, name: str, title: str) -> None:
            folder: Path = tmp_path / artist / name
            folder.mkdir(parents=True)
            track: Path = folder / "01 - so what.flac"
            silence(track)
            metadata.write(track, {Tag.TITLE: title})

        album("Miles Davis", "(1959) - kind of blue", "so what")
        album("Fela Kuti", "(1972) - zombie", "zombie")
        return tmp_path

    return build


def flac(album: Path) -> None:
    """Put a silent FLAC track in a folder, making its parents.

    Named "a track" rather than the shared helper's default, because one
    test asserts that lowercase name comes through untouched.

    Args:
        album: The album folder to fill.
    """
    silence(album / "a track.flac")


def lossy(album: Path) -> None:
    """Put a stub MP3 track in a folder, making its parents.

    Args:
        album: The album folder to fill.
    """
    album.mkdir(parents=True, exist_ok=True)
    _ = (album / "a track.mp3").write_bytes(b"x")


def opus(album: Path) -> None:
    """Put a stub Opus track in a folder, making its parents.

    Args:
        album: The album folder to fill.
    """
    album.mkdir(parents=True, exist_ok=True)
    _ = (album / "a track.opus").write_bytes(b"x")


@pytest.fixture()
def messy_artist(tmp_path: Path) -> Callable[[], Path]:
    """Return a factory building one artist in need of every step.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        A callable returning the artist folder.
    """

    def build() -> Path:
        artist: Path = tmp_path / "Miles Davis"
        flac(artist / "(1959) - kind of blue [flac]")  # lossless in root: move in, tag
        lossy(artist / "FLAC - (56 on 65)" / "(1972) - on the corner")  # lossy in container: out
        flac(artist / "FLAC - (56 on 65)" / "(1970) - bitches brew")  # lossless: stays
        (artist / "(1980) - missing").mkdir()  # empty placeholder: marked M
        return artist

    return build


# ==================================================================================== #
#                                      REFUSALS                                        #
# ==================================================================================== #
def test_a_refused_artist_is_left_out_of_the_tag_half(tmp_path: Path) -> None:
    """A refusal has to mean both halves, or it is not a refusal.

    Layout skipped the artist and the tag pass then re-found every album
    beneath the target and wrote to them anyway -- a shelf declared not
    understood, tagged from the folders that were not understood.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "Otis Redding - [1 \u2022 1F \u2022 0L \u2022 0M]"
    album: Path = artist / "01. (1965) - Otis Blue [FLAC]"
    first: Path = album / "CD 1" / "01.flac"
    silence(first)
    silence(album / "CD 2" / "01.flac")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert "split across disc folders" in result.output
    assert metadata.read(first, [Tag.ALBUM])[Tag.ALBUM] == ""
    assert not (album / "cover.jpg").exists()


# ==================================================================================== #
#                                     END TO END                                       #
# ==================================================================================== #
def test_fresh_material_is_laid_out_and_tagged(fresh_shelf: Callable[[], Path]) -> None:
    """The whole job: unlabelled folders come out organised and tagged.

    This is the case neither command does alone -- align-tags cannot find
    an unlabelled artist, and layout does not touch tags.

    Args:
        fresh_shelf: Factory building the shelf.
    """
    shelf: Path = fresh_shelf()

    result = runner.invoke(app, ["organize", "--path", str(shelf)], input="y\n")

    assert result.exit_code == 0
    # Folders: laid out and labelled. Miles is all-lossless, so no container
    # is built and the album sits flat under the artist.
    album: Path = (
        shelf
        / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
        / "01. (1959) - Kind of Blue [FLAC]"
    )
    assert album.is_dir()
    # Tags: written off those folders. Not the Title -- that is not a
    # folder's to answer for, and no pass here claims it.
    track: Path = next(album.glob("*.flac"))
    tags = metadata.read(track, [Tag.ALBUM, Tag.ALBUM_ARTIST, Tag.DATE])
    assert tags[Tag.ALBUM] == "Kind of Blue"
    assert tags[Tag.ALBUM_ARTIST] == "Miles Davis"
    assert tags[Tag.DATE] == "1959"


def test_both_phases_are_shown(fresh_shelf: Callable[[], Path]) -> None:
    """The run reads as two phases, layout before tags.

    Args:
        fresh_shelf: Factory building the shelf.
    """
    shelf: Path = fresh_shelf()

    result = runner.invoke(app, ["organize", "--path", str(shelf)], input="y\n")

    assert "Layout" in result.stdout
    assert "Tags" in result.stdout
    assert result.stdout.index("Layout") < result.stdout.index("Tags")


def test_a_single_confirmation_covers_both_halves(fresh_shelf: Callable[[], Path]) -> None:
    """One confirmation is asked, not one per half.

    Counted by the prompt's own "[y/N]" rather than by its wording, which
    is what stays true when the question is rephrased.

    Args:
        fresh_shelf: Factory building the shelf.
    """
    shelf: Path = fresh_shelf()

    result = runner.invoke(app, ["organize", "--path", str(shelf)], input="y\n")

    assert result.stdout.count("[y/N]") == 1


def test_the_confirmation_names_both_halves_and_the_target(
    fresh_shelf: Callable[[], Path],
) -> None:
    """The question carries the run, so a scrolled terminal still answers it.

    Args:
        fresh_shelf: Factory building the shelf.
    """
    shelf: Path = fresh_shelf()

    result = runner.invoke(app, ["organize", "--path", str(shelf)], input="n\n")

    question: str = f"Lay out 2 artist(s) beneath {shelf.name!r} and write every tag but genre?"
    assert question in result.stdout


def test_a_single_artist_target_is_followed_when_renamed(tmp_path: Path) -> None:
    """Pointed at one artist, layout renames it and the tags still land.

    The target folder is renamed by the label, so the tag half has to
    follow it to its new path rather than the one first given.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "Miles Davis"
    album: Path = artist / "(1959) - kind of blue"
    album.mkdir(parents=True)
    silence(album / "01 - so what.flac")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    laid_out: Path = tmp_path / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    track: Path = next(laid_out.rglob("*.flac"))
    assert metadata.read(track, [Tag.ALBUM_ARTIST])[Tag.ALBUM_ARTIST] == "Miles Davis"


# ==================================================================================== #
#                                        GUARDS                                        #
# ==================================================================================== #
def test_no_artists_is_an_error(tmp_path: Path) -> None:
    """A folder with no audio to anchor on cannot be organized.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    (tmp_path / "empty shelf").mkdir()

    result = runner.invoke(app, ["organize", "--path", str(tmp_path / "empty shelf")], input="y\n")

    assert result.exit_code == 1


def test_declining_changes_nothing(fresh_shelf: Callable[[], Path]) -> None:
    """Answering no leaves the folders and files exactly as found.

    Args:
        fresh_shelf: Factory building the shelf.
    """
    shelf: Path = fresh_shelf()

    result = runner.invoke(app, ["organize", "--path", str(shelf)], input="n\n")

    assert result.exit_code == 0
    assert (shelf / "Miles Davis" / "(1959) - kind of blue").is_dir()


def test_organize_forces_a_credited_album_artist_across_collections(tmp_path: Path) -> None:
    """--album-artist credits a whole collection tree to one artist.

    Modelled on DJ Screw: an artist whose albums live inside un-numbered
    collection folders, so each collection is laid out as its own scope.
    Without the flag each would tag its own name; the flag makes every
    track read as the one artist above them.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """

    def album(collection: str, name: str) -> None:
        folder: Path = tmp_path / "DJ Screw" / collection / name
        folder.mkdir(parents=True)
        silence(folder / "01 - track.flac")

    album("Original CDs", "01. (1994) - bigtyme vol I")
    album("Tapes", "DJ Screw - dusk 2 dawn (1996)")

    result = runner.invoke(
        app,
        ["organize", "--path", str(tmp_path / "DJ Screw"), "--album-artist", "DJ Screw"],
        input="y\n",
    )

    assert result.exit_code == 0
    assert "2 scope(s)" in result.stdout  # both collections named in the confirm
    from discography_toolkit.core.layout import find_audio_files

    for track in find_audio_files(tmp_path / "DJ Screw"):
        assert metadata.read(track, [Tag.ALBUM_ARTIST])[Tag.ALBUM_ARTIST] == "DJ Screw"


# ==================================================================================== #
#                                   THE LAYOUT HALF                                    #
# ==================================================================================== #
def test_a_messy_artist_is_fully_laid_out(messy_artist: Callable[[], Path]) -> None:
    """Every step runs, in order, against what the last one wrote.

    Args:
        messy_artist: Factory building the artist.
    """
    artist: Path = messy_artist()
    parent: Path = artist.parent

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    laid_out: Path = parent / "Miles Davis - [4 \u2022 2F \u2022 1L \u2022 1M]"
    assert laid_out.is_dir()
    assert subfolders(laid_out) == {
        "FLAC",
        "FLAC/01. (1959) - Kind of Blue [FLAC]",
        "FLAC/02. (1970) - Bitches Brew [FLAC]",
        "03. (1972) - On the Corner",
        "04. (1980) - M - Missing",
    }


def test_a_track_without_its_tags_keeps_its_name(messy_artist: Callable[[], Path]) -> None:
    """A track with no number and no title has nothing to be named from.

    So it keeps the name it arrived with, through every step.

    Args:
        messy_artist: Factory building the artist.
    """
    artist: Path = messy_artist()
    parent: Path = artist.parent

    _ = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    laid_out: Path = parent / "Miles Davis - [4 \u2022 2F \u2022 1L \u2022 1M]"
    tracks: set[str] = {p.name for p in laid_out.rglob("*.flac")}
    assert tracks == {"a track.flac"}


def test_a_track_is_named_from_its_tags_last(fresh_shelf: Callable[[], Path]) -> None:
    """The name is built from the tags as the tag pass left them.

    The Track tag goes in as "1" and the name comes out "01": the padding
    is the tag pass's, so the name can only be right if it is built after
    it. A second run renames nothing.

    Args:
        fresh_shelf: Factory building the shelf.
    """
    shelf: Path = fresh_shelf()
    arrived: Path = shelf / "Miles Davis" / "(1959) - kind of blue" / "01 - so what.flac"
    metadata.write(arrived, {Tag.TRACK: "1"})

    first = runner.invoke(app, ["organize", "--path", str(shelf)], input="y\n")
    second = runner.invoke(app, ["organize", "--path", str(shelf)], input="y\n")

    assert first.exit_code == 0
    album: Path = (
        shelf
        / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
        / "01. (1959) - Kind of Blue [FLAC]"
    )
    (track,) = album.glob("*.flac")
    title: str = metadata.read(track, [Tag.TITLE])[Tag.TITLE]
    assert track.name == f"01 - {title}.flac"
    assert "nothing to change" in second.stdout


def test_running_twice_settles(messy_artist: Callable[[], Path]) -> None:
    """A second run finds nothing to change: the layout is a fixed point.

    Args:
        messy_artist: Factory building the artist.
    """
    artist: Path = messy_artist()
    parent: Path = artist.parent

    _ = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")
    laid_out: Path = parent / "Miles Davis - [4 \u2022 2F \u2022 1L \u2022 1M]"

    second = runner.invoke(app, ["organize", "--path", str(laid_out)], input="y\n")

    assert second.exit_code == 0
    assert "1 artist(s) checked, nothing to change" in second.stdout
    # The name is unchanged, so the label did not accumulate a second bracket.
    assert (parent / "Miles Davis - [4 \u2022 2F \u2022 1L \u2022 1M]").is_dir()


def test_an_opus_duplicate_is_pruned_before_layout(tmp_path: Path) -> None:
    """An album held in both formats loses its Opus copy, keeping the FLAC.

    The Opus sits in the root and the FLAC in the container, as a real
    library keeps them; both name the same album, so the Opus is deleted
    and only the lossless one is laid out.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "DJ Example"
    opus(artist / "02. (1999) - mapouka [OPUS]")
    flac(artist / "FLAC" / "01. (1999) - mapouka [FLAC]")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    laid_out: Path = tmp_path / "DJ Example - [1 \u2022 1F \u2022 0L \u2022 0M]"
    remaining: list[str] = [child.name for child in laid_out.iterdir() if child.is_dir()]
    assert remaining == ["01. (1999) - Mapouka [FLAC]"]  # the Opus is gone, the FLAC kept


def test_an_opus_without_a_flac_twin_survives_layout(tmp_path: Path) -> None:
    """An Opus-only album is laid out, not pruned: it is nobody's copy.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "DJ Example"
    opus(artist / "(2020) - lonely nights")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    laid_out: Path = tmp_path / "DJ Example - [1 \u2022 0F \u2022 1L \u2022 0M]"
    assert (laid_out / "01. (2020) - Lonely Nights [OPUS]").is_dir()


def test_a_whole_shelf_is_walked(tmp_path: Path) -> None:
    """Two artists under a shelf are both laid out in one run.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    flac(tmp_path / "Shelf" / "Miles Davis" / "(1959) - kind of blue")
    lossy(tmp_path / "Shelf" / "Fela Kuti" / "(1972) - zombie")

    result = runner.invoke(app, ["organize", "--path", str(tmp_path / "Shelf")], input="y\n")

    assert result.exit_code == 0
    assert (tmp_path / "Shelf" / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]").is_dir()
    assert (tmp_path / "Shelf" / "Fela Kuti - [1 \u2022 0F \u2022 1L \u2022 0M]").is_dir()


def test_naming_runs_before_numbering(tmp_path: Path) -> None:
    """Numbering sorts on the year naming puts at the front, so order matters.

    One album carries its year at the end. Only once naming has moved it
    to the front does numbering sort the two by year; run the other way
    round, the later album would take "01".

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "Miles Davis"
    lossy(artist / "kind of blue (1959)")  # year at the end
    lossy(artist / "(1970) - live")  # year already at the front

    _ = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    laid_out: Path = tmp_path / "Miles Davis - [2 \u2022 0F \u2022 2L \u2022 0M]"
    assert (laid_out / "01. (1959) - Kind of Blue").is_dir()
    assert (laid_out / "02. (1970) - Live").is_dir()


# ==================================================================================== #
#                                  THE LAYOUT GUARDS                                   #
# ==================================================================================== #
def test_two_containers_skip_the_artist(tmp_path: Path) -> None:
    """An artist with two containers is skipped whole, not half laid out.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "Miles Davis"
    flac(artist / "FLAC" / "(1959) - kind of blue")
    flac(artist / "FLAC (65 on 65)" / "(1970) - bitches brew")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    assert "skipped" in result.stdout
    # Untouched: still lowercase, still two containers, no label.
    assert (artist / "FLAC" / "(1959) - kind of blue").is_dir()


def test_one_album_held_twice_skips_the_artist(tmp_path: Path) -> None:
    """Neither copy can be numbered into the sequence, so nothing runs.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "L'Orange"
    flac(artist / "16. (2021) - The World Is Still Chaos")
    flac(artist / "17. (2021) - the world is still chaos")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    assert "held more than once" in result.stdout
    # Refused before the first write, so both folders stand as they were,
    # unlabelled and uncased.
    assert (artist / "16. (2021) - The World Is Still Chaos").is_dir()
    assert (artist / "17. (2021) - the world is still chaos").is_dir()


def test_the_colliding_folders_are_named(tmp_path: Path) -> None:
    """Knowing which artist is not enough to go and fix it.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "L'Orange"
    flac(artist / "16. (2021) - Chaos")
    flac(artist / "17. (2021) - chaos")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert "16. (2021) - Chaos" in result.stdout
    assert "17. (2021) - chaos" in result.stdout


def test_a_notice_names_the_albums_it_means(tmp_path: Path) -> None:
    """A count alone is not something anyone can act on; the names are.

    An album whose name claims it is missing while the folder holds
    audio is a conflict only a person can settle -- so the run says
    which album, not merely that there was one.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "Miles Davis"
    flac(artist / "(1985) - M - Decoy")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    assert '1 album(s) marked "\u26a0"' in result.stdout
    assert "'(1985) - M - Decoy'" in result.stdout


def test_an_album_split_across_disc_folders_is_refused(tmp_path: Path) -> None:
    """A shape nothing downstream handles, and one only a person can settle.

    Two discs each starting at track one produce two files of the same
    name once flattened, and the disc number telling them apart lives in
    tags this pass neither reads nor writes. Flattening means trusting
    those tags, with no way back once the folders are gone.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "Otis Redding"
    album: Path = artist / "(1965) - Otis Blue"
    flac(album / "CD 1")
    flac(album / "CD 2")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    assert "split across disc folders" in result.stdout
    assert "'(1965) - Otis Blue' -- 2 disc folder(s)" in result.stdout
    # Refused before the first write, so the shelf is exactly as it was.
    assert album.is_dir()


def test_a_refusal_is_repeated_in_the_summary(tmp_path: Path) -> None:
    """A run of sixty needs its refusals gathered where the totals are.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "L'Orange"
    flac(artist / "16. (2021) - Chaos")
    flac(artist / "17. (2021) - chaos")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert "artist(s) skipped -- resolve and rerun" in result.stdout


def test_an_opus_duplicate_does_not_trip_the_guard(tmp_path: Path) -> None:
    """Pruning has an answer for that one, so the guard leaves it alone.

    The end-to-end test above proves the Opus is deleted; this proves the
    pair is not mistaken for a collision on the way there.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "DJ Example"
    opus(artist / "02. (1999) - mapouka [OPUS]")
    flac(artist / "FLAC" / "01. (1999) - mapouka [FLAC]")

    result = runner.invoke(app, ["organize", "--path", str(artist)], input="y\n")

    assert result.exit_code == 0
    assert "held more than once" not in result.stdout
