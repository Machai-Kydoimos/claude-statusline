# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""Keep what a release names in step, and check the release notes made for it.

Four things name a release: statusline.sh's VERSION, which --version prints; the newest
entry in CHANGELOG.md; the tag in the README's examples; and the /sl plugin's version, which
the entry that ships it names.
tools/release-notes.sh makes the notes from the newest entry. CONTRIBUTING.md's Releasing
section has the steps.

The plugin's icon is checked here too, because Claude Code's validator skips its dimensions.
"""

from __future__ import annotations

import json
import re
import textwrap
from typing import TYPE_CHECKING

from statusline import ROOT, STATUSLINE, command, printed

if TYPE_CHECKING:
    from pathlib import Path

    from statusline import Result

CHANGELOG = (ROOT / "CHANGELOG.md").read_text()
PLUGIN = json.loads((ROOT / "mod" / ".claude-plugin" / "plugin.json").read_text())
NOTES = ROOT / "tools" / "release-notes.sh"

# What Anthropic's plugin directory asks of an icon
ICON_SIDE = range(512, 2048 + 1)  # pixels
ICON_LIMIT = 2_000_000  # bytes


def released() -> str:
    """Return the release statusline.sh belongs to, as --version prints it."""
    out = printed(command("bash", STATUSLINE, "--version", stdin=""))
    match = re.fullmatch(r"claude-statusline (\d+\.\d+\.\d+)\n", out)
    assert match, out
    return match.group(1)


def test_the_newest_changelog_entry_is_the_scripts_release() -> None:
    """The release and its entry are made in one pull request, so neither goes out alone."""
    newest = re.search(r"^## (\d+\.\d+\.\d+) — \d{4}-\d{2}-\d{2}$", CHANGELOG, re.MULTILINE)
    assert newest, "no '## X.Y.Z — YYYY-MM-DD' entry in CHANGELOG.md"
    assert newest.group(1) == released()


def test_the_readmes_examples_install_that_release() -> None:
    """A tagged README is never edited again, so the tag it names is its own."""
    readme = (ROOT / "README.md").read_text()
    tags = re.findall(r"(?:git checkout |claude-statusline#)v([\d.]+\d)", readme)
    assert set(tags) == {released()}


def test_the_changelog_names_the_plugins_version() -> None:
    """The entry that ships a new version of the plugin names it.

    Claude Code updates an installed plugin only when its version changes, so the version
    moves with the plugin alone.
    """
    assert re.search(rf"\bstatusline-levels {re.escape(PLUGIN['version'])}\b", CHANGELOG), (
        f"CHANGELOG.md does not name statusline-levels {PLUGIN['version']}"
    )


def test_the_marketplace_lists_the_plugin_by_name_with_no_version_of_its_own() -> None:
    """The plugin's one version is in plugin.json; the marketplace entry only points at it."""
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    entry = {p["name"]: p for p in market["plugins"]}[PLUGIN["name"]]
    assert entry["source"] == "./mod"
    assert "version" not in entry


def test_the_plugins_icon_is_one_the_directory_takes() -> None:
    """It is a whole PNG, square, and within the directory's limits.

    A PNG opens with its signature and a header that gives its width, then its height, and
    closes with an empty IEND chunk.
    """
    png = (ROOT / "mod" / "assets" / "icon.png").read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    assert png.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82")
    width, height = int.from_bytes(png[16:20]), int.from_bytes(png[20:24])
    assert width == height
    assert width in ICON_SIDE
    assert len(png) < ICON_LIMIT


def release_notes(*args: str | Path) -> Result:
    """Run release-notes.sh, on this repository's changelog unless given another."""
    return command("bash", NOTES, *args)


def test_release_notes_are_the_newest_entry_one_line_per_paragraph(tmp_path: Path) -> None:
    """GitHub shows each newline in release notes as a line break.

    So the notes join each wrapped paragraph and list item onto one line; headings and code
    blocks stay as written.
    """
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        textwrap.dedent("""\
        # Changelog

        The header, which
        wraps.

        ## 1.1.0 — 2027-01-02

        The second release, which
        wraps here.

        - **An item** that wraps
          onto a second line.
          - A nested item
            that wraps too.
        - A short item.

        ### From before 1.1.0

        Move it over:

        ```sh
        claude plugin marketplace remove old
          an indented line stays
        ## not a heading inside code
        ```

        ## 1.0.0 — 2026-12-21

        The first release.
        """)
    )
    assert printed(release_notes(changelog)) == textwrap.dedent("""\
        The second release, which wraps here.

        - **An item** that wraps onto a second line.
          - A nested item that wraps too.
        - A short item.

        ### From before 1.1.0

        Move it over:

        ```sh
        claude plugin marketplace remove old
          an indented line stays
        ## not a heading inside code
        ```
        """)


def test_the_release_notes_of_this_changelog_change_only_line_breaks() -> None:
    """The real entry keeps every word, and no wrapped line is left outside a code block."""
    notes = printed(release_notes())
    entry = re.search(r"^## .*?\n(.*?)(?=^## |\Z)", CHANGELOG, re.MULTILINE | re.DOTALL)
    assert entry
    assert notes.split() == entry.group(1).split()
    fence = False
    for line in notes.splitlines():
        if line.startswith("```"):
            fence = not fence
        elif not fence:  # outside code, an indented line can only be a nested list item
            assert not re.match(r"[ \t]+(?![-*+] |\d+\. )\S", line), line


def test_the_release_notes_link_only_to_whole_addresses() -> None:
    """A link such as SECURITY.md works in the repository, but leads nowhere on a release's page."""
    assert not re.findall(r"\]\((?!https://)[^)]*\)", printed(release_notes()))


def test_release_notes_refuse_a_changelog_with_no_entry(tmp_path: Path) -> None:
    """The release command runs only if the notes do, so an empty changelog stops it."""
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("# Changelog\n\nNothing released yet.\n")
    result = release_notes(changelog)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == f'release-notes.sh: no "## " entry in {changelog}\n'
