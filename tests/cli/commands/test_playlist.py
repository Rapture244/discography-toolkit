# tests/cli/commands/test_playlist.py
"""Tests for the `rapt playlist` command.

The command moves folders and writes tags in one pass, with no dry run,
so a wrong answer reaches the files before anyone sees it. What matters
most here is the rule that nothing which fails to match is written to at
all -- and that a track is only ever given the name of the album it is
actually in.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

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
#                                       HELPERS                                        #
# ==================================================================================== #
@pytest.fixture()
def album(tmp_path: Path) -> Callable[..., Path]:
    """Return a factory building an album folder of tagged tracks.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        A callable taking a path relative to the temporary directory and
        the Album tag its tracks should carry.
    """

    def build(relative: str, tag: str | None = "Kind of Blue", tracks: int = 1) -> Path:
        folder: Path = tmp_path / relative
        folder.mkdir(parents=True, exist_ok=True)
        for index in range(tracks):
            track: Path = folder / f"{index + 1:02d}.flac"
            silence(track)
            # A track number as well as the album: the tags are mirrored
            # from the discography track this one pairs with, and the
            # pairing is by disc and track within the album.
            values: dict[Tag, str] = {Tag.TRACK: f"{index + 1:02d}"}
            if tag is not None:
                values[Tag.ALBUM] = tag
            metadata.write(track, values)
        return folder

    return build


def album_of(track: Path) -> str:
    """Read one track's Album tag.

    Args:
        track: The audio file to read.

    Returns:
        Its Album tag.
    """
    return metadata.read(track, [Tag.ALBUM])[Tag.ALBUM]


# ==================================================================================== #
#                                     THE SAFETY RULE                                  #
# ==================================================================================== #
def test_a_folder_holding_albums_is_left_entirely_alone(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The failure this command was taught by, end to end.

    A converter left an artist's albums nested one folder deeper than
    usual. That folder was read recursively, reported as the one album it
    found first, matched, moved, and every track beneath it stamped with
    that album's name -- two hundred files, and the tags are not undone
    by moving a folder back.

    Nothing about it should now change: not its place, not its name, and
    above all not one tag.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Miles Davis - [2 \u2022 2F \u2022 0L \u2022 0M]"
    (disco / "01. (1959) - Kind of Blue [FLAC]").mkdir(parents=True)
    (disco / "02. (1970) - Bitches Brew [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    first: Path = album("playlist/nested/Davis - 1959 - Kind of Blue", tag="Kind of Blue")
    second: Path = album("playlist/nested/Davis - 1970 - Bitches Brew", tag="Bitches Brew")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="y\n",
    )

    assert first.is_dir()
    assert second.is_dir()
    assert album_of(first / "01.flac") == "Kind of Blue"
    assert album_of(second / "01.flac") == "Bitches Brew"
    assert "nested" in result.output


# ==================================================================================== #
#                                       FOLDING                                        #
# ==================================================================================== #
def test_a_loose_album_is_filed_and_tagged(album: Callable[..., Path], tmp_path: Path) -> None:
    """The ordinary case: a conversion takes the discography's name and tags.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: str = "disco/Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    disco: Path = tmp_path / artist
    _ = album(f"{artist}/\u00a901. (1959) - Kind of Blue [FLAC]", tag="Kind of Blue")

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    _ = album("playlist/Miles Davis - Kind of Blue", tag="Kind of Blue")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="y\n",
    )

    assert "'Miles Davis/\u00a901. (1959) - Kind of Blue [FLAC]'" in result.output
    settled: Path = playlist / "Miles Davis" / "\u00a901. (1959) - Kind of Blue [FLAC]"
    assert settled.is_dir()
    assert album_of(settled / "01.flac") == "\u00a9(1959) - Kind of Blue [FLAC]"


def test_a_second_run_changes_nothing(album: Callable[..., Path], tmp_path: Path) -> None:
    """Syncing twice is syncing once.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    (disco / "01. (1959) - Kind of Blue [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    _ = album("playlist/Miles Davis - Kind of Blue", tag="Kind of Blue")

    command: list[str] = ["playlist", "--path", str(disco), "--converted", str(playlist)]
    _ = runner.invoke(app, command, input="y\n")

    result = runner.invoke(app, command, input="y\n")

    assert "already in step with the discography" in result.output


def test_a_pinned_container_is_mirrored_and_synced_again(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """An album in a "00." folder lands in one of that name, and stays in step.

    The second run is the point. Listed plainly, the playlist's own
    container was offered as one album, matched nothing, and the album
    inside it never followed the discography again.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: str = "disco/DJ Shadow - [1 \u2022 1F \u2022 0L \u2022 0M]"
    source: Path = album(f"{artist}/00. DJ Mix/01. (2005) - Mix [FLAC]", tag="Mix")

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    _ = album("playlist/DJ Shadow - Mix", tag="Mix")

    disco: Path = tmp_path / artist
    command: list[str] = ["playlist", "--path", str(disco), "--converted", str(playlist)]
    first = runner.invoke(app, command, input="y\n")
    assert (playlist / "DJ Shadow" / "00. DJ Mix" / "01. (2005) - Mix [FLAC]").is_dir()
    assert "'00. DJ Mix/01. (2005) - Mix [FLAC]'" in first.output

    _ = source.rename(source.with_name("\u00a901. (2005) - Mix [FLAC]"))
    _ = runner.invoke(app, command, input="y\n")

    pinned: Path = playlist / "DJ Shadow" / "00. DJ Mix" / "\u00a901. (2005) - Mix [FLAC]"
    assert pinned.is_dir()
    assert album_of(pinned / "01.flac") == "\u00a9(2005) - Mix [FLAC]"


def test_an_album_moved_out_of_its_container_stays_where_it_was_put(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The playlist decides where an album lives; the discography, its name.

    Taken out of "00. Instrumentals" by hand and filed under a genre of
    its own, it used to be marched back into a fresh container there.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: str = "disco/Madlib - [1 \u2022 1F \u2022 0L \u2022 0M]"
    _ = album(f"{artist}/00. Instrumentals/01. (2001) - Earth Sounds [FLAC]", tag="Earth Sounds")

    playlist: Path = tmp_path / "playlist"
    home: Path = playlist / "Rap - Instrumentals" / "Madlib"
    _ = album("playlist/Rap - Instrumentals/Madlib/Earth Sounds", tag="Earth Sounds")

    disco: Path = tmp_path / artist
    command: list[str] = ["playlist", "--path", str(disco), "--converted", str(playlist)]
    result = runner.invoke(app, command, input="y\n")

    settled: Path = home / "01. (2001) - Earth Sounds [FLAC]"
    assert settled.is_dir()
    assert not (home / "00. Instrumentals").exists()
    assert "\u2192 '01. (2001) - Earth Sounds [FLAC]'" in result.output
    assert album_of(settled / "01.flac") == "(2001) - Earth Sounds [FLAC]"


def test_a_container_only_the_playlist_has_is_kept(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A "00." folder made in the playlist alone is as much a choice as any.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    artist: str = "disco/Madlib - [1 \u2022 1F \u2022 0L \u2022 0M]"
    _ = album(f"{artist}/02. (2004) - Madvillainy [FLAC]", tag="Madvillainy")

    playlist: Path = tmp_path / "playlist"
    _ = album("playlist/Madlib/00. Favorites/Madvillainy", tag="Madvillainy")

    disco: Path = tmp_path / artist
    command: list[str] = ["playlist", "--path", str(disco), "--converted", str(playlist)]
    _ = runner.invoke(app, command, input="y\n")

    assert (playlist / "Madlib" / "00. Favorites" / "02. (2004) - Madvillainy [FLAC]").is_dir()


def test_an_artist_whose_folders_all_fail_says_so(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """Nothing to do and nothing that could be done are opposite facts.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    (disco / "01. (1959) - Kind of Blue [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    _ = album("playlist/Miles Davis/one", tag="Kind of Blue")
    _ = album("playlist/Miles Davis/two", tag="Kind of Blue")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="y\n",
    )

    assert "nothing here could be matched" in result.output
    assert "claimed by more than one folder" in result.output


def test_the_roster_is_shown_before_the_confirmation(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """An artist with nothing found is named, not silently omitted.

    "Not converted yet" and "wrong playlist" look identical when only the
    matches are listed.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    shelf: Path = tmp_path / "disco"
    (
        shelf
        / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
        / "01. (1959) - Kind of Blue [FLAC]"
    ).mkdir(parents=True)
    (
        shelf
        / "John Coltrane - [1 \u2022 1F \u2022 0L \u2022 0M]"
        / "01. (1965) - Ascension [FLAC]"
    ).mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    _ = album("playlist/Miles Davis - Kind of Blue", tag="Kind of Blue")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(shelf), "--converted", str(playlist)],
        input="n\n",
    )

    assert "John Coltrane" in result.output
    assert "nothing found in the playlist" in result.output


def test_an_unmatched_artist_folder_says_where_it_is(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A misspelled artist two levels down is shown by its path, not its name.

    The name alone was all the run printed, and the folder it named could
    be anywhere in the playlist.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Apollo Brown - [1 \u2022 1F \u2022 0L \u2022 0M]"
    (disco / "01. (2007) - Skilled Trade [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    stray: Path = playlist / "Rap - Boom Bap" / "Modern Boom Bap" / "Appollo Brown"
    _ = album("playlist/Rap - Boom Bap/Modern Boom Bap/Appollo Brown/Skilled Trade")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="n\n",
    )

    assert f"'{stray.relative_to(playlist)}'" in result.output


def test_a_loose_album_matching_nothing_is_named(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """An album that reaches neither the roster nor the fold is not reported twice.

    It was reported nowhere. Only an assigned folder becomes a candidate,
    and only a candidate reaches the fold that lists what it could not
    settle -- so a converter's drop that matched nothing simply stopped
    being mentioned by a run that said it had synced everything.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    (disco / "01. (1959) - Kind of Blue [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    stray: Path = album("playlist/Someone - Something Else", tag="Something Else")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="n\n",
    )

    assert "Someone - Something Else" in result.output
    assert "matches no album in the discography" in result.output
    assert stray.is_dir()


def test_a_loose_album_with_no_tag_says_so(album: Callable[..., Path], tmp_path: Path) -> None:
    """No tag is a fault in the file, not in the discography.

    The reasons are kept apart because they send you to different places
    to fix them.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    (disco / "01. (1959) - Kind of Blue [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    _ = album("playlist/untagged drop", tag=None)

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="n\n",
    )

    assert "carries no Album tag to match on" in result.output


def test_a_loose_album_two_artists_claim_is_named(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """Two artists holding a record of one name is not something a title settles.

    Filing it under either would be a guess, so it is left alone -- but
    saying "matches no artist" would be the opposite of true, which is
    why the reason travels with the folder.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    shelf: Path = tmp_path / "disco"
    for artist in ("Miles Davis", "John Coltrane"):
        (shelf / f"{artist} - [1 \u2022 1F \u2022 0L \u2022 0M]" / "01. (1959) - Blue Train").mkdir(
            parents=True
        )

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    _ = album("playlist/Blue Train", tag="Blue Train")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(shelf), "--converted", str(playlist)],
        input="n\n",
    )

    assert "claimed by 2 artists at once" in result.output


def test_a_folder_with_a_label_and_no_name_is_refused(tmp_path: Path) -> None:
    """A label is not a name, and the run has to say so rather than crash.

    "[1 * 1F * 0L * 0M]" alone passes `is_artist_folder` -- it carries a
    label and no album index -- while `strip_artist_label` reads nothing
    out of it. The roster is then not empty and the artists are, which
    reached `max()` on an empty sequence and ended the run in a
    traceback.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco"
    (disco / "[1 \u2022 1F \u2022 0L \u2022 0M]").mkdir(parents=True)
    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()

    result = runner.invoke(app, ["playlist", "--path", str(disco), "--converted", str(playlist)])

    assert result.exit_code == 1
    assert "No artist name could be read" in result.output


def test_the_confirmation_names_the_work_and_the_target(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The question carries the run, so a scrolled roster still answers it.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    (disco / "01. (1959) - Kind of Blue [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    _ = album("playlist/Miles Davis - Kind of Blue", tag="Kind of Blue")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="n\n",
    )

    assert "Sync 1 album(s) beneath 'playlist'?" in result.output
    assert "discography problem" not in result.output


def test_a_title_two_albums_share_is_warned_before_and_skipped(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A shared title is named before the prompt, and its folder left alone.

    Matching is by title, so a playlist folder whose title two discography
    albums share cannot be told which one it is. The warning names both
    albums as the discography holds them -- the fix is there -- and comes
    before the confirmation, so it can be acted on before anything runs.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Brian Bennett - [2 • 2F • 0L • 0M]"
    (disco / "12. (1979) - The World Around Us [FLAC]").mkdir(parents=True)
    (disco / "FLAC" / "27. (1998) - The World Around Us [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    folder: Path = album("playlist/Brian Bennett - The World Around Us", tag="The World Around Us")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="y\n",
    )

    warning: int = result.output.index("discography problem")
    assert warning < result.output.index("Sync 1 album(s)")
    assert "'12. (1979) - The World Around Us [FLAC]'" in result.output
    assert "'FLAC/27. (1998) - The World Around Us [FLAC]'" in result.output
    assert "1 playlist folder(s) skipped" in result.output
    assert folder.is_dir()
    assert album_of(folder / "01.flac") == "The World Around Us"


def test_refusing_the_prompt_changes_nothing(album: Callable[..., Path], tmp_path: Path) -> None:
    """Saying no leaves the playlist exactly as it was.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "Miles Davis - [1 \u2022 1F \u2022 0L \u2022 0M]"
    (disco / "01. (1959) - Kind of Blue [FLAC]").mkdir(parents=True)

    playlist: Path = tmp_path / "playlist"
    playlist.mkdir()
    folder: Path = album("playlist/Miles Davis - Kind of Blue", tag="Kind of Blue")

    result = runner.invoke(
        app,
        ["playlist", "--path", str(disco), "--converted", str(playlist)],
        input="n\n",
    )

    assert "No changes made" in result.output
    assert folder.is_dir()
    assert not (playlist / "Miles Davis").exists()
