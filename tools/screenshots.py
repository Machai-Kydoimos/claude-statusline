#!/usr/bin/env -S uv run --script
# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
# /// script
# requires-python = ">=3.12"
# dependencies = ["rich>=15", "wcwidth>=0.2"]
# ///
"""Draw the README's terminal pictures, in docs/, from what the scripts and Claude Code print.

The status line comes from statusline.sh's own output, and /sl's picker from a capture of
Claude Code's screen.

The session is made up: a scratch git repository standing in for ~/code/my-app, a payload
with invented figures, and a fake Loki that answers with invented sums, at a fixed clock.
No real ID, path or cost goes into a picture. rich draws each render, colors included, as
an SVG terminal window. After a change to what the status line prints, redraw them and look
at the diff:

    uv run tools/screenshots.py

docs/sl-picker.ans is the capture behind docs/sl-picker.svg: Claude Code's screen with the
picker open, as `tmux capture-pane -e -p` printed it, from the `❯ /sl` line to the picker's
last. CONTRIBUTING.md says how to take it again when the picker changes.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.text import Text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from statusline import ROOT, STATUSLINE, FakeLoki, command, printed, run

if TYPE_CHECKING:
    from collections.abc import Sequence

    from rich.console import RenderableType

    from statusline import JsonObject, Sums

DOCS = ROOT / "docs"
NOW = 1_798_000_000  # the clock, as STATUSLINE_NOW
LEVELS = ["minimal", "lean", "standard", "full"]

# The status line's links are OSC 8 sequences ended by BEL, which rich's ANSI parser does
# not take, and a picture cannot be clicked anyway.
LINK = re.compile(r"\x1b\]8;[^\x07\x1b]*(?:\x07|\x1b\\)")

# rich's pictures fetch Fira Code from a CDN, which an image in a README may not do: name
# local fonts instead. rich sets every run of text to its cell width, so any monospace
# font keeps the columns.
WEB_FONT = re.compile(r"\s*@font-face \{.*?\}", re.DOTALL)
RICH_FONTS = "font-family: Fira Code, monospace;"
LOCAL_FONTS = (
    'font-family: "Fira Code", "JetBrains Mono", "DejaVu Sans Mono", Menlo, Consolas, monospace;'
)


def about() -> dict[str, str]:
    """Read what /sl's picker says of each level, so the pictures say the same."""
    source = (ROOT / "mod" / "hooks" / "register.ts").read_text()
    found = dict(re.findall(r"^\s+(minimal|lean|standard|full): '([^']*)'", source, re.MULTILINE))
    if list(found) != LEVELS:
        message = f"no ABOUT table in register.ts: {found}"
        raise ValueError(message)
    return found


def demo_repo(home: Path) -> Path:
    """Make ~/code/my-app, a repository that gives the git segment something to say.

    It is on a branch one commit ahead of its upstream, with a change not yet committed.
    """
    project = home / "code" / "my-app"
    project.mkdir(parents=True)
    env = {
        **os.environ,
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "demo",
        "GIT_AUTHOR_EMAIL": "demo@example.invalid",
        "GIT_COMMITTER_NAME": "demo",
        "GIT_COMMITTER_EMAIL": "demo@example.invalid",
    }

    def git(*args: str) -> None:
        command("git", *args, cwd=project, env=env).check_returncode()

    remote = home / "remote.git"
    git("init", "-q", "--bare", str(remote))
    (project / "app.py").write_text("print('hi')\n")
    git("init", "-q", "-b", "main")
    git("add", ".")
    git("commit", "-q", "-m", "Start")
    git("remote", "add", "origin", str(remote))
    git("push", "-q", "-u", "origin", "main")
    git("switch", "-q", "-c", "feature/login")
    git("push", "-q", "-u", "origin", "feature/login")
    (project / "auth.py").write_text("SESSION_TTL = 3600\n")
    git("add", ".")
    git("commit", "-q", "-m", "Add a session timeout")
    (project / "app.py").write_text("print('hello')\n")
    return project


def demo_payload(project: Path) -> JsonObject:
    """Describe the made-up session, in the shape Claude Code 2.1.353 sends.

    It is an hour and twelve minutes in, with an open PR, a warm prompt cache and both rate
    limits. Its context counts against the 400k that Claude Code picks for a 1M model.
    """
    return {
        "session_id": "3f9c2a71-5b8e-4d2a-9c41-7e5d0b6a8f12",
        "transcript_path": "/nonexistent/transcript.jsonl",
        "cwd": str(project),
        "prompt_id": "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d",
        "effort": {"level": "high"},
        "session_name": "login flow",
        "model": {"id": "claude-opus-5-5", "display_name": "Opus 5.5"},
        "workspace": {
            "current_dir": str(project),
            "project_dir": str(project),
            "added_dirs": [],
            "repo": {"host": "github.com", "owner": "you", "name": "my-app"},
        },
        "pr": {
            "number": 42,
            "url": "https://github.com/you/my-app/pull/42",
            "review_state": "pending",
        },
        "version": "2.1.353",
        "output_style": {"name": "default"},
        "cost": {
            "total_cost_usd": 4.12,
            "total_duration_ms": 4_320_000,
            "total_api_duration_ms": 1_180_000,
            "total_lines_added": 214,
            "total_lines_removed": 37,
        },
        "context_window": {
            "total_input_tokens": 164_803,
            "total_output_tokens": 900,
            "context_window_size": 1_000_000,
            "current_usage": {
                "input_tokens": 3,
                "output_tokens": 900,
                "cache_creation_input_tokens": 2_400,
                "cache_read_input_tokens": 162_400,
            },
            "used_percentage": 41,
            "remaining_percentage": 59,
        },
        "exceeds_200k_tokens": False,
        "prompt_cache": {
            "warm": True,
            "caching_observed": True,
            "ttl": "1h",
            "expires_at": NOW + 2_900,
            "requests": 57,
            "misses": 1,
            "expected_rebuilds": 0,
            "hit_ratio": 0.962,
            "cache_write_tokens": 80_000,
            "miss_recache_tokens": 31_000,
            "last_miss_at": NOW - 1_500,
            "last_miss_cause": {"causes": ["ttl_expired_1h"]},
            "miss_causes": {"ttl_expired_1h": 1},
            "recache_tokens_if_cold": 164_800,
        },
        "fast_mode": False,
        "thinking": {"enabled": True},
        "rate_limits": {
            "five_hour": {"used_percentage": 31, "resets_at": NOW + 15_600},
            "seven_day": {"used_percentage": 22, "resets_at": NOW + 400_000},
        },
    }


# What the fake Loki answers: the sums line 4 asks for, labeled as in statusline.sh's query
SUMS: Sums = [
    ({"w": "today", "query_source": "repl_main_thread"}, 14.20),
    ({"w": "today", "query_source": "sdk"}, 1.10),
    ({"w": "today", "query_source": "agent:Explore"}, 2.30),
    ({"w": "today", "query_source": "compact"}, 0.40),
    ({"w": "h1"}, 2.85),
    ({"w": "w5h"}, 9.60),
    ({"w": "w7d"}, 61.00),
    ({"w": "prompt", "query_source": "repl_main_thread"}, 0.31),
    ({"w": "prompt", "query_source": "agent:Explore"}, 0.12),
    ({"w": "prompt_n"}, 7),
    ({"w": "session"}, 4.12),
]


class Demo:
    """The made-up session, which statusline.sh can render at any level and width."""

    def __init__(self, scratch: Path) -> None:
        """Set the scene in an empty folder: the repository, the payload and the fake Loki."""
        self.scratch = scratch
        self.home = scratch / "home"
        self.payload = json.dumps(demo_payload(demo_repo(self.home)))
        self.loki = FakeLoki()
        self.loki.results = SUMS
        # Grafana's datasource proxy, as a stock otel-lgtm serves it: line 2's ID links
        self.url = (
            f"http://127.0.0.1:{self.loki.server.server_port}"
            "/api/datasources/proxy/uid/loki/loki/api/v1/query"
        )

    def lines(self, level: str, columns: int, **config: str) -> list[Text]:
        """Render the session, and return its lines in color, without their links.

        `config` adds keys to the config file, such as layout="columns".
        """
        runtime = Path(tempfile.mkdtemp(dir=self.scratch))
        result = run(
            STATUSLINE,
            self.payload,
            columns=columns,
            runtime_dir=runtime,
            loki_url=None,
            config={"level": level, "loki": self.url, **config},
            env={
                "HOME": str(self.home),
                "STATUSLINE_NOW": str(NOW),
                "STATUSLINE_SESSION_START": str(NOW - 4_320),
            },
        )
        return [Text.from_ansi(LINK.sub("", line)) for line in printed(result).splitlines()]

    def about(self) -> dict[str, str]:
        """Read what the script says of each of its own layouts."""
        runtime = Path(tempfile.mkdtemp(dir=self.scratch))
        args = ("--json",)
        said = run(STATUSLINE, "", columns=80, runtime_dir=runtime, loki_url=None, args=args)
        layouts: dict[str, str] = json.loads(printed(said))["layouts_about"]
        return layouts

    def close(self) -> None:
        """Stop the fake Loki."""
        self.loki.server.shutdown()


def terminal(lines: list[Text], columns: int, title: str, caption: str = "") -> Panel:
    """Draw a terminal `columns` wide as a frame, which marks its edge.

    One column of padding puts the status line two columns in, where Claude Code draws it.
    """
    return Panel(
        Group(*lines),
        width=columns,
        box=box.ROUNDED,
        border_style="dim",
        padding=(0, 1),
        title=Text(title, style="bold"),
        title_align="left",
        subtitle=Text(caption, style="dim") if caption else None,
        subtitle_align="left",
    )


def save(name: str, title: str, width: int, rows: Sequence[RenderableType]) -> None:
    """Write docs/<name>.svg: a terminal window `width` columns wide with these rows in it."""
    console = Console(
        record=True,
        width=width,
        file=io.StringIO(),
        force_terminal=True,
        color_system="truecolor",
        legacy_windows=False,
    )
    for row in rows:
        console.print(row)
    path = DOCS / f"{name}.svg"
    svg = WEB_FONT.sub("", console.export_svg(title=title))
    path.write_text(svg.replace(RICH_FONTS, LOCAL_FONTS))
    print(f"wrote {path.relative_to(ROOT)}")


def main() -> None:
    """Redraw every picture."""
    DOCS.mkdir(exist_ok=True)
    descriptions = about()
    with tempfile.TemporaryDirectory() as tmp:
        demo = Demo(Path(tmp))
        try:
            # Under the prompt, as Claude Code draws it: the full level at 132 columns
            rule = Text("─" * 132, style="dim")
            prompt = Text.assemble(("❯ ", "bold"), (" ", "reverse"))
            save(
                "statusline",
                "claude-statusline: the full level, 132 columns",
                132,
                [rule, prompt, rule, *(Text("  ") + line for line in demo.lines("full", 132))],
            )

            # The four levels, each at 120 columns
            save(
                "levels",
                "claude-statusline: the four levels, at 120 columns",
                120,
                [
                    terminal(demo.lines(level, 120), 120, level, descriptions[level])
                    for level in LEVELS
                ],
            )

            # The lines as columns, at the first picture's width and the levels they suit
            save(
                "columns",
                "claude-statusline: the columns layout, at 132 columns",
                132,
                [
                    terminal(demo.lines(level, 132, layout="columns"), 132, level)
                    for level in ("standard", "full")
                ],
            )

            # The layouts that arrange the segments anew, each at 120 columns
            layouts = demo.about()
            save(
                "layouts",
                "claude-statusline: four more layouts, at 120 columns",
                120,
                [
                    terminal(demo.lines("full", 120, layout=name), 120, name, layouts[name])
                    for name in ("split", "single", "panel", "budget")
                ],
            )

            # One session at three widths: what goes first when a line does not fit
            save(
                "widths",
                "claude-statusline: the full level at three widths",
                140,
                [
                    terminal(demo.lines("full", columns), columns, f"{columns} columns")
                    for columns in (140, 100, 64)
                ],
            )
        finally:
            demo.close()

    # /sl's picker, as Claude Code drew it; the rule under the prompt is cut at 80 columns
    rows = [Text.from_ansi(line) for line in (DOCS / "sl-picker.ans").read_text().splitlines()]
    for row in rows:
        row.truncate(80, overflow="crop")
    save("sl-picker", "/sl: the level picker", 80, rows)


if __name__ == "__main__":
    main()
