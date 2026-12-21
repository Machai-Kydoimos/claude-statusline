"""What a release names, kept in step: statusline.sh's VERSION, which --version prints; the
newest entry in CHANGELOG.md; and the /sl plugin's version, which the entry that ships it
names. Also the release notes tools/release-notes.sh makes from the newest entry.
CONTRIBUTING.md's Releasing section has the steps.
"""

from __future__ import annotations

import json
import re
import subprocess
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = (ROOT / "CHANGELOG.md").read_text()
PLUGIN = json.loads((ROOT / "mod" / ".claude-plugin" / "plugin.json").read_text())
NOTES = ROOT / "tools" / "release-notes.sh"


def released() -> str:
    """The release statusline.sh belongs to, as --version prints it."""
    out = subprocess.run(
        ["bash", str(ROOT / "statusline.sh"), "--version"],
        input="",
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert out.returncode == 0 and out.stderr == "", out
    match = re.fullmatch(r"claude-statusline (\d+\.\d+\.\d+)\n", out.stdout)
    assert match, out.stdout
    return match.group(1)


def test_the_newest_changelog_entry_is_the_scripts_release():
    newest = re.search(r"^## (\d+\.\d+\.\d+) — \d{4}-\d{2}-\d{2}$", CHANGELOG, re.M)
    assert newest, "no '## X.Y.Z — YYYY-MM-DD' entry in CHANGELOG.md"
    assert newest.group(1) == released()


def test_the_changelog_names_the_plugins_version():
    """Claude Code updates an installed plugin only when its version changes, so the version
    moves with the plugin alone, and the entry that ships a new one names it."""
    assert re.search(rf"\bstatusline-levels {re.escape(PLUGIN['version'])}\b", CHANGELOG), (
        f"CHANGELOG.md does not name statusline-levels {PLUGIN['version']}"
    )


def test_the_marketplace_lists_the_plugin_by_name_with_no_version_of_its_own():
    """plugin.json holds the plugin's one version; the marketplace entry only points at it."""
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    entry = {p["name"]: p for p in market["plugins"]}[PLUGIN["name"]]
    assert entry["source"] == "./mod" and "version" not in entry


def release_notes(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(NOTES), *args], capture_output=True, text=True, timeout=10)


def test_release_notes_are_the_newest_entry_one_line_per_paragraph(tmp_path):
    """GitHub shows each newline in release notes as a line break, so the notes join
    each wrapped paragraph and list item onto one line; headings and code blocks stay as
    written."""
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
    result = release_notes(str(changelog))
    assert result.returncode == 0 and result.stderr == "", result
    assert result.stdout == textwrap.dedent("""\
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


def test_the_release_notes_of_this_changelog_change_only_line_breaks():
    result = release_notes()
    assert result.returncode == 0 and result.stderr == "", result
    entry = re.search(r"^## .*?\n(.*?)(?=^## |\Z)", CHANGELOG, re.M | re.S)
    assert entry and result.stdout.split() == entry.group(1).split()
    fence = False
    for line in result.stdout.splitlines():
        if line.startswith("```"):
            fence = not fence
        elif not fence:  # outside code, an indented line can only be a nested list item
            assert not re.match(r"[ \t]+(?![-*+] |\d+\. )\S", line), line


def test_release_notes_refuse_a_changelog_with_no_entry(tmp_path):
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("# Changelog\n\nNothing released yet.\n")
    result = release_notes(str(changelog))
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr == f'release-notes.sh: no "## " entry in {changelog}\n'
