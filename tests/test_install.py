# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""Run tools/install.sh into scratch folders only: never the real ~/.claude or config.

Each run gets its own HOME, so its own ~/.claude and ~/.config, and installs the working
copy as it stands (-f, since a copy under change is not committed). Git is told to trust
the checkout, which a CI container mounts as another user's.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
from typing import TYPE_CHECKING

import pytest

from statusline import ROOT, STATUSLINE, command

if TYPE_CHECKING:
    from pathlib import Path

    from statusline import JsonObject, Result

INSTALL = ROOT / "tools" / "install.sh"
FRAGMENT: JsonObject = json.loads((ROOT / "settings-fragment.json").read_text())
[VERSION] = re.findall(r"^VERSION=(\S+)$", STATUSLINE.read_text(), re.MULTILINE)


def install(home: Path, *args: str, script: Path = INSTALL, force: bool = True) -> Result:
    """Run install.sh with HOME at `home`, and none of the caller's Claude Code or XDG setup."""
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("STATUSLINE_", "CLAUDE_", "XDG_"))
    }
    env.update(
        HOME=str(home),
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="safe.directory",
        GIT_CONFIG_VALUE_0="*",
    )
    flags = ["-f"] if force else []
    return command("bash", script, *flags, *args, env=env, cwd=home, timeout=60)


def test_installs_into_a_claude_folder_not_made_yet(tmp_path: Path) -> None:
    """Before Claude Code's first run there is no ~/.claude; mktemp in it used to fail.

    What it installed is named by its release and, in a clone, its commit.
    """
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    installed = tmp_path / ".claude" / "statusline.sh"
    assert installed.read_bytes() == STATUSLINE.read_bytes()
    assert installed.stat().st_mode & stat.S_IXUSR
    assert "runs no status line yet" in result.stderr
    named = rf"^statusline\.sh: installed {re.escape(VERSION)} \([0-9a-f]{{7,}}"
    assert re.search(named, result.stdout, re.MULTILINE), result.stdout


def test_installs_from_a_release_download(tmp_path: Path) -> None:
    """A release's "Source code" archive holds every file but .git.

    So there is no commit to name, and no git to ask about uncommitted changes: its release
    names it, with no -f.
    """
    copy = tmp_path / f"claude-statusline-{VERSION}"
    left_out = shutil.ignore_patterns(".git", ".venv", "__pycache__", ".*_cache")
    shutil.copytree(ROOT, copy, ignore=left_out)
    home = tmp_path / "home"
    home.mkdir()
    result = install(home, script=copy / "tools" / "install.sh", force=False)
    assert result.returncode == 0, result.stderr
    named = rf"^statusline\.sh: installed {re.escape(VERSION)}$"
    assert re.search(named, result.stdout, re.MULTILINE), result.stdout
    assert (home / ".claude" / "statusline.sh").read_bytes() == STATUSLINE.read_bytes()


def test_a_dry_run_changes_nothing(tmp_path: Path) -> None:
    """With -n it only says what it would do, down to the folder it would create."""
    result = install(tmp_path, "-n")
    assert result.returncode == 0, result.stderr
    assert "would create" in result.stdout
    assert not (tmp_path / ".claude").exists()


def test_keeps_the_copy_it_replaces(tmp_path: Path) -> None:
    """A copy that differs is kept, whole, as statusline.sh.bak-<date>."""
    claude = tmp_path / ".claude"
    claude.mkdir()
    (claude / "statusline.sh").write_text("# an older status line\n")
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    assert [b.read_text() for b in claude.glob("statusline.sh.bak-*")] == [
        "# an older status line\n"
    ]
    assert (claude / "statusline.sh").read_bytes() == STATUSLINE.read_bytes()


@pytest.mark.parametrize(
    ("settings", "note"),
    [
        (None, "runs no status line yet"),
        ({"statusLine": FRAGMENT["statusLine"]}, None),  # ~/ as the fragment writes it
        ("spelled out", None),  # the home folder written out
        (
            {"statusLine": {"type": "command", "command": "bash ~/bin/mine.sh"}},
            "statusLine setting",
        ),
    ],
    ids=["no-file", "tilde", "home-spelled-out", "another-command"],
)
def test_notes_on_the_status_line_setting(
    tmp_path: Path, settings: JsonObject | str | None, note: str | None
) -> None:
    """It says so when settings.json runs no status line, or one that isn't the fragment's."""
    claude = tmp_path / ".claude"
    claude.mkdir()
    if settings == "spelled out":
        settings = json.loads(json.dumps(FRAGMENT).replace("~/", f"{tmp_path}/"))
    if settings is not None:
        (claude / "settings.json").write_text(json.dumps(settings))
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    notes = [
        line for line in result.stderr.splitlines() if "statusLine" in line or "status line" in line
    ]
    if note is None:
        assert notes == []
    else:
        assert len(notes) == 1, notes
        assert note in notes[0]


@pytest.mark.parametrize(
    ("script", "noted"),
    [("~/.claude/subagent-statusline.sh", True), ("~/bin/my-agents.sh", False)],
    ids=["ours", "their-own"],
)
def test_notes_the_setting_that_keeps_the_plugin_from_the_agent_rows(
    tmp_path: Path, script: str, *, noted: bool
) -> None:
    """The /sl plugin leaves the agent rows to that setting for as long as it is there."""
    claude = tmp_path / ".claude"
    claude.mkdir()
    rows = {"type": "command", "command": f"bash {script}"}
    (claude / "settings.json").write_text(json.dumps({**FRAGMENT, "subagentStatusLine": rows}))
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    assert ("Agent panel rows" in result.stderr) == noted
