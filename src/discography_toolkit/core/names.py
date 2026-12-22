# src/discography_toolkit/core/names.py
"""What things are called: the patterns in a folder or track name.

`layout` knows where a file sits; this knows what its name means. An
artist folder carries a count label, an album folder carries an index and
a year, and a title follows English casing -- all of it string work, none
of it touching disk.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final
import unicodedata

from titlecase import titlecase

if TYPE_CHECKING:
    from collections.abc import Callable

# ==================================================================================== #
#                                      CONSTANTS                                       #
# ==================================================================================== #
# What several values of one tag are joined with when read back as a
# single string. Vorbis comments and ID3v2.4 both let a field hold more
# than one value, and a handful of fields are wrong for doing so. Lives
# here rather than in `metadata` because both sides need it: that module
# joins with it, and the number settling below splits on it.
MULTIPLE: Final[str] = "; "

# What separates a disc number from the filename it fronts. A full stop
# rather than a space or a dash: those already appear in the names this
# sits in front of, and the prefix has to be told from them to be found
# again on the next run. Here rather than in `discs`, since a track's
# name is built around it as well as prefixed with it.
DISC_SEPARATOR: Final[str] = "."

# The count label an artist folder carries: "[90 • 60F • 0L • 30M]", or an
# older "[M31 on 90]". Anchored to the end, so a bracketed number earlier
# in the name is part of the title.
ARTIST_LABEL_RE: Final[re.Pattern[str]] = re.compile(r"\s*(?:-\s*)?\[\s*M?\d[^\[\]]*\]\s*$")

# The separator inside the label. U+2022 BULLET reads clearly at a file
# browser's font size and is about as widely present in fonts as anything
# outside Latin-1 -- chosen over the smaller U+00B7 and the rarer maths
# dots.
_LABEL_DOT: Final[str] = "\u2022"

# The two front marks: a verdict on the album, typed anywhere in the name
# and relocated to the very front on rebuild. "©" pins a favourite above
# the default sort; "✗" says the album is not worth the shelf space.
# Neither has anything to do with copyright or a trademark, and neither
# carries a year or quality meaning. Found anywhere, since they are typed
# wherever the eye lands, not anchored like the index.
#
# "✗" is U+2717 BALLOT X rather than the "®" that would pair with "©" by
# shape: at a file browser's font size those two are a squint apart, and
# a mark that has to be squinted at is not doing its job.
PIN_MARK: Final[str] = "©"
DUD_MARK: Final[str] = "✗"

# Either mark as a character class, so the index pattern below and the
# split share one definition instead of repeating the glyphs.
_MARK_CLASS: Final[str] = f"[{re.escape(PIN_MARK)}{re.escape(DUD_MARK)}]"
_MARK_RE: Final[re.Pattern[str]] = re.compile(_MARK_CLASS)

# Guards ARTIST_LABEL_RE: "90. (2013) - In India [1973]" matches the label
# by accident, and only the index tells the two apart. A mark may sit
# ahead of the index, which is where a rebuild puts it.
ALBUM_INDEX_RE: Final[re.Pattern[str]] = re.compile(rf"^{_MARK_CLASS}?\d+\.")

# A leading numbering index to preserve across a rename: "01. ", "(01) ",
# "[27] ", "5. ", trailing separators included. Broader than
# ALBUM_INDEX_RE, which only answers whether a folder looks numbered at
# all; this captures the exact prefix so a rebuild can keep it verbatim.
# "^" only -- an index is meaningful solely as a prefix -- and
# `\d{1,3}(?!\d)` so a four-digit title like "1999" is not read as one.
_INDEX_PREFIX_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?:\(\d{1,3}\)|\[\d{1,3}\]|\d{1,3}(?!\d))[._\s-]*"
)

# Strips the "M"/"⚠" marker for ordering, keeping the "(year) - " ahead of
# it. Unlike `_MISSING_MARKER_RE`, which reads the marker once the year is
# gone, this runs on the whole "(year) - M - Title" so a sort key can drop
# the marker without losing the year it orders by. The leading group is
# any parenthesised head, in practice the year.
_SORT_MARKER_RE: Final[re.Pattern[str]] = re.compile(r"^(\([^)]*\)\s*-\s*)(?:⚠|M)\s*-\s*")

# A year, with "x" standing in for a digit nobody knows: "1994", "199x",
# "19xx". Searched wrapped-first so a title carrying a bare number --
# "17.01.2002", "Helen 12 Trees" -- cannot outrank the real year in
# brackets beside it.
_YEAR_CORE: Final[str] = r"\d{2}[\dx]{2}"

# An optional month after the year, for the one thing a year alone cannot
# say: which of two albums from the same year came first.
#
# Ordering falls out of the string without a rule: ")" sorts below "-",
# so a bare "(2017)" leads the dated ones, and "(2017-03)" leads
# "(2017-10)". A shelf can be dated where it matters and left alone
# everywhere else.
#
# A range is not a month, since the pattern only admits 01 through 12:
# "1999-2001" resolves to "1999" and the rest stays in the title.
_MONTH_SUFFIX: Final[str] = r"(?:-(?:0[1-9]|1[0-2]))?"
_YEAR_TOKEN: Final[str] = rf"{_YEAR_CORE}{_MONTH_SUFFIX}"

_YEAR_WRAPPED_RE: Final[re.Pattern[str]] = re.compile(
    rf"\((?:{_YEAR_TOKEN})\)|\[(?:{_YEAR_TOKEN})\]"
)
_YEAR_BARE_RE: Final[re.Pattern[str]] = re.compile(rf"(?<!\d){_YEAR_TOKEN}(?!\d)")

# The "missing album" marker: an album known to exist but not held keeps
# an empty placeholder folder, marked between the year and the title. A
# plain "M" is the settled state -- declared missing, and the folder is
# indeed empty. "⚠" is a conflict: the name says missing while the folder
# holds audio. Neither resolution is the tool's to make -- the conflict
# clears by deleting stray files (back to "M") or dropping the marker by
# hand -- so a step states the problem in the name and stops there.
MISSING_MARKER: Final[str] = "M"
MISSING_CONFLICT_MARKER: Final[str] = "⚠"

# The bare title of a singles collection -- the yearless album that
# gathers loose tracks belonging to no release, pinned ahead of the dated
# albums at "00". Matched case-insensitively, so "singles" is recognised
# and rewritten to this.
SINGLES_TITLE: Final[str] = "Singles"

# One trailing "(...)" or "[...]" tag, stripped when reading a title so a
# collection kept in several formats -- "Singles [FLAC]", "Singles
# [OPUS]", "Singles [OGG]" -- is recognised whatever it is stored as. Only
# the last such group goes, and only at the very end.
_TRAILING_TAG_RE: Final[re.Pattern[str]] = re.compile(r"\s*[\[(][^\[\]()]*[\])]\s*$")

# Reads either marker at the front of what is left once the year is gone.
# The older "(1967) M - Title" and the current "(1967) - M - Title" both
# arrive as "M - Title", so one pattern covers both. Anchored, and the
# hyphen is required: a title merely starting with M -- "Mirror", "Miles
# Smiles" -- cannot match, and an album titled "M" carries no hyphen, so
# it stays a title.
#
# ponytail: a title genuinely written "M - Something", or the hyphenated
# genre "M-Base", reads as a marker and loses its first word. Upgrade by
# requiring spaces around the hyphen, which the older unseparated
# spelling above currently forbids -- so only once that spelling is gone
# from the shelf.
_MISSING_MARKER_RE: Final[re.Pattern[str]] = re.compile(r"^(?:⚠|M)\s*-\s*")

# A single "(...)" or "[...]" wrapper, captured whole so its inner text
# can be read. Some albums mixed the quality word into a bracket with
# another tag worth keeping -- "[FLAC, 40th Anniversary]", "(FLAC,
# Live)", "[FLAC m4a]" -- so the word is cut from the bracket while the
# rest of it survives.
_ANY_WRAPPED_RE: Final[re.Pattern[str]] = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]")

# The extended-play marker, in any of the shapes it is typed in: bare
# "EP", "(EP)" or "[EP]", anywhere in the name. Word-bounded, so it can
# never eat into a title -- "Epitaph", "Epic", "EPMD" all carry an
# adjoining letter and so cannot match -- and case-sensitive, so only
# the all-capital marker counts. The convention writes it in capitals,
# standing apart with spaces around it, and a lower-case "ep" is as
# likely to be a word as a marker.
EP_MARKER: Final[str] = "EP"
_EP_MARKER_RE: Final[re.Pattern[str]] = re.compile(rf"\b{EP_MARKER}\b")

# The one shape the marker is written in, wherever it was found.
# Parenthesised rather than bracketed, so it reads as part of what the
# release is while the square brackets stay the format's. The leading
# space is part of it: it always follows a title.
EP_TAG: Final[str] = f" ({EP_MARKER})"

# Square brackets are the format's: "[FLAC]", "[OPUS]". Anything else a
# title carries in them -- "[Live]", "[Deluxe]", "[40th Anniversary]" --
# says what the release is, and is written in parentheses for the same
# reason the EP marker is. A swap rather than a word list, so a
# descriptor nobody thought to list is settled like the rest.
#
# ponytail: an album whose real title holds square brackets gets
# parentheses too. None is known on the shelf; the upgrade is a list of
# the descriptors to swap, leaving every other bracket as typed.
_TO_PARENTHESES: Final[dict[int, int]] = str.maketrans("[]", "()")

# The typographic stand-ins rippers, taggers and keyboards write for one
# ASCII character. Apostrophes are settled to "'" wherever a name or a
# Title is written; quotes and dashes only where titles are compared,
# since a '"' is illegal in a Windows name and a dash in a title is the
# title's own typography. Written as escapes, being hard to tell apart.
_APOSTROPHES: Final[str] = "\u2018\u2019\u201b\u02bc\u2032\u00b4`"
_TO_APOSTROPHE: Final[dict[int, int]] = str.maketrans(_APOSTROPHES, "'" * len(_APOSTROPHES))
_QUOTES: Final[str] = "\u201c\u201d\u201e\u2033"
_DASHES: Final[str] = "\u2010\u2012\u2013\u2014\u2212"
_TO_ASCII: Final[dict[int, int]] = str.maketrans(
    _APOSTROPHES + _QUOTES + _DASHES,
    "'" * len(_APOSTROPHES) + '"' * len(_QUOTES) + "-" * len(_DASHES),
)

# A lower- or mixed-case "ep" standing as its own word, which is not
# taken as a marker but is worth pointing out: it is usually one typed
# in the wrong case, and only a person can say which. The lookahead
# excludes the all-capital form, which `_EP_MARKER_RE` has already
# claimed.
_EP_LOWERCASE_RE: Final[re.Pattern[str]] = re.compile(rf"\b(?!{EP_MARKER}\b)[Ee][Pp]\b")

# Every codec word a folder name might carry, whatever the album was
# ripped from or transcoded to. FLAC and OPUS are in the list like the
# rest: a tag is never trusted from a name, so all of them come off and
# the rebuild re-emits one from what the files actually are. Those two
# are simply the only ones a tier can produce -- an album held in APE or
# WAV is lossless, and reads as "[FLAC]" because the tag names the tier
# rather than the container.
_CODEC_WORDS: Final[frozenset[str]] = frozenset(
    {
        "AAC",
        "AC3",
        "AIF",
        "AIFF",
        "ALAC",
        "APE",
        "DFF",
        "DSD",
        "DSF",
        "DTS",
        "FLAC",
        "M4A",
        "MP3",
        "MQA",
        "OGG",
        "OPUS",
        "PCM",
        "TTA",
        "VORBIS",
        "WAV",
        "WAVPACK",
        "WMA",
        "WV",
    }
)

_CODEC_ALTERNATION: Final[str] = "|".join(sorted(_CODEC_WORDS))

# A codec word inside a bracket, where it is unambiguous: nothing but a
# rip tag is written that way. Case-insensitive and applied to bracket
# contents only, so "[flac]" and "[Mp3]" both go. The cost is that a
# bracket naming something else -- a label called "[Ape Records]" --
# loses the word; the same trade the codebase already made for "Opus".
_QUALITY_BRACKETED_RE: Final[re.Pattern[str]] = re.compile(
    rf"\b(?:{_CODEC_ALTERNATION})\b", re.IGNORECASE
)

# An unbracketed codec word left over from before the convention, e.g.
# "Some Album FLAC". Loose matching here is dangerous: "Opus" and "Ape"
# are ordinary words ("Magnum Opus"). Two guards make the mistake
# impossible -- anchored to the end, the only place a stale marker sits,
# and case-sensitive, since the convention writes the codec in caps
# while a title writes the word normally.
#
# ponytail: the guards are one-sided, so a lowercase trailing "flac"
# survives into the title and from there into the Album tag. Deliberate:
# the opposite error eats a word of a real title, which is worse and
# silent. Upgrade only for a codec that is no English word, where the
# case guard buys nothing.
_QUALITY_TRAILING_RE: Final[re.Pattern[str]] = re.compile(rf"\s*\b(?:{_CODEC_ALTERNATION})\s*$")

# Leftover separators (whitespace, hyphen, underscore, dot) at either end
# of a name once a token has been cut out.
_EDGE_SEPARATORS_RE: Final[re.Pattern[str]] = re.compile(r"^[\s._-]+|[\s._-]+$")

# Two or more spaces, left behind when a token is removed from the middle
# of a name rather than an edge.
_MULTI_SPACE_RE: Final[re.Pattern[str]] = re.compile(r"\s{2,}")

# The canonical album folder name, past its index: what every album on a
# settled shelf reads as. Written here as one pattern rather than left
# implicit in the f-string that builds it, so the shape is something the
# code knows and can hold an album to.
#
# The year and the separator are required; everything else is a fact
# about the album that may or may not hold. The title is non-greedy so
# the optional groups behind it win a trailing "(EP)" or "[FLAC]" rather
# than the title swallowing them.
ALBUM_BODY_RE: Final[re.Pattern[str]] = re.compile(
    rf"""
    ^
    \((?P<year>{_YEAR_TOKEN})\)[ ]-[ ]         # (1994) - or (1994-03) -
    (?:(?P<marker>⚠|M)[ ]-[ ])?               # M -
    (?P<title>.+?)                            # Album Name
    (?:[ ]\(EP\))?                            # (EP)
    (?:[ ]\[(?:FLAC|OPUS)\])?                 # [FLAC]
    $
    """,
    re.VERBOSE,
)

# Words kept in capitals against the title-caser, which would otherwise
# read them as shouting and lower them. Formats, media and rip types,
# a few country codes, roles and labels -- ambiguous ones a real word
# could shadow ("US", "LA", "AM", "MIX") are deliberately left out.
KEEP_CAPS: Final[frozenset[str]] = frozenset(
    {
        "FLAC",
        "OPUS",
        "MP3",
        "AAC",
        "ALAC",
        "WAV",
        "AIFF",
        "DSF",
        "DSD",
        "OGG",
        "WMA",
        "APE",
        "TTA",
        "MQA",
        "PCM",
        "OST",
        "EP",
        "LP",
        "CD",
        "DVD",
        "SACD",
        "HD",
        "HDCD",
        "VHS",
        "VBR",
        "CBR",
        "DIVX",
        "XVID",
        "USA",
        "UK",
        "USSR",
        "UAE",
        "DJ",
        "MC",
        "EDM",
        "IDM",
        "DNB",
        "BBC",
        "NPR",
        "NTS",
        "KEXP",
    }
)

# A roman numeral of two letters or more, built only from I, V and X.
# The restriction is what keeps the common word "MIX" (an M) from being
# read as one. A lone "I" or "V" is left to the caser, being as often a
# word as a number.
#
# ponytail: no numeral past XXXVIII, since L, C, D and M are excluded to
# save "MIX", and nothing checks that what matches is well formed --
# "XIVX" would pass. Upgrade to a real numeral check with a word
# blacklist, once an album needs a number past thirty-eight.
_ROMAN_RE: Final[re.Pattern[str]] = re.compile(r"[IVX]{2,}")

# Splits a token into its punctuation edges and alphanumeric core, so
# "[SF034]" and "III." are read past their brackets and stops. The core
# is non-greedy, letting the trailing run take every closing mark.
_WORD_EDGES: Final[re.Pattern[str]] = re.compile(
    r"^(?P<lead>[^0-9A-Za-z]*)(?P<core>.*?)(?P<trail>[^0-9A-Za-z]*)$"
)


# ==================================================================================== #
#                                     ARTIST NAMES                                     #
# ==================================================================================== #
def strip_artist_label(folder_name: str) -> str | None:
    """Take the count label off an artist folder's name.

    Anchored to the end, so everything left of it survives verbatim --
    including a prefix the name genuinely carries. Splitting on " - "
    would cut "(Ivory Coast) - Christy B - [90 • 60F • 0L • 30M]" at its
    first separator; matching the end removes only the label.

    Args:
        folder_name: The artist folder's name.

    Returns:
        The name without its label, or `None` when it carries none --
        meaning the folder has not been through the placement step and
        there is no agreed value to derive.
    """
    stripped: str = ARTIST_LABEL_RE.sub("", folder_name).strip()
    if stripped == folder_name.strip() or not stripped:
        return None
    # Collapsed after the check, not before: comparing a tidied name
    # against an untidied one would read a doubled space as a label
    # having been removed, and hand back a name for a folder that has no
    # label at all.
    return _MULTI_SPACE_RE.sub(" ", stripped)


def format_artist_label(total: int, flac: int, lossy: int, missing: int) -> str:
    """Build the count label appended to an artist folder's name.

    The three counts partition the total -- every album is one of
    lossless, lossy, or missing -- so `flac + lossy + missing` always
    equals `total`, and the label checks itself against a miscount.

    Args:
        total: How many albums the artist holds, both sides together.
        flac: How many are lossless.
        lossy: How many are held in a lossy format, opus among them.
        missing: How many are empty placeholders.

    Returns:
        A label of the form "[90 • 60F • 0L • 30M]".
    """
    dot: str = f" {_LABEL_DOT} "
    return f"[{total}{dot}{flac}F{dot}{lossy}L{dot}{missing}M]"


def with_artist_label(name: str, label: str) -> str:
    """Attach a fresh label to an artist folder name, replacing any old one.

    The whole existing bracket is replaced rather than edited, so an
    older "[M31 on 90]" and a label written with a different separator
    both converge on the current form, and a name with none simply gains
    one. A bracket that is part of the artist's real name -- "[Live]" --
    is left alone, since the label pattern requires a leading digit.

    Doubled spaces are closed while the name is in hand. Every other name
    on the shelf is tidied as it is rebuilt -- an album's through
    `clean_name`, a single's through `single_stem` -- and the artist
    folder was the one nothing touched, so a typo in it survived
    every pass and travelled into the Album Artist tag and the playlist
    folder named after it.

    Only whitespace is collapsed, not the edge punctuation `clean_name`
    also takes: an artist is entitled to a trailing stop, and "R.E.M."
    must not come back as "R.E.M".

    Args:
        name: The artist folder's current name.
        label: The label to attach, as built by `format_artist_label`.

    Returns:
        The name carrying exactly one label, at the end.
    """
    stripped: str = _MULTI_SPACE_RE.sub(" ", ARTIST_LABEL_RE.sub("", name)).strip()
    return f"{stripped} - {label}"


# ==================================================================================== #
#                                   FRONT MARK & INDEX                                 #
# ==================================================================================== #
def split_front_mark(name: str) -> tuple[str, str]:
    """Lift a verdict mark off a name, wherever it was typed.

    Either of them, handled identically: "©" floats a favourite above the
    default sort, "✗" says the album is not worth the shelf space. Neither
    is anchored -- both land wherever the eye was at the time -- so one is
    found anywhere, removed, and the gap it leaves tidied. Re-prefixing at
    the very front is the caller's job, which is what gives them one
    canonical place.

    Only the first is handled: the convention is that an album carries
    one verdict or the other, and never both.

    Args:
        name: The raw album folder name.

    Returns:
        A `(mark, remainder)` pair. `mark` is whichever mark was found,
        else an empty string; `remainder` has that one mark removed and
        its surroundings tidied.
    """
    match: re.Match[str] | None = _MARK_RE.search(name)
    if match is None:
        return "", name
    return match.group(0), clean_name(name[: match.start()] + name[match.end() :])


def split_index(name: str) -> tuple[str, str]:
    """Set aside a leading numbering index, keeping it verbatim.

    Makes the caller agnostic to whether numbering has run: an
    already-numbered album keeps its index untouched, a never-numbered
    one simply has nothing to set aside. The separator that follows the
    index is part of what is captured, so a rebuild can splice the rest
    of the name back on without guessing at spacing.

    Args:
        name: The raw album folder name, possibly index-prefixed.

    Returns:
        An `(index, remainder)` pair. `index` is the exact leading text
        matched, its trailing separator included, or an empty string when
        there is none; `remainder` is the rest, unchanged.
    """
    match: re.Match[str] | None = _INDEX_PREFIX_RE.match(name)
    if match is None:
        return "", name
    return match.group(0), name[match.end() :]


def sort_key(name: str) -> str:
    """Build the key an album orders by, ignoring what should not move it.

    Numbering runs down an artist's albums in this order and assigns
    "01.", "02." in turn, so the key has to leave out anything that is
    not the album's identity: the verdict mark, any existing index, the
    "M"/"⚠" availability marker, and the quality word. Dropping the mark
    keeps a verdict from renumbering the shelf -- pinning a favourite or
    writing off a dud says nothing about where the album belongs in
    sequence. Dropping the availability marker keeps the sequence stable
    the same way: an album that gains or loses audio holds its place
    instead of jumping to wherever the glyph happens to sort.

    The quality word has to go for a subtler reason. It is not an
    identity, but left in it decides ties: "Slime Season [FLAC]" and
    "Slime Season 2 [FLAC]" agree up to the sequel's number, and there
    the one compares "[" against the other's "2" -- which sorts the
    sequel first, ahead of the album it follows. Any album whose title is
    another's with something appended has the same fault.

    The year is kept, so albums order by year and then title.

    Args:
        name: The raw album folder name.

    Returns:
        The casefolded remainder, ready to sort on.
    """
    _, rest = split_front_mark(name)
    _, rest = split_index(rest)
    rest = _SORT_MARKER_RE.sub(r"\1", rest, count=1)
    return strip_quality_tag(rest).casefold()


def is_singles(name: str) -> bool:
    """Report whether an album is an artist's singles collection.

    A singles collection is the yearless exception: titled "Singles", it
    gathers loose tracks that belong to no release -- no album, EP or
    mixtape -- and is pinned ahead of the dated albums at "00". A name
    carrying a year, however it is titled, is an ordinary release and not
    this: a year is what a real album has and a singles pile does not.

    The mark, index, year, availability marker and one trailing format
    tag are all set aside before the title is read, so "©05. Singles
    [FLAC]" and a bare "singles" alike are recognised, and a collection
    kept in several formats is caught whatever bracket it wears.

    Args:
        name: The album folder's name.

    Returns:
        `True` when the album reads as a singles collection.
    """
    _, rest = split_front_mark(name)
    _, rest = split_index(rest)
    year, rest = split_year(rest)
    if year is not None:
        return False
    _, rest = split_missing_marker(rest)
    bare: str = _TRAILING_TAG_RE.sub("", rest).strip()
    return bare.casefold() == SINGLES_TITLE.casefold()


# ==================================================================================== #
#                                        YEARS                                         #
# ==================================================================================== #
def split_year(name: str) -> tuple[str | None, str]:
    """Find a year token and hand back the name without it.

    A wrapped year -- "(1994)", "[1994]" -- wins over a bare one wherever
    it sits, so "17.01.2002" or "In India [1973]" resolves to the year in
    its own brackets. Among equals the leftmost wins, which is where the
    convention puts the release over a reissue. The remainder is tidied,
    ready for the next thing to be read off its front.

    A wrapped year may carry a month -- "(2017-04)", "[2017-04]" -- for
    albums a year alone cannot order, and so may a bare one. The month is
    part of the token, so it reaches the Date tag and the rebuilt folder
    name together.

    Args:
        name: The album folder's name.

    Returns:
        A `(year, remainder)` pair. `year` is the token -- "1994",
        "199x", "2017-04" -- or `None` when the name carries none, in
        which case `remainder` is the name unchanged.
    """
    match: re.Match[str] | None = _YEAR_WRAPPED_RE.search(name)
    if match is None:
        match = _YEAR_BARE_RE.search(name)
    if match is None:
        return None, name
    token: str = match.group(0).strip("()[]")
    return token, clean_name(name[: match.start()] + name[match.end() :])


def extract_year(name: str) -> str | None:
    """Find the year token in an album folder name, leaving the name alone.

    The non-destructive read, for a caller that wants only the token --
    the year tag is derived from it, and the folder is not being
    rebuilt. Naming, which strips the year to keep parsing, wants
    `split_year` instead.

    Args:
        name: The album folder's name.

    Returns:
        The four-character token -- "1994", "199x" -- or `None` when the
        name carries no year at all.
    """
    return split_year(name)[0]


def is_approximate_year(year: str) -> bool:
    """Report whether a year token stands for one nobody knows exactly.

    Args:
        year: A token as returned by `extract_year`.

    Returns:
        `True` if it carries an "x" placeholder.
    """
    return "x" in year


# ==================================================================================== #
#                                   MISSING MARKER                                     #
# ==================================================================================== #
def split_missing_marker(name: str) -> tuple[bool, str]:
    """Take a leading "missing" marker off a name, reporting it as a flag.

    Accepts either spelling of the marker -- the settled "M - Title" and
    the conflict "⚠ - Title" -- so a step can re-emit it in one canonical
    place. The name is expected to have had its year removed already, the
    point at which the marker lands at the front.

    A title that merely begins with M does not match: the trailing hyphen
    is required, so "Mirror" and "Miles Smiles" stay titles. The cost is
    that a title genuinely written "M - Something", or the hyphenated
    genre "M-Base", reads as a marker; that is rare enough to fix by hand
    and shows up plainly in the rename preview.

    Args:
        name: A name with the year already removed, e.g. "M - Folk Soul"
            or "Mirror".

    Returns:
        A `(is_missing, remainder)` pair. `remainder` has the marker and
        its separator removed, or is the name unchanged when there is no
        marker.
    """
    match: re.Match[str] | None = _MISSING_MARKER_RE.match(name)
    if match is None:
        return False, name
    return True, name[match.end() :]


# ==================================================================================== #
#                                      EP MARKER                                       #
# ==================================================================================== #
def split_ep_marker(name: str) -> tuple[bool, str]:
    """Take an extended-play marker off a name, reporting it as a flag.

    The marker is typed in every shape and every place -- a bare "EP" at
    the front, "(EP)" after the title, "[EP]" among other tags -- so it
    is found wherever it sits and reported as a fact rather than a
    string. Emitting it in one canonical place is the caller's job, which
    is what makes the position settled.

    Where the marker shares a bracket with something worth keeping --
    "[EP, Remastered]" -- only the marker is cut and the rest of the
    bracket is rebuilt in the same style and place, as the quality word
    is. A bracket holding only the marker goes entirely.

    Only the all-capital form counts. A lower-case "ep" is as likely to
    be an ordinary word as a marker, and eating a word of the title is
    the worse error of the two; `has_lowercase_ep` points those out
    instead, for a person to settle.

    Args:
        name: A name, past year extraction.

    Returns:
        An `(is_ep, remainder)` pair. `remainder` has the marker removed
        and its surroundings tidied, or is the name unchanged when there
        is none.
    """
    for wrapped in _ANY_WRAPPED_RE.finditer(name):
        parens, brackets = wrapped.group(1), wrapped.group(2)
        is_paren: bool = parens is not None
        content: str = parens if is_paren else brackets
        opening, closing = ("(", ")") if is_paren else ("[", "]")

        marker: re.Match[str] | None = _EP_MARKER_RE.search(content)
        if marker is None:
            continue

        kept: str = content[: marker.start()] + content[marker.end() :]
        kept = _MULTI_SPACE_RE.sub(" ", kept.strip(" ,")).strip()
        replacement: str = f"{opening}{kept}{closing}" if kept else ""
        return True, clean_name(name[: wrapped.start()] + replacement + name[wrapped.end() :])

    bare: re.Match[str] | None = _EP_MARKER_RE.search(name)
    if bare is None:
        return False, name
    # A space bridges the cut, so a marker taken from the middle of a
    # name does not weld the words either side of it together.
    return True, clean_name(f"{name[: bare.start()]} {name[bare.end() :]}")


def has_lowercase_ep(name: str) -> bool:
    """Report whether a name carries an "ep" written in the wrong case.

    Not a marker, since only the all-capital form is taken as one, but
    worth a person's eye: it is usually a marker typed carelessly, and
    only they can say whether it is that or an ordinary word.

    Args:
        name: The album folder's name.

    Returns:
        `True` when a lower- or mixed-case "ep" stands as its own word.
    """
    return _EP_LOWERCASE_RE.search(name) is not None


# ==================================================================================== #
#                                     QUALITY TAG                                      #
# ==================================================================================== #
def strip_quality_tag(name: str) -> str:
    """Remove a stale codec word from a name.

    Only cleans up; it never decides a tier, which is the job of whatever
    reads the album's actual files. A folder easily carries a word from
    before its contents last changed -- a FLAC master transcoded to Opus
    keeps the old "[FLAC]" until this strips it -- so every codec word
    goes, not just the two a settled name can end up carrying. What the
    album is held in is a fact about the files, and a name that claims
    otherwise is claiming something it cannot know.

    Where the word shares a bracket with another tag worth keeping --
    "[FLAC, 40th Anniversary]", "(FLAC, Live)" -- only the codec words
    are cut and the rest of the bracket is rebuilt in the same style and
    place. A bracket holding nothing but codecs -- "[FLAC m4a]" -- is
    removed entirely. Failing any bracketed match, a bare trailing word
    is taken instead.

    Args:
        name: A name, past year extraction.

    Returns:
        The name with stale codec words removed and its surroundings
        tidied, or unchanged when there is no such word.
    """
    for wrapped in _ANY_WRAPPED_RE.finditer(name):
        parens, brackets = wrapped.group(1), wrapped.group(2)
        is_paren: bool = parens is not None
        content: str = parens if is_paren else brackets
        opening, closing = ("(", ")") if is_paren else ("[", "]")

        if _QUALITY_BRACKETED_RE.search(content) is None:
            continue

        # Every codec in the bracket, not just the first: "[FLAC m4a]"
        # names one album twice and should leave nothing behind.
        kept: str = _QUALITY_BRACKETED_RE.sub("", content)
        kept = _MULTI_SPACE_RE.sub(" ", kept.strip(" ,")).strip()
        replacement: str = f"{opening}{kept}{closing}" if kept else ""
        return clean_name(name[: wrapped.start()] + replacement + name[wrapped.end() :])

    trailing: re.Match[str] | None = _QUALITY_TRAILING_RE.search(name)
    if trailing is None:
        return name
    return clean_name(name[: trailing.start()] + name[trailing.end() :])


def parenthesize(text: str) -> str:
    """Write every square bracket in a title as a parenthesis.

    Meant for a title the quality word has already been cut from, so the
    one bracket the convention keeps square is not there to be swapped.

    Args:
        text: A title, past the quality cut.

    Returns:
        The text with "[" and "]" written as "(" and ")".
    """
    return text.translate(_TO_PARENTHESES)


def plain_apostrophes(text: str) -> str:
    """Write every typographic apostrophe as the ASCII one.

    Args:
        text: A title, or a name built around one.

    Returns:
        The text with "\u2019", "\u2018" and their kin written as "'".
    """
    return text.translate(_TO_APOSTROPHE)


def title_key(title: str) -> str:
    """Build the key two titles are compared by, so spelling alone never splits an album.

    The typographic stand-ins become ASCII, then NFKC folds the forms one
    character can be stored in -- an "\u00e9" written whole and one built
    from "e" and an accent, as a Mac writes filenames -- and the full-width
    letters into plain ones. Accents are kept: "Caf\u00e9" and "Cafe"
    are two words, and folding them together would merge two albums.

    Args:
        title: An album's title, as `album_title` or a tag reads it.

    Returns:
        The key, casefolded.
    """
    return unicodedata.normalize("NFKC", title.translate(_TO_ASCII)).casefold()


def peel_title(rest: str) -> str:
    """Finish reading a title once everything in front of it is off.

    The quality word goes, then any wrapper the peel orphaned; what is
    left in square brackets is written in parentheses, and a typographic
    apostrophe as the ASCII one. The one
    sequence `naming`, `album_title` and the playlist's matching all end
    on, so a folder, its Album tag and a converted copy cannot disagree
    about what an album is called.

    Args:
        rest: A name past its mark, index, year, availability marker and
            EP marker.

    Returns:
        The title, not yet cased.
    """
    return plain_apostrophes(parenthesize(drop_unpaired_wrappers(strip_quality_tag(rest))))


def clean_name(name: str) -> str:
    """Tidy the spacing and edge punctuation left when a token is cut out.

    Removing a year or a quality word from the middle of a name leaves a
    double space; removing one from an end leaves a dangling separator.
    This closes both.

    Args:
        name: A name with a token already removed.

    Returns:
        Internal whitespace collapsed to single spaces, and separator
        characters -- spaces, hyphens, underscores, dots -- trimmed from
        both ends.
    """
    collapsed: str = _MULTI_SPACE_RE.sub(" ", name)
    return _EDGE_SEPARATORS_RE.sub("", collapsed).strip()


def drop_unpaired_wrappers(text: str) -> str:
    """Remove a parenthesis or bracket with no partner, keeping pairs intact.

    A name arrives past the peel carrying the odd orphan: a "]" whose "["
    a step ahead took away with the token it wrapped, a "(" whose close
    never made it into the folder name. Both kinds are handled the same
    way and against each other, so a crossed "(a]" counts as two orphans
    rather than a pair.

    Balance is the test rather than absence, because a wrapper that pairs
    is part of the title and the title's to keep -- "[40th Anniversary]"
    and "(Remastered)" survive, "] the Mad Writer" loses its orphan and
    reads as the album it always was.

    Nothing here needs a person's judgement, which is why it repairs
    rather than reports: an orphan says nothing on its own, so there is
    no question of what was meant by it.

    Args:
        text: A name, past the peel and before casing.

    Returns:
        The text with every unpaired wrapper gone and its spacing tidied.
    """
    closers: dict[str, str] = {")": "(", "]": "["}
    open_at: list[int] = []
    orphans: set[int] = set()

    for position, char in enumerate(text):
        if char in {"(", "["}:
            open_at.append(position)
        elif char in closers:
            if open_at and text[open_at[-1]] == closers[char]:
                _ = open_at.pop()
            else:
                orphans.add(position)

    orphans.update(open_at)
    kept: str = "".join(char for position, char in enumerate(text) if position not in orphans)
    return clean_name(kept)


# ==================================================================================== #
#                                     ALBUM TITLES                                     #
# ==================================================================================== #
def album_title(name: str) -> str:
    """Read the title out of an album folder's name, EP marker included.

    The shelf's own bookkeeping comes off -- the verdict mark, the
    numbering index, the year, the availability marker, the quality word
    -- leaving what the album is actually called. Each of those describes
    where the album sits here, what its owner made of it, or how this
    copy was ripped, and none of it means anything to anyone else's
    library.

    The EP marker stays, and is the one thing peeled only to be put back.
    It is a fact about the release rather than a dressing on the folder:
    an artist who puts out an EP and then an album of the same name has
    made two records, and a title that cannot tell them apart is a title
    missing a word. Peeled and re-emitted rather than left where it was,
    because it is typed in every shape and place -- a bare "EP" at the
    front, "[EP, Remastered]" among other tags -- and only the peel
    settles it into the one position `naming` writes it in.

    A wrapper left without its partner comes off too. Dropping it here as
    well as in `naming` is what keeps one album's identity the same
    before and after the shelf is laid out, so a folder awaiting repair
    is not mistaken for a different album than the one it will become.

    The same sequence `naming` walks when it rebuilds a folder name,
    named here for the callers that want only its end. Casing is not
    applied: a folder the layout pass has settled already carries a cased
    title, and re-casing one it has not would invent a name the folder
    does not have.

    Args:
        name: The album folder's name.

    Returns:
        The title alone, its spacing tidied, carrying " (EP)" when the
        name marked one.
    """
    _, rest = split_front_mark(name)
    _, rest = split_index(rest)
    _, rest = split_year(rest)
    _, rest = split_missing_marker(rest)
    is_ep, rest = split_ep_marker(rest)
    title: str = peel_title(rest)
    return f"{title}{EP_TAG}" if is_ep else title


# ==================================================================================== #
#                                     CONFORMANCE                                      #
# ==================================================================================== #
def conforms_unnumbered(name: str) -> bool:
    """Report whether a name is canonical from the year onward.

    The index is left out of the judgement because numbering owns it and
    rewrites it wholesale: whatever shape it is in now -- "(01) ", "5. ",
    none at all -- it comes out as "01. " regardless. What matters before
    then is everything after it, which no later step touches.

    Args:
        name: An album folder's name, or one naming proposes.

    Returns:
        `True` when everything past the index is canonical.
    """
    _, rest = split_front_mark(name)
    _, rest = split_index(rest)
    return conforms_body(rest)


def conforms_body(body: str) -> bool:
    """Report whether a name past its index is canonical.

    Two shapes are canonical. A dated album carries its year, an optional
    availability marker, a title, and then whatever it happens to be --
    an EP, a lossless or Opus copy. A singles collection is the bare
    word: no year to date it, no tag, since one artist keeps one such
    pile whatever it is made of.

    This is the net rather than the mechanism. The rebuild is what brings
    a name into the pattern, and it repairs the drift it can -- an orphan
    bracket, a stale tag, a marker in the wrong place. What this catches
    is whatever the rebuild could not settle, which is the sort of thing
    a person has to look at.

    Matching the skeleton is not enough on its own -- the title is
    `.+?`, which swallows an orphan bracket as happily as a letter -- so
    what lands in it is judged too.

    Args:
        body: A name with its mark and index already removed.

    Returns:
        `True` when the body is canonical.
    """
    if body == SINGLES_TITLE:
        return True

    match: re.Match[str] | None = ALBUM_BODY_RE.match(body)
    return match is not None and _title_is_wellformed(match.group("title"))


def _title_is_wellformed(title: str) -> bool:
    """Report whether a title is something a rebuild could have produced.

    Three things a settled title never has: nothing at all, a wrapper
    without its partner, or spacing a rebuild would have closed. What it
    may have is anything else -- a full stop, an ampersand, a wrapper
    that pairs -- since those are the title's own and not the
    convention's to judge.

    Args:
        title: The title read out of a canonical body.

    Returns:
        `True` when the title is wellformed.
    """
    if not title:
        return False
    if title != _MULTI_SPACE_RE.sub(" ", title).strip():
        return False
    return wrappers_balanced(title)


def wrappers_balanced(text: str) -> bool:
    """Report whether every parenthesis and bracket has its partner.

    The question `drop_unpaired_wrappers` answers by acting; asked here
    without acting, for a caller checking that it did.

    Args:
        text: Any name or part of one.

    Returns:
        `True` when every opener meets its closer, in order.
    """
    closers: dict[str, str] = {")": "(", "]": "["}
    stack: list[str] = []

    for char in text:
        if char in {"(", "["}:
            stack.append(char)
        elif char in closers and (not stack or stack.pop() != closers[char]):
            return False

    return not stack


# ==================================================================================== #
#                                 TRACK AND DISC NUMBERS                               #
# ==================================================================================== #
def disc_number(raw: str) -> str | None:
    """Settle a disc number into the one form the collection uses.

    The bare integer, never padded: "01" and "1/2" both come out "1".
    Unlike a track number there is nothing to line up -- a disc number is
    read one at a time, at the front of a filename, where a leading zero
    only makes two discs of one album look unlike each other.

    The number itself is never decided here. Which disc a track belongs
    to is the ripper's answer and the only record of it; this settles how
    that answer is spelled and nothing more.

    Args:
        raw: The disc number as the file carries it, several values
            included -- a field holding "1" and "01" reads as "1; 01".

    Returns:
        The settled number, or `None` when there is nothing to settle --
        an empty tag, one holding something that is not a number, or
        several values that do not settle to the same one.
    """
    return _agreed(raw, lambda number: str(int(number)))


def track_number(raw: str) -> str | None:
    """Settle a track number into the one form the collection uses.

    Two digits, zero-padded, and nothing else: "1" and "5/12" both come
    out "05". The total is dropped -- a track's own number is what a
    player sorts on, and how many siblings it has is answered by looking
    at the folder. Keeping it would put something in this tag that no
    other tag carries.

    Padding is to two digits at least, never to exactly two: a box set's
    hundredth track stays "100" rather than being cut to fit.

    Args:
        raw: The track number as the file carries it, several values
            included -- a field holding "1" and "01" reads as "1; 01".

    Returns:
        The settled number, or `None` when there is nothing to settle --
        an empty tag, one holding something that is not a number at all,
        or several values that do not settle to the same one. Each is a
        person's to look at rather than a rule's to guess, so none is
        written.
    """
    return _agreed(raw, lambda number: f"{int(number):02d}")


def _agreed(raw: str, settle: Callable[[str], str]) -> str | None:
    """Settle every value a number field holds, if they say the same thing.

    A ripper that writes "1" and "01" into one field has said one thing
    twice, and the repair is to keep the settled form once. Two values
    that settle differently are two answers to "which track is this",
    which is not a rule's to pick between.

    Args:
        raw: The field as read, several values joined by `MULTIPLE`.
        settle: How one bare number is spelled in the collection's form.

    Returns:
        The settled number, or `None` when any value is not a number or
        they do not all settle alike.
    """
    settled: set[str] = set()
    for value in raw.split(MULTIPLE):
        number, _, _total = value.strip().partition("/")
        number = number.strip()
        if not number.isdigit():
            return None
        settled.add(settle(number))

    return settled.pop() if len(settled) == 1 else None


# Characters a filename cannot hold on Windows, mapped to what stands in
# for them. The slash and backslash become a hyphen because that is what
# they read as -- "AC/DC" is "AC-DC", not "ACDC". The colon takes a space
# with it: it separates a title from its subtitle and already carries one
# after it, so a bare hyphen would give "Blade Runner- 2049". The quote
# becomes its typographic cousin, and the rest carry no meaning worth
# keeping and go.
#
# Only ever applied to a name built from a tag. A name already on disk is
# legal by construction, and running this over one would be inventing a
# rename nobody asked for.
_ILLEGAL_FILENAME_CHARS: Final[dict[str, str]] = {
    "/": "-",
    "\\": "-",
    ":": " -",
    '"': "'",
    "<": "",
    ">": "",
    "|": "",
    "?": "",
    "*": "",
}

# The year, and the month when the tag carries one, off the front of a
# Date tag. Anchored: a date leads its field, and a number later in it is
# something else. The day is matched so it can be dropped -- "2019-05-12"
# dates to the month, since that is as fine as the shelf sorts.
_DATE_TAG_RE: Final[re.Pattern[str]] = re.compile(r"^\s*(\d{4})(?:[-/.](0[1-9]|1[0-2]))?")


# ==================================================================================== #
#                                    SINGLE NAMES                                      #
# ==================================================================================== #
def sanitize_filename(text: str) -> str:
    """Make text built from a tag safe to use as a filename.

    Every other name this module builds comes from a folder name, which
    is legal by construction. A single's does not: it is built from the
    Title tag, which is free to hold a slash, a colon or a question mark
    -- all of them ordinary in a song title and none of them allowed in
    a Windows filename. A typographic apostrophe is written as the ASCII
    one too, as the Title it is built from is settled to.

    Args:
        text: A title, or a name built around one.

    Returns:
        The text with every illegal character replaced or removed, its
        spacing and edge punctuation tidied.
    """
    return clean_name("".join(_ILLEGAL_FILENAME_CHARS.get(c, c) for c in plain_apostrophes(text)))


def date_prefix(tag: str) -> str | None:
    """Read the "(yyyy-mm)" a single's filename leads with, from its Date.

    The month is kept when the tag carries one and dropped when it does
    not, which is the same shape an album folder wears -- and it orders
    itself without a rule, since ")" sorts below "-": a bare "(2019)"
    leads the dated ones and "(2019-03)" leads "(2019-10)".

    A day is read only to be discarded. The shelf sorts to the month, and
    a third component would order the same records the same way while
    making every name longer.

    Args:
        tag: A Date tag as the file carries it.

    Returns:
        The prefix, e.g. "(2019-05)" or "(2019)", or `None` when the tag
        holds no year to build one from.
    """
    match: re.Match[str] | None = _DATE_TAG_RE.match(tag)
    if match is None:
        return None
    year, month = match.group(1), match.group(2)
    return f"({year}-{month})" if month else f"({year})"


def single_stem(date: str, title: str) -> str | None:
    """Build the filename stem a single should carry, from its own tags.

    One of the two places in the toolkit where a name is read out of the
    tags rather than the tags out of a name, `track_stem` being the
    other. Everywhere else the folder is the canonical form and every
    value comes off it -- but a single has no folder of its own, sharing
    one with every other single the artist released, so its own tags are
    the only record of what it is.

    No index. A single is not a track of anything, so a position in a
    running order would be inventing one; the date sorts them instead,
    which is what an album folder does with its year.

    Args:
        date: The Date tag as the file carries it.
        title: The Title tag as the file carries it.

    Returns:
        The stem, e.g. "(2019-05) - Some Song", or `None` when the track
        carries no year or no title -- neither of which is a rule's to
        guess, so the file is left alone and reported instead.
    """
    prefix: str | None = date_prefix(date)
    cased: str = sanitize_filename(title_case(title))
    if prefix is None or not cased:
        return None
    return f"{prefix} - {cased}"


def track_stem(disc: str, track: str, title: str) -> str | None:
    """Build the filename stem an album track should carry, from its own tags.

    "01 - So What", and "2.01 - So What" on an album of several discs --
    the disc in front in the form, and behind the separator, the disc
    pass uses, so that pass finds it already there.

    The title is taken as it stands and only made legal. Casing it is
    the tag pass's job, and a filename cased a second time could
    disagree with the tag it was built from.

    Args:
        disc: The Disc tag, empty on an album of one disc.
        track: The Track tag.
        title: The Title tag.

    Returns:
        The stem, or `None` when the track carries no readable number, no
        title, or a disc that will not settle -- none of them a rule's to
        guess, so the file is left alone and reported instead.
    """
    number: str | None = track_number(track)
    cleaned: str = sanitize_filename(title)
    if number is None or not cleaned:
        return None
    if not disc:
        return f"{number} - {cleaned}"
    settled: str | None = disc_number(disc)
    return None if settled is None else f"{settled}{DISC_SEPARATOR}{number} - {cleaned}"


# ==================================================================================== #
#                                     TITLE CASING                                     #
# ==================================================================================== #
# Where a word starts: the beginning, or after a space, a hyphen, an
# opening bracket, a slash or an opening quote -- straight, curly or a
# French guillemet, the last two written as escapes. An apostrophe is not on
# the list, so "don't" and "rock'n'roll" stay one word each.
_WORD_START_RE: Final[re.Pattern[str]] = re.compile(r"(^|[\s\-(\[{/\"\u201c\u00ab])(\w)")

# A French elided article or preposition at the start of a word -- "L'",
# "D'" once the word itself is capitalised -- and the letter after it,
# which is the start of the word that matters. The apostrophe is
# straight or curly, the curly one written as an escape. Only these two: "C'est",
# "J'ai" and "N'importe" keep the verb after them as written.
_ELISION_RE: Final[re.Pattern[str]] = re.compile(
    r"(^|[\s\-(\[{/\"\u201c\u00ab])([LD])(['\u2019])(\w)"
)


def is_all_lowercase(text: str) -> bool:
    """Report whether text holds lowercase letters and not one capital.

    The test for whether a title's casing was chosen by anyone. A single
    capital -- "iPhone", "DNA.", a title in full caps -- says it was, and
    the title is left as written. A script with no case at all, Chinese
    or Japanese, holds no lowercase letter and so is never touched.

    Args:
        text: The text to test.

    Returns:
        `True` when every cased letter in it is lowercase, and it has one.
    """
    return any(char.islower() for char in text) and not any(char.isupper() for char in text)


def mixed_case(text: str) -> str:
    """Capitalise the first letter of every word, the way Mp3tag's Mixed Case does.

    One rule for every language, because nothing on the shelf says which
    language a title is in: English small words are capitalised too
    ("Kind Of Blue"), so that a French "il a dit" never becomes "Il a Dit".
    The one French refinement is the elided article: "l'amour" is
    "L'Amour" and "d'âme" is "D'Âme", the letter after the apostrophe
    starting the word that matters -- while "c'est" and "j'ai" stay
    "C'est" and "J'ai".

    Nothing is ever lowercased, so a letter already capital stays so. A
    letter whose capital is more than one character -- German "ß" -- is
    left as it is rather than lengthen the word.

    Args:
        text: The title to case.

    Returns:
        The title with every word's first letter capitalised.
    """
    cased: str = _WORD_START_RE.sub(lambda found: found[1] + _capital(found[2]), text)
    return _ELISION_RE.sub(
        lambda found: f"{found[1]}{found[2]}{found[3]}{_capital(found[4])}", cased
    )


def _capital(char: str) -> str:
    """Capitalise one character, unless its capital is not one character.

    Args:
        char: The character to capitalise.

    Returns:
        Its capital, or the character itself.
    """
    upper: str = char.upper()
    return upper if len(upper) == 1 else char


def title_case(text: str) -> str:
    """Apply classic English title case, keeping known acronyms in caps.

    A pass to `titlecase`, John Gruber's algorithm, which already reads a
    wholly-capitalised title as shouting and normalises it -- "SO WHAT"
    to "So What". What it does not know is which words are meant to stay
    capitalised, so a callback holds those back: the acronyms in
    `KEEP_CAPS`, roman numerals, and any code that glues letters to
    digits, like a catalogue number "SF034" or a rip tag "24bVFLAC".

    The convention is English, so a German or French title comes out
    capitalised rather than correct. No library can settle that without
    knowing the language.

    Args:
        text: The text to case.

    Returns:
        The text in title case, its acronyms and codes left in caps.
    """
    # ponytail: English rules whatever the language, so a German or
    # French title comes out capitalised rather than correct -- "Warum
    # Bist Du Traurig" for a sentence that capitalises only its nouns.
    # Upgrade needs a language per album, which nothing on the shelf
    # carries and no library can guess from four words.
    #
    # titlecase only reads a title as shouting, and normalises it, when
    # every word is capital; one lower-case letter anywhere -- the "b" of
    # "[24bVFLAC]", the "s" of "1970's" -- and it leaves the rest of the
    # capitals be. Rips carry such tags routinely, so the shouting is
    # tamed here first: each all-caps word not worth keeping is lowered,
    # and titlecase then capitalises it as it would any ordinary word.
    tamed: str = " ".join(_tame(token) for token in text.split(" "))
    return titlecase(tamed, callback=_keep_caps)


def _tame(token: str) -> str:
    """Lower an all-caps word so the title-caser will recapitalise it.

    A word already worth keeping in caps -- an acronym, a roman numeral,
    a code -- is left alone; anything else that is wholly capital is
    shouting, and comes down to lower case for the caser to lift back up.

    Args:
        token: One whitespace-delimited token, punctuation included.

    Returns:
        The token, its core lowered when it was needless shouting.
    """
    edges: re.Match[str] | None = _WORD_EDGES.match(token)
    if edges is None:
        return token
    core: str = edges.group("core")
    if core.isalpha() and core.isupper() and _core_case(core) is None:
        return f"{edges.group('lead')}{core.lower()}{edges.group('trail')}"
    return token


def _keep_caps(word: str, **_kwargs: object) -> str | None:
    """Decide a word's case for `titlecase`, or defer to it.

    The word arrives with its surrounding punctuation -- "[SF034]",
    "III." -- so the alphanumeric core is read out, cased, and the
    punctuation put back. Returning `None` leaves the word to the
    ordinary algorithm.

    Args:
        word: One whitespace-delimited token, punctuation included.
        **_kwargs: Extra arguments `titlecase` passes, unused.

    Returns:
        The token cased, or `None` to let `titlecase` handle it.
    """
    edges: re.Match[str] | None = _WORD_EDGES.match(word)
    if edges is None:
        return None
    core: str = edges.group("core")
    cased: str | None = _core_case(core)
    if cased is None:
        return None
    return f"{edges.group('lead')}{cased}{edges.group('trail')}"


def _core_case(core: str) -> str | None:
    """Case one word's core if it is an acronym, a roman numeral or a code.

    A known acronym and a roman numeral are forced to caps -- so a
    lower-cased "ost" or "iii" is restored, not just preserved. A code
    gluing letters to digits is kept exactly as written, since its case
    is not ours to normalise: "24bVFLAC" is not "24BVFLAC".

    Args:
        core: A word stripped of its surrounding punctuation.

    Returns:
        The core cased, or `None` when the ordinary algorithm should
        decide.
    """
    if not core:
        return None
    upper: str = core.upper()
    if upper in KEEP_CAPS or _ROMAN_RE.fullmatch(upper) is not None:
        return upper
    if any(char.isalpha() for char in core) and any(char.isdigit() for char in core):
        return core
    return None
