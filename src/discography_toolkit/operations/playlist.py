# src/discography_toolkit/operations/playlist.py
"""Folding converted albums into a playlist that mirrors the discography.

An album leaves the discography as FLAC and comes back from a converter
as Opus, under a folder the converter named from the tags it found:
"(Tuva) - Huun Huur Tu - 60 Horses in My Herd". The Album tag is the
bare title, deliberately, because a discography is shared and what
leaves it should say what a record is and nothing about the shelf it sat
on. That leaves the conversion with no index, no year, no pin and no
quality word -- everything a playlist wants in order to read the way the
discography does.

This puts them back, from the discography rather than from a name. Each
converted folder is matched to the album it came from by its Album tag,
takes that album's name with the quality word decided from its own
files, and moves under one folder named for the artist.

The discography is read and never written. Everything here happens on
the converted side, so a wrong match cannot damage the source.

Matching reads the tag rather than the folder, which is what makes a
second run a sync rather than a refusal. A folder this pass already
settled carries "©(1993) - 60 Horses in My Herd [OPUS]", a fresh
conversion carries the bare title, and an album copied straight out of
the discography carries the bare title too -- all three peel to the same
identity. Rename an album in the discography, run again, and the
playlist follows. Unpin one and the pin comes off, since the
discography is the source and a sync removes as readily as it adds.

Planning never writes. Applying creates the artist folder and moves what
matched, leaving anything it could not settle exactly where it is.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from discography_toolkit.core import artwork, metadata, names
from discography_toolkit.core.layout import (
    AUDIO_EXTENSIONS,
    QUALITY_TAG,
    album_tracks,
    detect_tier,
    holds_audio,
    is_pinned_container,
    rename,
)
from discography_toolkit.core.metadata import Tag

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence, Set
    from pathlib import Path

    from discography_toolkit.core.artwork import Cover

# ==================================================================================== #
#                                      CONSTANTS                                       #
# ==================================================================================== #
# The tags a playlist track takes from the discography track it came
# from. Album is absent on purpose: the discography writes the bare
# title, being shared, while the playlist writes the pinned and dated
# form a player sorts on -- so it is built from the folder name the fold
# has settled rather than copied, and follows the discography that way.
#
# Artist is here though `align-tags` never writes it. That command
# derives from folders, and no folder can say who played on one track of
# a collaboration; this one copies, so it carries whatever the
# discography holds -- including a performer credited by hand.
MIRRORED: Final[tuple[Tag, ...]] = (
    Tag.ALBUM_ARTIST,
    Tag.ARTIST,
    Tag.DATE,
    Tag.DISC,
    Tag.GENRE,
    Tag.TITLE,
    Tag.TRACK,
)

# The name a folder wears mid-move, for a change that only alters case.
# Hidden, and distinct enough that no album is it.
_STAGING_PREFIX: str = ".__playlist__"

# The name an album's own loose cover is written under. A phone that will
# not read the embedded art looks for this beside the tracks, and reads
# it by extension rather than by content -- which is why the bytes are
# forced to JPEG rather than saved as whatever the album happened to
# carry. A track carrying art of its own is named after itself instead.
COVER_NAME: Final[str] = "cover.jpg"


# ==================================================================================== #
#                                     RESULT TYPES                                     #
# ==================================================================================== #
@dataclass(frozen=True, slots=True)
class Match:
    """One converted album and the discography album it came from.

    Attributes:
        album: The converted folder as it stands.
        target: Where it belongs -- inside the artist folder, under the
            discography's name for it with its own quality word.
        source: The discography album it matched. Kept because the tags
            are read off its own tracks rather than derived, so a run
            has to be able to get back to them.
    """

    album: Path
    target: Path
    source: Path

    @property
    def needs_move(self) -> bool:
        """Whether applying this would change the folder on disk."""
        return self.album != self.target


@dataclass(frozen=True, slots=True)
class SinglesMerge:
    """Several converted folders holding one artist's singles collection.

    A converter names its output from the tags it reads, and a singles
    collection carries no year of its own -- so one whose singles span
    several years comes back as one folder per year, every one of them
    tagged "Singles". They are gathered rather than contested: the
    discography deliberately keeps many releases in one yearless folder,
    and no converter can express that.

    Attributes:
        into: The folder the tracks gather in, which keeps its place and
            goes on to be matched like any other folder would.
        moves: `(track, destination)` for every track changing folder.
        absorbed: The folders the moves empty, removed once they are. One
            still holding a blocked track is left out, not being empty.
        blocked: Tracks whose name is already taken in `into`, left where
            they are rather than written over.
    """

    into: Path
    moves: tuple[tuple[Path, Path], ...] = ()
    absorbed: tuple[Path, ...] = ()
    blocked: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class PlaylistPlan:
    """What a run would fold, before anything is moved.

    The four refusals are kept apart because they are different
    problems. A folder matching nothing may be another artist's, or an
    album since removed from the discography. One with no readable tag
    cannot be matched at all. The two contests are the discography and
    the playlist disagreeing about how many albums there are, in one
    direction or the other -- settled by the year where it can be, since
    jazz is full of two records sharing a title years apart, and refused
    where it cannot.

    Several folders claiming one singles collection is the exception,
    and no contest at all -- see `SinglesMerge`.

    Attributes:
        matches: One entry per converted album that was placed.
        unmatched: Folders whose album is in no discography album.
        untagged: Folders carrying no readable Album tag to match on.
        contested: Each discography album claimed by several folders the
            year did not tell apart, with the folders.
        ambiguous: Each folder whose title several discography albums
            share and whose year did not pick one, with the albums.
        merges: Singles collections a converter split by year, gathered
            back into one folder before anything moves.
    """

    matches: tuple[Match, ...] = ()
    unmatched: tuple[Path, ...] = ()
    untagged: tuple[Path, ...] = ()
    contested: tuple[tuple[Path, tuple[Path, ...]], ...] = ()
    ambiguous: tuple[tuple[Path, tuple[Path, ...]], ...] = ()
    merges: tuple[SinglesMerge, ...] = ()

    @property
    def blocked(self) -> tuple[Path, ...]:
        """Tracks a merge would not gather, their name being taken."""
        return tuple(track for merge in self.merges for track in merge.blocked)

    @property
    def pending(self) -> tuple[Match, ...]:
        """Albums whose folder would move or be renamed."""
        return tuple(match for match in self.matches if match.needs_move)

    @property
    def settled(self) -> int:
        """Albums already in place under the right name."""
        return sum(1 for match in self.matches if not match.needs_move)


@dataclass(frozen=True, slots=True)
class PlaylistReport:
    """What happened when a plan was applied.

    Attributes:
        moved: How many folders were successfully placed.
        gathered: How many tracks were moved into a singles collection
            the converter had split.
        removed: How many folders those moves emptied and cleared away.
        failures: `(path, reason)` for each move or removal that failed.
    """

    moved: int = 0
    gathered: int = 0
    removed: int = 0
    failures: tuple[tuple[Path, str], ...] = ()


@dataclass(frozen=True, slots=True)
class NamePlan:
    """What a run would rename inside a converted album.

    Every file takes its discography twin's name. The discography's
    filenames are already settled -- a disc prefix by `organize` and
    `align-tags`, a single's date and title by `names.single_stem` -- so
    copying them carries all of that across, and the playlist settles
    nothing about a filename of its own.

    Attributes:
        renames: `(track, destination)` for every file whose name should
            follow its discography twin's.
        blocked: Tracks whose wanted name is already taken by another
            file in the folder, left as they are rather than written
            over.
    """

    renames: tuple[tuple[Path, Path], ...] = ()
    blocked: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class NameReport:
    """What happened when a naming plan was applied.

    Attributes:
        renamed: How many files took their twin's name.
        failures: `(path, reason)` for each rename that failed.
    """

    renamed: int = 0
    failures: tuple[tuple[Path, str], ...] = ()


@dataclass(frozen=True, slots=True)
class LooseCoverWrite:
    """One loose image file, and the bytes it should hold.

    Attributes:
        target: The file to write -- `cover.jpg` for the album's own
            cover, the track's own name for art belonging to one track.
        data: The image, capped and forced to JPEG.
    """

    target: Path
    data: bytes


@dataclass(frozen=True, slots=True)
class LooseCoverPlan:
    """What a run would write beside the tracks, before anything is written.

    "Loose" tells this apart from `operations.covers`, which settles an
    album's artwork in both places it lives and reads every copy to
    decide which wins. This one only ever writes the file beside the
    tracks, from the art the tracks already carry -- one direction, one
    source, nothing embedded.

    Attributes:
        writes: The loose files to write. An ordinary album has one,
            "cover.jpg", plus one named after any track carrying art of
            its own; a singles collection has one per track, each
            answering for itself. A file already holding the right bytes
            is absent.
        without_artwork: Albums, or individual tracks, carrying no
            readable cover, so there is nothing to write out.
    """

    writes: tuple[LooseCoverWrite, ...] = ()
    without_artwork: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class LooseCoverReport:
    """What happened when a loose cover plan was applied.

    Attributes:
        written: How many loose covers were written.
        failures: `(path, reason)` for each write that failed.
    """

    written: int = 0
    failures: tuple[tuple[Path, str], ...] = ()


# ==================================================================================== #
#                                      PUBLIC API                                      #
# ==================================================================================== #
def find_homes(root: Path, artist_names: Set[str]) -> tuple[dict[str, list[Path]], list[Path]]:
    """Find where each artist already lives in the playlist, and who else does.

    One artist may have several homes, or none. The playlist is a
    curation rather than a mirror -- an album filed under "Classical"
    because that is what it is to you sits beside the same artist's other
    shelf elsewhere -- so every folder named for them is theirs, and the
    run syncs all of them against the one discography.

    Folders that hold albums but answer to no name in the roster come
    back too. They are nobody's to sync, the discography saying nothing
    about them, but the walk passes them and staying quiet would mean a
    whole artist sitting in the playlist that the run never mentioned.

    One walk for every artist rather than a walk apiece, and it stops
    descending on three conditions: a folder that matches, since an
    artist holds albums and never another artist; a folder holding audio
    of its own, which is an album or a disc; and a folder whose children
    hold audio, which is an artist by shape whatever it is called.

    Names are matched exactly. Nothing types these -- the fold writes
    them from the discography and a converter writes them from the tag --
    so a difference in case is a folder that has drifted, and reporting
    it as missing is more use than quietly syncing it under a name the
    discography does not agree with.

    Args:
        root: The playlist path to search.
        artist_names: The names to look for, from the discography.

    Returns:
        Each name mapped to the folders found for it, in walk order, and
        the artist-shaped folders belonging to no name in the roster.
        A name with no folder is absent.
    """
    found: dict[str, list[Path]] = defaultdict(list)
    strangers: list[Path] = []
    _collect_homes(root, artist_names, found, strangers)

    # The root is not a stranger to itself: pointed at a converter's drop
    # folder it holds albums directly, which is the ordinary case.
    return dict(found), [folder for folder in strangers if folder != root]


def loose_albums(root: Path, homes: Iterable[Path]) -> tuple[list[Path], list[Path]]:
    """Sort the playlist path's own children into albums and the unreadable.

    What a converter leaves behind: album folders dropped directly into
    one place, belonging to no artist folder yet. A playlist that has
    been tidied has none of these, and a fresh drop folder is nothing
    but.

    An album is a folder holding audio of its own, directly or one disc
    down. A folder whose audio lies deeper is not one, and must never be
    treated as one: moving it would take everything beneath it along.

    Such a folder is usually a region -- "Africa" holding the artists who
    hold the albums -- and there is nothing to report about it, since the
    artists inside were already found by walking through it. Only a
    folder holding neither audio of its own nor any artist is genuinely
    passed over, and only those come back.

    Direct children only. An album deeper down is inside somebody's
    folder already, and moving it would be deciding where it lives.

    Nothing at all is loose when the playlist path is itself an artist's
    folder, which is what a settled playlist looks like once it has been
    moved somewhere permanent and pointed at directly. Its children are
    that artist's albums, gathered already from the home they sit in, and
    counting them a second time here would have every album contest
    itself and settle nothing.

    Args:
        root: The playlist path.
        homes: Every artist folder found beneath it, which are not
            albums.

    Returns:
        The loose albums, and the folders that are neither an album nor
        anything holding a known artist, each sorted by path.
    """
    settled: set[Path] = set(homes)
    if root in settled:
        return [], []

    albums: list[Path] = []
    unreadable: list[Path] = []

    for entry in sorted(root.iterdir()):
        if not entry.is_dir() or entry.name.startswith(".") or entry in settled:
            continue
        if holds_audio(entry):
            albums.append(entry)
        elif not any(home.is_relative_to(entry) for home in settled):
            unreadable.append(entry)

    return albums, unreadable


def by_title(albums: Iterable[Path]) -> dict[str, list[Path]]:
    """Group discography albums by the title a playlist folder is matched on.

    The title is the first half of the matching key; the year settles
    what it leaves open.

    Args:
        albums: Discography album folders.

    Returns:
        Each casefolded title mapped to the albums carrying it, in the
        order given.
    """
    grouped: dict[str, list[Path]] = {}
    for album in albums:
        grouped.setdefault(names.title_key(names.album_title(album.name)), []).append(album)
    return grouped


def plan(
    folders: Sequence[tuple[Path, Path]],
    disco_albums: Sequence[Path],
    on_progress: Callable[[Path], None] | None = None,
) -> PlaylistPlan:
    """Match every converted album to its discography album, without moving.

    Matched on the title, and on the year where the title leaves it open:
    two discography albums of one title, or two folders claiming one
    album. Two records of one name years apart are two records, as
    `organize` already holds them to be. The year is the folder's Date
    tag against the discography folder's own, to the year alone, since
    a month is not always on both sides. Where every folder involved
    carries one and exactly one lines up, that one is the match and the
    rest are other albums; where not, the contest is refused rather than
    guessed.

    A singles collection is the exception: it carries no year, so a
    converter naming folders from tags splits it into one per year.
    Those are gathered back together rather than refused.

    Args:
        folders: `(folder, destination)` pairs -- the album as it stands,
            and the artist folder it belongs in. An album already inside
            one of its artist's folders is paired with that folder, so
            it is renamed where it sits rather than moved; a loose one is
            paired with where it should be filed. Deciding which is the
            caller's, since only it knows the artists.
        disco_albums: The discography's album folders, read-only.
        on_progress: Called with each folder as it is examined.

    Returns:
        What would move, and everything that could not be settled.
    """
    disco: dict[str, list[Path]] = by_title(disco_albums)

    claims: defaultdict[Path, list[tuple[Path, Path]]] = defaultdict(list)
    untagged: list[Path] = []
    unmatched: list[Path] = []
    ambiguous: list[tuple[Path, tuple[Path, ...]]] = []

    for candidate, destination in folders:
        title: str | None = identity(candidate)
        if title is None:
            untagged.append(candidate)
        elif title not in disco:
            unmatched.append(candidate)
        elif (chosen := _by_year(disco[title], candidate)) is None:
            ambiguous.append((candidate, tuple(disco[title])))
        else:
            claims[chosen].append((candidate, destination))
        if on_progress is not None:
            on_progress(candidate)

    matches: list[Match] = []
    merges: list[SinglesMerge] = []
    contested: list[tuple[Path, tuple[Path, ...]]] = []
    for source, claimants in claims.items():
        if len(claimants) > 1 and not names.is_singles(source.name):
            dated: list[tuple[Path, Path]] = _same_year(source, claimants)
            if len(dated) != 1:
                contested.append((source, tuple(folder for folder, _ in claimants)))
                continue
            unmatched.extend(pair[0] for pair in claimants if pair not in dated)
            claimants = dated

        # By name, so a re-run gathers into the same folder as the first.
        ordered: list[tuple[Path, Path]] = sorted(claimants, key=lambda pair: pair[0].name)
        if len(ordered) > 1:
            merges.append(_gather_singles([folder for folder, _ in ordered]))

        claimant, destination = ordered[0]
        matches.append(
            Match(
                album=claimant,
                target=_home_for(source, claimant, destination) / settled_name(source, claimant),
                source=source,
            )
        )

    return PlaylistPlan(
        matches=tuple(matches),
        unmatched=tuple(unmatched),
        untagged=tuple(untagged),
        contested=tuple(contested),
        ambiguous=tuple(ambiguous),
        merges=tuple(merges),
    )


def apply(
    playlist_plan: PlaylistPlan,
    on_progress: Callable[[Path], None] | None = None,
) -> PlaylistReport:
    """Gather the split collections, then move everything the plan matched.

    In that order: a gathered folder is one of the folders that then
    moves, so the tracks have to arrive before it goes anywhere.

    A move that fails is recorded and the run continues: one folder
    blocked by a name collision should not abandon the others. A target
    already in place and not the folder's own is refused rather than
    written over.

    An emptied folder is cleared with `rmdir`, which refuses one still
    holding something -- a converter's stray file, or a track whose move
    failed. Both are safer kept than discarded, so the refusal is
    recorded like any other failure.

    Args:
        playlist_plan: A plan produced by `plan`.
        on_progress: Called with each album as it is dealt with.

    Returns:
        A count of what moved and the failures collected along the way.
    """
    moved: int = 0
    gathered: int = 0
    removed: int = 0
    failures: list[tuple[Path, str]] = []

    for merge in playlist_plan.merges:
        for track, destination in merge.moves:
            stopped: str | None = rename(track, destination, staging_prefix=_STAGING_PREFIX)
            if stopped is None:
                gathered += 1
            else:
                failures.append((track, stopped))
        for folder in merge.absorbed:
            emptied: str | None = _remove_empty(folder)
            if emptied is None:
                removed += 1
            else:
                failures.append((folder, emptied))

    for match in playlist_plan.pending:
        match.target.parent.mkdir(parents=True, exist_ok=True)
        detail: str | None = _place(match)
        if detail is None:
            moved += 1
        else:
            failures.append((match.album, detail))
        if on_progress is not None:
            on_progress(match.album)

    return PlaylistReport(
        moved=moved,
        gathered=gathered,
        removed=removed,
        failures=tuple(failures),
    )


def plan_covers(
    albums: Sequence[Path],
    on_progress: Callable[[Path], None] | None = None,
) -> LooseCoverPlan:
    """Work out which loose files a run would write, without writing.

    The source is the art already inside the tracks, which the converter
    carried across from the discography. Nothing is read from the
    discography and nothing is embedded: the tracks are the source here,
    and the loose files are the copies.

    A file already holding the right bytes is left out, so a second run
    writes nothing. One holding different bytes is overwritten, which is
    what makes re-arting an album in the discography reach the playlist.

    An ordinary album's tracks no longer have to agree. `operations.covers`
    lets a track claim artwork of its own -- a single collected onto a rap
    album, whose cover arrived beside it -- and keeps that image on disk
    under the track's name, beside the album's "cover.jpg". This mirrors
    that shape rather than inventing one: the album's cover is voted for,
    and every track carrying something else gets a file of its own.

    A singles collection is settled a track at a time. Its tracks are
    several releases sharing a folder rather than one release in several
    files, so there is no album cover to write out -- each gets a file
    named after it, and no track's art is read on another's behalf.

    Args:
        albums: The playlist's album folders.
        on_progress: Called with each album as it is examined.

    Returns:
        What would be written, and what carried no art to write.
    """
    writes: list[LooseCoverWrite] = []
    without_artwork: list[Path] = []

    for album in albums:
        if names.is_singles(album.name):
            _plan_single_covers(album, writes, without_artwork)
        else:
            _plan_album_covers(album, writes, without_artwork)
        if on_progress is not None:
            on_progress(album)

    return LooseCoverPlan(writes=tuple(writes), without_artwork=tuple(without_artwork))


def _plan_album_covers(
    album: Path, writes: list[LooseCoverWrite], without_artwork: list[Path]
) -> None:
    """Work out an album's cover, and a file for any track that differs.

    The vote is `artwork.choose`, the same one `operations.covers` settles
    an album with, and it is here for the same reason: a track holding a
    claimed single's artwork is a minority of one against the album. Taking
    the first track's art -- which is what this did -- wrote that single's
    cover out as the album's whenever it happened to sort first.

    Divergence is judged on the embedded bytes rather than the converted
    ones. Both came from one picture block the converter copied through,
    so the comparison is exact, and only the files actually written are
    ever encoded.

    Reads the album's own tracks, and those one disc down, rather than
    everything beneath it -- the same limit `identity` keeps, and for the
    same reason: handed a folder that merely holds albums, a recursive
    read would take art from some track buried inside it and write it out
    as though it belonged to the whole tree.

    Args:
        album: The album folder.
        writes: The run's writes, appended to in place.
        without_artwork: The run's artless entries, appended to in place.
    """
    found: dict[Path, Cover] = {}
    for track in album_tracks(album):
        cover: Cover | None = _cover_of(track)
        if cover is not None:
            found[track] = cover

    chosen: Cover | None = artwork.choose(list(found.values()))
    if chosen is None or not _write_jpeg(album / COVER_NAME, chosen, writes):
        without_artwork.append(album)
        return

    for track, cover in found.items():
        if cover.data == chosen.data:
            continue
        if not _write_jpeg(track.with_name(f"{track.stem}.jpg"), cover, writes):
            without_artwork.append(track)


def _plan_single_covers(
    album: Path, writes: list[LooseCoverWrite], without_artwork: list[Path]
) -> None:
    """Work out one file per single, named after the track it belongs to.

    The discography side names these the same way, from the track's
    filename rather than its Title tag -- a filename is already legal on
    this platform and already unique in its folder, and the fold has
    just settled it.

    Args:
        album: The singles folder.
        writes: The run's writes, appended to in place.
        without_artwork: The run's artless entries, appended to in place.
    """
    for track in album_tracks(album):
        cover: Cover | None = _cover_of(track)
        if cover is None or not _write_jpeg(track.with_name(f"{track.stem}.jpg"), cover, writes):
            without_artwork.append(track)


def apply_covers(
    cover_plan: LooseCoverPlan,
    on_progress: Callable[[Path], None] | None = None,
) -> LooseCoverReport:
    """Write every loose cover the plan found.

    A write that fails is recorded and the run continues: one unwritable
    folder should not cost the rest their artwork.

    Args:
        cover_plan: A plan produced by `plan_covers`.
        on_progress: Called with each file as it is dealt with.

    Returns:
        A count of writes and the failures collected along the way.
    """
    written: int = 0
    failures: list[tuple[Path, str]] = []

    for write in cover_plan.writes:
        try:
            _ = write.target.write_bytes(write.data)
        except OSError as exc:
            failures.append((write.target, str(exc)))
        else:
            written += 1
        if on_progress is not None:
            on_progress(write.target)

    return LooseCoverReport(written=written, failures=tuple(failures))


def plan_names(match: Match) -> NamePlan:
    """Work out which of a converted album's files should be renamed.

    The name wanted is the discography twin's stem with the converted
    file's own extension -- "(2019-06) - Flexin'.opus" beside
    "(2019-06) - Flexin'.flac". A converter names its output from the
    tags it read, in a pattern of its own, so a file arrives under a name
    the discography does not use.

    A wanted name already held by another file in the folder is refused
    rather than written over. That is two files settling on one
    filename, which a flat discography folder cannot hold, so it means
    the two sides disagree about what is in the folder.

    Args:
        match: A converted album and the discography album it came from.

    Returns:
        The renames, and the tracks whose name was taken. Both empty for
        an album already named after its twins, so a second run finds
        nothing to do.
    """
    pairs, _unpaired = _paired(match)
    taken: set[str] = {track.name for track in album_tracks(match.target)}

    renames: list[tuple[Path, Path]] = []
    blocked: list[Path] = []

    for track, twin in sorted(pairs.items()):
        wanted: str = f"{twin.stem}{track.suffix}"
        if wanted == track.name:
            continue
        if wanted in taken:
            blocked.append(track)
            continue
        # The old name is free once this rename is queued, and the runs
        # apply in this order, so a later track may take it.
        taken.discard(track.name)
        taken.add(wanted)
        renames.append((track, track.with_name(wanted)))

    return NamePlan(renames=tuple(renames), blocked=tuple(blocked))


def apply_names(
    name_plan: NamePlan,
    on_progress: Callable[[Path], None] | None = None,
) -> NameReport:
    """Rename every file the plan settled on, in the order it settled them.

    In order because a name one track gives up may be the name the next
    one takes.

    Args:
        name_plan: A plan produced by `plan_names`.
        on_progress: Called with each file as it is dealt with.

    Returns:
        A count of renames and the failures collected along the way.
    """
    renamed: int = 0
    failures: list[tuple[Path, str]] = []

    for track, destination in name_plan.renames:
        detail: str | None = rename(track, destination, staging_prefix=_STAGING_PREFIX)
        if detail is None:
            renamed += 1
        else:
            failures.append((track, detail))
        if on_progress is not None:
            on_progress(track)

    return NameReport(renamed=renamed, failures=tuple(failures))


def mirror(match: Match) -> tuple[dict[Path, dict[Tag, str]], tuple[Path, ...]]:
    """Read what each converted track's discography track says.

    The playlist is a subset of the discography, so it should say what
    the discography says. A converter copies the tags once, at the moment
    it runs; anything changed afterwards only reaches here by being read
    again.

    Tracks are paired within the album by disc and track number, which is
    the one key both sides share -- filenames differ by extension and
    separator, and titles repeat across the discs of a set. The numbers
    are settled before comparing, so a playlist still carrying the "01"
    it was converted with pairs with a discography since settled to "1".

    A track that pairs with nothing, or with more than one, is left
    untouched and returned. Writing another track's tags onto it would be
    worse than leaving it as the converter found it.

    Args:
        match: A converted album and the discography album it came from.

    Returns:
        Each converted track mapped to the tags it should carry, and the
        tracks that could not be paired.
    """
    pairs, unpaired = _paired(match)
    return {track: _read(twin) for track, twin in pairs.items()}, unpaired


def _paired(match: Match) -> tuple[dict[Path, Path], tuple[Path, ...]]:
    """Pair each converted track with the discography track it came from.

    The one place the two sides are lined up, so the tags and the
    filenames cannot disagree about which track is which.

    Args:
        match: A converted album and the discography album it came from.

    Returns:
        Each converted track mapped to its discography twin, and the
        tracks that paired with nothing or with more than one.
    """
    return _pair(album_tracks(match.source), album_tracks(match.target))


def _pair(
    source_tracks: Sequence[Path], target_tracks: Sequence[Path]
) -> tuple[dict[Path, Path], tuple[Path, ...]]:
    """Pair converted tracks with discography tracks by disc and number.

    Args:
        source_tracks: The discography album's tracks.
        target_tracks: The converted album's tracks.

    Returns:
        Each converted track mapped to its discography twin, and the
        tracks that paired with nothing or with more than one.
    """
    source, _source_loose = _keyed(source_tracks)
    target, target_loose = _keyed(target_tracks)

    pairs: dict[Path, Path] = {}
    unpaired: list[Path] = list(target_loose)

    for key, track in target.items():
        twin: Path | None = source.get(key)
        if twin is None:
            unpaired.append(track)
            continue
        pairs[track] = twin

    return pairs, tuple(sorted(unpaired))


def unpaired(match: Match, joining: Sequence[Path] = ()) -> tuple[Path, ...]:
    """Find a matched album's tracks no discography track answers for.

    The pairing the tag pass makes after the fold, made against the
    folder as it stands -- a track's key is its disc and number, not
    where it sits, so moving the folder changes nothing it depends on.
    Asked before the run, so a half-synced album is a reason not to
    start rather than something found once everything else has moved.

    Args:
        match: A converted album and the discography album it came from.
        joining: Tracks a singles merge will gather into the folder,
            which are its own by the time the tag pass pairs it.

    Returns:
        The tracks that pair with nothing or with more than one.
    """
    _pairs, loose = _pair(album_tracks(match.source), [*album_tracks(match.album), *joining])
    return loose


def identity(album: Path) -> str | None:
    """Read which album a folder holds, from the tags rather than the name.

    The first readable Album tag settles it -- the tracks of one folder
    are one album, so a second opinion would only cost a file open.

    Reads the folder's own tracks, and those one disc down, rather than
    everything beneath it. Handed something that merely holds albums, a
    recursive read would find a track several levels down and report one
    confident identity for the whole tree, which is how a container comes
    to be matched and moved as though it were an album.

    Args:
        album: The converted folder to read.

    Returns:
        The album's title as `names.title_key` compares it, or `None`
        when no track carries a readable Album tag.
    """
    for track in album_tracks(album):
        value: str = _tag_of(track, Tag.ALBUM)
        if value:
            return names.title_key(_bare_title(value))
    return None


def settled_name(disco_album: Path, converted: Path) -> str:
    """Build the name a converted album should carry in the playlist.

    The discography's name, with its quality word replaced by one
    decided from the converted files. Everything else it carries -- the
    pin, the index, the year, the availability marker, an "(EP)" -- is
    the discography's to say and comes across as written, which is what
    makes a rename there reach the playlist on the next run.

    The quality is never copied. A FLAC album arrives as Opus and reads
    "[OPUS]"; one copied across as MP3 earns no word at all, exactly as
    a lossy album does in the discography.

    Args:
        disco_album: The album folder in the discography.
        converted: The converted folder, read for its tier.

    Returns:
        The folder name the converted album should take.
    """
    # A singles collection wears no quality word on either side. The
    # discography refuses it one -- `naming` settles the pile to the bare
    # word and drops a stale tag -- because one artist keeps one such
    # folder, whatever mix of formats it holds, so there is nothing for a
    # tag to tell apart. The playlist holds one too, for the same reason.
    if names.is_singles(disco_album.name):
        return disco_album.name

    bare: str = names.strip_quality_tag(disco_album.name)
    return f"{bare}{QUALITY_TAG.get(detect_tier(converted), '')}"


def album_tag(name: str) -> str:
    """Build the Album tag a settled playlist folder should carry.

    The folder's own name, less the numbering index. The index is what a
    file browser sorts on and it belongs in the name; a player sorts on
    the tag instead, where a pin and then a year give favourites first
    and chronological after -- without an index that goes stale the
    moment the discography renumbers.

    Args:
        name: A settled playlist folder's name.

    Returns:
        The Album tag, e.g. "©(1993) - 60 Horses in My Herd [OPUS]".
    """
    pin, rest = names.split_front_mark(name)
    _, rest = names.split_index(rest)
    return f"{pin}{rest}"


# ==================================================================================== #
#                                   HELPER FUNCTIONS                                   #
# ==================================================================================== #
def _collect_homes(
    folder: Path,
    artist_names: Set[str],
    found: dict[str, list[Path]],
    strangers: list[Path],
) -> None:
    """Descend a folder, adding the artists found and not stepping past them.

    Args:
        folder: The folder to examine.
        artist_names: The names to look for.
        found: The mapping to append matches to, in place.
        strangers: The list to append unrecognised artists to, in place.
    """
    if folder.name in artist_names:
        found[folder.name].append(folder)
        return

    children: list[Path] = []
    for entry in sorted(folder.iterdir(), key=lambda path: path.name):
        if entry.is_file() and entry.suffix.lower() in AUDIO_EXTENSIONS:
            return  # an album or a disc: it holds tracks, never an artist
        if entry.is_dir() and not entry.name.startswith("."):
            children.append(entry)

    if any(holds_audio(child) for child in children):
        strangers.append(folder)  # its children are albums, so it is an artist
        return

    for child in children:
        _collect_homes(child, artist_names, found, strangers)


def _home_for(source: Path, claimant: Path, destination: Path) -> Path:
    """Work out which folder of the artist's a converted album belongs in.

    An album already inside the artist's folder stays in the folder it
    sits in, at whatever depth. Where it lives is the playlist's call --
    a person moved it there, out of a container or into one the
    discography has never heard of -- and the discography only says
    what it is called.

    Only a loose album, dropped by a converter, is filed: into the artist
    folder itself, unless the discography keeps the album in a pinned
    container, in which case the playlist keeps one of the same name and
    the album goes inside it. The FLAC container is deliberately not
    mirrored: it sorts by format, and everything in the playlist is one
    format by definition.

    Args:
        source: The discography album this one came from.
        claimant: The converted folder as it stands.
        destination: The artist folder in the playlist.

    Returns:
        The folder the converted album's own folder belongs in.
    """
    if claimant.is_relative_to(destination):
        return claimant.parent
    if is_pinned_container(source.parent):
        return destination / source.parent.name
    return destination


def _gather_singles(claimants: Sequence[Path]) -> SinglesMerge:
    """Work out the moves gathering one split collection into its first folder.

    A track whose name is already taken is left where it is. Two singles
    settle on one filename only when they share a title and a month,
    which `track_naming` already refuses on the discography side, so this
    is a converter's doing -- and overwriting one with the other would
    lose a release for good.

    Args:
        claimants: The folders holding the collection, in name order.

    Returns:
        The merge they need, gathering into the first.
    """
    into: Path = claimants[0]
    taken: set[str] = {track.name for track in album_tracks(into)}

    moves: list[tuple[Path, Path]] = []
    absorbed: list[Path] = []
    blocked: list[Path] = []

    for folder in claimants[1:]:
        stuck: list[Path] = []
        for track in album_tracks(folder):
            if track.name in taken:
                stuck.append(track)
                continue
            taken.add(track.name)
            moves.append((track, into / track.name))
        blocked.extend(stuck)
        if not stuck:
            absorbed.append(folder)

    return SinglesMerge(
        into=into,
        moves=tuple(moves),
        absorbed=tuple(absorbed),
        blocked=tuple(blocked),
    )


def _remove_empty(folder: Path) -> str | None:
    """Clear away an emptied folder, reporting failure rather than raising.

    Args:
        folder: The folder to remove.

    Returns:
        The failure's detail, or `None` on success.
    """
    try:
        folder.rmdir()
    except OSError as exc:
        return str(exc)
    return None


def _write_jpeg(target: Path, cover: Cover, writes: list[LooseCoverWrite]) -> bool:
    """Queue one loose file, unless it already holds the right bytes.

    Capped because the copy is for a phone, and to the same size the
    tracks already hold, so in practice this is the embedded image
    written out rather than anything re-encoded. Forced to JPEG because
    every name written here promises one, and a player reads it by
    extension rather than by content.

    Args:
        target: The file to write.
        cover: The art it should hold.
        writes: The run's writes, appended to in place.

    Returns:
        `False` when the bytes will not convert -- art there is nothing
        to write, which is the same answer as none at all.
    """
    jpeg: Cover | None = artwork.as_jpeg(artwork.for_embedding(cover))
    if jpeg is None:
        return False

    if _on_disk(target) != jpeg.data:
        writes.append(LooseCoverWrite(target=target, data=jpeg.data))
    return True


def _cover_of(track: Path) -> Cover | None:
    """Read one track's front cover, or nothing when it cannot be read.

    Args:
        track: The audio file to read.

    Returns:
        Its front cover, or `None` when it carries none or will not read.
    """
    try:
        return metadata.read_cover(track)
    except Exception:  # noqa: BLE001 - any file can fail in ways not worth enumerating
        return None


def _on_disk(target: Path) -> bytes | None:
    """Read what a loose cover file already holds.

    Args:
        target: The file to read.

    Returns:
        Its bytes, or `None` when it is absent or will not read -- both
        of which mean it does not hold what it should.
    """
    try:
        return target.read_bytes()
    except OSError:
        return None


def _keyed(tracks: Sequence[Path]) -> tuple[dict[tuple[str, str], Path], list[Path]]:
    """Key an album's tracks by disc and track number, settled.

    The disc counts toward the key only where the track numbers need it
    -- where one repeats, as on a set numbered 01-04 on each disc. Where
    every number is already unique the disc adds nothing, and requiring
    it would pair nothing whenever the two sides disagree about it: a
    discography tagging "Big Fun" discs 1 and 2 against a copy carrying
    no disc at all, both numbered 01-08 straight through. Pairing is what
    carries the Disc tag across, so a copy refused here could never be
    repaired by a later run.

    Each side decides alone. A set numbered per disc against a copy
    numbered straight through still pairs nothing, which is right: which
    "01" a "05" was is not a rule's to guess.

    Args:
        tracks: One album's audio files.

    Returns:
        Each usable key mapped to its track, and the tracks with no
        usable key -- no track number, or a key two of them share.
    """
    read: list[tuple[Path, str, str | None]] = []
    for track in tracks:
        current: dict[Tag, str] = _read(track, (Tag.DISC, Tag.TRACK))
        read.append(
            (
                track,
                names.disc_number(current.get(Tag.DISC, "")) or "",
                names.track_number(current.get(Tag.TRACK, "")),
            )
        )

    numbers: list[str] = [number for _, _, number in read if number is not None]
    split: bool = len(numbers) != len(set(numbers))

    grouped: defaultdict[tuple[str, str], list[Path]] = defaultdict(list)
    loose: list[Path] = []

    for track, disc, number in read:
        if number is None:
            loose.append(track)
            continue
        grouped[(disc if split else "", number)].append(track)

    # Every track sharing a key is loose, not all but the last: keeping
    # only the last dropped the others from both answers, so an album of
    # two "01"s reported one track unpaired and said nothing of the other.
    keyed: dict[tuple[str, str], Path] = {}
    for key, found in grouped.items():
        if len(found) == 1:
            keyed[key] = found[0]
        else:
            loose.extend(found)

    return keyed, loose


def _read(track: Path, tags: Sequence[Tag] = MIRRORED) -> dict[Tag, str]:
    """Read a track's tags, or nothing when the file will not open.

    Args:
        track: The audio file to read.
        tags: Which fields to read.

    Returns:
        Each tag mapped to its value, empty throughout when unreadable.
    """
    try:
        return metadata.read(track, tags)
    except Exception:  # noqa: BLE001 - any file can fail in ways not worth enumerating
        return dict.fromkeys(tags, "")


def _tag_of(track: Path, tag: Tag) -> str:
    """Read one of a track's tags, or nothing when it cannot be read.

    An unreadable track is not the album's answer -- the next one may
    well be -- so it is passed over rather than raised on, the way an
    unreadable track casts no vote when a cover is chosen.

    Args:
        track: The audio file to read.
        tag: Which tag to read.

    Returns:
        The tag's value, empty when absent or when the file will not
        read.
    """
    try:
        return metadata.read(track, [tag])[tag]
    except Exception:  # noqa: BLE001 - any file can fail in ways not worth enumerating
        return ""


def _by_year(albums: Sequence[Path], candidate: Path) -> Path | None:
    """Pick which of a title's discography albums a folder holds.

    Args:
        albums: Every discography album carrying the folder's title.
        candidate: The converted folder.

    Returns:
        The album, or `None` when several share the title and the
        folder's year does not single one out -- no Date tag, or a year
        two of them share.
    """
    if len(albums) == 1:
        return albums[0]
    year: str | None = _year_of(candidate)
    hits: list[Path] = [album for album in albums if year is not None and _year(album.name) == year]
    return hits[0] if len(hits) == 1 else None


def _same_year(source: Path, claimants: Sequence[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
    """Keep the claimants whose year is the discography album's.

    Only asked of claimants that all carry a year. One without cannot be
    ruled out, so its presence leaves the contest as it was -- an empty
    answer, which the caller refuses.

    Args:
        source: The discography album several folders claim.
        claimants: `(folder, destination)` for each of them.

    Returns:
        The claimants dated to the album's year, or none when any of
        them carries no year to judge by.
    """
    dated: list[tuple[str | None, tuple[Path, Path]]] = [
        (_year_of(folder), (folder, destination)) for folder, destination in claimants
    ]
    if any(year is None for year, _ in dated):
        return []
    wanted: str | None = _year(source.name)
    return [pair for year, pair in dated if year == wanted]


def _year_of(album: Path) -> str | None:
    """Read the year a converted folder's tracks are dated to.

    The first readable Date tag settles it, as the first Album tag
    settles the title.

    Args:
        album: The converted folder to read.

    Returns:
        The four-character year, or `None` when no track carries one.
    """
    for track in album_tracks(album):
        value: str = _tag_of(track, Tag.DATE)
        if value:
            return _year(value)
    return None


def _year(text: str) -> str | None:
    """Read the year alone out of a folder name or a Date tag.

    Args:
        text: "(1957-03) - Coltrane [FLAC]", "1957-03-12", "1957".

    Returns:
        The four-character year, or `None` when there is none.
    """
    token: str | None = names.extract_year(text)
    return None if token is None else token[:4]


def _bare_title(tag: str) -> str:
    """Read an album's title out of whatever an Album tag happens to hold.

    Two shapes arrive here and only one wants peeling. A fresh conversion
    and a copy taken straight out of the discography both carry the bare
    title already, since that is all the discography writes. A folder
    this pass settled on an earlier run carries the playlist's own form,
    "©(1993) - 60 Horses in My Herd [OPUS]", which has to come apart.

    They are told apart by shape rather than peeled alike, because
    peeling a bare title damages it. `names.album_title` reads a folder
    name, so its first act is to take a leading number for a numbering
    index -- and "60 Horses in My Herd" loses its first word. Stripping
    a year unconditionally is no safer: an album titled "1999" would
    lose everything.

    The index is not peeled even from the playlist form, since a tag
    never carries one -- `album_tag` drops it deliberately.

    A quality word is peeled from both shapes. The discography never
    writes one into a tag, so anything carrying one was written from a
    playlist folder's own name -- and a singles collection settled under
    the old rule carries "Singles [OPUS]", which conforms to nothing and
    would otherwise match no album at all.

    The EP marker is peeled and put straight back, exactly as
    `names.album_title` does on the folder side. The two have to land on
    the same string or an EP matches nothing: this is the key a converted
    folder is looked up by, and that is the key it is looked up in.

    Args:
        tag: An Album tag as found on a track.

    Returns:
        The album's title, carrying " (EP)" when the tag marked one.
    """
    _, rest = names.split_front_mark(tag)
    if not names.conforms_body(rest):
        # Swapped here too, or a copy still tagged "Live-Evil [Live]"
        # stops matching a discography since settled to "(Live)".
        return names.parenthesize(names.strip_quality_tag(tag))

    _, rest = names.split_year(rest)
    _, rest = names.split_missing_marker(rest)
    is_ep, rest = names.split_ep_marker(rest)
    title: str = names.peel_title(rest)
    return f"{title}{names.EP_TAG}" if is_ep else title


def _place(match: Match) -> str | None:
    """Move one album to its place, refusing to overwrite.

    A target already in place holds an album of its own, so the move is
    refused rather than destroying it. "In place" is judged by file
    identity, not path text, so a change that only alters case -- which
    reads as "already there" on a case-insensitive filesystem -- is
    recognised as the move it is.

    Args:
        match: The album and where it belongs.

    Returns:
        The failure's detail, or `None` on success.
    """
    if match.target.exists() and not match.target.samefile(match.album):
        return f"a folder named {match.target.name!r} is already there"
    return rename(match.album, match.target, staging_prefix=_STAGING_PREFIX)
