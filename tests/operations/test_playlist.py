# tests/operations/test_playlist.py
"""Tests for folding converted albums into a playlist.

Every case here is a mistake this module made against a real library.
The command moves folders and writes tags in one pass with no dry run,
so a wrong answer reaches the files: one folder matched wrongly once
cost an entire artist their Album tags. What the tests pin, above all,
is that nothing which is not an album is ever treated as one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from discography_toolkit.core import artwork, metadata
from discography_toolkit.core.metadata import Tag
from discography_toolkit.operations.playlist import (
    COVER_NAME,
    Match,
    album_tag,
    apply,
    apply_covers,
    apply_names,
    find_homes,
    identity,
    loose_albums,
    plan,
    plan_covers,
    plan_names,
    settled_name,
    unpaired,
)

import pytest
from tests.helpers import encode, silence

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


# ==================================================================================== #
#                                       FIXTURES                                       #
# ==================================================================================== #
@pytest.fixture()
def album(tmp_path: Path) -> Callable[..., Path]:
    """Return a factory building an album folder of tagged tracks.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        A callable taking a path relative to the temporary directory, the
        Album tag its tracks should carry -- `None` for none at all --
        and how many tracks to write.
    """

    def build(relative: str, tag: str | None = "Kind of Blue", tracks: int = 1) -> Path:
        folder: Path = tmp_path / relative
        folder.mkdir(parents=True, exist_ok=True)
        for index in range(tracks):
            track: Path = folder / f"{index + 1:02d}.flac"
            silence(track)
            if tag is not None:
                metadata.write(track, {Tag.ALBUM: tag})
        return folder

    return build


# ==================================================================================== #
#                                      IDENTITY                                        #
# ==================================================================================== #
def test_identity_reads_the_bare_title(album: Callable[..., Path]) -> None:
    """A fresh conversion carries the title alone, which needs no peeling.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Miles Davis - Kind of Blue", tag="Kind of Blue")

    assert identity(folder) == "kind of blue"


def test_identity_peels_a_folder_this_pass_settled(album: Callable[..., Path]) -> None:
    """A second run must read its own writing, or it would fold twice.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("settled", tag="\u00a9(1993) - 60 Horses in My Herd [OPUS]")

    assert identity(folder) == "60 horses in my herd"


def test_identity_keeps_a_title_starting_with_a_number(album: Callable[..., Path]) -> None:
    """A leading number is part of the title, not a numbering index.

    `album_title` peels a folder name, so its first act is to read "60"
    as an index and hand back "Horses in My Herd" -- which matched no
    album and left the record unconverted with no explanation.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("bare", tag="60 Horses in My Herd")

    assert identity(folder) == "60 horses in my herd"


def test_identity_ignores_audio_deeper_than_a_disc(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A folder holding albums has no identity of its own.

    The bug that cost an artist their tags: a converter left the albums
    nested one folder deeper than usual, a recursive read found a track
    several levels down, and the whole tree was reported as that one
    album -- then matched, moved, and stamped with its name.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    _ = album("drop/(Australia) -/Hudson - 1991 - Sound of the Earth", tag="Sound of the Earth")
    _ = album("drop/(Australia) -/Hudson - 1993 - Woolunda", tag="Woolunda")

    assert identity(tmp_path / "drop" / "(Australia) -") is None


def test_identity_reads_a_disc_subfolder(album: Callable[..., Path], tmp_path: Path) -> None:
    """One disc down is still the album's own, unlike anything deeper.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    _ = album("Bitches Brew/CD 1", tag="Bitches Brew")

    assert identity(tmp_path / "Bitches Brew") == "bitches brew"


def test_identity_keeps_an_ep_marker(album: Callable[..., Path]) -> None:
    """The marker survives the peel, or an EP matches nothing.

    This key is looked up in a dictionary built from `album_title`, and
    that one keeps the marker. The two peel the same name from different
    ends -- one a folder, one a tag -- and have to land on the same
    string.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("settled", tag="\u00a9(2013) - Summer Knights (EP) [OPUS]")

    assert identity(folder) == "summer knights (ep)"


def test_identity_is_none_without_a_readable_tag(album: Callable[..., Path]) -> None:
    """Nothing to match on is a refusal, not a guess from the folder name.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Miles Davis - Kind of Blue", tag=None)

    assert identity(folder) is None


# ==================================================================================== #
#                                      DISCOVERY                                       #
# ==================================================================================== #
def test_loose_albums_keeps_a_folder_of_albums_out(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """Only a folder holding audio of its own is a candidate to move.

    Anything else holds albums, and moving it would take everything
    beneath it along.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    root: Path = tmp_path / "playlist"
    _ = album("playlist/An Album", tag="An Album")
    _ = album("playlist/Region/Artist/Their Album", tag="Their Album")

    albums, unreadable = loose_albums(root, [])

    assert albums == [root / "An Album"]
    assert unreadable == [root / "Region"]


def test_a_folder_holding_a_known_artist_is_not_reported(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A region folder is the shelf's shape, not something passed over.

    Its artists were found by walking through it, so there is nothing to
    say about it.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    root: Path = tmp_path / "playlist"
    _ = album("playlist/Region/Artist/Their Album", tag="Their Album")

    albums, unreadable = loose_albums(root, [root / "Region" / "Artist"])

    assert albums == []
    assert unreadable == []


def test_find_homes_finds_an_artist_at_any_depth(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The playlist is not assumed to mirror the discography's shelf.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    root: Path = tmp_path / "playlist"
    _ = album("playlist/Region/Miles Davis/An Album", tag="An Album")

    homes, strangers = find_homes(root, {"Miles Davis"})

    assert homes == {"Miles Davis": [root / "Region" / "Miles Davis"]}
    assert strangers == []


def test_find_homes_finds_one_artist_in_several_places(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A playlist is a curation: one artist may sit wherever you filed them.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    root: Path = tmp_path / "playlist"
    _ = album("playlist/Japan/Rodrigo/One", tag="One")
    _ = album("playlist/Classical/Rodrigo/Two", tag="Two")

    found, _strangers = find_homes(root, {"Rodrigo"})

    assert sorted(found["Rodrigo"]) == sorted(
        [root / "Japan" / "Rodrigo", root / "Classical" / "Rodrigo"]
    )


def test_find_homes_does_not_look_inside_an_album(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """An album holds tracks, never an artist, so the walk stops there.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    root: Path = tmp_path / "playlist"
    folder: Path = album("playlist/An Album", tag="An Album")
    (folder / "Miles Davis").mkdir()

    homes, strangers = find_homes(root, {"Miles Davis"})

    assert homes == {}
    assert strangers == []


def test_find_homes_names_an_artist_the_roster_does_not_know(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """An artist in the playlist the discography knows nothing about.

    Nobody's to sync, but the walk goes right past them, and saying
    nothing means a whole artist sitting in the playlist that the run
    never mentions -- as though they were not there at all.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    root: Path = tmp_path / "playlist"
    _ = album("playlist/Africa/(Mali) - Toumani Diabat\u00e9/02. (1988) - Kaira", tag="Kaira")

    homes, strangers = find_homes(root, {"Miles Davis"})

    assert homes == {}
    assert strangers == [root / "Africa" / "(Mali) - Toumani Diabat\u00e9"]


def test_the_playlist_path_may_be_the_artist_folder_itself(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A settled playlist moved somewhere permanent is pointed at directly.

    The artist folder is then the root, and its children are that
    artist's albums -- gathered from the home they sit in. Counted a
    second time as loose, every album would claim itself, contest
    itself, and settle nothing.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    root: Path = tmp_path / "Mamady Keita"
    _ = album("Mamady Keita/Keita - 1989 - Wassolon", tag="Wassolon")
    _ = album("Mamady Keita/Keita - 1992 - Nankama", tag="Nankama")

    homes, strangers = find_homes(root, {"Mamady Keita"})
    albums, unreadable = loose_albums(root, [home for found in homes.values() for home in found])

    assert homes == {"Mamady Keita": [root]}
    assert strangers == []
    assert albums == []
    assert unreadable == []


# ==================================================================================== #
#                                       NAMING                                         #
# ==================================================================================== #
def test_settled_name_takes_its_quality_from_the_converted_files(tmp_path: Path) -> None:
    """The discography's name, but never the discography's quality word.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "\u00a901. (1993) - 60 Horses in My Herd [FLAC]"
    disco.mkdir()
    converted: Path = tmp_path / "converted"
    converted.mkdir()
    _ = (converted / "01.opus").write_bytes(b"x")

    assert settled_name(disco, converted) == "\u00a901. (1993) - 60 Horses in My Herd [OPUS]"


def test_a_lossy_conversion_earns_no_quality_word(tmp_path: Path) -> None:
    """As in the discography, lossy is held but not worth announcing.

    Args:
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "01. (1993) - Kind of Blue [FLAC]"
    disco.mkdir()
    converted: Path = tmp_path / "converted"
    converted.mkdir()
    _ = (converted / "01.mp3").write_bytes(b"x")

    assert settled_name(disco, converted) == "01. (1993) - Kind of Blue"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "\u00a901. (1993) - 60 Horses in My Herd [OPUS]",
            "\u00a9(1993) - 60 Horses in My Herd [OPUS]",
        ),
        ("03. (1996) - Fly Fly My Sadness [OPUS]", "(1996) - Fly Fly My Sadness [OPUS]"),
        # A written-off album carries its mark like a pinned one does.
        ("\u271703. (2006) - Inner Thoughts [OPUS]", "\u2717(2006) - Inner Thoughts [OPUS]"),
        ("07. (2001) - Best Live [Live] [OPUS]", "(2001) - Best Live [Live] [OPUS]"),
    ],
)
def test_album_tag_drops_the_index_and_keeps_the_mark(name: str, expected: str) -> None:
    """A browser sorts on the index; a player sorts on the tag.

    The index would go stale in the tag the moment the discography
    renumbered, where the mark and the year are what make a player list
    favourites first and chronological after.

    Args:
        name: A settled playlist folder's name.
        expected: The Album tag it should carry.
    """
    assert album_tag(name) == expected


# ==================================================================================== #
#                                      PLANNING                                        #
# ==================================================================================== #
def test_a_matched_album_takes_the_discography_name(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The discography decides the name; the playlist decides the place.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "\u00a901. (1993) - Kind of Blue [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    folder: Path = album("loose/Miles Davis - Kind of Blue", tag="Kind of Blue")

    result = plan([(folder, home)], [disco])

    assert len(result.matches) == 1
    assert result.matches[0].target == home / "\u00a901. (1993) - Kind of Blue [FLAC]"


def test_folders_claiming_one_album_are_all_refused(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """Two folders for one album is not something a name can settle.

    A converter that writes one album's tags across a whole batch makes
    every folder claim the same record. Guessing which is which would
    file sixteen albums under the wrong names.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "01. (1991) - Sound of the Earth [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    first: Path = album("loose/one", tag="Sound of the Earth")
    second: Path = album("loose/two", tag="Sound of the Earth")

    result = plan([(first, home), (second, home)], [disco])

    assert result.matches == ()
    assert result.contested == ((disco, (first, second)),)


def test_a_copy_with_a_curly_apostrophe_matches(album: Callable[..., Path], tmp_path: Path) -> None:
    """The Fela Kuti case: the copy's tag says "\u2019", the discography "'".

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "43. (1986) - Teacher Don't Teach Me Nonsense [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    folder: Path = album(
        "loose/Fela Kuti - 1986 - Teacher Don\u2019t Teach Me Nonsense",
        tag="Teacher Don\u2019t Teach Me Nonsense",
    )

    result = plan([(folder, home)], [disco])

    assert result.unmatched == ()
    assert [match.album for match in result.matches] == [folder]


def test_two_folders_of_one_title_are_told_apart_by_year(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The Coltrane case: 1957 and 1962 are two records, not one contested.

    The discography holds only the 1962 one, so that folder matches and
    the 1957 one is an album the discography does not have.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "20. (1962-11) - Coltrane [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    older: Path = album("loose/John Coltrane - 1957 - Coltrane (FLAC)", tag="Coltrane")
    newer: Path = album("loose/John Coltrane - 1962 - Coltrane", tag="Coltrane")
    for folder, date in ((older, "1957"), (newer, "1962-11-01")):
        for track in folder.glob("*.flac"):
            metadata.write(track, {Tag.DATE: date})

    result = plan([(older, home), (newer, home)], [disco])

    assert result.contested == ()
    assert [match.album for match in result.matches] == [newer]
    assert result.unmatched == (older,)


def test_a_title_two_albums_share_is_settled_by_year(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The Brian Bennett case: one copy, two discography albums years apart.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    first: Path = tmp_path / "disco" / "12. (1979) - The World Around Us [FLAC]"
    second: Path = tmp_path / "disco" / "FLAC" / "27. (1998) - The World Around Us [FLAC]"
    first.mkdir(parents=True)
    second.mkdir(parents=True)
    home: Path = tmp_path / "home"
    folder: Path = album("loose/Brian Bennett - The World Around Us", tag="The World Around Us")
    metadata.write(next(folder.glob("*.flac")), {Tag.DATE: "1998"})

    result = plan([(folder, home)], [first, second])

    assert result.ambiguous == ()
    assert [match.source for match in result.matches] == [second]


def test_folders_without_a_year_stay_contested(album: Callable[..., Path], tmp_path: Path) -> None:
    """One claimant with no Date tag cannot be ruled out, so nothing is guessed.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "20. (1962) - Coltrane [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    dated: Path = album("loose/one", tag="Coltrane")
    undated: Path = album("loose/two", tag="Coltrane")
    metadata.write(next(dated.glob("*.flac")), {Tag.DATE: "1962"})

    result = plan([(dated, home), (undated, home)], [disco])

    assert result.matches == ()
    assert result.contested == ((disco, (dated, undated)),)


def test_a_refused_folder_is_never_moved(album: Callable[..., Path], tmp_path: Path) -> None:
    """Nothing matched means nothing written, which is the whole safety rule.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "01. (1991) - Sound of the Earth [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    first: Path = album("loose/one", tag="Sound of the Earth")
    second: Path = album("loose/two", tag="Sound of the Earth")

    report = apply(plan([(first, home), (second, home)], [disco]))

    assert report.moved == 0
    assert first.is_dir()
    assert second.is_dir()
    assert not home.exists()


def test_a_singles_collection_split_by_year_is_gathered(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The one contest that is not a disagreement, and must not be refused.

    A singles collection carries no year, so a converter naming folders
    from tags splits it into one per year -- every one of them tagged
    "Singles", every one claiming the same album. Refused as contested,
    an artist's whole singles pile never reached the playlist.

    Handed in reverse, to pin that the folder kept is the first by name
    rather than the first offered -- a re-run has to gather into the
    same one.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "00. Singles"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    first: Path = album("loose/Pop Smoke - 2019 - Singles", tag="Singles", tracks=2)
    second: Path = album("loose/Pop Smoke - 2021 - Singles", tag="Singles", tracks=2)
    for track in sorted(second.iterdir()):
        _ = track.rename(track.with_name(f"2021 - {track.name}"))

    result = plan([(second, home), (first, home)], [disco])

    assert result.contested == ()
    assert [merge.into for merge in result.merges] == [first]
    assert result.merges[0].absorbed == (second,)
    assert [match.album for match in result.matches] == [first]


def test_a_gathered_single_never_overwrites_one_already_there(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """Two singles of one filename would be one release lost for good.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "00. Singles"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    first: Path = album("loose/Artist - 2019 - Singles", tag="Singles")
    second: Path = album("loose/Artist - 2021 - Singles", tag="Singles")

    result = plan([(first, home), (second, home)], [disco])

    assert result.merges[0].moves == ()
    assert result.merges[0].absorbed == ()
    assert result.blocked == (second / "01.flac",)


def test_applying_gathers_the_singles_and_clears_the_emptied_folder(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The gather happens before the fold, since the kept folder then moves.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "00. Singles"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    first: Path = album("loose/Pop Smoke - 2019 - Singles", tag="Singles", tracks=2)
    second: Path = album("loose/Pop Smoke - 2021 - Singles", tag="Singles", tracks=2)
    for track in sorted(second.iterdir()):
        _ = track.rename(track.with_name(f"2021 - {track.name}"))

    report = apply(plan([(first, home), (second, home)], [disco]))

    assert report.gathered == 2
    assert report.removed == 1
    assert not second.exists()
    assert len(list((home / "00. Singles").glob("*.flac"))) == 4


def test_an_unmatched_folder_is_reported_not_placed(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A folder the discography does not know is left exactly where it is.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "01. (1993) - Kind of Blue [FLAC]"
    disco.mkdir(parents=True)
    folder: Path = album("loose/Something Else", tag="Something Else")

    result = plan([(folder, tmp_path / "home")], [disco])

    assert result.matches == ()
    assert result.unmatched == (folder,)


def test_an_ep_matches_the_album_it_was_converted_from(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """The two halves of the EP marker's journey have to meet.

    The discography side is keyed by `album_title` and the converted side
    by its Album tag, which is that same title as the discography wrote
    it. Strip the marker from one and not the other and every EP in the
    playlist reports as matching nothing.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "03. (2013) - Summer Knights (EP) [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    folder: Path = album("loose/Joey - Summer Knights", tag="Summer Knights (EP)")

    result = plan([(folder, home)], [disco])

    assert len(result.matches) == 1
    assert result.matches[0].target == home / "03. (2013) - Summer Knights (EP) [FLAC]"


def test_a_copy_tagged_before_the_brackets_were_settled_still_matches(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A converted copy keeps the "[Live]" it was tagged with until the next sync.

    The discography has since written it "(Live)", so the two keys only
    meet if the converted side settles its brackets the same way.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "45. (1971) - Live-Evil (Live) [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    folder: Path = album("loose/Miles Davis - Live-Evil", tag="Live-Evil [Live]")

    result = plan([(folder, home)], [disco])

    assert result.unmatched == ()
    assert len(result.matches) == 1


def test_an_ep_does_not_match_the_album_that_shares_its_name(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """Two records of one name are told apart by the marker, not confused by it.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "04. (2013) - Summer Knights [FLAC]"
    disco.mkdir(parents=True)
    folder: Path = album("loose/the ep", tag="Summer Knights (EP)")

    result = plan([(folder, tmp_path / "home")], [disco])

    assert result.matches == ()
    assert result.unmatched == (folder,)


def test_an_album_already_in_place_is_not_pending(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A second run finds nothing to do, which is what makes this a sync.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "01. (1993) - Kind of Blue [FLAC]"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    folder: Path = album("home/01. (1993) - Kind of Blue [FLAC]", tag="Kind of Blue")

    result = plan([(folder, home)], [disco])

    assert len(result.matches) == 1
    assert result.pending == ()


# ==================================================================================== #
#                                        COVERS                                        #
# ==================================================================================== #
def embed(track: Path, data: bytes) -> None:
    """Give a track a front cover.

    Args:
        track: The audio file to write into.
        data: The image bytes to embed.
    """
    cover = artwork.read(data)
    assert cover is not None
    metadata.write_cover(track, cover)


def test_the_art_the_tracks_carry_is_written_beside_them(album: Callable[..., Path]) -> None:
    """The phone that will not read embedded art looks for a file instead.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Kind of Blue")
    embed(folder / "01.flac", encode(600))

    result = plan_covers([folder])

    assert len(result.writes) == 1
    assert result.writes[0].target == folder / COVER_NAME
    assert result.without_artwork == ()


def test_an_album_holding_the_right_bytes_is_left_out(album: Callable[..., Path]) -> None:
    """A second run writes nothing, which is what makes this a sync.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Kind of Blue")
    embed(folder / "01.flac", encode(600))
    _ = apply_covers(plan_covers([folder]))

    assert plan_covers([folder]).writes == ()


def test_stale_bytes_are_replaced(album: Callable[..., Path]) -> None:
    """Re-arting an album upstream has to reach the playlist.

    The counterpart to leaving a settled album alone: the test above
    would pass just as well if nothing were ever written twice.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Kind of Blue")
    embed(folder / "01.flac", encode(600, seed=1))
    _ = (folder / COVER_NAME).write_bytes(encode(600, seed=2))

    assert len(plan_covers([folder]).writes) == 1


def test_an_album_whose_tracks_carry_no_art_is_named(album: Callable[..., Path]) -> None:
    """Nothing to write is worth saying: it is the one thing to go and fix.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Bare")

    result = plan_covers([folder])

    assert result.writes == ()
    assert result.without_artwork == (folder,)


def test_art_deeper_than_a_disc_is_not_the_folder_s_own(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """A folder holding albums has no artwork of its own.

    The same limit `identity` keeps, and for the same reason: a recursive
    read would take art from some track buried inside and write it out as
    though it belonged to the whole tree.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    inner: Path = album("drop/Miles Davis - Kind of Blue")
    embed(inner / "01.flac", encode(600))
    drop: Path = tmp_path / "drop"

    result = plan_covers([drop])

    assert result.writes == ()
    assert result.without_artwork == (drop,)


def test_a_png_cover_is_written_as_jpeg(album: Callable[..., Path]) -> None:
    """The file is always "cover.jpg", so the bytes had better be one.

    Players read this one by extension rather than by content, so a PNG
    saved under it is a name that lies.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Kind of Blue")
    embed(folder / "01.flac", encode(600, fmt="PNG"))

    written = plan_covers([folder]).writes[0]

    assert written.target.name == COVER_NAME
    assert written.data.startswith(b"\xff\xd8\xff")


def test_applying_writes_the_file(album: Callable[..., Path]) -> None:
    """The bytes on disk are the ones the tracks were carrying.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Kind of Blue")
    art: bytes = encode(600)
    embed(folder / "01.flac", art)

    report = apply_covers(plan_covers([folder]))

    assert report.written == 1
    assert (folder / COVER_NAME).read_bytes() == art


def test_a_claimed_track_s_art_does_not_become_the_album_s(album: Callable[..., Path]) -> None:
    """One track holding a single's cover must not speak for the record.

    `covers` lets a numbered image claim the track it was named for, so
    the tracks of one album no longer agree. Taking the first readable
    cover -- which is what this did -- wrote the single's art out as the
    album's whenever it sorted first, which for track 01 it always does.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Melt My Eyez", tracks=4)
    embed(folder / "01.flac", encode(600, seed=2))
    for name in ("02.flac", "03.flac", "04.flac"):
        embed(folder / name, encode(600, seed=1))

    _ = apply_covers(plan_covers([folder]))

    assert (folder / COVER_NAME).read_bytes() == encode(600, seed=1)


def test_a_claimed_track_keeps_a_file_of_its_own(album: Callable[..., Path]) -> None:
    """The discography keeps that image beside the track, so this does too.

    `covers._claim` renames the numbered image to the track's stem rather
    than deleting it. A playlist folder holding only "cover.jpg" would
    show the album's art against a track that is not the album's.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Melt My Eyez", tracks=4)
    embed(folder / "01.flac", encode(600, seed=2))
    for name in ("02.flac", "03.flac", "04.flac"):
        embed(folder / name, encode(600, seed=1))

    _ = apply_covers(plan_covers([folder]))

    assert (folder / "01.jpg").read_bytes() == encode(600, seed=2)
    assert not (folder / "02.jpg").exists()


def test_a_singles_folder_gets_one_file_per_track(album: Callable[..., Path]) -> None:
    """Several releases sharing a folder, not one release in several files.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("00. Singles")
    first: Path = folder / "Song A.flac"
    second: Path = folder / "Song B.flac"
    silence(first)
    silence(second)
    embed(first, encode(600, seed=1))
    embed(second, encode(600, seed=2))

    result = plan_covers([folder])
    _ = apply_covers(result)

    assert (folder / "Song A.jpg").is_file()
    assert (folder / "Song B.jpg").is_file()
    assert not (folder / COVER_NAME).exists()
    assert (folder / "Song A.jpg").read_bytes() != (folder / "Song B.jpg").read_bytes()


def test_a_write_that_fails_is_reported(album: Callable[..., Path]) -> None:
    """One unwritable folder must not cost the rest their artwork.

    Args:
        album: Factory building an album folder.
    """
    folder: Path = album("Kind of Blue")
    embed(folder / "01.flac", encode(600))
    # A directory of that name refuses the write on every platform.
    (folder / COVER_NAME).mkdir()

    report = apply_covers(plan_covers([folder]))

    assert report.written == 0
    assert [path for path, _ in report.failures] == [folder / COVER_NAME]


def test_a_singles_collection_takes_no_quality_word(album: Callable[..., Path]) -> None:
    """One artist keeps one singles pile, whatever formats it is made of.

    The discography refuses it a quality word for that reason, dropping a
    stale one rather than settling it. The playlist holds one pile too,
    so a "[OPUS]" here would say a difference that does not exist -- and
    two folders differing only by it would be the same collection twice.

    Args:
        album: Factory building an album folder.
    """
    disco: Path = album("disco/00. Singles", tracks=1)
    converted: Path = album("loose/Artist - 2019 - Singles", tracks=1)

    assert settled_name(disco, converted) == "00. Singles"


def test_a_singles_collection_settled_with_a_quality_word_still_matches(
    album: Callable[..., Path], tmp_path: Path
) -> None:
    """An earlier run gave the pile a "[OPUS]", and its tag says so.

    `album_tag` writes the folder's own name into the Album tag, so a
    collection settled under the old rule carries "Singles [OPUS]". That
    conforms to nothing -- no year, no index -- so it was returned
    unpeeled, matched no album, and sat in the playlist reported as a
    stranger while the folder it should have been renamed to went
    unwritten.

    Args:
        album: Factory building an album folder.
        tmp_path: Pytest's per-test temporary directory.
    """
    disco: Path = tmp_path / "disco" / "00. Singles"
    disco.mkdir(parents=True)
    home: Path = tmp_path / "home"
    stale: Path = album("home/00. Singles [OPUS]", tag="Singles [OPUS]")

    result = plan([(stale, home)], [disco])

    assert result.unmatched == ()
    assert [match.target.name for match in result.matches] == ["00. Singles"]


# ==================================================================================== #
#                                    TRACK NAMING                                      #
# ==================================================================================== #
def test_a_single_takes_the_name_of_its_discography_track(album: Callable[..., Path]) -> None:
    """A converter numbers a single as though it were track one of a record.

    The discography settles a single to a date and a title, deliberately
    refusing to give it a position it does not have. The playlist copy
    comes back as "01.flac", which says the opposite.

    Args:
        album: Factory building an album folder.
    """
    disco: Path = album("disco/00. Singles", tracks=2)
    played: Path = album("home/00. Singles", tracks=2)
    # The pairing keys on the track number, so both sides need one --
    # a single carries its own, which is all it has to be found by.
    for folder in (disco, played):
        for index, track in enumerate(sorted(folder.glob("*.flac")), start=1):
            metadata.write(track, {Tag.TRACK: f"{index:02d}"})

    stems: tuple[str, str] = ("(2019-06) - Flexin'", "(2021-02) - Ap")
    for track, stem in zip(sorted(disco.glob("*.flac")), stems, strict=True):
        _ = track.rename(track.with_name(f"{stem}.flac"))

    report = apply_names(plan_names(Match(album=played, target=played, source=disco)))

    assert report.renamed == 2
    assert sorted(path.name for path in played.glob("*.flac")) == [
        f"{stems[0]}.flac",
        f"{stems[1]}.flac",
    ]


def test_an_ordinary_album_takes_its_twins_names(album: Callable[..., Path]) -> None:
    """Every file follows the discography, disc prefix and all.

    The discography's names already carry the prefix `organize` put on
    them, so copying the name is what puts it here -- paired by disc and
    track number, which is why two tracks numbered "01" still land apart.

    Args:
        album: Factory building an album folder.
    """
    disco: Path = album("disco/01. (1959) - Kind of Blue [FLAC]", tracks=2)
    played: Path = album("home/01. (1959) - Kind of Blue [OPUS]", tracks=2)
    for folder in (disco, played):
        for disc, track in enumerate(sorted(folder.glob("*.flac")), start=1):
            metadata.write(track, {Tag.DISC: str(disc), Tag.TRACK: "01"})

    stems: tuple[str, str] = ("1.01 - So What", "2.01 - Freddie Freeloader")
    for track, stem in zip(sorted(disco.glob("*.flac")), stems, strict=True):
        _ = track.rename(track.with_name(f"{stem}.flac"))

    report = apply_names(plan_names(Match(album=played, target=played, source=disco)))

    assert report.renamed == 2
    assert sorted(path.name for path in played.glob("*.flac")) == [f"{stem}.flac" for stem in stems]


def test_a_copy_without_its_disc_tags_still_pairs(album: Callable[..., Path]) -> None:
    """Numbered straight through, the disc is not needed to tell tracks apart.

    The "Big Fun" case: the discography tags discs 1 and 2, the copy
    carries no disc at all, and both number 01-04 across the set. Keyed
    on the disc, nothing paired -- and since pairing is what carries the
    Disc tag across, nothing ever would.

    Args:
        album: Factory building an album folder.
    """
    disco: Path = album("disco/47. (1974) - Big Fun (Re.) [FLAC]", tracks=4)
    played: Path = album("home/47. (1974) - Big Fun (Re.) [OPUS]", tracks=4)
    stems: list[str] = ["1.01 - A", "1.02 - B", "2.03 - C", "2.04 - D"]
    for index, (track, stem) in enumerate(zip(sorted(disco.glob("*.flac")), stems, strict=True)):
        metadata.write(track, {Tag.DISC: stem[0], Tag.TRACK: f"{index + 1:02d}"})
        _ = track.rename(track.with_name(f"{stem}.flac"))
    for index, track in enumerate(sorted(played.glob("*.flac"))):
        metadata.write(track, {Tag.TRACK: f"{index + 1:02d}"})

    report = apply_names(plan_names(Match(album=played, target=played, source=disco)))

    assert report.renamed == 4
    assert sorted(path.name for path in played.glob("*.flac")) == [f"{stem}.flac" for stem in stems]


def test_every_track_sharing_a_number_is_reported(album: Callable[..., Path]) -> None:
    """Two tracks numbered "01" are both unpaired -- neither is silently dropped.

    Args:
        album: Factory building an album folder.
    """
    disco: Path = album("disco/45. (1966) - Ascension [FLAC]", tracks=2)
    played: Path = album("home/John Coltrane - 1966 - Ascension", tracks=2)
    for index, track in enumerate(sorted(disco.glob("*.flac"))):
        metadata.write(track, {Tag.TRACK: f"{index + 1:02d}"})
    for track in played.glob("*.flac"):
        metadata.write(track, {Tag.TRACK: "01"})

    loose = unpaired(Match(album=played, target=played, source=disco))

    assert sorted(loose) == sorted(played.glob("*.flac"))


def test_numbers_repeating_across_discs_still_need_the_disc(album: Callable[..., Path]) -> None:
    """Two "01"s with no disc to tell them apart are refused, not guessed.

    Args:
        album: Factory building an album folder.
    """
    disco: Path = album("disco/01. (1970) - Bitches Brew [FLAC]", tracks=4)
    played: Path = album("home/01. (1970) - Bitches Brew [OPUS]", tracks=4)
    for index, track in enumerate(sorted(disco.glob("*.flac"))):
        metadata.write(track, {Tag.DISC: str(index // 2 + 1), Tag.TRACK: f"{index % 2 + 1:02d}"})
    for index, track in enumerate(sorted(played.glob("*.flac"))):
        metadata.write(track, {Tag.TRACK: f"{index % 2 + 1:02d}"})

    name_plan = plan_names(Match(album=played, target=played, source=disco))

    assert name_plan.renames == ()


def test_a_second_run_renames_nothing(album: Callable[..., Path]) -> None:
    """Already named after its twins, the folder is left exactly as it is.

    Args:
        album: Factory building an album folder.
    """
    disco: Path = album("disco/00. Singles", tracks=1)
    played: Path = album("home/00. Singles", tracks=1)
    for folder in (disco, played):
        metadata.write(next(folder.glob("*.flac")), {Tag.TRACK: "01"})
    # Settled on the discography side, so there is a name to take. Left
    # as "01.flac" the two would already agree and the first run would
    # rename nothing, which is not what this pins.
    twin: Path = next(disco.glob("*.flac"))
    _ = twin.rename(twin.with_name("(2019-06) - Flexin'.flac"))

    settled: Match = Match(album=played, target=played, source=disco)
    renamed = apply_names(plan_names(settled)).renamed

    assert renamed == 1
    assert plan_names(settled).renames == ()
