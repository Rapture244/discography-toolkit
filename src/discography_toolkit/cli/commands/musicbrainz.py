# src/discography_toolkit/cli/commands/musicbrainz.py
"""The `rapt musicbrainz` command.

Writes the Artist tag -- who performed the track -- and the Title, both
from what MusicBrainz holds for that track. The one command here whose
answer comes from outside the shelf, and the one that reads a tag rather
than a folder to decide what to ask.

The two travel together because they are one fact split in half.
MusicBrainz keeps a featured artist in the credit and out of the title,
so a file tagged "Punch Drunk Love (Feat. Kanye West)" by "Common" comes
back as "Punch Drunk Love" by "Common feat. Kanye West". Writing one
without the other would say the guest twice or not at all.

Not the Album Artist: that names the discography the track belongs to
and is read off the artist folder, unchanged by whoever guested on one
song. This is the other half of that distinction, and the reason the
toolkit has kept them apart -- a rap album's tracks share one album
artist and rarely share an artist.

An album is settled by the first rung that holds, and printed with the
reason each rung refused when none do. Each rung names an edition rather
than an album, because the thirteen-track version and the fifteen-track
one are different records and crediting one from the other is the
failure this exists to avoid:

1. The MusicBrainz release id, and each file's release-track id. Exact.
2. The barcode, which names the physical product, and then each file's
   ISRC, which names the recording. Exact, and refused outright when the
   barcode turns up more than one release.
3. Nothing. The album is named and left alone.

No rung infers. Matching by running order was a third, and it was
removed: a file's track number follows whichever edition it was ripped
from, which need not be the one its barcode names, and nothing in the
file can show the difference. An album no id settles is a person's to
tag, not the tool's to guess.

Every rung is one-to-one or nothing. A folder whose files name two
releases is refused before anything is asked, and two files claiming one
track -- the same release-track id, or ISRCs naming the same track --
refuse the rung, since one of them is wearing another's identity and
crediting both would write a wrong title onto it.
"""

from __future__ import annotations

from collections import Counter

# Runtime import, not a type-checking one: Typer resolves annotations
# with get_type_hints() when it builds the command, so every name used in
# a signature has to exist in module globals.
from pathlib import Path  # noqa: TC003
from typing import TYPE_CHECKING, Annotated

from rich.cells import cell_len, set_cell_size
import typer

from discography_toolkit.cli.commands.tags.notices import unreadable
from discography_toolkit.cli.console import (
    echo_banner,
    echo_notices,
    echo_result,
    make_advancer,
    make_bar,
    make_progress,
)
from discography_toolkit.cli.scope import confirm_or_exit, require_tracks, resolve_path
from discography_toolkit.core import metadata, musicbrainz as musicbrainz_api
from discography_toolkit.core.layout import find_artist_folders, owning_folder
from discography_toolkit.core.metadata import Tag
from discography_toolkit.core.names import strip_artist_label
from discography_toolkit.operations import tagging

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from discography_toolkit.cli.console import Notice


# ==================================================================================== #
#                                    PUBLIC COMMAND                                    #
# ==================================================================================== #
def musicbrainz(
    path: Annotated[
        Path | None,
        typer.Option(
            "--path",
            "-p",
            help="Folder to work beneath. An artist, or a shelf holding several.",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
) -> None:
    """Write each track's Artist and Title from what MusicBrainz holds.

    Args:
        path: Folder to work beneath; prompted for if omitted.

    Raises:
        typer.Exit: On an invalid path, no audio found, a user abort, or
            a completed run.
    """
    target: Path = resolve_path(path, "Path to write Artist and Title tags beneath")
    echo_banner("MusicBrainz", target.name)

    tracks: list[Path] = require_tracks(target)
    albums: dict[Path, dict[Path, metadata.Identifiers]] = _by_album(tracks)

    typer.secho(
        f"\nAsking MusicBrainz about {len(albums)} album(s), one request a second.",
        fg=typer.colors.CYAN,
    )
    with make_progress(noun="albums") as progress:
        advance = make_bar(progress, "Artist: looking up", len(albums))
        wanted, refused = _resolve(albums, advance)

    with make_progress() as progress:
        writing = make_advancer(progress, target.name, list(wanted), [])
        plan = tagging.plan(
            list(wanted), [Tag.ARTIST, Tag.TITLE], _wants(wanted), on_progress=writing
        )

    _echo_albums(target, albums, refused, plan)
    pending: int = len(plan.pending)
    typer.secho(
        f"  {pending} to tag", fg=typer.colors.GREEN if pending else typer.colors.BRIGHT_BLACK
    )
    notices: list[Notice] = [notice for notice in (unreadable(plan),) if notice is not None]
    echo_notices(notices)

    if not pending:
        typer.secho(
            "\nEvery identified file already carries its credit. Nothing to do.",
            fg=typer.colors.GREEN,
        )
        raise typer.Exit(code=0)

    confirm_or_exit(f"\nWrite Artist and Title to {pending} file(s)?")

    with make_progress() as progress:
        writing = make_advancer(
            progress, target.name, [outcome.path for outcome in plan.pending], []
        )
        report = tagging.apply(plan, on_progress=writing)

    echo_result("Artist + Title", report.written, "tagged", failures=report.failures)


# ==================================================================================== #
#                                     THE LADDER                                       #
# ==================================================================================== #
def _resolve(
    albums: Mapping[Path, Mapping[Path, metadata.Identifiers]],
    on_progress: Callable[[Path], None],
) -> tuple[dict[Path, musicbrainz_api.Credited], dict[Path, str]]:
    """Settle every album by the first rung that holds.

    Args:
        albums: Each album folder mapped to its tracks and their ids.
        on_progress: Called with each album as it is dealt with.

    Returns:
        Each track mapped to what MusicBrainz says it is, and each album
        that could not be settled mapped to why.
    """
    wanted: dict[Path, musicbrainz_api.Credited] = {}
    refused: dict[Path, str] = {}

    for album, identified in albums.items():
        try:
            credited, reason = _settle(album, identified)
        except (OSError, TypeError, ValueError) as exc:
            refused[album] = f"MusicBrainz could not be read - {exc}"
        else:
            wanted.update(credited)
            if reason:
                refused[album] = reason
        on_progress(album)

    return wanted, refused


def _settle(
    album: Path, identified: Mapping[Path, metadata.Identifiers]
) -> tuple[dict[Path, musicbrainz_api.Credited], str]:
    """Work out what each track of one album is, or why it cannot be.

    Args:
        album: The album folder, unused beyond naming it in a refusal.
        identified: Its tracks and the ids each carries.

    Returns:
        Each track mapped to what MusicBrainz says it is, and the reason
        the album was refused -- empty when it was settled.
    """
    _ = album
    release_id, unnamed = _release_of(identified)
    if not release_id:
        return {}, unnamed

    found, failures = musicbrainz_api.releases_for([release_id])
    if release_id in failures:
        return {}, f"MusicBrainz could not be read - {failures[release_id]}"

    release: musicbrainz_api.Release = found[release_id]
    refusals: list[str] = []
    for match in (_by_track_id, _by_isrc):
        outcome: dict[Path, musicbrainz_api.Credited] | str = match(identified, release)
        if isinstance(outcome, str):
            refusals.append(outcome)
            continue
        return outcome, ""

    return {}, "; ".join(refusals)


def _release_of(identified: Mapping[Path, metadata.Identifiers]) -> tuple[str, str]:
    """Name the one release an album's files point at, or say why there is none.

    The id when the files carry one, the barcode's release when they do
    not. Files naming two releases are a folder mixing editions, and are
    refused outright rather than settled through the barcode: asking
    about either would credit the other's files from it.

    Args:
        identified: An album's tracks and the ids each carries.

    Returns:
        The release id and an empty reason, or an empty id and the
        reason no release could be named.

    Raises:
        URLError: When the barcode search fails or the service refuses it.
    """
    ids: set[str] = {found.release for found in identified.values() if found.release}
    if len(ids) > 1:
        return "", f"its files name {len(ids)} different releases"
    if ids:
        return next(iter(ids)), ""

    barcodes: set[str] = {found.barcode for found in identified.values() if found.barcode}
    if not barcodes:
        return "", "no MusicBrainz id or barcode"
    if len(barcodes) > 1:
        return "", f"its files carry {len(barcodes)} different barcodes"

    barcode: str = next(iter(barcodes))
    release_id: str | None = musicbrainz_api.release_for_barcode(barcode)
    if release_id is None:
        return "", f"barcode {barcode} names no single release on MusicBrainz"
    return release_id, ""


def _by_track_id(
    identified: Mapping[Path, metadata.Identifiers],
    release: musicbrainz_api.Release,
) -> dict[Path, musicbrainz_api.Credited] | str:
    """Match each file by the release-track id it carries.

    Args:
        identified: An album's tracks and the ids each carries.
        release: The release they name.

    Returns:
        Each track mapped to what it is, or why this rung refused: a file
        whose id is not on the release, or two files carrying one id.
    """
    by_id: dict[str, musicbrainz_api.Credited] = {
        found.track_id: found.credited for found in release.tracks
    }
    carried: list[str] = [found.track for found in identified.values()]

    strangers: int = sum(1 for track_id in carried if track_id not in by_id)
    if strangers:
        return f"{strangers} of {len(carried)} file(s) carry no release-track id of it"

    doubled: int = _doubled(carried)
    if doubled:
        return f"{doubled} file(s) carry a release-track id another file carries too"

    return {track: by_id[found.track] for track, found in identified.items()}


def _by_isrc(
    identified: Mapping[Path, metadata.Identifiers],
    release: musicbrainz_api.Release,
) -> dict[Path, musicbrainz_api.Credited] | str:
    """Match each file by the ISRC of the recording it holds.

    An ISRC shared by two tracks of one release -- the same recording
    listed twice -- is dropped rather than picked between, so a file
    carrying it is one this rung cannot place.

    Args:
        identified: An album's tracks and the ids each carries.
        release: The release they name.

    Returns:
        Each track mapped to what it is, or why this rung refused: a file
        whose ISRC names no single track of it, or two files naming one.
    """
    listed: Counter[str] = Counter(isrc for found in release.tracks for isrc in found.isrcs)
    by_isrc: dict[str, musicbrainz_api.ReleaseTrack] = {
        isrc: found for found in release.tracks for isrc in found.isrcs if listed[isrc] == 1
    }
    carried: list[str] = [found.isrc for found in identified.values()]

    strangers: int = sum(1 for isrc in carried if isrc not in by_isrc)
    if strangers:
        return f"{strangers} of {len(carried)} file(s) carry no ISRC naming one track of it"

    # Two ISRCs can name one track -- a recording holds several -- so the
    # claim is checked on the track they land on, not on the code.
    doubled: int = _doubled([by_isrc[isrc].track_id for isrc in carried])
    if doubled:
        return f"{doubled} file(s) name by ISRC a track another file names too"

    return {track: by_isrc[found.isrc].credited for track, found in identified.items()}


def _doubled(claims: Sequence[str]) -> int:
    """Count the files whose claim another file makes too.

    Args:
        claims: One claim per file, in any order.

    Returns:
        How many files share their claim with at least one other -- both
        of a pair counted, since neither can be told from the other.
    """
    counts: Counter[str] = Counter(claims)
    return sum(count for count in counts.values() if count > 1)


# ==================================================================================== #
#                                   VALUE DERIVATION                                   #
# ==================================================================================== #
def _by_album(tracks: Sequence[Path]) -> dict[Path, dict[Path, metadata.Identifiers]]:
    """Group every track under its folder, with the ids it carries.

    Grouped because the ladder is an album's to climb, not a file's: a
    barcode names the record and a position only means anything against
    the whole running order.

    Args:
        tracks: Every audio file in scope.

    Returns:
        Each album folder mapped to its tracks and their identifiers.
    """
    albums: dict[Path, dict[Path, metadata.Identifiers]] = {}

    for track in tracks:
        try:
            found = metadata.read_identifiers(track)
        except Exception:  # noqa: BLE001 - an unreadable file is reported, not raised
            found = metadata.Identifiers()
        albums.setdefault(track.parent, {})[track] = found

    return albums


def _wants(answered: Mapping[Path, musicbrainz_api.Credited]) -> tagging.Desired:
    """Build the value function: each track's own credit and title.

    Both come from the one response, so asking for the title costs no
    request that the credit did not already make.

    Args:
        answered: Each track mapped to what MusicBrainz says it is.

    Returns:
        A `Desired` callable returning nothing for a track MusicBrainz
        did not answer for, which leaves it untouched.
    """

    def desired(track: Path, _current: Mapping[Tag, str]) -> Mapping[Tag, str]:
        credited: musicbrainz_api.Credited | None = answered.get(track)
        if credited is None:
            return {}
        return {Tag.ARTIST: credited.artist, Tag.TITLE: credited.title}

    return desired


# ==================================================================================== #
#                                      RENDERING                                       #
# ==================================================================================== #
def _echo_albums(
    target: Path,
    albums: Mapping[Path, Mapping[Path, metadata.Identifiers]],
    refused: Mapping[Path, str],
    plan: tagging.TagPlan,
) -> None:
    """Print one line per album, under its artist, before anything is agreed to.

    Each says what the album comes to: how many of its files would be
    written, that it is already correct, or why it was refused. The
    refusals send you to different places -- no id at all is Picard's
    job, a barcode matching several releases is one to pick by hand, a
    folder naming two releases holds two editions, and two files claiming
    one track means a tag was copied onto the wrong file -- so each
    carries its reason rather than being counted.

    An album is named relative to its artist, so one inside the FLAC
    container or a "00." folder says so, and the artist by its name
    alone, the count label being noise here.

    Args:
        target: The path the run was given.
        albums: Each album folder mapped to its tracks and their ids.
        refused: Each album no rung settled, mapped to why.
        plan: What the tag pass would write.
    """
    artists: list[Path] = find_artist_folders(target)
    pending: Counter[Path] = Counter(outcome.path.parent for outcome in plan.pending)

    grouped: dict[Path | None, list[Path]] = {}
    for album in sorted(albums):
        grouped.setdefault(owning_folder(album, artists), []).append(album)

    labels: dict[Path, str] = {
        album: str(album.relative_to(artist)) if artist else album.name
        for artist, held in grouped.items()
        for album in held
    }
    width: int = max(cell_len(label) for label in labels.values())

    for artist, held in grouped.items():
        heading: str = (strip_artist_label(artist.name) or artist.name) if artist else target.name
        typer.secho(f"\n  {heading}", fg=typer.colors.CYAN, bold=True)
        for album in held:
            files: int = len(albums[album])
            label: str = set_cell_size(labels[album], width)
            if album in refused:
                typer.secho(f"    {label}  refused: {refused[album]}", fg=typer.colors.YELLOW)
            elif pending[album]:
                typer.secho(f"    {label}  {pending[album]}/{files} to tag", fg=typer.colors.GREEN)
            else:
                typer.secho(f"    {label}  already correct ({files})", fg=typer.colors.BRIGHT_BLACK)
    typer.echo()
