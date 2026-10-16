# src/discography_toolkit/operations/track_naming.py
"""Settling the filename of every track, from its own tags.

Two shapes, told apart by the folder holding the track. A single is
named "(2019-05) - Some Song", from its Date and Title: it shares one
folder with every other single the artist released, so a position in a
running order would be inventing one, and the date sorts them instead.
Every other track is named "01 - So What", from its Track and Title,
with its disc in front -- "2.01 - So What" -- on an album of several.

The two are planned apart because they run at different points. A
single is named during the layout, from the tags its ripper wrote. An
album track is named last, after the tag pass, since its number, disc
and title are exactly what that pass settles -- named any earlier, it
would be renamed again on the next run.

A track whose tags cannot say -- no year or no title for a single, no
track number or no title for an album track -- is left exactly as it is
and reported. Each is a person's to fill in, and a name invented around
a missing one would be a guess written to disk.

Two tracks clash when they settle on one name, or when the name one
wants is already held by another. Renaming into a clash would have one
file quietly overwrite the other, and which of two deserves the name is
not a rule's to pick, so every track in a clash is reported and none is
renamed.

Planning never writes. Applying renames each track, routing a change
that only alters case through a staging name -- on a case-insensitive
filesystem the source and target are one file, and a direct rename is
rejected or silently does nothing depending on the platform.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from discography_toolkit.core import metadata, names
from discography_toolkit.core.layout import rename
from discography_toolkit.core.metadata import Tag

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

# ==================================================================================== #
#                                      CONSTANTS                                       #
# ==================================================================================== #
# The prefix a file wears mid-rename, for the case-only two-step. Hidden,
# and distinct enough that no track is named it, so an interrupted run
# leaves something obvious behind rather than a plausible filename.
_STAGING_PREFIX: str = ".__track_naming__"


# ==================================================================================== #
#                                     RESULT TYPES                                     #
# ==================================================================================== #
@dataclass(frozen=True, slots=True)
class TrackName:
    """What one track's filename should become.

    Attributes:
        track: The file as it stands.
        new_name: The name built from its tags, extension included.
        collision: Whether the new name is already taken in the folder,
            by a file not itself moving out of the way -- in which case
            it cannot be renamed without loss.
    """

    track: Path
    new_name: str
    collision: bool = False

    @property
    def needs_rename(self) -> bool:
        """Whether the built name differs from the one on disk."""
        return self.new_name != self.track.name

    @property
    def target(self) -> Path:
        """Where the file would be renamed to."""
        return self.track.with_name(self.new_name)


@dataclass(frozen=True, slots=True)
class TrackNamePlan:
    """What a run would rename, before anything is written.

    Attributes:
        outcomes: One entry per track examined, in the order given.
        unnamed: Tracks left alone because their tags cannot build a
            name -- no year or no title for a single, no track number or
            no title for an album track.
    """

    outcomes: tuple[TrackName, ...]
    unnamed: tuple[Path, ...] = ()

    @property
    def pending(self) -> tuple[TrackName, ...]:
        """Tracks that can be safely renamed -- changed, and not clashing."""
        return tuple(o for o in self.outcomes if o.needs_rename and not o.collision)

    @property
    def collisions(self) -> tuple[TrackName, ...]:
        """Tracks whose name is taken, which cannot be renamed."""
        return tuple(o for o in self.outcomes if o.collision)


@dataclass(frozen=True, slots=True)
class TrackNameReport:
    """What happened when a plan was applied.

    Attributes:
        renamed: How many files were successfully renamed.
        failures: `(track, reason)` for each rename that failed.
    """

    renamed: int = 0
    failures: tuple[tuple[Path, str], ...] = ()


# ==================================================================================== #
#                                      PUBLIC API                                      #
# ==================================================================================== #
def plan(
    tracks: Sequence[Path],
    on_progress: Callable[[Path], None] | None = None,
) -> TrackNamePlan:
    """Work out each single's settled name, and which names clash.

    Only the tracks in a singles folder are planned; an album track is
    `plan_album_tracks`'s, at the end of the run. Which it is comes from
    the folder holding it, so a caller hands over a flat list of tracks
    and needs to know nothing about the distinction.

    Args:
        tracks: The audio files to examine. Discovery belongs to the
            caller.
        on_progress: Called with each track as it is examined, so a
            caller can drive a display without this module knowing one
            exists.

    Returns:
        One outcome per single, in the order given, and the singles that
        could not be named.
    """
    return _plan(
        tracks, lambda track: names.is_singles(track.parent.name), _single_stem, on_progress
    )


def plan_album_tracks(
    tracks: Sequence[Path],
    on_progress: Callable[[Path], None] | None = None,
) -> TrackNamePlan:
    """Work out each album track's settled name, and which names clash.

    Every track outside a singles folder. Meant to run after the tag
    pass, whose settled number, disc and title the name is built from.

    Args:
        tracks: The audio files to examine. Discovery belongs to the
            caller.
        on_progress: Called with each track as it is examined.

    Returns:
        One outcome per album track, in the order given, and the tracks
        that could not be named.
    """
    return _plan(
        tracks, lambda track: not names.is_singles(track.parent.name), _album_stem, on_progress
    )


def _plan(
    tracks: Sequence[Path],
    wanted: Callable[[Path], bool],
    stem_of: Callable[[Path], str | None],
    on_progress: Callable[[Path], None] | None,
) -> TrackNamePlan:
    """Build each wanted track's name and find the clashes, without writing.

    Args:
        tracks: The audio files to examine.
        wanted: Whether a track is one this plan names.
        stem_of: Reads a track's stem out of its tags, `None` when they
            cannot say.
        on_progress: Called with each track as it is examined.

    Returns:
        One outcome per wanted track, and the ones that could not be
        named.
    """
    drafts: list[tuple[Path, str]] = []
    unnamed: list[Path] = []

    for track in tracks:
        if wanted(track):
            stem: str | None = stem_of(track)
            if stem is None:
                unnamed.append(track)
            drafts.append((track, track.name if stem is None else f"{stem}{track.suffix}"))
        if on_progress is not None:
            on_progress(track)

    clashing: set[Path] = _clashing(
        [(track, new_name) for track, new_name in drafts if track.name != new_name]
    )
    outcomes: tuple[TrackName, ...] = tuple(
        TrackName(track=track, new_name=new_name, collision=track in clashing)
        for track, new_name in drafts
    )
    return TrackNamePlan(outcomes=outcomes, unnamed=tuple(unnamed))


def _single_stem(track: Path) -> str | None:
    """Read one single's name out of its own tags.

    Args:
        track: The single to read.

    Returns:
        Its stem, or `None` when the tags cannot say -- no year, no
        title, or a file that will not open.
    """
    try:
        current: dict[Tag, str] = metadata.read(track, [Tag.DATE, Tag.TITLE])
    except Exception:  # noqa: BLE001 - a corrupt file is left as it is, not raised on
        return None
    return names.single_stem(current.get(Tag.DATE, ""), current.get(Tag.TITLE, ""))


def _album_stem(track: Path) -> str | None:
    """Read one album track's name out of its own tags.

    Args:
        track: The album track to read.

    Returns:
        Its stem, or `None` when the tags cannot say -- no number, no
        title, or a file that will not open.
    """
    try:
        current: dict[Tag, str] = metadata.read(track, [Tag.DISC, Tag.TRACK, Tag.TITLE])
    except Exception:  # noqa: BLE001 - a corrupt file is left as it is, not raised on
        return None
    return names.track_stem(
        current.get(Tag.DISC, ""), current.get(Tag.TRACK, ""), current.get(Tag.TITLE, "")
    )


def apply(
    name_plan: TrackNamePlan,
    on_progress: Callable[[Path], None] | None = None,
) -> TrackNameReport:
    """Rename every track the plan cleared, leaving clashes untouched.

    Only `pending` is renamed -- the tracks that changed and did not
    clash -- so a clash is never applied. A rename that fails is recorded
    and the run continues.

    Args:
        name_plan: A plan produced by `plan`.
        on_progress: Called with each track as it is dealt with.

    Returns:
        A count of successes and the failures collected along the way.
    """
    renamed: int = 0
    failures: list[tuple[Path, str]] = []

    for outcome in name_plan.pending:
        detail: str | None = rename(outcome.track, outcome.target, staging_prefix=_STAGING_PREFIX)
        if detail is None:
            renamed += 1
        else:
            failures.append((outcome.track, detail))
        if on_progress is not None:
            on_progress(outcome.track)

    return TrackNameReport(renamed=renamed, failures=tuple(failures))


# ==================================================================================== #
#                                   HELPER FUNCTIONS                                   #
# ==================================================================================== #
def _clashing(changing: Sequence[tuple[Path, str]]) -> set[Path]:
    """Find the tracks whose target name is already taken in their folder.

    A target is taken when a file of that name exists that is not the
    track itself. "Itself" is judged by file identity, not by path text,
    so a change that only alters case -- where the file's own name reads
    as the target on a case-insensitive filesystem -- is a rename, not a
    clash, while a differently-cased *other* file still collides.

    Checked per folder, since `with_name` keeps the parent: two albums
    may each hold a track of the same name without clashing.

    Every track claiming one name is refused, not all but the first:
    which of them deserves it is not a rule's to pick.

    A file whose target is held by another that is itself moving away is
    refused all the same -- two tracks swapping names between them.
    Refusing is the conservative answer: the alternative is ordering the
    moves and staging the cycle, for a case that means two tracks were
    mislabelled.

    Args:
        changing: `(track, new_name)` for every track whose name changes.

    Returns:
        The tracks that cannot be renamed safely.
    """
    claims: Counter[Path] = Counter(track.with_name(new_name) for track, new_name in changing)
    clashing: set[Path] = set()

    for track, new_name in changing:
        target: Path = track.with_name(new_name)
        taken_on_disk: bool = target.exists() and not target.samefile(track)
        if taken_on_disk or claims[target] > 1:
            clashing.add(track)

    return clashing
