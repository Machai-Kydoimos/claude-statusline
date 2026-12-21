"""What a release names, kept in step: statusline.sh's VERSION, which --version prints; the
newest entry in CHANGELOG.md; and the /sl plugin's version, which the entry that ships it
names. CONTRIBUTING.md's Releasing section has the steps.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = (ROOT / "CHANGELOG.md").read_text()
PLUGIN = json.loads((ROOT / "mod" / ".claude-plugin" / "plugin.json").read_text())


def released() -> str:
    """The release statusline.sh belongs to, as --version prints it."""
    out = subprocess.run(["bash", str(ROOT / "statusline.sh"), "--version"], input="",
                         capture_output=True, text=True, timeout=10)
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
        f"CHANGELOG.md does not name statusline-levels {PLUGIN['version']}")


def test_the_marketplace_lists_the_plugin_by_name_with_no_version_of_its_own():
    """plugin.json holds the plugin's one version; the marketplace entry only points at it."""
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    entry = {p["name"]: p for p in market["plugins"]}[PLUGIN["name"]]
    assert entry["source"] == "./mod" and "version" not in entry
