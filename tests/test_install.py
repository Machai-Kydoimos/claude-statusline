"""tools/install.sh, run into scratch folders only: never the real ~/.claude or config.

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
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INSTALL = ROOT / "tools" / "install.sh"
SCRIPTS = ("statusline.sh", "subagent-statusline.sh")
FRAGMENT = json.loads((ROOT / "settings-fragment.json").read_text())
VERSION = re.search(r"^VERSION=(\S+)$", (ROOT / "statusline.sh").read_text(), re.M).group(1)


def install(
    home: Path, *args: str, script: Path = INSTALL, force: bool = True
) -> subprocess.CompletedProcess[str]:
    """install.sh with HOME at `home` and nothing of the caller's Claude Code or XDG setup."""
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("STATUSLINE_", "CLAUDE_", "XDG_"))
    }
    env.update(
        HOME=str(home),
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="safe.directory",
        GIT_CONFIG_VALUE_0="*",
    )
    return subprocess.run(
        ["bash", str(script), *(["-f"] if force else []), *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=home,
        timeout=60,
    )


def test_installs_into_a_claude_folder_not_made_yet(tmp_path):
    """Before Claude Code's first run there is no ~/.claude; mktemp in it used to fail.
    What it installed is named by its release and, in a clone, its commit."""
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    for name in SCRIPTS:
        installed = tmp_path / ".claude" / name
        assert installed.read_bytes() == (ROOT / name).read_bytes()
        assert installed.stat().st_mode & stat.S_IXUSR
    assert "runs no status line yet" in result.stderr
    assert re.search(
        rf"^statusline\.sh: installed {re.escape(VERSION)} \([0-9a-f]{{7,}}", result.stdout, re.M
    ), result.stdout


def test_installs_from_a_release_download(tmp_path):
    """A release's "Source code" archive holds every file but .git, so there is no commit
    to name and no git to ask about uncommitted changes: its release names it, no -f."""
    copy = tmp_path / f"claude-statusline-{VERSION}"
    shutil.copytree(
        ROOT,
        copy,
        ignore=shutil.ignore_patterns(
            ".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"
        ),
    )
    home = tmp_path / "home"
    home.mkdir()
    result = install(home, script=copy / "tools" / "install.sh", force=False)
    assert result.returncode == 0, result.stderr
    assert re.search(rf"^statusline\.sh: installed {re.escape(VERSION)}$", result.stdout, re.M), (
        result.stdout
    )
    for name in SCRIPTS:
        assert (home / ".claude" / name).read_bytes() == (ROOT / name).read_bytes()


def test_a_dry_run_changes_nothing(tmp_path):
    result = install(tmp_path, "-n")
    assert result.returncode == 0, result.stderr
    assert "would create" in result.stdout
    assert not (tmp_path / ".claude").exists()


def test_keeps_the_copy_it_replaces(tmp_path):
    claude = tmp_path / ".claude"
    claude.mkdir()
    (claude / "statusline.sh").write_text("# an older status line\n")
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    assert [b.read_text() for b in claude.glob("statusline.sh.bak-*")] == [
        "# an older status line\n"
    ]
    assert (claude / "statusline.sh").read_bytes() == (ROOT / "statusline.sh").read_bytes()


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
def test_notes_on_the_status_line_setting(tmp_path, settings, note):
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
        assert len(notes) == 1 and note in notes[0], notes
