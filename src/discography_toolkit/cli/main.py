# src/discography_toolkit/cli/main.py
"""Assembly of the `rapt` command line.

This module owns the root app and nothing else. Command bodies live in
`commands/`, one module per group, and are mounted here -- so adding a
command means one new file plus one line, rather than growing a single
module until it is unreadable.

`pyproject.toml` points at the `app` object below:

    [project.scripts]
    rapt = "discography_toolkit.cli.main:app"

which is what makes `rapt` exist on the PATH after an install.
"""

from __future__ import annotations

import typer

from discography_toolkit.cli.commands import (
    align_tags,
    listing,
    musicbrainz,
    organize,
    playlist,
    tags,
)

# ==================================================================================== #
#                                      TYPER APP                                       #
# ==================================================================================== #
app = typer.Typer(
    name="rapt",
    help="Organize a music discography: folder layout and audio tags.",
    add_completion=False,
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """Anchor the app as a command group rather than a single command.

    Typer promotes a lone command to the root when no callback exists,
    so `rapt --help` would show that command's own options and the
    subcommand name would disappear. Declaring a callback fixes the
    shape now, before the first command arrives, instead of letting the
    interface change under the user the moment a second one lands.
    """


# ==================================================================================== #
#                                   GROUP REGISTRY                                     #
# ==================================================================================== #
# Groups, not bare commands: the toolkit splits into what it does to the
# folders and what it writes inside the files, and `rapt --help` should
# say so before listing nine verbs.
app.add_typer(tags.app, name="tags")

# The read-only half, kept apart from everything that writes. A survey
# and a rewrite should not be one letter apart on the command line.
app.add_typer(listing.app, name="list")

# The exceptions are bare commands, not groups: each is a single
# protocol rather than a family of verbs, so it reads as one on
# `rapt --help`.
#
# The tag half of organize, on its own: the folders are settled, this
# settles the tags to match them -- every one the structure determines,
# genre aside.
_ = app.command(
    name="align-tags",
    help="Write every folder-derived tag -- album, album artist, year, track, disc, cover.",
)(align_tags.align_tags)

# The whole job in one: the layout pass, then align-tags. The folder half
# has no command of its own -- nobody settles the folders and stops.
_ = app.command(
    name="organize",
    help="Lay out the folders and then write every folder-derived tag.",
)(organize.organize)

# The other half of the collection: albums converted out of the
# discography, folded back into a playlist that reads the way it does.
# Not under `tags`, since it settles folders as well as writing a tag,
# and its scope is one artist rather than any path.
_ = app.command(
    name="playlist",
    help="Fold converted albums into a playlist mirroring the discography.",
)(playlist.playlist)

# The one command that leaves the shelf: it asks MusicBrainz about the
# ids a tagger left in the files. A tag command by what it writes, but
# kept out of `tags` so that going to the network is never hidden one
# level down in the help.
_ = app.command(
    name="musicbrainz",
    help="Write Title and Artist from MusicBrainz, by the IDs Picard left in the files.",
)(musicbrainz.musicbrainz)
