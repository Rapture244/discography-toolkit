# src/discography_toolkit/operations/covers.py
"""Settling one front cover per album, on disk and inside every track.

An album's artwork lives in two places: a loose file the file manager
shows, and a copy inside each track the player reads. This works out
which image both should hold, what the loose file should be called, and
which tracks are missing it.

The winner is the best copy found anywhere, not whatever the tags happen
to hold. That matters on a second run: the embedded copy is capped, so
trusting the tags would read the capped image back, call it the album's
cover, and overwrite the full-resolution file on disk with it --
destroying the master the first run went out of its way to keep.

Planning never writes. It reads what is there, decides what should be
there, and records the difference, so a caller can show the whole change
before any of it happens, and an album already settled is left alone
rather than rewritten.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from discography_toolkit.core import artwork, layout, metadata, names

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from discography_toolkit.core.artwork import Cover

# ==================================================================================== #
#                                      CONSTANTS                                       #
# ==================================================================================== #
_HELD: Final[str] = "kept: the album's cover file could not be settled"
"""Why a duplicate outlived a run -- reported rather than silently skipped."""


# ==================================================================================== #
#                                     RESULT TYPES                                     #
# ==================================================================================== #
@dataclass(frozen=True, slots=True)
class Settlement:
    """What an album's artwork needs, once it has some.

    `write` and `rename_from` are alternatives: the loose file is either
    written from the chosen bytes or moved into place, never both, and
    neither when it is already correct.

    Attributes:
        cover: The image the album settled on, at full resolution.
        payload: The capped copy each track gets.
        target: What the loose file ends up called, set even when it
            already is, so a report can name it.
        write: `True` when `target` must be written from `cover`.
        rename_from: An image already holding the right bytes under
            another name, moved into `target` rather than copied.
        delete: Loose images left over once `target` is in place --
            duplicates of the same artwork under names nothing reads.
        embed: Tracks whose front cover needs writing.
    """

    cover: Cover
    payload: Cover
    target: Path
    write: bool = False
    rename_from: Path | None = None
    delete: tuple[Path, ...] = ()
    embed: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class AlbumPlan:
    """What one album needs done.

    Attributes:
        album: The album folder.
        tracks: How many audio files it holds, so an album with tracks
            and no artwork is not mistaken for an empty placeholder.
        unsupported: Tracks whose format carries no cover here.
        settlements: The artwork work. One entry for an ordinary album,
            whose tracks share a cover; one per track for a singles
            collection, whose tracks share nothing but a folder. Empty
            when there is no artwork to settle.
        bare: Singles carrying no art of their own, named individually
            because the folder as a whole is not the thing lacking one.
            Always empty for an ordinary album, where `without_artwork`
            answers the same question at the level it is asked.
        singles: Whether the folder is a singles collection, and so
            settled a track at a time.
    """

    album: Path
    tracks: int = 0
    unsupported: int = 0
    settlements: tuple[Settlement, ...] = ()
    bare: tuple[Path, ...] = ()
    singles: bool = False

    @property
    def changes(self) -> int:
        """How many operations applying this album would perform."""
        return sum(
            int(settlement.write)
            + int(settlement.rename_from is not None)
            + len(settlement.delete)
            + len(settlement.embed)
            for settlement in self.settlements
        )


@dataclass(frozen=True, slots=True)
class CoverPlan:
    """What a run would change, before anything is written.

    Attributes:
        albums: One entry per album examined, in the order given.
    """

    albums: tuple[AlbumPlan, ...]

    @property
    def pending(self) -> tuple[AlbumPlan, ...]:
        """Albums with something to do."""
        return tuple(album for album in self.albums if album.changes)

    @property
    def without_artwork(self) -> tuple[AlbumPlan, ...]:
        """Albums holding tracks but no cover anywhere.

        A singles collection is never one of these, however little art
        it holds: its tracks answer for themselves, and `bare_singles`
        names the ones that carry none.
        """
        return tuple(
            album
            for album in self.albums
            if not album.singles and not album.settlements and album.tracks > 0
        )

    @property
    def bare_singles(self) -> tuple[Path, ...]:
        """Singles carrying no art of their own, across every collection."""
        return tuple(track for album in self.albums for track in album.bare)

    @property
    def empty(self) -> tuple[AlbumPlan, ...]:
        """Placeholder folders holding no tracks at all."""
        return tuple(album for album in self.albums if album.tracks == 0)

    @property
    def settlements(self) -> tuple[tuple[AlbumPlan, Settlement], ...]:
        """Every settlement with the album it belongs to, in plan order.

        Paired rather than flattened, since a caller rendering the work
        names the folder each piece of it sits in.
        """
        return tuple(
            (album, settlement) for album in self.albums for settlement in album.settlements
        )

    @property
    def writes(self) -> int:
        """Loose cover files to write."""
        return sum(1 for _, settlement in self.settlements if settlement.write)

    @property
    def renames(self) -> int:
        """Loose cover files to move into place."""
        return sum(1 for _, settlement in self.settlements if settlement.rename_from)

    @property
    def deletions(self) -> int:
        """Duplicate images to remove."""
        return sum(len(settlement.delete) for _, settlement in self.settlements)

    @property
    def embeds(self) -> int:
        """Tracks to embed a cover into."""
        return sum(len(settlement.embed) for _, settlement in self.settlements)

    @property
    def touched(self) -> tuple[Path, ...]:
        """Every path applying the plan reports, in the order it will.

        A caller sizing a progress display needs the paths themselves
        rather than a count: bars are grouped by the artist a path sits
        under. Re-deriving this outside would mean a second copy of
        `apply`'s order, free to drift from the first.

        The count equals `changes` exactly, so a bar built from these
        fills to the brim and no further.
        """
        paths: list[Path] = []

        for _, settlement in self.settlements:
            if settlement.rename_from is not None:
                paths.append(settlement.rename_from)
            if settlement.write:
                paths.append(settlement.target)
            paths.extend(settlement.delete)
            paths.extend(settlement.embed)

        return tuple(paths)

    @property
    def changes(self) -> int:
        """How many operations applying the whole plan would perform."""
        return sum(album.changes for album in self.albums)


@dataclass(frozen=True, slots=True)
class CoverReport:
    """What happened when a plan was applied.

    Attributes:
        written: Loose cover files written from the chosen bytes.
        renamed: Loose cover files moved into place.
        deleted: Duplicate images removed.
        embedded: Tracks successfully given their cover.
        failures: `(path, reason)` for each operation that failed.
    """

    written: int = 0
    renamed: int = 0
    deleted: int = 0
    embedded: int = 0
    failures: tuple[tuple[Path, str], ...] = ()


# ==================================================================================== #
#                                      PUBLIC API                                      #
# ==================================================================================== #
def plan(
    albums: Sequence[Path],
    on_progress: Callable[[Path], None] | None = None,
) -> CoverPlan:
    """Work out what every album needs, without writing.

    Args:
        albums: The album folders to examine. Discovery belongs to the
            caller.
        on_progress: Called with each album as it is examined, so a
            caller can drive a display without this module knowing one
            exists.

    Returns:
        One plan per album, in the order given.
    """
    plans: list[AlbumPlan] = []

    for album in albums:
        plans.append(_plan_album(album))
        if on_progress is not None:
            on_progress(album)

    return CoverPlan(albums=tuple(plans))


def apply(
    cover_plan: CoverPlan,
    on_progress: Callable[[Path], None] | None = None,
) -> CoverReport:
    """Carry out every change the plan found.

    An operation that fails is recorded and the run continues: one
    unwritable track should not abandon the other five hundred.

    Args:
        cover_plan: A plan produced by `plan`.
        on_progress: Called with each path as it is dealt with, whether
            or not the operation succeeded, so a bar sized from the
            plan's `changes` still fills.

    Returns:
        Counts of what was done, and the failures collected along the
        way.
    """
    written: int = 0
    renamed: int = 0
    deleted: int = 0
    embedded: int = 0
    failures: list[tuple[Path, str]] = []

    def record(path: Path, detail: str | None) -> bool:
        """Note one operation's outcome and report it to the caller.

        Args:
            path: What was operated on.
            detail: Why it failed, or `None` when it succeeded.

        Returns:
            `True` when the operation succeeded.
        """
        if detail is not None:
            failures.append((path, detail))
        if on_progress is not None:
            on_progress(path)
        return detail is None

    for album in cover_plan.pending:
        for settlement in album.settlements:
            settled: bool = True
            moved: Path | None = settlement.rename_from
            if moved is not None:
                settled = record(moved, _rename(moved, settlement.target))
                renamed += int(settled)

            if settlement.write:
                target: Path = settlement.target
                settled = record(target, _write(target, settlement.cover))
                written += int(settled)

            # Duplicates go only once the canonical file is in place.
            # Deleting them after a failed write would leave the album
            # with no artwork at all, which is worse than leaving it
            # untidy.
            for stale in settlement.delete:
                deleted += int(record(stale, _delete(stale) if settled else _HELD))

            for track in settlement.embed:
                embedded += int(record(track, _embed(track, settlement.payload)))

    return CoverReport(
        written=written,
        renamed=renamed,
        deleted=deleted,
        embedded=embedded,
        failures=tuple(failures),
    )


# ==================================================================================== #
#                                       PLANNING                                       #
# ==================================================================================== #
def _plan_album(album: Path) -> AlbumPlan:
    """Decide what one album needs, without changing anything.

    Args:
        album: The album folder to examine.

    Returns:
        Its plan -- the chosen cover, where the loose file belongs, and
        which tracks are missing it.
    """
    tracks: list[Path] = layout.find_audio_files(album)
    if not tracks:
        # No music, no album: a stray image in a placeholder folder is
        # not artwork anything will ever read.
        return AlbumPlan(album=album)

    taggable: list[Path] = [track for track in tracks if metadata.supports_cover(track)]
    unsupported: int = len(tracks) - len(taggable)

    if names.is_singles(album.name):
        return _plan_singles(album, len(tracks), unsupported, taggable)

    # Tracks carrying artwork of their own, matched to a numbered image
    # sitting beside them. Settled first and then held out of the vote
    # below: a single's cover is not a candidate for the album's, and an
    # album cover is not something to write over it.
    claimed: dict[Path, tuple[Path, Cover]] = _numbered_images(taggable)
    settlements: list[Settlement] = [
        _claim(track, image, cover) for track, (image, cover) in claimed.items()
    ]

    shared: list[Path] = [track for track in taggable if track not in claimed]
    found: dict[Path, tuple[Cover | None, bool]] = {track: _front_cover(track) for track in shared}
    loose: dict[Path, Cover] = _loose_covers(album)

    chosen: Cover | None = _best({track: cover for track, (cover, _) in found.items()}, loose)
    if chosen is None:
        return AlbumPlan(
            album=album,
            tracks=len(tracks),
            unsupported=unsupported,
            settlements=tuple(settlements),
        )

    payload: Cover = artwork.for_embedding(chosen)
    embed: tuple[Path, ...] = tuple(track for track, held in found.items() if _stale(held, payload))

    return AlbumPlan(
        album=album,
        tracks=len(tracks),
        unsupported=unsupported,
        settlements=(*settlements, _settle(album, "cover", chosen, payload, loose, embed)),
    )


def _claim(track: Path, image: Path, cover: Cover) -> Settlement:
    """Settle one track on the artwork found sitting beside it.

    The image wins outright rather than being put to `_best`. Its being
    there is the statement -- somebody kept a separate cover for this one
    track -- and size cannot answer that. It also has to be able to undo
    the damage: a run that already wrote the album cover into this track
    may well have left it holding something larger, and bigger-wins would
    keep the wrong art forever.

    Args:
        track: The track the image belongs to.
        image: The image found beside it.
        cover: What that image holds.

    Returns:
        The settlement, renaming the image to the track's own name so a
        later run matches it by name rather than by number.
    """
    payload: Cover = artwork.for_embedding(cover)
    embed: tuple[Path, ...] = (track,) if _stale(_front_cover(track), payload) else ()
    return _settle(track.parent, track.stem, cover, payload, {image: cover}, embed)


def _numbered_images(tracks: Sequence[Path]) -> dict[Path, tuple[Path, Cover]]:
    """Match images to the tracks they were numbered for.

    An album is usually one release with one cover, but a rap album is
    often several singles collected, and the artwork of each arrives
    beside the tracks: "04. Denzel Curry - SUMO - ZUMO.jpg" next to
    "04 - Sumo Zumo.flac". `find_cover_images` never saw those -- it
    matches five fixed names -- so they were neither read nor deleted,
    while the album vote quietly wrote one cover over every track they
    belonged to.

    Matched on the leading number alone, because nothing else survives:
    the stems share no words, the titles disagree on spelling and case,
    and the artist's name is in one and not the other. That is a looser
    key than the stem a singles folder uses, so it is kept tight -- the
    number leads the name, and two images claiming one number settle
    nothing rather than guessing between them.

    Per folder, since a second disc numbers from one again.

    Args:
        tracks: The album's taggable tracks.

    Returns:
        Each matched track mapped to its image and what it holds.
    """
    matched: dict[Path, tuple[Path, Cover]] = {}

    for folder in dict.fromkeys(track.parent for track in tracks):
        by_number: dict[str, Path | None] = {}
        for image in sorted(layout.find_images(folder)):
            number: str | None = _leading_number(image.name)
            if number is None:
                continue
            # Two images for one track name a person's problem, not a
            # coin to toss: the second sets the entry to None and both
            # are left where they are.
            by_number[number] = None if number in by_number else image

        for track in tracks:
            if track.parent != folder:
                continue
            number = _leading_number(track.name)
            image = by_number.get(number) if number is not None else None
            if image is None:
                continue
            cover: Cover | None = _read(image)
            if cover is not None:
                matched[track] = (image, cover)

    return matched


def _leading_number(name: str) -> str | None:
    """Read the track number a filename leads with, padded to two digits.

    Args:
        name: A filename, audio or image.

    Returns:
        The number, or `None` when the name does not lead with one.
    """
    index, _ = names.split_index(name)
    return None if not index else names.track_number(index.strip(" .-_()[]"))


def _read(image: Path) -> Cover | None:
    """Read one image off disk, ignoring anything unreadable.

    Args:
        image: The file to read.

    Returns:
        What it holds, or `None`.
    """
    try:
        data: bytes = image.read_bytes()
    except OSError:
        return None
    return artwork.read(data)


def _plan_singles(album: Path, held: int, unsupported: int, taggable: Sequence[Path]) -> AlbumPlan:
    """Decide what each single in a collection needs, one at a time.

    A singles folder is the exception to everything this module assumes.
    Its tracks are not one release in several files but several releases
    in one folder, each with artwork of its own -- so the vote that
    settles an album is exactly wrong here. Held, it would pick one
    winner and write it into every other single, which is not a cover
    being settled but twenty being lost.

    So each track is its own album of one: its own cover chosen between
    what it carries and the image beside it, its own loose file named
    after it rather than "cover", and never a byte written into a
    neighbour.

    The loose file is named from the track's filename rather than its
    Title tag. A filename is already legal on this platform and already
    unique in its folder -- a title is neither, being free to hold "/"
    or to repeat across a remaster.

    An image whose name matches no track is left alone, a folder-level
    "cover.jpg" among them: nothing here can tell one somebody put there
    on purpose from one left over, and deleting is the answer that
    cannot be undone.

    Args:
        album: The singles folder.
        held: How many audio files it holds, taggable or not.
        unsupported: How many of those carry no cover in their format.
        taggable: The tracks whose format can hold a cover.

    Returns:
        Its plan, one settlement per single that has art anywhere.
    """
    settlements: list[Settlement] = []
    bare: list[Path] = []

    for track in taggable:
        current: tuple[Cover | None, bool] = _front_cover(track)
        loose: dict[Path, Cover] = _track_images(track)

        chosen: Cover | None = _best({track: current[0]}, loose)
        if chosen is None:
            bare.append(track)
            continue

        payload: Cover = artwork.for_embedding(chosen)
        embed: tuple[Path, ...] = (track,) if _stale(current, payload) else ()
        settlements.append(_settle(track.parent, track.stem, chosen, payload, loose, embed))

    return AlbumPlan(
        album=album,
        tracks=held,
        unsupported=unsupported,
        settlements=tuple(settlements),
        bare=tuple(bare),
        singles=True,
    )


def _best(embedded: dict[Path, Cover | None], loose: dict[Path, Cover]) -> Cover | None:
    """Pick the album's cover from everything it carries.

    The tracks vote first, so a stray scan on one file cannot win. The
    loose file then takes over only by being genuinely bigger, which is
    what keeps a full-resolution master from being replaced by the
    capped copy embedded from it.

    Args:
        embedded: Each taggable track and the cover it carries, if any.
        loose: Images sitting in the album folder, canonical name first.

    Returns:
        The winner, or `None` when the album has no artwork at all.
    """
    chosen: Cover | None = artwork.choose([cover for cover in embedded.values() if cover])

    if loose:
        # Ties keep the first, and `find_cover_images` orders canonical
        # names first, so "cover.jpg" beats an identical "folder.jpg".
        best: Cover = max(loose.values(), key=artwork.longest_edge)
        if chosen is None or artwork.longest_edge(best) > artwork.longest_edge(chosen):
            return best

    return chosen


def _settle(
    folder: Path,
    stem: str,
    chosen: Cover,
    payload: Cover,
    loose: dict[Path, Cover],
    embed: tuple[Path, ...],
) -> Settlement:
    """Decide how the loose file reaches its canonical name.

    The extension tells the truth about the bytes -- ".png" only when
    the artwork genuinely is one. An album already using "folder.jpg"
    has it moved rather than gaining a second copy, and anything
    recognizable left over afterwards is the same artwork under a name
    no player looks for.

    Args:
        folder: Where the loose file belongs -- the album folder, or the
            folder a single sits in.
        stem: What the file is called before its extension: "cover" for
            an album, the track's own name for a single.
        chosen: The cover it settled on.
        payload: The capped copy for its tracks.
        loose: Images already in scope for this name.
        embed: Tracks needing the cover written.

    Returns:
        The settlement.
    """
    target: Path = folder / f"{stem}{chosen.extension}"
    settled: Cover | None = loose.get(target)

    write: bool = False
    rename_from: Path | None = None
    if settled is None:
        rename_from = next(
            (path for path, cover in loose.items() if cover.data == chosen.data), None
        )
        write = rename_from is None
    elif settled.data != chosen.data:
        # The name is taken by different bytes, so it is overwritten
        # rather than moved onto -- a move would have to delete it first.
        write = True

    return Settlement(
        cover=chosen,
        payload=payload,
        target=target,
        write=write,
        rename_from=rename_from,
        delete=tuple(path for path in loose if path not in {target, rename_from}),
        embed=embed,
    )


def _front_cover(track: Path) -> tuple[Cover | None, bool]:
    """Read a track's embedded front cover, if it has a readable one.

    Args:
        track: The audio file to read.

    Returns:
        Its front cover, or `None` when it carries none or cannot be
        read -- an unreadable track casts no vote rather than abandoning
        the album -- and whether the picture holding it is labelled
        front cover.
    """
    try:
        return metadata.read_cover_marked(track)
    except Exception:  # noqa: BLE001 - any file can fail in ways not worth enumerating
        return None, False


def _stale(held: tuple[Cover | None, bool], payload: Cover) -> bool:
    """Report whether a track's embedded cover needs writing.

    It does when it is missing, when it holds other art, and when it
    holds the right art in a picture not labelled front cover. That last
    is a write of the same bytes, made for the label alone: anything
    asking for the front cover by type would otherwise not find it, and
    conversions made from the file would carry the blind spot onward.

    Args:
        held: What `_front_cover` read from the track.
        payload: The capped copy the track should carry.

    Returns:
        `True` when the track belongs in the settlement's `embed`.
    """
    cover, marked = held
    return cover is None or cover.data != payload.data or not marked


def _loose_covers(album: Path) -> dict[Path, Cover]:
    """Read the images sitting in an album folder.

    Args:
        album: The album folder to search.

    Returns:
        Each readable image by path, canonical name first, so a caller
        settling on one filename knows which it should be.
    """
    found: dict[Path, Cover] = {}

    for path in layout.find_cover_images(album):
        try:
            data: bytes = path.read_bytes()
        except OSError:
            continue
        cover: Cover | None = artwork.read(data)
        if cover is not None:
            found[path] = cover

    return found


def _track_images(track: Path) -> dict[Path, Cover]:
    """Read the images sitting beside one single, named after it.

    Only its own name, in each image extension. A single's neighbour in
    the folder is another release, and its artwork is no more this
    track's than a different album's would be.

    Args:
        track: The single to look beside.

    Returns:
        Each readable image by path.
    """
    found: dict[Path, Cover] = {}

    for extension in sorted(layout.IMAGE_EXTENSIONS):
        path: Path = track.with_name(f"{track.stem}{extension}")
        try:
            data: bytes = path.read_bytes()
        except OSError:
            continue
        cover: Cover | None = artwork.read(data)
        if cover is not None:
            found[path] = cover

    return found


# ==================================================================================== #
#                                       APPLYING                                       #
# ==================================================================================== #
def _rename(source: Path, target: Path) -> str | None:
    """Move an image onto the canonical name.

    Args:
        source: The file to move.
        target: Where it belongs.

    Returns:
        The failure's detail, or `None` on success.
    """
    try:
        _ = source.replace(target)
    except OSError as exc:
        return str(exc)
    return None


def _write(target: Path, cover: Cover) -> str | None:
    """Write the loose cover file, at full resolution.

    Args:
        target: Where it belongs.
        cover: The image to write.

    Returns:
        The failure's detail, or `None` on success.
    """
    try:
        _ = target.write_bytes(cover.data)
    except OSError as exc:
        return str(exc)
    return None


def _delete(stale: Path) -> str | None:
    """Remove a duplicate of the settled artwork.

    Args:
        stale: The file to remove.

    Returns:
        The failure's detail, or `None` on success.
    """
    try:
        stale.unlink()
    except OSError as exc:
        return str(exc)
    return None


def _embed(track: Path, payload: Cover) -> str | None:
    """Write one track's front cover.

    Args:
        track: The audio file to write into.
        payload: The capped copy to embed.

    Returns:
        The failure's detail, or `None` on success.
    """
    try:
        metadata.write_cover(track, payload)
    except Exception as exc:  # noqa: BLE001 - a corrupt file must not stop the run
        return str(exc)
    return None
