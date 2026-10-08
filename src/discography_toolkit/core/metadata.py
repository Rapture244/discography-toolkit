# src/discography_toolkit/core/metadata.py
"""Reading and writing audio metadata, across every supported format.

The only module that imports mutagen. Everything above it works in plain
strings, which keeps a library with no type information from leaking
`Unknown` through the rest of the package -- and means adding a format
touches one file.

Twelve extensions fall into five families, each with its own key for the
same tag. `_KEYS` is that table; `read` and `write` are the single
dispatch over it.

Cover art rides along in the same boundary, though not every family
carries it: APEv2 and ASF store pictures in ways too loosely specified to
write blind, so they report as unsupported rather than being written
badly.

Formats are exercised by the tests where a file can be generated: FLAC,
OGG, Opus, MP3, WAV and AIFF. MP4, APEv2 and ASF are written from their
specifications and mutagen's API but are not covered by tests.
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
import signal
from typing import TYPE_CHECKING, Final

from mutagen import MutagenError
from mutagen.aiff import AIFF
from mutagen.asf import ASF
from mutagen.dsdiff import DSDIFF
from mutagen.dsf import DSF
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, Frames
from mutagen.monkeysaudio import MonkeysAudio
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.trueaudio import TrueAudio
from mutagen.wave import WAVE
from mutagen.wavpack import WavPack

from discography_toolkit.core import artwork
from discography_toolkit.core.artwork import PNG
from discography_toolkit.core.names import MULTIPLE

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Mapping, Sequence
    from pathlib import Path
    from types import FrameType

    from discography_toolkit.core.artwork import Cover


# ==================================================================================== #
#                                      CONSTANTS                                       #
# ==================================================================================== #
class Tag(StrEnum):
    """A metadata field, named independently of how a format stores it."""

    ALBUM = "album"
    ALBUM_ARTIST = "album_artist"
    ARTIST = "artist"
    DATE = "date"
    DISC = "disc"
    GENRE = "genre"
    TITLE = "title"
    TRACK = "track"


class Family(StrEnum):
    """A group of formats sharing one tagging mechanism."""

    VORBIS = "vorbis"
    ID3 = "id3"
    MP4 = "mp4"
    APEV2 = "apev2"
    ASF = "asf"


_FAMILIES: Final[dict[Family, frozenset[str]]] = {
    Family.VORBIS: frozenset({".flac", ".ogg", ".opus"}),
    Family.ID3: frozenset({".mp3", ".wav", ".aiff", ".aif", ".dsf", ".dff", ".tta"}),
    Family.MP4: frozenset({".m4a"}),
    Family.APEV2: frozenset({".ape", ".wv"}),
    Family.ASF: frozenset({".wma"}),
}

_EXTENSION_FAMILY: Final[dict[str, Family]] = {
    extension: family for family, extensions in _FAMILIES.items() for extension in extensions
}

SUPPORTED_EXTENSIONS: Final[frozenset[str]] = frozenset(_EXTENSION_FAMILY)

# The same field under five different names. ALBUM_ARTIST is TPE2 rather
# than TPE1: TPE1 is the per-track performer, which a collaboration album
# needs to keep.
_KEYS: Final[dict[Tag, dict[Family, str]]] = {
    Tag.ALBUM: {
        Family.VORBIS: "album",
        Family.ID3: "TALB",
        Family.MP4: "\xa9alb",
        Family.APEV2: "Album",
        Family.ASF: "WM/AlbumTitle",
    },
    Tag.ALBUM_ARTIST: {
        Family.VORBIS: "albumartist",
        Family.ID3: "TPE2",
        Family.MP4: "aART",
        Family.APEV2: "Album Artist",
        Family.ASF: "WM/AlbumArtist",
    },
    Tag.ARTIST: {
        Family.VORBIS: "artist",
        Family.ID3: "TPE1",
        Family.MP4: "\xa9ART",
        Family.APEV2: "Artist",
        Family.ASF: "Author",
    },
    Tag.DATE: {
        Family.VORBIS: "date",
        Family.ID3: "TDRC",
        Family.MP4: "\xa9day",
        Family.APEV2: "Year",
        Family.ASF: "WM/Year",
    },
    Tag.GENRE: {
        Family.VORBIS: "genre",
        Family.ID3: "TCON",
        Family.MP4: "\xa9gen",
        Family.APEV2: "Genre",
        Family.ASF: "WM/Genre",
    },
    Tag.TITLE: {
        Family.VORBIS: "title",
        Family.ID3: "TIT2",
        Family.MP4: "\xa9nam",
        Family.APEV2: "Title",
        Family.ASF: "Title",
    },
    Tag.TRACK: {
        Family.VORBIS: "tracknumber",
        Family.ID3: "TRCK",
        Family.MP4: "trkn",
        Family.APEV2: "Track",
        Family.ASF: "WM/TrackNumber",
    },
    Tag.DISC: {
        Family.VORBIS: "discnumber",
        Family.ID3: "TPOS",
        Family.MP4: "disk",
        Family.APEV2: "Disc",
        Family.ASF: "WM/PartOfSet",
    },
}

# The two tags MP4 stores as numbers rather than strings -- a
# (number, total) pair in an atom, with nowhere to put a leading zero.
# Mapped to the width each is read back at, so a padded track number
# written here compares equal on the next run instead of being rewritten
# every time. A disc number is never padded, and so is read back plain.
_MP4_NUMERIC: Final[dict[Tag, int]] = {Tag.TRACK: 2, Tag.DISC: 1}

# The fields that must hold one value, read as all of theirs so a field
# holding several cannot compare equal to the one value it should have.
# Album Artist names the one artist folder a track sits under; Date the
# one year its album folder carries; Track and Disc are one number each.
#
# Artist and Genre are absent on purpose -- several values there are
# correct, and neither is written from a folder. Album and Title are
# absent because nothing writes them twice in practice, and a joined
# Title would reach `track_naming.single_stem` and land in a filename.
_SINGLE_VALUED: Final[frozenset[Tag]] = frozenset({Tag.ALBUM_ARTIST, Tag.DATE, Tag.TRACK, Tag.DISC})

# Vorbis comments are free-form text, so a ripper can leave a second key
# meaning the same field beside the canonical one -- "TRACK" next to
# "TRACKNUMBER", "YEAR" next to "DATE". A tag editor merges the two into
# one line and shows "1\\01"; this read only the canonical key, so the
# stale one never differed from what a pass wanted and survived every
# run. Read together and deleted on write, so a settled file carries one
# key per field.
#
# ID3 and MP4 need no such table: their frame and atom names are a fixed
# vocabulary, not free text, so there is nothing for a ripper to invent.
#
# Deliberately short. An alias left alone is untidy; one deleted wrongly
# is gone. Several fields look like aliases without being them --
# "ALBUMARTISTS" is a list, "ALBUMARTISTSORT" a sort name, "ORIGINALDATE"
# the first release rather than this one, and every "TOTALTRACKS" or
# "DISCTOTAL" a count rather than a number.
_ALIASES: Final[dict[Tag, tuple[str, ...]]] = {
    Tag.ALBUM_ARTIST: ("album artist", "album_artist"),
    Tag.DATE: ("year",),
    Tag.TRACK: ("track",),
    Tag.DISC: ("disc",),
}


# The identifiers a tagger leaves behind, and the only routes to an exact
# lookup. Kept out of `_KEYS` on purpose -- that table is fields this
# toolkit writes, and these are read and never touched. Vorbis only,
# since ID3 stores them in TXXX frames keyed by a text description,
# which is a different mechanism from every row above.
_ID_KEYS: Final[dict[str, str]] = {
    "release": "musicbrainz_albumid",
    "track": "musicbrainz_releasetrackid",
    "barcode": "barcode",
    "isrc": "isrc",
}


# Families whose picture storage is well enough specified to write.
# APEv2 and ASF are deliberately absent.
COVER_FAMILIES: Final[frozenset[Family]] = frozenset({Family.VORBIS, Family.ID3, Family.MP4})

# ID3 picture type 3 is "cover (front)". It is what is read and
# replaced -- see `_cover_positions` for the one exception -- and a back
# cover or an artist photo beside it is left alone.
_FRONT_COVER: Final[int] = 3

# ID3 picture type 0 is "other" -- a picture with no stated role, which
# is what some taggers write for a cover. See `_cover_positions`.
_UNLABELLED: Final[int] = 0


# The open files `read_once` is holding, innermost scope last. Empty
# outside any scope, which is how every caller but a sync runs.
_HELD: Final[list[dict[Path, tuple[tuple[int, int], object]]]] = []


class UnsupportedFormatError(ValueError):
    """Raised for a file this module has no tagging mechanism for."""


# ==================================================================================== #
#                                      PUBLIC API                                      #
# ==================================================================================== #
def family_of(path: Path) -> Family:
    """Identify which tagging mechanism a file uses.

    Args:
        path: The audio file.

    Returns:
        The family its extension belongs to.

    Raises:
        UnsupportedFormatError: If the extension is not supported.
    """
    family: Family | None = _EXTENSION_FAMILY.get(path.suffix.lower())
    if family is None:
        msg = f"Unsupported audio format: {path.suffix}"
        raise UnsupportedFormatError(msg)
    return family


@contextmanager
def uninterrupted() -> Generator[None]:
    """Hold off Ctrl-C until the block finishes.

    Saving a tag is not atomic. A comment header that changes size means
    every page after it moves, so mutagen rewrites the file in place --
    and a Ctrl-C landing in the middle leaves new data running into old,
    unreadable by anything. It has happened: an Opus track cut off
    mid-rewrite, its picture comment sitting where an audio page should
    be.

    One file's write takes milliseconds, so waiting that long costs a
    person nothing and saves the file. The interrupt is not swallowed --
    it is raised the moment the write is done, so a run still stops when
    asked, just between files rather than inside one.

    Only the main thread can install a handler, and only there does
    Python deliver the signal, so anywhere else this does nothing and
    says so by simply running the block.

    The window is one write. A save that hangs cannot be interrupted, and
    nothing here bounds it -- but a hang is mutagen's or the disk's, and
    a corrupt file is worse than a wait.

    Yields:
        Nothing; the block runs with SIGINT held.

    Raises:
        KeyboardInterrupt: After the block, if one arrived during it.
    """
    arrived: list[tuple[int, FrameType | None]] = []

    def defer(number: int, frame: FrameType | None) -> None:
        arrived.append((number, frame))

    try:
        previous = signal.signal(signal.SIGINT, defer)
    except ValueError:
        yield  # not the main thread: nothing to defer
        return

    try:
        yield
    finally:
        _ = signal.signal(signal.SIGINT, previous)
        if arrived:
            if callable(previous):
                previous(*arrived[-1])
            raise KeyboardInterrupt


@contextmanager
def read_once() -> Generator[None]:
    """Open each file at most once for reading, for the length of the block.

    A sync reads one track from several passes -- pairing, comparing,
    the disc pass, the cover pass -- and each used to open and parse it
    again. Inside this block the first read keeps the opened file, and
    every later read of that path, tags or cover, is answered from it.

    A kept file is used only while it still is the file on disk. Its
    size and modification time are checked on every read and a mismatch
    reads it afresh, and `write` and `write_cover` drop it outright, so
    a pass that runs after a write sees what was written. A renamed file
    is a new path and is simply read again.

    ponytail: the check is size and modification time, not content. A
    different file moved onto a kept path with both identical would be
    answered from the old one. Nothing inside a sync moves a file onto a
    name it has read, so the ceiling is a second program doing so in the
    same moment; the upgrade would be hashing, at the cost of the very
    reads this saves.

    Scoped rather than permanent because a kept file holds its embedded
    art: one artist's worth is a few hundred megabytes at most, a whole
    shelf's would not be.

    Yields:
        Nothing; reads inside the block share their opens.
    """
    _HELD.append({})
    try:
        yield
    finally:
        _ = _HELD.pop()


def read(path: Path, tags: Iterable[Tag]) -> dict[Tag, str]:
    """Read tags from a file.

    An absent tag comes back as an empty string rather than `None`. The
    two mean the same thing to every caller -- no value -- and
    collapsing them keeps comparisons from having to handle both.

    A field holding several values reads as the first one. The fields
    that must hold exactly one -- Album Artist, Date, Track, Disc -- read
    as all of theirs instead, so a track carrying two cannot compare
    equal to the single value it should have, and is repaired rather than
    passed over. For those four, a Vorbis file is read together with the
    aliases a ripper may have left beside the canonical key.

    Args:
        path: The audio file to read.
        tags: Which fields to read.

    Returns:
        Each requested tag mapped to its value, empty where absent.

    Raises:
        UnsupportedFormatError: If the file's format is not supported.
    """
    family: Family = family_of(path)
    audio = _loaded(path, family)
    return {tag: _read_one(audio, family, tag) for tag in tags}


def write(path: Path, values: Mapping[Tag, str]) -> None:
    """Write tags to a file and save it.

    All values are written in one pass, so a step setting several fields
    opens and saves the file once.

    An empty value clears the field. ID3 cannot store an empty frame, so
    the frame is removed instead -- the same outcome, since a missing
    frame and an empty one both read back as empty.

    Writing a Vorbis field also removes any alias of it the file carries,
    whether the value is being set or cleared, so a settled file holds
    one key per field.

    Args:
        path: The audio file to write.
        values: Each field mapped to its new value.

    Raises:
        UnsupportedFormatError: If the file's format is not supported.
    """
    if not values:
        return

    family: Family = family_of(path)
    audio = _open(path, family)
    for tag, value in values.items():
        _write_one(audio, family, tag, value)
    try:
        with uninterrupted():
            audio.save()
    finally:
        _forget(path)


# ==================================================================================== #
#                                     IDENTIFIERS                                      #
# ==================================================================================== #
@dataclass(frozen=True, slots=True)
class Identifiers:
    """What a file says about which recording it holds.

    Four, because they answer different halves of the question and a file
    rarely carries all of them. The MusicBrainz pair names a release and
    a track on it outright. The barcode names the physical product, which
    is a release too -- the thirteen-track edition and the fifteen-track
    one carry different ones. The ISRC names the recording, so it finds
    the track once the release is known.

    Attributes:
        release: The MusicBrainz release id.
        track: The MusicBrainz release-track id.
        barcode: The release's barcode.
        isrc: The recording's ISRC.
    """

    release: str = ""
    track: str = ""
    barcode: str = ""
    isrc: str = ""


def read_identifiers(path: Path) -> Identifiers:
    """Read every identifier a tagger may have written, in one open.

    All empty is the ordinary answer for a file nothing has identified,
    and it is a refusal rather than a problem: with none of them a lookup
    would have to match on a name, which is how the wrong edition of an
    album gets credited.

    Args:
        path: The audio file to read.

    Returns:
        Each identifier, empty where absent, and all empty for a format
        that does not store them this way.

    Raises:
        UnsupportedFormatError: If the file's format is not supported.
    """
    if family_of(path) is not Family.VORBIS:
        return Identifiers()

    audio = _loaded(path, Family.VORBIS)
    return Identifiers(**{name: _first(audio, key) for name, key in _ID_KEYS.items()})


def _first(audio, key: str) -> str:
    """Read one Vorbis comment's first value.

    Args:
        audio: An open mutagen file object.
        key: The comment's name.

    Returns:
        The value, or an empty string when the file carries none.
    """
    values = audio.get(key)
    return str(values[0]) if values else ""


# ==================================================================================== #
#                                        CODEC                                         #
# ==================================================================================== #
def is_lossless_m4a(path: Path) -> bool:
    """Report whether a `.m4a` file holds ALAC rather than AAC.

    The extension cannot say: an MP4 container carries either the lossy
    AAC or the lossless ALAC, and only the codec inside tells them apart.
    mutagen reports `"alac"` for Apple Lossless and an `"mp4a"`-prefixed
    value for AAC.

    Args:
        path: A `.m4a` file.

    Returns:
        `True` when the codec is ALAC. `False` for AAC, or when the file
        cannot be read -- an unreadable file is not confirmed lossless,
        and one bad file must not stop a scan.
    """
    try:
        info = MP4(path).info
    except (MutagenError, OSError):
        # ponytail: an unreadable file is reported as AAC, so an album
        # whose `.m4a` tracks cannot be read comes out lossy -- it loses
        # the "[FLAC]" tag it has earned and is filed out of the
        # container. Non-destructive: nothing is deleted, and repairing
        # the file and rerunning settles it. Upgrading means giving
        # `detect_tier` a channel for warnings as well as a tier, and
        # threading it up through naming, placement and the artist label
        # into layout's notices -- four signatures widened for a case
        # that is a corrupt file you would notice by other means.
        return False
    codec = getattr(info, "codec", None)
    return isinstance(codec, str) and codec.lower().startswith("alac")


# ==================================================================================== #
#                                        COVERS                                        #
# ==================================================================================== #
def supports_cover(path: Path) -> bool:
    """Report whether a file's format can carry cover art here.

    Args:
        path: The audio file.

    Returns:
        `True` when its family has a picture mechanism this writes.

    Raises:
        UnsupportedFormatError: If the extension is not supported at all.
    """
    return family_of(path) in COVER_FAMILIES


def read_cover(path: Path) -> Cover | None:
    """Read a file's front cover.

    Args:
        path: The audio file to read.

    Returns:
        The front cover, or `None` when the file carries none or its
        format has no picture mechanism here.

    Raises:
        UnsupportedFormatError: If the extension is not supported at all.
    """
    cover, _ = read_cover_marked(path)
    return cover


def read_cover_marked(path: Path) -> tuple[Cover | None, bool]:
    """Read a file's front cover, and whether it is labelled as one.

    The label is what the cover pass needs to put right: a cover held in
    an unlabelled picture reads fine here but is invisible to anything
    that asks for the front cover by type, so it is rewritten as one.

    Args:
        path: The audio file to read.

    Returns:
        The cover as `read_cover` gives it, and `True` when the picture
        holding it is marked front cover -- `False` when it is not, or
        when there is no cover at all.

    Raises:
        UnsupportedFormatError: If the extension is not supported at all.
    """
    family: Family = family_of(path)
    if family not in COVER_FAMILIES:
        return None, False

    pictures: list[Picture] = _pictures(path, family)
    positions: set[int] = _cover_positions([picture.type for picture in pictures])
    if not positions:
        return None, False

    picture: Picture = pictures[min(positions)]
    return artwork.read(bytes(picture.data)), picture.type == _FRONT_COVER


def write_cover(path: Path, cover: Cover) -> None:
    """Write a file's front cover and save it.

    Any other picture the file carries -- a back cover, an artist photo
    -- is kept. MP4 is the exception: it has no picture-type concept, so
    its cover list is replaced outright.

    Args:
        path: The audio file to write.
        cover: The image to embed.

    Raises:
        UnsupportedFormatError: If the format has no picture mechanism
            here, or is not supported at all.
    """
    family: Family = family_of(path)
    if family not in COVER_FAMILIES:
        msg = f"Cover art is not supported for {path.suffix}"
        raise UnsupportedFormatError(msg)

    # Each writer saves the file itself, so the guard wraps the dispatch
    # rather than being repeated five times inside it.
    try:
        with uninterrupted():
            if family is Family.MP4:
                _write_mp4_cover(path, cover)
            elif family is Family.ID3:
                _write_id3_cover(path, cover)
            elif path.suffix.lower() == ".flac":
                _write_flac_cover(path, cover)
            else:
                _write_ogg_cover(path, cover)
    finally:
        _forget(path)


# ==================================================================================== #
#                                   HELPER FUNCTIONS                                   #
# ==================================================================================== #
def _loaded(path: Path, family: Family) -> object:
    """Open a file for reading, reusing the open `read_once` holds for it.

    Outside a `read_once` block this is `_open`. The result is only ever
    read from: anything that writes opens the file afresh, so a kept file
    can never carry one pass's edits into another.

    Args:
        path: The audio file to read.
        family: Its tagging mechanism.

    Returns:
        A mutagen file object with usable tags.
    """
    if not _HELD:
        return _open(path, family)

    stat = path.stat()
    seen: tuple[int, int] = (stat.st_mtime_ns, stat.st_size)
    kept: tuple[tuple[int, int], object] | None = _HELD[-1].get(path)
    if kept is not None and kept[0] == seen:
        return kept[1]

    audio = _open(path, family)
    _HELD[-1][path] = (seen, audio)
    return audio


def _forget(path: Path) -> None:
    """Drop a file from every `read_once` block, once it has been written.

    Every block rather than the innermost, so a write inside a nested one
    cannot leave the outer holding the file as it was.

    Args:
        path: The file just written.
    """
    for held in _HELD:
        _ = held.pop(path, None)


def _open(path: Path, family: Family):
    """Open a file with the right mutagen class, creating tags if absent.

    Args:
        path: The audio file to open.
        family: Its tagging mechanism.

    Returns:
        A mutagen file object with usable tags.
    """
    suffix: str = path.suffix.lower()

    match family:
        case Family.VORBIS:
            if suffix == ".flac":
                return FLAC(path)
            return OggOpus(path) if suffix == ".opus" else OggVorbis(path)
        case Family.MP4:
            audio = MP4(path)
        case Family.APEV2:
            audio = MonkeysAudio(path) if suffix == ".ape" else WavPack(path)
        case Family.ASF:
            return ASF(path)
        case Family.ID3:
            audio = _open_id3(path, suffix)

    if audio.tags is None:
        audio.add_tags()
    return audio


def _open_id3(path: Path, suffix: str):
    """Open an ID3-tagged file.

    MP3 goes through the raw frame interface like the rest, not mutagen's
    Easy wrapper, so every ID3 format takes one code path.

    Note that ID3 still normalizes a numeric genre on load: written as
    "17" it reads back as "Rock", whatever interface is used. A caller
    comparing the two would rewrite the file on every run, so genres are
    best given as text.

    Args:
        path: The audio file to open.
        suffix: Its lowercase extension.

    Returns:
        A mutagen file object carrying ID3 tags.
    """
    match suffix:
        case ".mp3":
            return MP3(path)
        case ".wav":
            return WAVE(path)
        case ".aiff" | ".aif":
            return AIFF(path)
        case ".tta":
            return TrueAudio(path)
        case ".dff":
            return DSDIFF(path)
        case _:
            return DSF(path)


def _read_one(audio, family: Family, tag: Tag) -> str:
    """Read a single tag from an already-open file.

    A field holding several values reads as the first one, which is the
    shape every caller works in -- one tag, one string. The fields that
    must hold exactly one are the exception: for those, two values is a
    state to repair rather than a value to pick from, so all of them are
    joined and the comparison cannot come back equal. The write that
    follows collapses the field to a single value.

    A Vorbis field is read together with the aliases a ripper may have
    left beside it, for the same reason and by the same route.

    Args:
        audio: An open mutagen file object.
        family: Its tagging mechanism.
        tag: The field to read.

    Returns:
        The stored value, or an empty string if absent.
    """
    key: str = _KEYS[tag][family]

    if family is Family.MP4 and tag in _MP4_NUMERIC:
        return _read_mp4_number(audio, key, _MP4_NUMERIC[tag])

    if family is Family.ID3:
        frame = audio.tags.get(key) if audio.tags is not None else None
        text = getattr(frame, "text", None)
        return _joined(text, tag) if text else ""

    values = audio.get(key)
    if family is not Family.VORBIS:
        if not values:
            return ""
        return _joined(values, tag) if isinstance(values, list) else str(values)

    found: list[object] = list(values or [])
    for alias in _ALIASES.get(tag, ()):
        found.extend(audio.get(alias) or [])
    return _joined(found, tag) if found else ""


def _joined(values: list[object], tag: Tag) -> str:
    """Reduce a field's values to the one string a caller compares on.

    Typed as `object` rather than `str`: these come out of mutagen, which
    ships no type information, and nothing here needs them to be strings
    -- each is passed through `str` on the way out.

    Args:
        values: Everything the field holds, never empty.
        tag: The field they belong to.

    Returns:
        Every value for a field that must hold one, the first alone for
        anything else.
    """
    if tag not in _SINGLE_VALUED:
        return str(values[0])
    return MULTIPLE.join(str(value) for value in values)


def _read_mp4_number(audio, key: str, width: int) -> str:
    """Read an MP4 numeric atom, which holds a `(number, total)` pair.

    Args:
        audio: An open MP4 file object.
        key: The atom name.
        width: How many digits to pad the number to.

    Returns:
        The number alone, empty when absent or malformed. The total is
        dropped: a track's own number is what any of this sorts on, and
        the count of its siblings is derivable by looking.
    """
    pairs = audio.get(key)
    if not pairs:
        return ""
    first = pairs[0]
    number = first[0] if isinstance(first, tuple) and first else first
    return f"{int(number):0{width}d}" if isinstance(number, int) else ""


def _write_one(audio, family: Family, tag: Tag, value: str) -> None:
    """Write a single tag into an already-open file, without saving.

    Args:
        audio: An open mutagen file object.
        family: Its tagging mechanism.
        tag: The field to write.
        value: The new value; empty clears the field.
    """
    key: str = _KEYS[tag][family]

    if family is Family.MP4 and tag in _MP4_NUMERIC:
        if value.isdigit():
            audio[key] = [(int(value), 0)]
        elif key in audio:
            del audio[key]
        return

    match family:
        case Family.ID3:
            if audio.tags is None:
                audio.add_tags()
            frames = audio.tags
            if frames is None:
                return
            if value:
                frames.setall(key, [Frames[key](encoding=3, text=[value])])
            else:
                frames.delall(key)
        case Family.APEV2:
            if value:
                audio[key] = value
            elif key in audio:
                del audio[key]
        case _:
            if value:
                audio[key] = [value]
            elif key in audio:
                del audio[key]
            # After the canonical key either way: clearing a field has to
            # take the alias with it, or a disc number the album does not
            # need survives under "DISC" having never been under
            # "DISCNUMBER" at all.
            if family is Family.VORBIS:
                for alias in _ALIASES.get(tag, ()):
                    if alias in audio:
                        del audio[alias]


def _cover_positions(types: Sequence[int]) -> set[int]:
    """Find which of a file's pictures hold its cover.

    The one rule both reading and writing follow, so what is read as the
    cover is what a write replaces -- reading an unlabelled picture as
    the cover while writing beside it would leave the art in the file
    twice.

    Every picture marked front cover, when there is one. Otherwise the
    file's only picture, provided it is unlabelled: some taggers write a
    cover as type 0, "other", and a lone image with no stated role is the
    file's art by any player's reading. A lone picture labelled something
    else -- a back cover -- says what it is, and is not taken. Several
    pictures with none marked front is not settled either: picking one
    would be a guess, so the file reads as having no cover.

    Args:
        types: Each picture's type, in the order the file holds them.

    Returns:
        The positions holding the cover, empty when there is none.
    """
    marked: set[int] = {index for index, kind in enumerate(types) if kind == _FRONT_COVER}
    if marked:
        return marked
    return {0} if list(types) == [_UNLABELLED] else set()


def _pictures(path: Path, family: Family) -> list[Picture]:
    """Collect every picture a file carries, whatever the mechanism.

    Read through `_loaded`, so inside a `read_once` block a file whose
    tags were just read is not opened a second time for its art.

    Args:
        path: The audio file to read.
        family: Its tagging mechanism.

    Returns:
        Each picture as a FLAC-style block, so callers compare one shape.
    """
    audio: object = _loaded(path, family)

    if isinstance(audio, MP4):
        covers = audio.tags.get("covr") if audio.tags is not None else None
        return [_as_picture(bytes(covers[0]))] if covers else []

    if isinstance(audio, FLAC):
        return list(audio.pictures)

    if isinstance(audio, (OggOpus, OggVorbis)):
        encoded: list[str] = list(audio.get("metadata_block_picture") or [])
        return [Picture(base64.b64decode(value)) for value in encoded]

    if isinstance(audio, (MP3, WAVE, AIFF, TrueAudio, DSF, DSDIFF)):
        if audio.tags is None:
            return []
        return [_as_picture(bytes(frame.data), frame.type) for frame in audio.tags.getall("APIC")]

    return []


def _as_picture(data: bytes, kind: int = _FRONT_COVER) -> Picture:
    """Wrap raw picture bytes in a FLAC-style block.

    MP4 has no picture-type concept, so its single cover is taken as the
    front one.

    Args:
        data: The image bytes.
        kind: The picture type, front cover by default.

    Returns:
        A `Picture` carrying the bytes and type.
    """
    picture = Picture()
    picture.data = data
    picture.type = kind
    return picture


def _write_flac_cover(path: Path, cover: Cover) -> None:
    """Replace a FLAC's front cover, keeping any other picture.

    Args:
        path: The FLAC file.
        cover: The image to embed.
    """
    audio = FLAC(path)
    pictures: list[Picture] = list(audio.pictures)
    cover_at: set[int] = _cover_positions([picture.type for picture in pictures])
    kept = [picture for index, picture in enumerate(pictures) if index not in cover_at]
    audio.clear_pictures()
    for picture in [*kept, _build_picture(cover)]:
        audio.add_picture(picture)
    audio.save()


def _write_ogg_cover(path: Path, cover: Cover) -> None:
    """Replace an Ogg file's front cover, keeping any other picture.

    Args:
        path: The Ogg Vorbis or Opus file.
        cover: The image to embed.
    """
    audio = OggOpus(path) if path.suffix.lower() == ".opus" else OggVorbis(path)
    encoded_all: list[str] = list(audio.get("metadata_block_picture") or [])
    cover_at: set[int] = _cover_positions(
        [Picture(base64.b64decode(encoded)).type for encoded in encoded_all]
    )
    kept: list[str] = [
        encoded for index, encoded in enumerate(encoded_all) if index not in cover_at
    ]
    kept.append(base64.b64encode(_build_picture(cover).write()).decode("ascii"))
    audio["metadata_block_picture"] = kept
    audio.save()


def _write_id3_cover(path: Path, cover: Cover) -> None:
    """Replace an ID3 front-cover frame, keeping any other picture.

    Args:
        path: The audio file.
        cover: The image to embed.
    """
    audio = _open_id3(path, path.suffix.lower())
    if audio.tags is None:
        audio.add_tags()
    frames = audio.tags
    if frames is None:
        return
    apics = frames.getall("APIC")
    cover_at: set[int] = _cover_positions([frame.type for frame in apics])
    kept = [frame for index, frame in enumerate(apics) if index not in cover_at]
    kept.append(APIC(encoding=3, mime=cover.mime, type=_FRONT_COVER, desc="Cover", data=cover.data))
    frames.setall("APIC", kept)
    audio.save()


def _write_mp4_cover(path: Path, cover: Cover) -> None:
    """Set an MP4 file's cover atom.

    MP4 has no picture-type concept, so the cover list is replaced
    outright rather than merged.

    Args:
        path: The MP4 file.
        cover: The image to embed.
    """
    audio = MP4(path)
    if audio.tags is None:
        audio.add_tags()
    if audio.tags is None:
        return
    image_format = MP4Cover.FORMAT_PNG if cover.mime == PNG else MP4Cover.FORMAT_JPEG
    audio.tags["covr"] = [MP4Cover(cover.data, imageformat=image_format)]
    audio.save()


def _build_picture(cover: Cover) -> Picture:
    """Build a FLAC-style picture block.

    Used directly by FLAC and, base64-encoded, by Ogg Vorbis and Opus.

    Args:
        cover: The image to wrap.

    Returns:
        A `Picture` marked as the front cover.
    """
    picture = Picture()
    picture.data = cover.data
    picture.type = _FRONT_COVER
    picture.mime = cover.mime
    picture.desc = "Cover"
    return picture
