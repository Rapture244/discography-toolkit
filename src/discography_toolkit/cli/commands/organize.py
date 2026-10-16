# src/discography_toolkit/cli/commands/organize.py
"""The `rapt organize` command.

The whole job in one pass: lay out the folders, then write the tags off
them. The layout half runs first and only first -- it is what labels the
artists, and the tag half, `rapt align-tags`, finds them by their labels,
so the tags can only be read once the folders have been settled. The
folder half has no command of its own: nobody settles the folders and
stops, so it lives here, in the one command that runs it.

The layout half renames each album from its parts, renumbers them into
one sequence, names every single from its own tags, files each album on
the correct side of the FLAC container, and labels the artist with a
breakdown of what it holds. The five run as a protocol, not five passes
that could be reordered freely. Each reads what the last one wrote --
numbering sorts on the year that naming puts at the front, the label
counts what placement has settled -- so a step has to be applied before
the next can plan against it. That is also why there is no dry run: a
preview of step two would be a preview of a tree that does not exist
yet, since step one has not run. A single confirmation, covering both
halves, stands in for one.

Last, once the tags are written, every album track takes its filename
from them -- "01 - So What", or "2.01 - So What" on an album of several
discs. Last because it reads the number, the disc and the title the tag
pass has just settled; built any earlier, the name would be built from
tags about to change, and the next run would rename the file again.

An artist is checked before any of it runs, and skipped whole where the
check fails. Two FLAC containers cannot be merged without guessing. A
pinned "00." container anywhere but the artist's root is a shape a
person has to settle, since moving a folder full of albums on the
strength of its name is not the tool's call. An album held twice cannot
be numbered into one sequence -- one copy would take a place that is not
its own, and which to keep is not the tool's call. An album split across
disc subfolders has a shape nothing here handles yet, and flattening it
means trusting disc numbers the pass cannot check. And a name the
rebuild would not settle into the convention is worth a person's eye
rather than a shelf that quietly reads wrong: naming plans without
writing, so what it would produce can be held to the pattern before a
single folder moves.

Skipping before the first write is what keeps a refused artist untouched
rather than half laid out, and the run carries on to the rest. A refused
artist is dropped from the tag half too: a refusal says the shelf was not
understood well enough to write to it, and writing tags to it anyway
would be worse than not refusing at all.

Artists are found by their audio rather than a label, since the label is
what the layout half creates -- an artist has none until it has been
here. An artist whose albums are every one an empty placeholder holds no
audio to find, and is left for a path pointed straight at it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Runtime import, not a type-checking one: Typer resolves annotations
# with get_type_hints() when it builds the command, so every name used in
# a signature has to exist in module globals.
from pathlib import Path  # noqa: TC003
from typing import TYPE_CHECKING, Annotated

import typer

from discography_toolkit.cli.commands import align_tags
from discography_toolkit.cli.console import (
    Notice,
    artist_names,
    echo_banner,
    echo_failures,
    echo_notices,
    echo_result,
    make_advancer,
    make_progress,
)
from discography_toolkit.cli.scope import confirm_or_exit, resolve_path
from discography_toolkit.core import names
from discography_toolkit.core.layout import (
    disc_folders,
    discover_albums,
    find_albums,
    find_artist_folders,
    find_artists,
    find_audio_files,
    find_containers,
    misplaced_pinned,
)
from discography_toolkit.operations import (
    artist_label,
    naming,
    numbering,
    placement,
    pruning,
    track_naming,
)

if TYPE_CHECKING:
    from collections.abc import Sequence


# ==================================================================================== #
#                                     RESULT TYPES                                     #
# ==================================================================================== #
@dataclass(frozen=True, slots=True)
class Skipped:
    """An artist the pass refused, and why.

    Attributes:
        artist: The artist folder, untouched.
        reason: The short phrase naming the problem, for the line and the
            closing summary.
        details: The specifics a person needs to go and fix it -- the
            colliding folder names, the album that would not settle.
            Empty where the reason says all there is.
    """

    artist: Path
    reason: str
    details: tuple[str, ...] = field(default=())


@dataclass(frozen=True, slots=True)
class ArtistResult:
    """What laying out one artist changed.

    Attributes:
        artist: The artist folder after the run, renamed by the label.
        pruned: Opus albums deleted for duplicating a lossless one.
        named: Album folders renamed.
        numbered: Album folders renumbered.
        singles_named: Singles renamed from their own tags.
        moved: Albums moved across the container.
        labelled: Whether the artist folder was renamed.
        failures: `(path, reason)` for each operation that failed. The
            reason is the one thing that says what to do next, so it is
            carried rather than counted.
        notices: What the pass saw but would not act on, each phrased,
            counted, and naming the folders it means. Not changes --
            things a person has to look at, gathered into one list so a
            new kind of notice costs a line here rather than a field, a
            render and a tally.
    """

    artist: Path
    pruned: int
    named: int
    numbered: int
    singles_named: int
    moved: int
    labelled: bool
    failures: tuple[tuple[Path, str], ...] = ()
    notices: tuple[Notice, ...] = ()

    @property
    def changed(self) -> bool:
        """Whether anything about the artist changed."""
        return bool(
            self.pruned
            or self.named
            or self.numbered
            or self.singles_named
            or self.moved
            or self.labelled
        )


# ==================================================================================== #
#                                    PUBLIC COMMAND                                    #
# ==================================================================================== #
def organize(
    path: Annotated[
        Path | None,
        typer.Option(
            "--path",
            "-p",
            help="Folder to organize. A shelf of artists, or a single artist.",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    credit: Annotated[
        str | None,
        typer.Option(
            "--album-artist",
            help="Force this Album Artist on every track, in place of the folder's name.",
        ),
    ] = None,
) -> None:
    """Lay out the folders and then write every folder-derived tag.

    Args:
        path: Folder to organize; prompted for if omitted.
        credit: An Album Artist to force on every track; derived per
            folder when omitted. Meant for a discography split across
            collection folders that should read as one artist.

    Raises:
        typer.Exit: On an invalid path, no artist found, a user abort, or
            a completed run.
    """
    target: Path = resolve_path(path, "Path to organize")
    artists: list[Path] = find_artists(target)
    echo_banner("Organize", target.name, children=artist_names(target, artists))

    if not artists:
        typer.secho(
            f"\nNo artist folder found at or beneath {target.name!r}.",
            fg=typer.colors.RED,
            err=True,
        )
        typer.secho(
            "Artists are recognised by their audio -- point at one holding tracks.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    typer.echo()
    if credit is not None:
        scopes: int = len(artists)
        typer.secho(
            f"Forcing Album Artist = {credit!r} on every track under {target.name!r} ({scopes} scope(s)).",
            fg=typer.colors.YELLOW,
        )
    typer.secho("Opus albums that duplicate a FLAC one will be deleted.", fg=typer.colors.YELLOW)
    typer.secho("There is no dry run.", fg=typer.colors.YELLOW)
    question: str = (
        f"Lay out {len(artists)} artist(s) beneath {target.name!r} and write every tag but genre?"
    )
    confirm_or_exit(question)

    typer.secho("\nLayout", fg=typer.colors.CYAN, bold=True)
    results, skipped = _lay_out_all(artists)

    # Layout has just labelled the artists, so they are now findable the
    # ordinary way. If the target was itself a lone artist, it was renamed
    # under it -- follow it to its new path rather than the stale one.
    root: Path = target
    if not target.exists() and results:
        root = results[0].artist

    # A refused artist is left untouched, and that has to mean by both
    # halves: layout skipping one and the tag pass writing to it anyway
    # is worse than not refusing at all, since the refusal says the
    # shelf was not understood. Refusals happen before the first write,
    # so their folders were never renamed and their paths still hold.
    refused: list[Path] = [refusal.artist for refusal in skipped]
    labelled: list[Path] = _outside(find_artist_folders(root), refused)
    albums: list[Path] = _outside(find_albums(root), refused)
    tracks: list[Path] = _outside(find_audio_files(root), refused)

    if not albums:
        _echo_summary(results, skipped, tagged=0, settled=0, prefixed=0, named=0, failures=0)
        return

    typer.secho("\nTags", fg=typer.colors.CYAN, bold=True)
    cover_report, tag_report, disc_report = align_tags.run(albums, tracks, labelled, credit)
    # Listed again rather than reusing `tracks`: the disc prefixing has
    # just renamed some of the files it names.
    name_report = _name_tracks(_outside(find_audio_files(root), refused), labelled)

    settled: int = cover_report.written + cover_report.renamed + cover_report.embedded
    failures: int = (
        len(cover_report.failures)
        + len(tag_report.failures)
        + len(disc_report.failures)
        + len(name_report.failures)
    )
    _echo_summary(
        results,
        skipped,
        tagged=tag_report.written,
        settled=settled,
        prefixed=disc_report.renamed,
        named=name_report.renamed,
        failures=failures,
    )


# ==================================================================================== #
#                                   THE LAYOUT HALF                                    #
# ==================================================================================== #
def _lay_out_all(artists: Sequence[Path]) -> tuple[list[ArtistResult], list[Skipped]]:
    """Lay out each artist in turn, printing its line as it finishes.

    The layout half, run once the confirmation has been answered and
    before the tag half.

    Args:
        artists: The artist folders to lay out.

    Returns:
        The result for each artist laid out, and one entry per artist
        refused before anything was written.
    """
    results: list[ArtistResult] = []
    skipped: list[Skipped] = []
    for artist in artists:
        refusal: Skipped | None = _check(artist)
        if refusal is not None:
            skipped.append(refusal)
            _echo_skip(refusal)
            continue
        result: ArtistResult = _lay_out(artist)
        results.append(result)
        _echo_artist(result)

    return results, skipped


# ==================================================================================== #
#                                     THE GUARDS                                       #
# ==================================================================================== #
def _check(artist: Path) -> Skipped | None:
    """Decide whether an artist can be laid out at all.

    Runs before the first write, so an artist that fails is left exactly
    as it was rather than part-way through the protocol.

    Args:
        artist: The artist folder to check.

    Returns:
        The refusal, or `None` when the artist is fit to lay out.
    """
    if len(find_containers(artist)) > 1:
        # Two containers cannot be merged without guessing which is the
        # real one, so the artist is skipped whole.
        return Skipped(artist=artist, reason="more than one FLAC container")

    stray: list[Path] = misplaced_pinned(artist)
    if stray:
        # Where it should go is obvious, but a folder full of albums is
        # not moved on the strength of its name. The albums inside are
        # still read correctly meanwhile -- see `discover_albums` -- so
        # this refuses the rewrite, not the shelf.
        return Skipped(
            artist=artist,
            reason="pinned container inside the FLAC container -- move it to the root",
            details=tuple(f"{folder.parent.name!r}/{folder.name!r}" for folder in stray),
        )

    split: tuple[str, ...] = _split_across_discs(artist)
    if split:
        trouble: str = f"{len(split)} album(s) split across disc folders"
        return Skipped(
            artist=artist,
            reason=f"{trouble} -- flatten them and check their disc numbers",
            details=split,
        )

    repeats: tuple[tuple[Path, ...], ...] = _unresolved_duplicates(artist)
    if repeats:
        return Skipped(
            artist=artist,
            reason=f"{len(repeats)} album(s) held more than once",
            details=tuple(_describe(group) for group in repeats),
        )

    unsettled: tuple[str, ...] = _unsettled_names(artist)
    if unsettled:
        return Skipped(
            artist=artist,
            reason=f"{len(unsettled)} album(s) would not settle into the pattern",
            details=unsettled,
        )

    return None


def _split_across_discs(artist: Path) -> tuple[str, ...]:
    """Find albums whose tracks sit in disc subfolders.

    Nothing downstream handles that shape. Track filenames are built per
    folder, so two discs each starting at track one produce two files of
    the same name; and the disc number that would tell them apart lives
    only in the tags, which this pass neither reads nor writes.

    Flattening is the fix, and it is a person's: it means trusting the
    disc numbers already on the tracks, and there is no way back once the
    folders that carried the distinction are gone.

    Args:
        artist: The artist folder to inspect.

    Returns:
        One line per split album, naming it and how many discs it holds.
    """
    return tuple(
        f"{album.name!r} -- {len(discs)} disc folder(s)"
        for album in discover_albums(artist)
        if (discs := disc_folders(album))
    )


def _unresolved_duplicates(artist: Path) -> tuple[tuple[Path, ...], ...]:
    """Find albums held twice that pruning will not settle by itself.

    Pruning's own duplicates are excluded, since an Opus copy of a
    lossless album has an answer and is about to get it. What is left is
    two copies neither of which can remake the other, and choosing
    between them means looking at tags, artwork or a mis-ripped track --
    a judgement, not a rule.

    Args:
        artist: The artist folder to inspect.

    Returns:
        One tuple per repeated identity, each holding the folders that
        share it.
    """
    albums: list[Path] = discover_albums(artist)
    doomed: set[Path] = {prune.album for prune in pruning.plan(albums).prunes}
    return pruning.duplicates([album for album in albums if album not in doomed])


def _unsettled_names(artist: Path) -> tuple[str, ...]:
    """Find albums the rebuild would not bring into the pattern.

    Naming plans without writing, and numbering only replaces the index
    ahead of what naming produces, so what a folder would end up called
    is known before anything moves. Anything that would still read wrong
    -- an orphan bracket the peel left behind, a folder with no year to
    build a name around -- is reported here rather than written to disk
    and found later by eye.

    Args:
        artist: The artist folder to inspect.

    Returns:
        One line per album that would not settle, naming it and saying
        what it would have become.
    """
    unsettled: list[str] = []
    for outcome in naming.plan(discover_albums(artist)).outcomes:
        if outcome.skipped:
            unsettled.append(f"{outcome.album.name!r} -- no year to build a name around")
        elif not names.conforms_unnumbered(outcome.new_name):
            unsettled.append(f"{outcome.album.name!r} -- would become {outcome.new_name!r}")

    return tuple(unsettled)


def _describe(group: Sequence[Path]) -> str:
    """Name one set of duplicate folders, for the refusal's detail line.

    Args:
        group: Folders sharing one identity.

    Returns:
        Their names, comma-joined.
    """
    return ", ".join(f"{album.name!r}" for album in group)


# ==================================================================================== #
#                                     THE PROTOCOL                                     #
# ==================================================================================== #
def _lay_out(artist: Path) -> ArtistResult:
    """Run the five steps on one artist, each against the last one's output.

    Albums and tracks are re-read before every step that needs them,
    because the step before renamed or moved what this one reads. Pruning
    runs first, so the count and the numbering settle over what remains
    once the Opus duplicates are gone. The label runs last: it renames
    the artist folder, which invalidates every path beneath it.

    Args:
        artist: The artist folder to lay out.

    Returns:
        A tally of what changed.
    """
    pruned = pruning.apply(pruning.plan(discover_albums(artist)))
    # The plans are held rather than passed straight through: each
    # carries what its pass noticed but would not act on, which the
    # report reads once the writing is done.
    name_plan = naming.plan(discover_albums(artist))
    named = naming.apply(name_plan)
    numbered = numbering.apply(numbering.plan(discover_albums(artist)))
    single_plan = track_naming.plan(find_audio_files(artist))
    singles_named = track_naming.apply(single_plan)
    place_plan = placement.plan(artist)
    placed = placement.apply(place_plan)
    labelled = artist_label.apply(artist_label.plan(artist))

    failures: list[tuple[Path, str]] = [
        *pruned.failures,
        *named.failures,
        *numbered.failures,
        *singles_named.failures,
        *placed.failures,
    ]
    if labelled.detail is not None:
        failures.append((labelled.artist, labelled.detail))

    return ArtistResult(
        artist=labelled.artist,
        pruned=pruned.deleted,
        named=named.renamed,
        numbered=numbered.renamed,
        singles_named=singles_named.renamed,
        moved=placed.moved,
        labelled=labelled.renamed,
        failures=tuple(failures),
        notices=_notices(name_plan, single_plan, place_plan),
    )


def _notices(
    name_plan: naming.NamePlan,
    single_plan: track_naming.TrackNamePlan,
    place_plan: placement.PlacementPlan,
) -> tuple[Notice, ...]:
    """Phrase everything the pass saw but would not act on.

    Six things resolve to a person rather than a rule: a name claiming
    an album missing over a folder that holds audio, an album this run
    was the first to call missing, a miscased "ep", a single whose name
    is already taken, a single with no year or title to build one from,
    and an album blocked from moving by a folder of its name. None is an error -- nothing failed -- but each leaves
    the shelf in a state only a person can settle, and saying nothing
    would let it pass silently.

    Each names what it means. "3 album(s) marked ⚠" across sixty artists
    is not something anyone can act on; the three folder names are.
    Names rather than paths, since the artist is printed on the line
    above and the rest of the path would be noise.

    Args:
        name_plan: What naming worked out.
        single_plan: What singles naming worked out.
        place_plan: What placement worked out.

    Returns:
        One notice per kind there was, empty when there was none.
    """
    found: tuple[tuple[tuple[str, ...], str], ...] = (
        (
            tuple(outcome.album.name for outcome in name_plan.conflicts),
            'album(s) marked "⚠" -- named missing while holding audio',
        ),
        (
            tuple(outcome.album.name for outcome in name_plan.newly_missing),
            'album(s) newly marked "M" -- no audio found in them',
        ),
        (
            tuple(outcome.album.name for outcome in name_plan.lowercase_eps),
            'album(s) carry a lower-case "ep" -- left as written',
        ),
        (
            tuple(outcome.track.name for outcome in single_plan.collisions),
            "single(s) not renamed -- the name is already taken",
        ),
        (
            tuple(track.name for track in single_plan.unnamed),
            "single(s) not renamed -- no year or no title to build a name from",
        ),
        (
            tuple(outcome.album.name for outcome in place_plan.collisions),
            "album(s) not filed -- a folder of that name is in the way",
        ),
    )

    return tuple(
        Notice(
            summary=f"{len(names)} {phrase}",
            details=tuple(f"{name!r}" for name in names),
        )
        for names, phrase in found
        if names
    )


# ==================================================================================== #
#                                    THE FILENAMES                                     #
# ==================================================================================== #
def _name_tracks(tracks: Sequence[Path], artists: Sequence[Path]) -> track_naming.TrackNameReport:
    """Name every album track from its tags, as the run's last step.

    Args:
        tracks: Every audio file in scope, as the disc prefixing left
            them.
        artists: The artist folders, for the per-artist sub-bars.

    Returns:
        What the renaming did.
    """
    with make_progress() as progress:
        advance = make_advancer(progress, "Files: reading", tracks, artists)
        name_plan = track_naming.plan_album_tracks(tracks, on_progress=advance)

    report = track_naming.TrackNameReport()
    if name_plan.pending:
        with make_progress() as progress:
            renaming: list[Path] = [outcome.track for outcome in name_plan.pending]
            advance = make_advancer(progress, "Files: renaming", renaming, artists)
            report = track_naming.apply(name_plan, on_progress=advance)

    # Named with their album, since a run over a shelf reports tracks
    # from any of hundreds, and "01.flac" alone says nowhere to look.
    found: tuple[tuple[tuple[Path, ...], str], ...] = (
        (
            tuple(outcome.track for outcome in name_plan.collisions),
            "file(s) not renamed -- the name is already taken",
        ),
        (
            name_plan.unnamed,
            "file(s) not renamed -- no track number or no title to build a name from",
        ),
    )
    notices: tuple[Notice, ...] = tuple(
        Notice(
            summary=f"{len(left)} {phrase}",
            details=tuple(f"{track.parent.name!r}/{track.name!r}" for track in left),
        )
        for left, phrase in found
        if left
    )
    echo_result("Files", report.renamed, "named from their tags", notices, report.failures)
    return report


# ==================================================================================== #
#                                      REFUSALS                                        #
# ==================================================================================== #
def _outside(found: list[Path], refused: list[Path]) -> list[Path]:
    """Drop everything sitting under an artist the layout half refused.

    Args:
        found: Paths discovered beneath the target.
        refused: The artist folders that were skipped.

    Returns:
        Those under none of them.
    """
    if not refused:
        return found
    return [path for path in found if not any(path.is_relative_to(folder) for folder in refused)]


# ==================================================================================== #
#                                      RENDERING                                       #
# ==================================================================================== #
def _echo_skip(refusal: Skipped) -> None:
    """Print the line for an artist the pass refused.

    Args:
        refusal: Why it was refused.
    """
    typer.secho(f"  skipped  {refusal.artist.name!r} -- {refusal.reason}", fg=typer.colors.RED)
    for detail in refusal.details:
        typer.secho(f"      {detail}", fg=typer.colors.BRIGHT_BLACK)


def _echo_artist(result: ArtistResult) -> None:
    """Print one line for an artist as it finishes, plus its changes.

    The name carries its own outcome -- a fresh label means it was laid
    out -- so it stands alone, green when something changed and dim when
    nothing did. What changed is listed beneath it, and beneath that
    anything the pass noticed but would not act on.

    Args:
        result: What laying the artist out changed.
    """
    if result.changed:
        typer.secho(f"  {result.artist.name!r}", fg=typer.colors.GREEN)
        typer.secho(f"      {_phrase(result)}", fg=typer.colors.BRIGHT_BLACK)
    else:
        typer.secho(f"  {result.artist.name!r}", fg=typer.colors.BRIGHT_BLACK)

    if result.failures:
        typer.secho(f"      {len(result.failures)} operation(s) failed", fg=typer.colors.RED)
        echo_failures(result.failures)
    echo_notices(result.notices)


def _phrase(result: ArtistResult) -> str:
    """Name only the kinds of change there were, for one artist's line.

    Args:
        result: The artist's tally.

    Returns:
        A comma-joined phrase, e.g. "3 named, 4 single(s) renamed".
    """
    parts: list[str] = []
    if result.pruned:
        parts.append(f"{result.pruned} Opus pruned")
    if result.named:
        parts.append(f"{result.named} named")
    if result.numbered:
        parts.append(f"{result.numbered} renumbered")
    if result.singles_named:
        parts.append(f"{result.singles_named} single(s) renamed")
    if result.moved:
        parts.append(f"{result.moved} moved")
    if result.labelled:
        parts.append("labelled")
    return ", ".join(parts)


def _echo_skipped(skipped: Sequence[Skipped]) -> None:
    """List every refused artist at the end of a run.

    A person reading a run of sixty artists needs the refusals gathered
    where the totals are, not scrolled past on the lines above.

    Args:
        skipped: The artists refused, in the order they were met.
    """
    if not skipped:
        return

    typer.secho(f"{len(skipped)} artist(s) skipped -- resolve and rerun:", fg=typer.colors.RED)
    for refusal in skipped:
        typer.secho(f"  {refusal.artist.name!r} -- {refusal.reason}", fg=typer.colors.RED)
        for detail in refusal.details:
            typer.secho(f"      {detail}", fg=typer.colors.BRIGHT_BLACK)


def _echo_summary(
    results: list[ArtistResult],
    skipped: list[Skipped],
    *,
    tagged: int,
    settled: int,
    prefixed: int,
    named: int,
    failures: int,
) -> None:
    """Print the closing totals across both halves.

    The scope comes first and the changes after, only what happened being
    named. "0 of 1 artist(s) laid out" read as a run that did nothing,
    for a run that had checked an artist, found its folders settled, and
    renamed forty of its files.

    Args:
        results: What each laid-out artist changed.
        skipped: Artists the layout half refused, each carrying its own
            reason -- two containers, an album split across discs, or an
            album held more than once.
        tagged: How many files the tag pass wrote.
        settled: How many cover changes were settled.
        prefixed: How many files took a disc prefix.
        named: How many album tracks took their name from their tags.
        failures: How many write operations failed across the run.
    """
    changed: int = sum(1 for result in results if result.changed)

    parts: list[str] = []
    if changed:
        parts.append(f"{changed} artist(s) laid out")
    if settled:
        parts.append(f"{settled} cover change(s) settled")
    if tagged:
        parts.append(f"{tagged} file(s) tagged")
    if prefixed:
        parts.append(f"{prefixed} file(s) prefixed with their disc")
    if named:
        parts.append(f"{named} file(s) named from their tags")

    checked: str = f"{len(results)} artist(s) checked"
    closing: str = f"{checked}; {', '.join(parts)}" if parts else f"{checked}, nothing to change"
    typer.secho(f"\nDone. {closing}.", fg=typer.colors.GREEN, bold=True)

    _echo_skipped(skipped)
    if failures:
        typer.secho(f"{failures} operation(s) failed during writing.", fg=typer.colors.RED)
