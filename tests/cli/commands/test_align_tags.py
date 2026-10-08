# tests/cli/commands/test_align_tags.py
"""Tests for the `rapt align-tags` command.

The command wires the cover pass and a tag pass over a laid-out shelf,
so these check the wiring: that each tag is read off the right folder,
that a dry run writes nothing, and that the guards behave. The
individual tag derivations have their own unit tests.

Title is settled in place rather than read off a folder: an
all-lowercase one is capitalised word by word, and one holding any
capital, or carrying a MusicBrainz release-track id, is left alone.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mutagen.flac import FLAC
from typer.testing import CliRunner

from discography_toolkit.cli.main import app
from discography_toolkit.core import metadata
from discography_toolkit.core.metadata import Tag

import pytest
from tests.helpers import silence

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

runner = CliRunner()


# ==================================================================================== #
#                                       FIXTURES                                       #
# ==================================================================================== #
@pytest.fixture()
def shelf(tmp_path: Path) -> Callable[..., Path]:
    """Return a factory building a laid-out artist with one album.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        A callable taking the album folder name and an initial Title,
        returning the track's path.
    """

    def build(album_name: str = "01. (1959) - Kind of Blue [FLAC]", title: str = "") -> Path:
        artist: Path = tmp_path / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
        album: Path = artist / "FLAC" / album_name
        album.mkdir(parents=True)
        track: Path = album / "01 - so what.flac"
        silence(track)
        if title:
            metadata.write(track, {Tag.TITLE: title})
        return track

    return build


def tags_of(track: Path) -> dict[Tag, str]:
    """Read the aligned tags off a track, and its Title.

    Args:
        track: The file to read.

    Returns:
        Its Album, Album Artist, Date, and Title.
    """
    return dict(metadata.read(track, [Tag.ALBUM, Tag.ALBUM_ARTIST, Tag.DATE, Tag.TITLE]))


# ==================================================================================== #
#                                     END TO END                                       #
# ==================================================================================== #
def test_the_folder_derived_tags_are_written(shelf: Callable[..., Path]) -> None:
    """Album, Album Artist and Date are read off the folders and written.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="So What")

    result = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    assert result.exit_code == 0
    tags = tags_of(track)
    assert tags[Tag.ALBUM] == "Kind of Blue"
    assert tags[Tag.ALBUM_ARTIST] == "Miles Davis"
    assert tags[Tag.DATE] == "1959"


def test_an_all_lowercase_title_is_capitalised_word_by_word(
    shelf: Callable[..., Path],
) -> None:
    """Every word, small ones included, so a French title is never half-cased.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="l'amour toujours")

    _ = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    assert tags_of(track)[Tag.TITLE] == "L'Amour Toujours"


@pytest.mark.parametrize("title", ["SO WHAT", "iPhone song", "So what", "夜に駆ける"])
def test_a_title_with_a_capital_or_no_case_is_left_as_written(
    shelf: Callable[..., Path], title: str
) -> None:
    """One capital means somebody chose the casing; no case means none to choose.

    Args:
        shelf: Factory building a laid-out artist.
        title: The title the track starts with.
    """
    track: Path = shelf(title=title)

    _ = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    assert tags_of(track)[Tag.TITLE] == title


def test_a_title_musicbrainz_answers_for_is_left_alone(shelf: Callable[..., Path]) -> None:
    """Two writers for one field is the bug; this pass gives way.

    A title deliberately lower-cased by its artist stays that way in
    MusicBrainz, and recasing it here would undo `rapt musicbrainz` on
    every run.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="so what")
    audio = FLAC(track)
    audio["musicbrainz_releasetrackid"] = "t1"
    audio.save()

    _ = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    assert tags_of(track)[Tag.TITLE] == "so what"


def test_a_track_with_no_title_is_left_untitled(shelf: Callable[..., Path]) -> None:
    """With no Title tag, none is invented from the filename beside it.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="")

    _ = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    assert tags_of(track)[Tag.TITLE] == ""


def test_an_approximate_year_clears_the_date(shelf: Callable[..., Path]) -> None:
    """A "(199x)" is not a date, so the Date field is left empty.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(album_name="01. (199x) - Unknown [FLAC]", title="So What")

    _ = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    assert tags_of(track)[Tag.DATE] == ""


def test_running_twice_settles(shelf: Callable[..., Path]) -> None:
    """A second run finds every tag already right and writes nothing.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="So What")
    root: Path = track.parents[3]

    _ = runner.invoke(app, ["align-tags", "--path", str(root)], input="y\n")
    second = runner.invoke(app, ["align-tags", "--path", str(root)], input="y\n")

    assert second.exit_code == 0
    assert "nothing to change" in second.stdout


def test_each_pass_shows_by_name(shelf: Callable[..., Path]) -> None:
    """Every pass reports itself, covers before the tags, for visibility.

    A long run should say which work it is doing rather than settle
    covers and write four tags behind one silent bar.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="So What")

    result = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    for name in ("Covers", "Album", "Album Artist", "Year", "Track"):
        assert name in result.stdout
    # Covers is settled before the first tag is written.
    assert result.stdout.index("Covers") < result.stdout.index("Album ")


def test_a_file_needing_several_tags_is_written_once(shelf: Callable[..., Path]) -> None:
    """The tags share one save: the breakdown sums past the files tagged.

    One track needs Album, Album Artist and Year -- three fields, but one
    file, written once. The per-tag lines each count it, while the
    summary counts the file a single time.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="so what")

    result = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    # Every field landed, proving the one save carried all of them.
    tags = tags_of(track)
    assert tags[Tag.ALBUM]
    assert tags[Tag.ALBUM_ARTIST]
    assert tags[Tag.DATE]
    # The file is counted once, not once per field.
    assert "1 file(s) tagged" in result.stdout


def test_the_breakdown_counts_only_the_tags_that_change(tmp_path: Path) -> None:
    """A tag already right is not counted; only what changes is.

    Album and Album Artist are pre-set correctly and only the Date is
    missing, so the breakdown must read the Year alone.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: Path = tmp_path / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    album: Path = artist / "FLAC" / "01. (1959) - Kind of Blue [FLAC]"
    album.mkdir(parents=True)
    track: Path = album / "01 - so what.flac"
    silence(track)
    metadata.write(
        track,
        {
            Tag.ALBUM: "Kind of Blue",
            Tag.ALBUM_ARTIST: "Miles Davis",
            Tag.TRACK: "01",
            # Date is the one field left for the run to write.
        },
    )

    result = runner.invoke(app, ["align-tags", "--path", str(tmp_path)], input="y\n")

    assert f"  {'Album':<13} 0 tagged" in result.stdout
    assert f"  {'Year':<13} 1 dated" in result.stdout


# ==================================================================================== #
#                                     DRY RUN & GUARDS                                 #
# ==================================================================================== #
def test_a_dry_run_writes_nothing(shelf: Callable[..., Path]) -> None:
    """The plan is shown, but no tag is touched.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="So What")

    result = runner.invoke(app, ["align-tags", "--path", str(track.parents[3]), "--dry-run"])

    assert result.exit_code == 0
    assert tags_of(track)[Tag.ALBUM] == ""


def test_declining_the_prompt_writes_nothing(shelf: Callable[..., Path]) -> None:
    """Answering no leaves every tag as it was.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="So What")

    result = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="n\n")

    assert result.exit_code == 0
    assert tags_of(track)[Tag.ALBUM] == ""


def test_unlaid_material_is_an_error(tmp_path: Path) -> None:
    """Without labelled artists, there are no folders to read tags from.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    # An unlabelled artist: no count label, so find_albums sees nothing.
    album: Path = tmp_path / "Miles Davis" / "(1959) - Kind of Blue"
    album.mkdir(parents=True)
    silence(album / "track.flac")

    result = runner.invoke(app, ["align-tags", "--path", str(tmp_path)], input="y\n")

    assert result.exit_code == 1


def test_genre_is_never_touched(shelf: Callable[..., Path]) -> None:
    """Align leaves Genre alone: it is the one tag not derived from folders.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="So What")
    metadata.write(track, {Tag.GENRE: "Jazz"})

    _ = runner.invoke(app, ["align-tags", "--path", str(track.parents[3])], input="y\n")

    assert metadata.read(track, [Tag.GENRE])[Tag.GENRE] == "Jazz"


def test_a_forced_album_artist_overrides_the_folder(shelf: Callable[..., Path]) -> None:
    """--album-artist wins over the name derived from the artist folder.

    The folder says "Miles Davis"; the flag says "DJ Screw", and it is
    the flag that lands in the file. The other tags are unaffected.

    Args:
        shelf: Factory building a laid-out artist.
    """
    track: Path = shelf(title="So What")

    result = runner.invoke(
        app,
        ["align-tags", "--path", str(track.parents[3]), "--album-artist", "DJ Screw"],
        input="y\n",
    )

    assert result.exit_code == 0
    tags = tags_of(track)
    assert tags[Tag.ALBUM_ARTIST] == "DJ Screw"
    assert tags[Tag.ALBUM] == "Kind of Blue"  # still folder-derived
    assert "DJ Screw" in result.stdout  # named in the confirmation
