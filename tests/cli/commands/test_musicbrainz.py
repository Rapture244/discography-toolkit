# tests/cli/commands/test_musicbrainz.py
"""Tests for the ladder `rapt musicbrainz` climbs to settle an album.

No network: the release a folder names is handed in as MusicBrainz would
return it, so what is tested is the matching -- which files are settled,
which are refused, and that the refusal says why. Every case here is one
where a wrong title would otherwise have been written.
"""

from __future__ import annotations

from pathlib import Path

from mutagen.flac import FLAC
from typer.testing import CliRunner

from discography_toolkit.cli.commands import musicbrainz as command
from discography_toolkit.cli.main import app
from discography_toolkit.core import metadata, musicbrainz as musicbrainz_api
from discography_toolkit.core.metadata import Identifiers, Tag

import pytest
from tests.helpers import silence

ALBUM: Path = Path("Album")
RELEASE: str = "release-1"


# ==================================================================================== #
#                                       FIXTURES                                       #
# ==================================================================================== #
def release_of(*tracks: tuple[str, str, str]) -> musicbrainz_api.Release:
    """Build a release from `(track id, isrc, title)` triples.

    Args:
        tracks: Each track's id, its recording's ISRC, and its title.

    Returns:
        The release, every track credited to "Artist".
    """
    return musicbrainz_api.Release(
        tracks=tuple(
            musicbrainz_api.ReleaseTrack(
                track_id=track_id,
                isrcs=frozenset({isrc}) if isrc else frozenset(),
                credited=musicbrainz_api.Credited(artist="Artist", title=title),
            )
            for track_id, isrc, title in tracks
        )
    )


@pytest.fixture()
def serve(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Answer every release fetch with a four-track release, and record the asks.

    Args:
        monkeypatch: Pytest's attribute patcher.

    Returns:
        The release ids asked about, in order -- empty when nothing was.
    """
    asked: list[str] = []
    release = release_of(
        ("t1", "ISRC1", "Song 1"),
        ("t2", "ISRC2", "Song 2"),
        ("t3", "ISRC3", "Song 3"),
        ("t4", "ISRC4", "Song 4"),
    )

    def releases_for(
        release_ids: list[str],
    ) -> tuple[dict[str, musicbrainz_api.Release], dict[str, str]]:
        asked.extend(release_ids)
        return dict.fromkeys(release_ids, release), {}

    def release_for_barcode(_barcode: str) -> str:
        return RELEASE

    monkeypatch.setattr(musicbrainz_api, "releases_for", releases_for)
    monkeypatch.setattr(musicbrainz_api, "release_for_barcode", release_for_barcode)
    return asked


def settle(files: dict[str, Identifiers], album: Path = ALBUM) -> tuple[dict[str, str], str]:
    """Run the ladder on one album and read back titles by file name.

    Args:
        files: Each file's name and the ids it carries.
        album: The folder the files sit in -- a real one only where the
            test needs the files themselves.

    Returns:
        Each settled file mapped to the title it would be given, and the
        reason the album was refused -- empty when it was settled.
    """
    identified: dict[Path, Identifiers] = {album / name: ids for name, ids in files.items()}
    credited, reason = command._settle(album, identified)  # pyright: ignore[reportPrivateUsage]
    return {track.name: found.title for track, found in credited.items()}, reason


# ==================================================================================== #
#                                    RUNG 1: TRACK ID                                  #
# ==================================================================================== #
def test_each_file_is_settled_by_its_release_track_id(serve: list[str]) -> None:
    """The exact rung: the id names the track, whatever order the files are in.

    Args:
        serve: The stubbed MusicBrainz, recording what it was asked.
    """
    titles, reason = settle(
        {
            "a.flac": Identifiers(release=RELEASE, track="t3"),
            "b.flac": Identifiers(release=RELEASE, track="t1"),
        }
    )

    assert reason == ""
    assert titles == {"a.flac": "Song 3", "b.flac": "Song 1"}
    assert serve == [RELEASE]


def test_two_files_carrying_one_track_id_are_refused(serve: list[str]) -> None:
    """A copied tag puts one track's id on two files; neither is credited.

    Args:
        serve: The stubbed MusicBrainz.
    """
    _ = serve
    titles, reason = settle(
        {
            "c.flac": Identifiers(release=RELEASE, track="t3"),
            "d - really track 4.flac": Identifiers(release=RELEASE, track="t3"),
        }
    )

    assert titles == {}
    assert "2 file(s) carry a release-track id another file carries too" in reason


# ==================================================================================== #
#                                      RUNG 2: ISRC                                    #
# ==================================================================================== #
def test_each_file_is_settled_by_its_isrc(serve: list[str]) -> None:
    """With no track ids, the barcode's release is matched by recording.

    Args:
        serve: The stubbed MusicBrainz.
    """
    _ = serve
    titles, reason = settle(
        {
            "a.flac": Identifiers(barcode="0123", isrc="ISRC2"),
            "b.flac": Identifiers(barcode="0123", isrc="ISRC4"),
        }
    )

    assert reason == ""
    assert titles == {"a.flac": "Song 2", "b.flac": "Song 4"}


def test_two_files_naming_one_track_by_isrc_are_refused(serve: list[str]) -> None:
    """The same copied-tag mistake, through the other handle.

    Args:
        serve: The stubbed MusicBrainz.
    """
    _ = serve
    titles, reason = settle(
        {
            "c.flac": Identifiers(barcode="0123", isrc="ISRC3"),
            "d.flac": Identifiers(barcode="0123", isrc="ISRC3"),
        }
    )

    assert titles == {}
    assert "2 file(s) name by ISRC a track another file names too" in reason


# ==================================================================================== #
#                                      REFUSALS                                        #
# ==================================================================================== #
def test_files_naming_two_releases_are_refused_before_asking(serve: list[str]) -> None:
    """A folder mixing editions is not settled through either of them.

    Args:
        serve: The stubbed MusicBrainz, which must not have been asked.
    """
    titles, reason = settle(
        {
            "a.flac": Identifiers(release="edition-15", track="t1", barcode="0123"),
            "b.flac": Identifiers(release="edition-18", track="t2", barcode="0123"),
        }
    )

    assert titles == {}
    assert reason == "its files name 2 different releases"
    assert serve == []


def test_files_carrying_two_barcodes_are_refused(serve: list[str]) -> None:
    """Two barcodes is two products; neither names the folder.

    Args:
        serve: The stubbed MusicBrainz.
    """
    titles, reason = settle(
        {
            "a.flac": Identifiers(barcode="0123"),
            "b.flac": Identifiers(barcode="4567"),
        }
    )

    assert titles == {}
    assert reason == "its files carry 2 different barcodes"
    assert serve == []


def test_a_complete_folder_is_not_matched_by_running_order(
    serve: list[str], tmp_path: Path
) -> None:
    """Four real files numbered 1 to 4, for a four-track release, and no id.

    The count matching once let those numbers stand in for an id. It no
    longer does: the album is refused, and the reason names both rungs.

    Args:
        serve: The stubbed MusicBrainz.
        tmp_path: Pytest's per-test temporary directory.
    """
    _ = serve
    album: Path = tmp_path / "Album"
    for number in range(1, 5):
        track: Path = album / f"0{number}.flac"
        silence(track)
        metadata.write(track, {Tag.TRACK: str(number)})

    titles, reason = settle(
        {f"0{n}.flac": Identifiers(barcode="0123") for n in range(1, 5)}, album=album
    )

    assert titles == {}
    assert "4 of 4 file(s) carry no release-track id of it" in reason
    assert "4 of 4 file(s) carry no ISRC naming one track of it" in reason


# ==================================================================================== #
#                                    THE ALBUM LINES                                   #
# ==================================================================================== #
def identified_track(path: Path, track_id: str, *, artist: str = "", title: str = "") -> None:
    """Write a silent FLAC carrying Picard's two ids, and optionally a credit.

    Args:
        path: Where to write it.
        track_id: Its release-track id on `RELEASE`.
        artist: An Artist tag it already carries.
        title: A Title tag it already carries.
    """
    silence(path)
    audio = FLAC(path)
    audio["musicbrainz_albumid"] = RELEASE
    audio["musicbrainz_releasetrackid"] = track_id
    if artist:
        audio["artist"] = artist
    if title:
        audio["title"] = title
    audio.save()


def test_each_album_gets_its_own_line_under_its_artist(serve: list[str], tmp_path: Path) -> None:
    """The preview names every album and what it comes to, then asks.

    Args:
        serve: The stubbed MusicBrainz.
        tmp_path: Pytest's per-test temporary directory.
    """
    _ = serve
    artist: Path = tmp_path / "SAINT JHN - [3 \u2022 3F \u2022 0L \u2022 0M]"
    tagging: Path = artist / "01. (2018) - Collection One [FLAC]"
    identified_track(tagging / "01.flac", "t1")
    identified_track(tagging / "02.flac", "t2")
    settled: Path = artist / "02. (2019) - Ghetto Lenny's Love Songs [FLAC]"
    identified_track(settled / "01.flac", "t3", artist="Artist", title="Song 3")
    bare: Path = artist / "FLAC" / "03. (2021) - While the World Was Burning [FLAC]"
    silence(bare / "01.flac")

    result = CliRunner().invoke(app, ["musicbrainz", "--path", str(artist)], input="n\n")

    lines: list[str] = [line.strip() for line in result.output.splitlines()]
    nested: str = str(Path("FLAC", bare.name))
    expected: dict[str, str] = {
        "01. (2018) - Collection One [FLAC]": "2/2 to tag",
        "02. (2019) - Ghetto Lenny's Love Songs [FLAC]": "already correct (1)",
        nested: "refused: no MusicBrainz id or barcode",
    }
    for label, outcome in expected.items():
        assert any(line.startswith(label) and line.endswith(outcome) for line in lines), label
    assert lines.index("SAINT JHN") < min(
        index for index, line in enumerate(lines) if line.startswith(tuple(expected))
    )
    assert "2 to tag" in lines
    # Asked, answered no: the preview comes before the question, and
    # nothing is written without a yes.
    assert "Write Artist and Title to 2 file(s)?" in result.output
    assert "No changes made." in result.output
