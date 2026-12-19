"""Run the status line scripts the way Claude Code runs them, and measure what they print.

Claude Code pipes the session JSON to the command's stdin, sets COLUMNS and LINES, and draws
each output line indented by two columns. A line wider than COLUMNS - 4 is cut to that width
with a trailing "…" (measured on 2.1.351 in a 100-column tmux pane).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from wcwidth import wcswidth

ROOT = Path(__file__).resolve().parent.parent
PAYLOADS = Path(__file__).resolve().parent / "payloads"
STATUSLINE = ROOT / "statusline.sh"
SUBAGENT_STATUSLINE = ROOT / "subagent-statusline.sh"

# The only escapes Claude Code draws in a status line: SGR styles and OSC 8 links.
ESCAPES = re.compile(r"\x1b\[[0-9;:]*m|\x1b\]8;[^\x07\x1b]*(?:\x07|\x1b\\)")

# Epoch-second fields, as paths into the payload.
TIME_FIELDS = (
    ("prompt_cache", "expires_at"),
    ("prompt_cache", "last_miss_at"),
    ("rate_limits", "five_hour", "resets_at"),
    ("rate_limits", "seven_day", "resets_at"),
    ("rate_limits", "spend_limit", "resets_at"),
)


def load(name: str, now: float | None = None) -> dict:
    """A payload fixture, its epoch-second fields moved so each stands as far from now as it
    stood from the moment of capture (the script reads the clock itself)."""
    doc = json.loads((PAYLOADS / name).read_text())
    payload = doc["payload"]
    shift = int((time.time() if now is None else now) - doc["captured_at"])
    for path in TIME_FIELDS:
        node = payload
        for key in path[:-1]:
            node = node.get(key) if isinstance(node, dict) else None
        if isinstance(node, dict) and isinstance(node.get(path[-1]), int | float):
            node[path[-1]] += shift
    return payload


def visible(line: str) -> str:
    """The text of a line as the terminal shows it."""
    return ESCAPES.sub("", line)


def width(line: str) -> int:
    """Terminal columns a line occupies."""
    return wcswidth(visible(line))


def run(script: Path, stdin: str, *, columns: int, runtime_dir: Path,
        loki_url: str = "http://127.0.0.1:1/unreachable",
        env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run a status line script with an isolated runtime, cache and state dir and Loki."""
    cache = runtime_dir / "cache"
    cache.mkdir(exist_ok=True)
    full_env = {
        **os.environ,
        "COLUMNS": str(columns),
        "LINES": "40",
        "XDG_RUNTIME_DIR": str(runtime_dir),
        "XDG_CACHE_HOME": str(cache),
        "XDG_STATE_HOME": str(runtime_dir / "state"),
        "STATUSLINE_LOKI_URL": loki_url,
        **(env or {}),
    }
    return subprocess.run(["bash", str(script)], input=stdin, capture_output=True,
                          text=True, env=full_env, cwd=runtime_dir, timeout=20)


def render(payload: dict | str, **kwargs) -> subprocess.CompletedProcess[str]:
    """Run statusline.sh on a payload."""
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return run(STATUSLINE, stdin, **kwargs)


if __name__ == "__main__":
    import argparse
    import tempfile

    parser = argparse.ArgumentParser(description="Render a payload fixture and show widths.")
    parser.add_argument("fixture", help="a file in tests/payloads, e.g. live-2.1.351.json")
    parser.add_argument("--columns", type=int, default=160)
    parser.add_argument("--loki", default=os.environ.get(
        "STATUSLINE_LOKI_URL", "http://127.0.0.1:1/unreachable"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = render(load(args.fixture), columns=args.columns, runtime_dir=Path(tmp),
                        loki_url=args.loki)
    limit = args.columns - 4
    for line in result.stdout.splitlines():
        w = width(line)
        print(f"{w:4d}{'!' if w > limit else ' '} {line}")
    print(f"exit {result.returncode}; COLUMNS={args.columns}, widest that shows uncut {limit}")
    if result.stderr:
        print("stderr:", result.stderr)
