# src/discography_toolkit/cli/commands/playlist.py
"""The `rapt playlist` command.

Syncs a playlist against the discography that is its source of truth.

Two paths, and neither is assumed to mirror the other. The discography
path is the roster: every artist at or beneath it, and for each of them
the albums they hold. The playlist path is the search area: wherever
those artists already live under it, at whatever depth.

The playlist is a curation, not a copy. One artist may sit in several
places -- a shakuhachi record filed under "Classical" because that is
what it is to you, beside the same artist's shelf under "Japan" -- and
all of those folders are theirs. So nothing here decides where an album
lives. An album already inside one of its artist's folders is renamed
where it sits; only one dropped loose by a converter, belonging to no
artist folder yet, is filed, and then into a folder named for its artist
beside the others.

What the discography does decide is everything about the name: the
index, the year, the front mark, the availability marker, an "(EP)".
Only the quality word is read from the playlist's own files, since a
FLAC album arrives here as Opus. The files inside follow too: each takes
its discography twin's name, disc prefix and all, keeping only its own
extension.

The tags are read straight off the discography's own tracks, paired
within the album by disc and track number. A converter copies them once,
at the moment it runs; anything retagged upstream afterwards only
reaches here by being read again. The Album tag is the one exception,
built from the folder name instead -- the discography writes the bare
title, being shared, while a playlist wants the pinned and dated form a
player sorts on.

That is what makes a second run a sync: rename or renumber an album in
the discography, run again, and the playlist follows -- and unpin one
there and the pin comes off here.

Four passes per artist, in an order that cannot change: fold, then write
the tags, then name every file after its discography twin, then write a
cover.jpg from the art the tracks carry. That order is why
there is no dry run -- a preview of the tag pass would describe folders
that do not exist yet -- so the fold alone is shown before a single
confirmation, as `organize` has.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Runtime import, not a type-checking one: Typer resolves annotations
# with get_type_hints() when it builds the command, so every name used in
# a signature has to exist in module globals.
from pathlib import Path  # noqa: TC003
from typing import TYPE_CHECKING, Annotated

from rich.cells import cell_len, set_cell_size
import typer

from discography_toolkit.cli.console import (
    BannerLine,
    Notice,
    echo_banner,
    echo_failures,
    echo_notices,
    make_bar,
    make_progress,
)
from discography_toolkit.cli.scope import confirm_or_exit, resolve_path
from discography_toolkit.core.layout import (
    album_tracks,
    discover_albums,
    find_artist_folders,
)
from discography_toolkit.core.metadata import Tag, read_once
from discography_toolkit.core.names import album_title, strip_artist_label, title_key
from discography_toolkit.operations import playlist as folding, tagging

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence


# ==================================================================================== #
#                                     RESULT TYPES                                     #
# ==================================================================================== #
@dataclass(frozen=True, slots=True)
class Artist:
    """One artist as both sides see them.

    Attributes:
        name: The discography folder's name without its count label.
        folder: That discography folder, which its albums are shown
            relative to.
        region: The discography folder holding them -- "Japan", "Tuva".
            Empty when the run was pointed at the artist itself, there
            being nothing above them in scope.
        albums: The albums the discography holds for them.
        homes: The playlist folders named for them, empty when the
            playlist holds none of their work yet.
        candidates: `(folder, destination)` for every album folder this
            run should try to place.
    """

    name: str
    folder: Path
    region: str
    albums: tuple[Path, ...]
    homes: tuple[Path, ...]
    candidates: tuple[tuple[Path, Path], ...]


@dataclass(frozen=True, slots=True)
class Synced:
    """What a run did for one artist.

    Attributes:
        name: The artist's name.
        matched: How many folders were placed against a discography
            album. Zero with candidates present means nothing could be
            settled, which is a different thing from nothing to do.
        folded: How many album folders were moved or renamed.
        tagged: How many tracks had their tags written.
        gathered: How many tracks were moved into a singles collection
            the converter had split by year.
        renamed: How many files took their discography twin's name.
        covered: How many loose covers were written.
        notices: What the run saw but would not act on.
        failures: `(path, reason)` for each operation that failed.
    """

    name: str
    matched: int = 0
    folded: int = 0
    tagged: int = 0
    gathered: int = 0
    renamed: int = 0
    covered: int = 0
    notices: tuple[Notice, ...] = ()
    failures: tuple[tuple[Path, str], ...] = field(default=())

    @property
    def changed(self) -> bool:
        """Whether anything about this artist actually moved."""
        return bool(self.folded or self.tagged or self.gathered or self.renamed or self.covered)


# ==================================================================================== #
#                                    PUBLIC COMMAND                                    #
# ==================================================================================== #
def playlist(
    path: Annotated[
        Path | None,
        typer.Option(
            "--path",
            "-p",
            help="A discography path: one artist, or a shelf of them. Read, never written.",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    converted: Annotated[
        Path | None,
        typer.Option(
            "--converted",
            "-c",
            help="The playlist path to sync, or the folder a converter wrote into.",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
) -> None:
    """Sync a playlist against the discography it was converted from.

    Args:
        path: A discography path; prompted for if omitted.
        converted: The playlist path; prompted for if omitted.

    Raises:
        typer.Exit: When no artist is found, nothing matches, the user
            aborts, or the run completes.
    """
    disco: Path = resolve_path(path, "Path to the discography")
    target: Path = resolve_path(converted, "Path to the playlist")

    roster: list[Path] = find_artist_folders(disco)
    if not roster:
        typer.secho(
            f"\nNo labelled artist found at or beneath {disco.name!r}.",
            fg=typer.colors.RED,
            err=True,
        )
        typer.secho(
            "Run `rapt organize` first -- it writes the label this reads from.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    echo_banner("Playlist", target.name, children=[BannerLine(str(disco)), BannerLine(str(target))])

    artists, skipped, unclaimed = _gather(roster, disco, target)
    # A folder can carry a label and no name -- "[1 * 1F * 0L * 0M]" and
    # nothing else passes `is_artist_folder` while `strip_artist_label`
    # reads no name out of it. Refused here rather than left to the width
    # below, where an empty roster reaches `max()` and ends the run in a
    # traceback instead of a sentence.
    if not artists:
        typer.secho(
            f"\nNo artist name could be read beneath {disco.name!r}.",
            fg=typer.colors.RED,
            err=True,
        )
        typer.secho(
            "A folder wearing only its count label has no name to sync under.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    # One column for the whole run: the roster below, and the progress
    # bar labels after it, so every bar starts where the names ended.
    width: int = max(cell_len(artist.name) for artist in artists)
    _echo_found(artists, skipped, target, width)

    workable: list[Artist] = [artist for artist in artists if artist.candidates]
    wanted: int = sum(len(artist.candidates) for artist in workable)

    planned: list[tuple[Artist, folding.PlaylistPlan]] = []
    spoils: list[tuple[tuple[Path, int, int], ...]] = []
    if wanted:
        typer.echo()
        with make_progress(noun="albums") as progress:
            matching = make_bar(progress, "Playlist: matching", wanted)
            planned = [
                (artist, folding.plan(artist.candidates, artist.albums, on_progress=matching))
                for artist in workable
            ]
            pairing = make_bar(
                progress, "Playlist: pairing", sum(len(plan.matches) for _, plan in planned)
            )
            spoils = [_unpaired(fold_plan, pairing) for _, fold_plan in planned]

    # Everything that would leave the playlist half-synced, found before
    # anything moves and refused as a whole: a run that stops part-way
    # through hands back a playlist that is neither the old one nor the
    # new one, and the problem only shows once it has moved everything
    # else.
    blocking: list[tuple[Artist, list[tuple[int, str, tuple[str, ...]]]]] = [
        (artist, found)
        for (artist, fold_plan), spoiled in zip(planned, spoils, strict=True)
        if (found := _problems(artist, fold_plan, spoiled))
    ]
    if blocking or unclaimed:
        _echo_problems(blocking, unclaimed)
        raise typer.Exit(code=1)

    if not wanted:
        typer.secho(f"\nNothing of these artists found in {target}", fg=typer.colors.YELLOW)
        raise typer.Exit(code=0)

    moves: int = sum(len(plan.pending) for _, plan in planned)
    _echo_unmatched(planned)
    _echo_moves(planned)

    typer.echo()
    typer.secho(f"{moves} album folder(s) will be moved or renamed.", fg=typer.colors.YELLOW)
    typer.secho(
        "Each matched album then takes its tags and filenames from the discography, and a cover.",
        fg=typer.colors.YELLOW,
    )
    typer.secho("There is no dry run.", fg=typer.colors.YELLOW)
    confirm_or_exit(f"Sync {wanted} album(s) beneath {target.name!r}?")

    # One bar for the writing, sized before anything moves: every track
    # to be read for its tags, and one step per album for its cover.
    # Counted from the folders as they stand, a move changing where they
    # are and not how many tracks they hold.
    # The gathered tracks are counted separately: they are read for their
    # tags like any other, but they are not in the folder they will be
    # read from yet, so counting the folders as they stand misses them.
    total: int = sum(
        len(album_tracks(match.album)) + 1
        for _, fold_plan in planned
        for match in fold_plan.matches
    ) + sum(len(merge.moves) for _, fold_plan in planned for merge in fold_plan.merges)

    typer.echo()
    results: list[Synced] = []
    with make_progress() as progress:
        writing = make_bar(progress, "Playlist: writing", total)
        for artist, fold_plan in planned:
            results.append(_sync(artist, fold_plan, writing))

    # Printed after the bar closes, not between artists: a live display
    # and a stream of lines to the same terminal fight over the cursor.
    for result in results:
        _echo_artist(result)

    _echo_summary(results)


# ==================================================================================== #
#                                      GATHERING                                       #
# ==================================================================================== #
def _gather(
    roster: Sequence[Path], disco: Path, target: Path
) -> tuple[list[Artist], list[Path], list[tuple[Path, str]]]:
    """Work out, for every artist, which folders this run should place.

    Two kinds of candidate, told apart by where they sit. One already
    inside a folder of its artist's is paired with that folder, so it is
    renamed where it is and the playlist's own arrangement survives. A
    loose one -- what a converter drops -- has no owner, so it is offered
    to whichever artist's discography claims its title, and filed beside
    them.

    A loose folder claimed by more than one artist is left out of every
    one of them: two artists holding an album of the same title is not
    something a name can settle, and guessing would file it under the
    wrong one.

    Args:
        roster: The discography's artist folders.
        disco: The discography path the run was given, so an artist
            pointed at directly is known to have no region above it.
        target: The playlist path to search.

    Returns:
        One entry per artist, in roster order; the folders in the
        playlist the run has nothing to say about -- an artist the
        discography does not know, or something that is neither; and
        `(folder, reason)` for each loose album that could not be given
        to an artist.
    """
    names: dict[Path, str] = {}
    for folder in roster:
        label: str | None = strip_artist_label(folder.name)
        if label is not None:
            names[folder] = label

    regions: dict[str, str] = {
        name: (folder.parent.name if folder != disco else "") for folder, name in names.items()
    }

    homes, strangers = folding.find_homes(target, set(names.values()))
    settled: list[Path] = [home for found in homes.values() for home in found]
    # Strangers count as settled for this: a region folder holding one is
    # not a folder the run passed over, it is a folder it walked through.
    loose, skipped = folding.loose_albums(target, [*settled, *strangers])

    albums: dict[str, tuple[Path, ...]] = {
        name: tuple(discover_albums(folder)) for folder, name in names.items()
    }
    titles: dict[str, set[str]] = {
        name: {title_key(album_title(album.name)) for album in found}
        for name, found in albums.items()
    }
    owners, unclaimed = _assign(loose, titles)

    artists: list[Artist] = []
    for folder, name in names.items():
        found = homes.get(name, [])
        # Through `discover_albums` rather than a plain listing, so a
        # pinned container settled on an earlier run is opened rather than
        # offered as one album -- which it would fail to match, leaving
        # every album inside it unsynced from the second run on.
        candidates: list[tuple[Path, Path]] = [
            (album, home) for home in found for album in discover_albums(home)
        ]
        candidates.extend(
            (album, found[0] if found else target / name)
            for album, owner in owners.items()
            if owner == name
        )
        artists.append(
            Artist(
                name=name,
                folder=folder,
                region=regions[name],
                albums=albums[name],
                homes=tuple(found),
                candidates=tuple(candidates),
            )
        )

    return artists, [*skipped, *strangers], unclaimed


def _assign(
    loose: Sequence[Path], titles: Mapping[str, set[str]]
) -> tuple[dict[Path, str], list[tuple[Path, str]]]:
    """Decide which artist each loose album folder belongs to.

    Read from the folder's own Album tag rather than its name, as every
    other match here is.

    A folder that cannot be assigned comes back with the reason, because
    nothing downstream will mention it otherwise: only an assigned folder
    becomes a candidate, and only a candidate reaches the fold that
    reports what it could not settle. Left out of both, an album a
    converter dropped would vanish from a run that claimed to have synced
    everything.

    The three reasons are kept apart because they send you to different
    places. No tag is a fault in the file; no claimant is a fault in the
    discography, or an album since removed from it; two claimants is two
    artists holding a record of one name, which is not something a title
    can settle.

    Args:
        loose: Album folders sitting in the playlist path itself.
        titles: Each artist's album titles, casefolded.

    Returns:
        Each assignable folder mapped to its artist's name, and
        `(folder, reason)` for each one that could not be.
    """
    owners: dict[Path, str] = {}
    unclaimed: list[tuple[Path, str]] = []

    for album in loose:
        title: str | None = folding.identity(album)
        if title is None:
            unclaimed.append((album, "carries no Album tag to match on"))
            continue

        claimants: list[str] = [name for name, held in titles.items() if title in held]
        if len(claimants) == 1:
            owners[album] = claimants[0]
        elif claimants:
            unclaimed.append((album, f"claimed by {len(claimants)} artists at once"))
        else:
            unclaimed.append((album, "matches no album in the discography"))

    return owners, unclaimed


# ==================================================================================== #
#                                      SYNCING                                         #
# ==================================================================================== #
def _sync(
    artist: Artist,
    fold_plan: folding.PlaylistPlan,
    advance: Callable[[Path], None],
) -> Synced:
    """Fold, tag, name and cover one artist's albums.

    In that order and only that order: the Album tag is read off the
    folder name the fold has just written, and the cover off the tracks
    once they are where they belong. Which is also why the plan is made
    before the confirmation and handed in here -- the fold can be shown
    before it happens, and the two passes that follow it cannot.

    Args:
        artist: The artist to sync.
        fold_plan: What the fold worked out, already shown and agreed to.
        advance: The run's single progress callback, shared by every
            artist so the whole write reads as one bar.

    Returns:
        What the three passes did, and what they could not.
    """
    report = folding.apply(fold_plan)

    placed: list[folding.Match] = [match for match in fold_plan.matches if match.target.is_dir()]
    settled: list[Path] = sorted({match.target for match in placed})

    # One open per file across the three passes, where each used to open
    # every track again. Per artist, so what is held stays one artist's
    # worth of embedded art.
    with read_once():
        tagged, tag_notices, tag_failures = _write_tags(placed, advance)
        renamed, name_notices, name_failures = _rename_tracks(placed)
        covered, art_notices, art_failures = _write_covers(settled, advance)

    return Synced(
        name=artist.name,
        matched=len(fold_plan.matches),
        folded=report.moved,
        tagged=tagged,
        gathered=report.gathered,
        renamed=renamed,
        covered=covered,
        notices=(*_fold_notices(fold_plan), *tag_notices, *name_notices, *art_notices),
        failures=(
            *report.failures,
            *tag_failures,
            *name_failures,
            *art_failures,
        ),
    )


def _rename_tracks(
    placed: Sequence[folding.Match],
) -> tuple[int, tuple[Notice, ...], tuple[tuple[Path, str], ...]]:
    """Name each file after the discography track it came from.

    No disc pass of its own: the discography's names already carry the
    prefix, put there by `organize` and `align-tags`, so copying them
    carries it across. A multi-disc album not yet prefixed there stays
    unprefixed here until it is, rather than the two sides each settling
    the name and undoing the other on every run.

    Before the covers: the cover pass names a single's loose artwork from
    the track's stem, so a rename afterwards would leave every "01.jpg"
    beside a file no longer called "01".

    Args:
        placed: The matches whose folders are on disk.

    Returns:
        How many files were renamed, a notice for any that could not be,
        and the failures.
    """
    renamed: int = 0
    blocked: list[Path] = []
    failures: list[tuple[Path, str]] = []

    for match in placed:
        name_plan = folding.plan_names(match)
        blocked.extend(name_plan.blocked)
        report = folding.apply_names(name_plan)
        renamed += report.renamed
        failures.extend(report.failures)

    notices: tuple[Notice, ...] = ()
    if blocked:
        notices = (
            Notice(
                summary=f"{len(blocked)} file(s) could not take their discography name",
                details=tuple(f"{track.name!r} -- that name is already taken" for track in blocked),
            ),
        )

    return renamed, notices, tuple(failures)


def _write_tags(
    placed: Sequence[folding.Match],
    advance: Callable[[Path], None],
) -> tuple[int, tuple[Notice, ...], tuple[tuple[Path, str], ...]]:
    """Write each converted track's tags from the track it came from.

    The playlist is a subset of the discography, so it says what the
    discography says. A converter copies the tags once and they drift the
    moment anything is retagged upstream; this reads them again and puts
    them back.

    The Album tag is the one exception, built from the folder the fold has
    just named rather than copied. The discography's is the bare title,
    being shared; the playlist's carries the pin, the year and the format
    a player sorts on. It follows the discography all the same -- through
    the folder name, which the fold takes from it.

    Args:
        placed: The matches whose folders are in place.
        advance: The run's progress callback, called per track read.

    Returns:
        How many tracks were written, what could not be paired, and what
        failed.
    """
    wanted: dict[Path, dict[Tag, str]] = {}
    spoiled: list[tuple[Path, int, int]] = []

    for match in placed:
        mirrored, missing = folding.mirror(match)
        album: str = folding.album_tag(match.target.name)
        for track, values in mirrored.items():
            wanted[track] = {**values, Tag.ALBUM: album}
        if missing:
            spoiled.append((match.target, len(missing), len(mirrored) + len(missing)))

    if not wanted:
        return 0, _unpaired_notice(spoiled), ()

    plan = tagging.plan(
        list(wanted),
        [Tag.ALBUM, *folding.MIRRORED],
        lambda track, _current: wanted.get(track, {}),
        on_progress=advance,
    )
    report = tagging.apply(plan)

    return report.written, _unpaired_notice(spoiled), report.failures


def _unpaired_notice(spoiled: Sequence[tuple[Path, int, int]]) -> tuple[Notice, ...]:
    """Name the albums holding tracks no discography track answers for.

    Grouped by album and counted against its size, because that is what
    tells the two cases apart. A few tracks of one album is a conversion
    that skipped some, or leftovers from an older run. Every track of an
    album is the pairing itself failing -- most often because one side
    carries no track numbers at all -- and a flat list of forty-seven
    filenames hides which of the two it is.

    Args:
        spoiled: Each album, how many of its tracks went unpaired, and
            how many it holds.

    Returns:
        One notice when there were any, empty otherwise.
    """
    if not spoiled:
        return ()

    total: int = sum(count for _, count, _ in spoiled)
    return (
        Notice(
            summary=f"{total} track(s) match no track in the discography",
            details=tuple(
                f"{album.name!r} -- {count} of {held} track(s)" for album, count, held in spoiled
            ),
        ),
    )


def _write_covers(
    settled: Sequence[Path],
    advance: Callable[[Path], None],
) -> tuple[int, tuple[Notice, ...], tuple[tuple[Path, str], ...]]:
    """Write one cover.jpg per album, from the art its tracks carry.

    Args:
        settled: The artist's album folders, as they now stand.
        advance: The run's progress callback, called per album read.

    Returns:
        How many covers were written, what had no art, and what failed.
    """
    if not settled:
        return 0, (), ()

    plan = folding.plan_covers(settled, on_progress=advance)
    report = folding.apply_covers(plan)

    notices: tuple[Notice, ...] = ()
    if plan.without_artwork:
        notices = (
            Notice(
                summary=f"{len(plan.without_artwork)} album(s) carry no art to write out",
                details=tuple(f"{album.name!r}" for album in plan.without_artwork),
            ),
        )
    return report.written, notices, report.failures


# ==================================================================================== #
#                                      RENDERING                                       #
# ==================================================================================== #
def _fold_notices(fold_plan: folding.PlaylistPlan) -> tuple[Notice, ...]:
    """Phrase what the fold saw but would not act on.

    Only what can still reach here. Everything that would leave an album
    half-synced stops the run before it starts, and a folder matching
    nothing is named then too.

    Args:
        fold_plan: The plan the fold worked from.

    Returns:
        One notice when singles could not be gathered, empty otherwise.
    """
    if not fold_plan.blocked:
        return ()
    return (
        Notice(
            summary=f"{len(fold_plan.blocked)} single(s) could not be gathered",
            details=tuple(
                f"{track.parent.name!r}/{track.name!r} -- that name is already taken"
                for track in fold_plan.blocked
            ),
        ),
    )


def _unpaired(
    fold_plan: folding.PlaylistPlan, advance: Callable[[Path], None]
) -> tuple[tuple[Path, int, int], ...]:
    """Find, before anything moves, the albums holding tracks that pair with nothing.

    A singles collection is paired with the tracks its merge will gather
    in, since those are its own by the time the tag pass reads it.

    Args:
        fold_plan: What matching worked out for one artist.
        advance: The pairing bar's callback, called once per album.

    Returns:
        Each album, how many of its tracks pair with nothing, and how
        many it will hold.
    """
    joining: dict[Path, list[Path]] = {
        merge.into: [track for track, _ in merge.moves] for merge in fold_plan.merges
    }
    spoiled: list[tuple[Path, int, int]] = []
    for match in fold_plan.matches:
        extra: list[Path] = joining.get(match.album, [])
        loose: tuple[Path, ...] = folding.unpaired(match, extra)
        if loose:
            spoiled.append((match.album, len(loose), len(album_tracks(match.album)) + len(extra)))
        advance(match.album)
    return tuple(spoiled)


def _problems(
    artist: Artist,
    fold_plan: folding.PlaylistPlan,
    spoiled: Sequence[tuple[Path, int, int]],
) -> list[tuple[int, str, tuple[str, ...]]]:
    """Phrase what stops one artist's sync, before anything moves.

    Discography albums are shown relative to the artist folder, where a
    "FLAC/" or a "00." container says where to go and look.

    Args:
        artist: The artist, for where their discography albums sit.
        fold_plan: What matching worked out for them.
        spoiled: Their albums holding tracks that pair with nothing.

    Returns:
        `(count, phrase, details)` for each kind of problem found, empty
        when the artist can be synced.
    """

    def where(album: Path) -> str:
        return f"'{album.relative_to(artist.folder).as_posix()}'"

    found: list[tuple[int, str, tuple[str, ...]]] = []
    if fold_plan.contested:
        found.append(
            (
                len(fold_plan.contested),
                "discography album(s) claimed by more than one playlist folder, the year not settling it",
                tuple(
                    line
                    for source, folders in fold_plan.contested
                    for line in (
                        f"{where(source)} is claimed by",
                        *(f"    {folder.name!r}" for folder in folders),
                    )
                ),
            )
        )
    if fold_plan.ambiguous:
        found.append(
            (
                len(fold_plan.ambiguous),
                "playlist folder(s) that could be several discography albums, the year not settling it",
                tuple(
                    line
                    for folder, albums in fold_plan.ambiguous
                    for line in (
                        f"{folder.name!r} could be any of",
                        *(f"    {where(album)}" for album in albums),
                    )
                ),
            )
        )
    if fold_plan.untagged:
        found.append(
            (
                len(fold_plan.untagged),
                "playlist folder(s) carry no Album tag to match on",
                tuple(f"{folder.name!r}" for folder in fold_plan.untagged),
            )
        )
    if spoiled:
        found.append(
            (
                len(spoiled),
                "album(s) with tracks that match no track in the discography",
                tuple(
                    f"{album.name!r} -- {count} of {held} track(s)"
                    for album, count, held in spoiled
                ),
            )
        )
    return found


def _echo_found(
    artists: Sequence[Artist],
    skipped: Sequence[Path],
    target: Path,
    width: int,
) -> None:
    """Print what the roster turned up, before anything is agreed to.

    Every artist the discography path covers, and where each stands in
    the playlist. An artist with nothing there is named too, dimmed: with
    eight of them it is the difference between "you have not converted
    these yet" and "you pointed at the wrong playlist", and a run that
    listed only the ones it found would look identical either way.

    Grouped under the discography folder that holds them, which is a fact
    about the artist rather than about where you filed their music -- one
    artist may sit in several places in the playlist, or none. The
    heading only appears when there is more than one region to tell
    apart, so pointing at a single one reads as a plain list.

    Args:
        artists: Every artist in the roster, with what was found for
            them.
        skipped: Folders in the playlist the run has nothing to say
            about -- an artist the discography does not know, or
            something that is neither an album nor an artist.
        target: The playlist path. A skipped folder is shown relative to
            it, since one can sit at any depth and its name alone does
            not say where to look -- while the full path would repeat the
            banner on every line.
        width: The column every artist's name is padded to. By cell
            width, not character count: a CJK name is half as many
            characters as it is columns wide, and "{:<40}" would step
            the column left by one for every one of them.
    """
    typer.echo()
    grouped: bool = len({artist.region for artist in artists}) > 1
    indent: str = "    " if grouped else "  "
    region: str = ""

    for artist in artists:
        if grouped and artist.region != region:
            region = artist.region
            typer.secho(f"  {region}", fg=typer.colors.MAGENTA, bold=True)

        name: str = set_cell_size(artist.name, width)
        if not artist.candidates:
            typer.secho(
                f"{indent}{name}  nothing found in the playlist",
                fg=typer.colors.BRIGHT_BLACK,
            )
            continue

        where: str = (
            f"in {len(artist.homes)} folder(s)"
            if len(artist.homes) > 1
            else ("to file" if not artist.homes else "to sync")
        )
        typer.secho(
            f"{indent}{name}  {len(artist.candidates)} album(s) {where}",
            fg=typer.colors.CYAN,
        )

    if skipped:
        typer.secho(
            f"\n  {len(skipped)} folder(s) in the playlist match no artist in the discography:",
            fg=typer.colors.YELLOW,
        )
        for folder in skipped:
            # Quoted by hand: repr would double every Windows backslash.
            typer.secho(f"      '{folder.relative_to(target)}'", fg=typer.colors.BRIGHT_BLACK)


def _echo_moves(planned: Sequence[tuple[Artist, folding.PlaylistPlan]]) -> None:
    """Show every rename the fold would make, before it is agreed to.

    The one part of the run that can be previewed, and the one that
    moves things. The two passes after it cannot be: the Album tag is
    read off a folder name the fold has not written yet.

    Every move is listed rather than counted or truncated. A count told
    nobody that seventeen albums were about to be folded into one folder
    under the name of a single record; the line saying so would have.
    Truncating would hide exactly the odd one out, which is the only line
    worth reading.

    An album changing folder is shown with the folder it lands in --
    "Madlib/..." for one filed beside the others, "00. Instrumentals/..."
    for one filed into a pinned container. A rename in place shows the
    name alone, which is all that changes.

    An artist with nothing to move is left out. On a sync -- the ordinary
    case, everything already in place -- that means this prints nothing
    at all.

    Args:
        planned: Each artist and what the fold worked out for them.
    """
    for artist, fold_plan in planned:
        if not fold_plan.pending and not fold_plan.merges:
            continue

        typer.secho(f"\n  {artist.name}", fg=typer.colors.CYAN, bold=True)
        for merge in fold_plan.merges:
            gathering: int = len(merge.absorbed) + 1
            typer.secho(
                f"      {len(merge.moves)} track(s) from {gathering} folder(s)",
                fg=typer.colors.BRIGHT_BLACK,
            )
            typer.secho(f"        \u2192 {merge.into.name!r}", fg=typer.colors.GREEN)
        for match in fold_plan.pending:
            landing: str = match.target.name
            if match.target.parent != match.album.parent:
                landing = f"{match.target.parent.name}/{landing}"
            typer.secho(f"      {match.album.name!r}", fg=typer.colors.BRIGHT_BLACK)
            typer.secho(f"        \u2192 {landing!r}", fg=typer.colors.GREEN)


def _echo_problems(
    blocking: Sequence[tuple[Artist, list[tuple[int, str, tuple[str, ...]]]]],
    unclaimed: Sequence[tuple[Path, str]],
) -> None:
    """Print everything that stops the run, and say nothing was changed.

    Red throughout: each of these leaves an album half-synced or not
    synced at all, and the run refuses to start until they are fixed.

    Args:
        blocking: Each artist with problems, and the problems.
        unclaimed: `(folder, reason)` for each loose album that could not
            be given to an artist -- refused here, since an album that
            reaches no artist is one the run would simply stop
            mentioning.
    """
    for artist, found in blocking:
        total: int = sum(count for count, _, _ in found)
        typer.secho(
            f"\n  {artist.name} -- {total} problem(s) to fix before anything is synced",
            fg=typer.colors.RED,
            bold=True,
        )
        for count, phrase, details in found:
            typer.secho(f"      {count} {phrase}:", fg=typer.colors.RED)
            for line in details:
                typer.secho(f"          {line}", fg=typer.colors.BRIGHT_BLACK)

    if unclaimed:
        typer.secho(
            f"\n  {len(unclaimed)} loose album(s) could not be given to an artist:",
            fg=typer.colors.RED,
            bold=True,
        )
        for folder, reason in unclaimed:
            typer.secho(f"          {folder.name!r} -- {reason}", fg=typer.colors.BRIGHT_BLACK)

    typer.secho(
        "\nNothing was changed. Fix the above and run again.", fg=typer.colors.RED, bold=True
    )


def _echo_unmatched(planned: Sequence[tuple[Artist, folding.PlaylistPlan]]) -> None:
    """Name the folders matching no discography album, which the run leaves alone.

    Red, but not a reason to stop: such a folder may be an album you
    took out of the discography on purpose, and refusing every sync
    until it was deleted would make keeping it impossible.

    Args:
        planned: Each artist and what matching worked out for them.
    """
    for artist, fold_plan in planned:
        if not fold_plan.unmatched:
            continue
        count: str = f"{len(fold_plan.unmatched)} playlist folder(s)"
        typer.secho(
            f"\n  {artist.name} -- {count} match no album in the discography, left as they are:",
            fg=typer.colors.RED,
        )
        for folder in fold_plan.unmatched:
            typer.secho(f"      {folder.name!r}", fg=typer.colors.BRIGHT_BLACK)


def _echo_artist(result: Synced) -> None:
    """Print one artist's line, with anything needing an eye beneath it.

    Args:
        result: What the run did for them.
    """
    typer.secho(f"  {result.name!r}", fg=typer.colors.CYAN, bold=True)

    if result.changed:
        done: str = f"{result.folded} folded, {result.tagged} tagged"
        typer.secho(f"      {done}, {result.covered} cover(s) written", fg=typer.colors.GREEN)
        if result.gathered:
            typer.secho(
                f"      {result.gathered} single(s) gathered into one folder",
                fg=typer.colors.GREEN,
            )
        if result.renamed:
            typer.secho(
                f"      {result.renamed} file(s) named after the discography",
                fg=typer.colors.GREEN,
            )
    elif result.matched:
        typer.secho("      already in step with the discography", fg=typer.colors.BRIGHT_BLACK)
    else:
        typer.secho(
            "      nothing here could be matched to the discography", fg=typer.colors.YELLOW
        )

    if result.failures:
        typer.secho(f"      {len(result.failures)} operation(s) failed", fg=typer.colors.RED)
        echo_failures(result.failures)
    echo_notices(result.notices)


def _echo_summary(results: Sequence[Synced]) -> None:
    """Print the closing line for the whole run.

    Three outcomes, not two. An artist whose albums were all found and
    all already right has been synced as surely as one that changed --
    counting only the changes said "0 of 1 synced" for a run that did
    exactly what it was asked and found nothing left to do. An artist
    nothing could be matched for is the one that did not.

    Only the outcomes that happened are named, so the ordinary run reads
    as one clause rather than two zeroes.

    Args:
        results: What the run did for each artist.
    """
    changed: int = sum(1 for result in results if result.changed)
    in_step: int = sum(1 for result in results if not result.changed and result.matched)
    unmatched: int = sum(1 for result in results if not result.matched)
    failures: int = sum(len(result.failures) for result in results)

    parts: list[str] = []
    if changed:
        parts.append(f"{changed} artist(s) updated")
    if in_step:
        parts.append(f"{in_step} already in step")
    if unmatched:
        parts.append(f"{unmatched} with nothing matched")

    colour: str = typer.colors.YELLOW if unmatched and not changed else typer.colors.GREEN
    typer.secho(f"\nDone. {', '.join(parts)}.", fg=colour, bold=True)

    if failures:
        typer.secho(f"{failures} operation(s) failed.", fg=typer.colors.RED)
