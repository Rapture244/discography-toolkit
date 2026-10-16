# tests/operations/test_track_naming.py
"""Tests for settling audio filenames.

Run against real files. Ordinary tracks need no audio content -- they
are only ever looked at, never renamed -- so they are empty files. The
singles need silent FLACs, since a single's name is read out of its own
tags, and every rename, clash and staging step is driven through them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from discography_toolkit.core import metadata
from discography_toolkit.core.metadata import Tag
from discography_toolkit.operations import track_naming

import pytest
from tests.helpers import silence

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


# ==================================================================================== #
#                                       FIXTURES                                       #
# ==================================================================================== #
@pytest.fixture()
def album(tmp_path: Path) -> Callable[..., list[Path]]:
    """Return a factory making files in a folder and handing back their paths.

    Skips the test outright if the requested names can't coexist on the
    host filesystem -- e.g. two names differing only by case on NTFS or
    a case-insensitive APFS volume, where the second `touch()` just
    re-touches the first file instead of creating a second one. That is
    a property of the disk under the test runner, not of the code under
    test, so letting the test fail would blame the wrong thing.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        A callable taking filenames and returning their paths, in order.
    """

    def build(*filenames: str, folder: str = "album") -> list[Path]:
        base: Path = tmp_path / folder
        base.mkdir(exist_ok=True)
        made: list[Path] = []
        for name in filenames:
            track: Path = base / name
            track.touch()
            made.append(track)

        on_disk: set[str] = {child.name for child in base.iterdir()}
        if any(name not in on_disk for name in filenames):
            pytest.skip("host filesystem can't hold names differing only by case")

        return made

    return build


def names_on_disk(track: Path) -> list[str]:
    """List the filenames sitting beside a track, sorted.

    Args:
        track: Any file, used to find its folder.

    Returns:
        The visible sibling filenames.
    """
    return sorted(child.name for child in track.parent.iterdir() if child.name[0] != ".")


# ==================================================================================== #
#                                   ORDINARY TRACKS                                    #
# ==================================================================================== #
def test_an_ordinary_track_keeps_its_name(album: Callable[..., list[Path]]) -> None:
    """Singles naming leaves an album track out of its plan entirely.

    Its name is `plan_album_tracks`'s, built at the end of the run once
    the tags it reads are settled -- not here, from tags about to change.

    Args:
        album: Factory making files.
    """
    tracks: list[Path] = album(
        "01 - kind of blue.flac",
        "02 - SO  WHAT.flac",
        folder="01. (1959) - Kind of Blue",
    )

    result = track_naming.plan(tracks)

    assert result.outcomes == ()
    assert result.unnamed == ()


def test_an_ordinary_track_is_never_renamed(album: Callable[..., list[Path]]) -> None:
    """Applying the singles plan leaves every album track's name as found.

    Args:
        album: Factory making files.
    """
    tracks: list[Path] = album("01 - kind of blue.flac", folder="01. (1959) - Kind of Blue")

    report = track_naming.apply(track_naming.plan(tracks))

    assert report.renamed == 0
    assert names_on_disk(tracks[0]) == ["01 - kind of blue.flac"]


def test_progress_is_reported_for_every_track(album: Callable[..., list[Path]]) -> None:
    """Every track examined announces itself, the ones left alone included.

    Args:
        album: Factory making files.
    """
    tracks: list[Path] = album("a.flac", "b.flac")
    seen: list[Path] = []

    _ = track_naming.plan(tracks, on_progress=seen.append)

    assert seen == tracks


# ==================================================================================== #
#                                       SINGLES                                        #
# ==================================================================================== #
@pytest.fixture()
def singles(tmp_path: Path) -> Callable[..., list[Path]]:
    """Return a factory making tagged singles in a "00. Singles" folder.

    Real FLACs rather than empty files: a single's name is read out of
    its Date and Title, so there has to be something to read.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        A callable taking `(filename, date, title)` triples and
        returning the paths, in order.
    """

    def build(*tracks: tuple[str, str, str], folder: str = "00. Singles") -> list[Path]:
        base: Path = tmp_path / folder
        base.mkdir(parents=True, exist_ok=True)
        made: list[Path] = []
        for name, date, title in tracks:
            track: Path = base / name
            silence(track)
            metadata.write(track, {Tag.DATE: date, Tag.TITLE: title})
            made.append(track)
        return made

    return build


def test_a_single_is_named_from_its_own_tags(singles: Callable[..., list[Path]]) -> None:
    """The one name read out of the tags rather than the tags out of a name.

    A single shares its folder with every other single the artist put
    out, so nothing above it says what it is.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019-05", "some song"))

    outcome = track_naming.plan(tracks).outcomes[0]

    assert outcome.new_name == "(2019-05) - Some Song.flac"


def test_nothing_is_written_by_planning(singles: Callable[..., list[Path]]) -> None:
    """Planning reads the tags and the names, and touches nothing.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019-05", "Some Song"))

    _ = track_naming.plan(tracks)

    assert names_on_disk(tracks[0]) == ["whatever.flac"]


def test_a_single_dated_to_the_year_takes_no_month(
    singles: Callable[..., list[Path]],
) -> None:
    """The month is optional, exactly as it is on an album folder.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019", "Some Song"))

    assert track_naming.plan(tracks).outcomes[0].new_name == "(2019) - Some Song.flac"


def test_a_day_in_the_date_is_dropped(singles: Callable[..., list[Path]]) -> None:
    """The shelf sorts to the month, so a third component only lengthens it.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019-05-12", "Some Song"))

    assert track_naming.plan(tracks).outcomes[0].new_name == "(2019-05) - Some Song.flac"


def test_a_title_holding_a_slash_is_made_legal(singles: Callable[..., list[Path]]) -> None:
    """A title is free to hold what a filename cannot.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019", "AC/DC: Who Made Who?"))

    report = track_naming.apply(track_naming.plan(tracks))

    assert report.renamed == 1
    assert names_on_disk(tracks[0]) == ["(2019) - AC-DC - Who Made Who.flac"]


def test_a_single_with_no_date_is_left_alone_and_reported(
    singles: Callable[..., list[Path]],
) -> None:
    """A name built around a missing year would be a guess written to disk.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "", "Some Song"))

    result = track_naming.plan(tracks)

    assert result.unnamed == (tracks[0],)
    assert result.pending == ()
    assert names_on_disk(tracks[0]) == ["whatever.flac"]


def test_a_single_with_no_title_is_left_alone_and_reported(
    singles: Callable[..., list[Path]],
) -> None:
    """The same rule, for the other half of the name.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019", ""))

    result = track_naming.plan(tracks)

    assert result.unnamed == (tracks[0],)
    assert result.pending == ()


def test_two_singles_settling_on_one_name_collide(
    singles: Callable[..., list[Path]],
) -> None:
    """Two releases of one title in one month: neither takes the name.

    Which of them deserves it is not a rule's to pick.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(
        ("a.flac", "2019-05", "Some Song"),
        ("b.flac", "2019-05", "Some Song"),
    )

    result = track_naming.plan(tracks)

    assert result.pending == ()
    assert len(result.collisions) == 2


def test_renaming_a_single_is_idempotent(singles: Callable[..., list[Path]]) -> None:
    """A second run finds the name settled, which is what makes it repeatable.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019-05", "Some Song"))
    parent: Path = tracks[0].parent

    _ = track_naming.apply(track_naming.plan(tracks))

    assert track_naming.plan(list(parent.iterdir())).pending == ()


# ==================================================================================== #
#                                      COLLISIONS                                      #
# ==================================================================================== #
def test_a_target_held_by_a_settled_file_collides(singles: Callable[..., list[Path]]) -> None:
    """A name already on disk, not itself moving, blocks the rename.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(
        ("(2019-05) - Some Song.flac", "2019-05", "Some Song"),
        ("b.flac", "2019-05", "Some Song"),
    )

    result = track_naming.plan(tracks)

    # The settled one stays put; "b.flac" would need its name and cannot
    # have it.
    assert [outcome.track.name for outcome in result.collisions] == ["b.flac"]
    assert result.pending == ()


def test_same_name_in_different_folders_does_not_collide(
    singles: Callable[..., list[Path]],
) -> None:
    """A name is unique only within its folder; two artists may share one.

    Args:
        singles: Factory making tagged singles.
    """
    first: list[Path] = singles(("a.flac", "2019", "Some Song"), folder="One/00. Singles")
    second: list[Path] = singles(("a.flac", "2019", "Some Song"), folder="Two/00. Singles")

    result = track_naming.plan([*first, *second])

    assert result.collisions == ()
    assert len(result.pending) == 2


def test_a_collision_is_not_renamed(singles: Callable[..., list[Path]]) -> None:
    """Applying touches only the safe renames; the clash is left in place.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(
        ("a.flac", "2019-05", "Some Song"),
        ("b.flac", "2019-05", "Some Song"),
    )

    _ = track_naming.apply(track_naming.plan(tracks))

    # Both files survive under the names they had: neither took the
    # contested one, so nothing could be written over.
    assert names_on_disk(tracks[0]) == ["a.flac", "b.flac"]


# ==================================================================================== #
#                                       APPLYING                                       #
# ==================================================================================== #
def test_applying_renames_the_files(singles: Callable[..., list[Path]]) -> None:
    """The files on disk take the names built from their tags.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(
        ("a.flac", "2019-05", "Some Song"),
        ("b.flac", "2020", "Other Song"),
    )

    report = track_naming.apply(track_naming.plan(tracks))

    assert report.renamed == 2
    assert names_on_disk(tracks[0]) == ["(2019-05) - Some Song.flac", "(2020) - Other Song.flac"]


def test_a_case_only_change_is_applied(singles: Callable[..., list[Path]]) -> None:
    """A change of case alone still lands, routed through a staging name.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("(2019-05) - some song.flac", "2019-05", "Some Song"))

    report = track_naming.apply(track_naming.plan(tracks))

    assert report.renamed == 1
    assert names_on_disk(tracks[0]) == ["(2019-05) - Some Song.flac"]


def test_applying_leaves_no_staging_names(singles: Callable[..., list[Path]]) -> None:
    """A finished run shows only final names, no half-renamed files.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("(2019-05) - some song.flac", "2019-05", "Some Song"))

    _ = track_naming.apply(track_naming.plan(tracks))

    assert all(not name.startswith(".") for name in names_on_disk(tracks[0]))


def test_a_case_only_change_routes_through_staging(
    singles: Callable[..., list[Path]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A case-only rename goes via a staging name, not straight across.

    On a case-sensitive host the two are indistinguishable by result, so
    the code path itself is checked: the staging step is what makes the
    rename unambiguous on the case-insensitive filesystems this runs on.

    Args:
        singles: Factory making tagged singles.
        monkeypatch: Pytest's attribute patcher.
    """
    tracks: list[Path] = singles(("(2019-05) - some song.flac", "2019-05", "Some Song"))
    moves: list[tuple[str, str]] = []
    real_rename = type(tracks[0]).rename

    def spy(self: Path, target: Path) -> Path:
        moves.append((self.name, target.name))
        return real_rename(self, target)

    monkeypatch.setattr(type(tracks[0]), "rename", spy)
    _ = track_naming.apply(track_naming.plan(tracks))

    assert any(after.startswith(".__track_naming__") for _, after in moves)
    assert moves[-1][1] == "(2019-05) - Some Song.flac"


def test_a_plain_change_does_not_stage(
    singles: Callable[..., list[Path]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A change that alters more than case is a single, direct rename.

    Args:
        singles: Factory making tagged singles.
        monkeypatch: Pytest's attribute patcher.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019-05", "Some Song"))
    moves: list[tuple[str, str]] = []
    real_rename = type(tracks[0]).rename

    def spy(self: Path, target: Path) -> Path:
        moves.append((self.name, target.name))
        return real_rename(self, target)

    monkeypatch.setattr(type(tracks[0]), "rename", spy)
    _ = track_naming.apply(track_naming.plan(tracks))

    assert len(moves) == 1
    assert not any(after.startswith(".__track_naming__") for _, after in moves)


def test_a_failed_rename_is_reported(singles: Callable[..., list[Path]]) -> None:
    """A file removed after planning fails to rename, and the run goes on.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(
        ("gone.flac", "2019", "Gone"),
        ("here.flac", "2020", "Here"),
    )
    plan = track_naming.plan(tracks)
    tracks[0].unlink()

    report = track_naming.apply(plan)

    assert report.renamed == 1
    assert len(report.failures) == 1
    assert report.failures[0][0] == tracks[0]
    assert "(2020) - Here.flac" in names_on_disk(tracks[1])


def test_progress_is_reported_for_every_rename(singles: Callable[..., list[Path]]) -> None:
    """Every file touched announces itself, so a bar can be sized from the plan.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("a.flac", "2019", "A"), ("b.flac", "2020", "B"))
    plan = track_naming.plan(tracks)
    seen: list[Path] = []

    _ = track_naming.apply(plan, on_progress=seen.append)

    assert seen == [o.track for o in plan.pending]


# ==================================================================================== #
#                                     ALBUM TRACKS                                     #
# ==================================================================================== #
@pytest.fixture()
def tagged(tmp_path: Path) -> Callable[..., list[Path]]:
    """Return a factory making album tracks carrying their own tags.

    Args:
        tmp_path: Pytest's per-test temporary directory.

    Returns:
        A callable taking `(filename, tags)` pairs and returning the
        paths, in order.
    """

    def build(
        *tracks: tuple[str, dict[Tag, str]], folder: str = "01. (1959) - Kind of Blue"
    ) -> list[Path]:
        base: Path = tmp_path / folder
        base.mkdir(parents=True, exist_ok=True)
        made: list[Path] = []
        for name, tags in tracks:
            track: Path = base / name
            silence(track)
            metadata.write(track, tags)
            made.append(track)
        return made

    return build


def test_an_album_track_is_named_from_its_number_and_title(
    tagged: Callable[..., list[Path]],
) -> None:
    """The number is padded, and a title's slash made legal.

    Args:
        tagged: Factory making tagged album tracks.
    """
    tracks: list[Path] = tagged(
        ("whatever.flac", {Tag.TRACK: "1", Tag.TITLE: "So What"}),
        ("other.flac", {Tag.TRACK: "02", Tag.TITLE: "Blue/Green"}),
    )

    report = track_naming.apply(track_naming.plan_album_tracks(tracks))

    assert report.renamed == 2
    assert names_on_disk(tracks[0]) == ["01 - So What.flac", "02 - Blue-Green.flac"]


def test_an_album_of_several_discs_keeps_its_disc_in_front(
    tagged: Callable[..., list[Path]],
) -> None:
    """In the disc pass's own form, so that pass finds nothing to add.

    Args:
        tagged: Factory making tagged album tracks.
    """
    tracks: list[Path] = tagged(
        ("a.flac", {Tag.DISC: "1", Tag.TRACK: "01", Tag.TITLE: "Intro"}),
        ("b.flac", {Tag.DISC: "2", Tag.TRACK: "01", Tag.TITLE: "Intro"}),
    )

    _ = track_naming.apply(track_naming.plan_album_tracks(tracks))

    assert names_on_disk(tracks[0]) == ["1.01 - Intro.flac", "2.01 - Intro.flac"]


def test_an_album_track_with_no_title_is_left_and_reported(
    tagged: Callable[..., list[Path]],
) -> None:
    """A name invented around a missing title would be a guess on disk.

    Args:
        tagged: Factory making tagged album tracks.
    """
    tracks: list[Path] = tagged(("a.flac", {Tag.TRACK: "01"}))

    result = track_naming.plan_album_tracks(tracks)

    assert result.unnamed == (tracks[0],)
    assert result.pending == ()


def test_singles_are_left_to_their_own_naming(singles: Callable[..., list[Path]]) -> None:
    """A single has no running order, so "Track - Title" is not its shape.

    Args:
        singles: Factory making tagged singles.
    """
    tracks: list[Path] = singles(("whatever.flac", "2019-05", "Some Song"))

    assert track_naming.plan_album_tracks(tracks).outcomes == ()


def test_naming_an_album_track_twice_renames_nothing(tagged: Callable[..., list[Path]]) -> None:
    """A file already wearing its name is not touched on the next run.

    Args:
        tagged: Factory making tagged album tracks.
    """
    tracks: list[Path] = tagged(("whatever.flac", {Tag.TRACK: "01", Tag.TITLE: "So What"}))
    parent: Path = tracks[0].parent

    _ = track_naming.apply(track_naming.plan_album_tracks(tracks))

    assert track_naming.plan_album_tracks(list(parent.iterdir())).pending == ()
