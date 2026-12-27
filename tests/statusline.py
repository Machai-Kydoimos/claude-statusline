# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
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
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict, Unpack, override

from wcwidth import wcswidth

if TYPE_CHECKING:
    from collections.abc import Mapping

# A JSON object as parsed: a session's payload, or a settings file. The tests reach into one
# and change it freely, so what it holds stays untyped: the one Any written out here.
type JsonObject = dict[str, Any]  # type: ignore[explicit-any]
# What Loki answers: each sum's labels, `w` naming the sum, and its value.
type Sums = list[tuple[dict[str, str], float]]
type Result = subprocess.CompletedProcess[str]

ROOT = Path(__file__).resolve().parent.parent
PAYLOADS = Path(__file__).resolve().parent / "payloads"
STATUSLINE = ROOT / "statusline.sh"

# The status line's four lines, by their names in the config.
LINES = ("where", "session", "usage", "account")

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# The variables a run gets only from its test. The script reads Claude Code's own too, which
# a Claude Code session that the tests run in would set.
SET_BY_TESTS = re.compile(r"STATUSLINE_|CLAUDE_|DISABLE_(AUTO_)?COMPACT$")

# What /autocompact 700k had saved in the live payloads' sessions, whose % counts against it
SAVED_700K: JsonObject = {"modelSettings": {"claude-opus-5-5": {"autoCompactWindow": 700_000}}}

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

# What a fake Loki answers: labeled sums as statusline.sh's one query asks for them.
SUMS: Sums = [
    ({"w": "today", "query_source": "repl_main_thread"}, 10.5),
    ({"w": "today", "query_source": "sdk"}, 2.25),
    ({"w": "today", "query_source": "agent:custom"}, 1.5),
    ({"w": "today", "query_source": "compact"}, 0.75),
    ({"w": "h1"}, 3.0),
    ({"w": "w5h"}, 6.0),
    ({"w": "w7d"}, 40.0),
    ({"w": "prompt", "query_source": "repl_main_thread"}, 0.9),
    ({"w": "prompt", "query_source": "agent:web-fetch"}, 0.4),
    ({"w": "prompt_n"}, 12),
    ({"w": "err", "status_code": "429"}, 2),
    ({"w": "err", "status_code": "529"}, 1),
]


def with_session(cost: float) -> Sums:
    """Add the session's own sum to SUMS; line 4 trusts Loki when it matches line 3's cost."""
    return [*SUMS, ({"w": "session"}, cost)]


class FakeLoki:
    """Answer every query from `results`, the way Loki's instant query does.

    Any path answers, so a URL shaped like Grafana's datasource proxy works too. `queries`
    keeps each path asked for.
    """

    def __init__(self) -> None:
        """Start serving on a free local port, with no results yet."""
        self.results: Sums = []
        self.queries: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                fake.queries.append(self.path)
                result = [
                    {"metric": labels, "value": [0, str(value)]} for labels, value in fake.results
                ]
                data = {"resultType": "vector", "result": result}
                body = json.dumps({"status": "success", "data": data}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            @override
            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/loki/api/v1/query"
        # shutdown() waits for the next poll, which is every half second unless told otherwise
        polling = {"poll_interval": 0.01}
        threading.Thread(target=self.server.serve_forever, kwargs=polling, daemon=True).start()


def load(name: str, now: float | None = None) -> JsonObject:
    """Load a payload fixture, its epoch-second fields moved to the present.

    Each then stands as far from now as it stood from the moment of capture, since the
    script reads the clock itself.
    """
    doc = json.loads((PAYLOADS / name).read_text())
    payload: JsonObject = doc["payload"]
    shift = int((time.time() if now is None else now) - doc["captured_at"])
    for *parents, field in TIME_FIELDS:
        node: object = payload
        for key in parents:
            node = node.get(key) if isinstance(node, dict) else None
        if isinstance(node, dict) and isinstance(node.get(field), int | float):
            node[field] += shift
    return payload


def visible(line: str) -> str:
    """Return the text of a line as the terminal shows it."""
    return ESCAPES.sub("", line)


def width(line: str) -> int:
    """Count the terminal columns a line occupies."""
    return wcswidth(visible(line))


def command(
    *argv: str | Path,
    stdin: str | None = None,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
    timeout: float = 20,
) -> Result:
    """Run a command to its end and capture what it prints.

    A failing status is the caller's to judge, since some tests are there to see one.
    """
    return subprocess.run(  # noqa: S603 (the one call: every command is this repository's own)
        argv,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=cwd,
        timeout=timeout,
    )


def printed(result: Result) -> str:
    """Return what a run printed, or raise if it failed or wrote to stderr."""
    if result.returncode or result.stderr:
        message = f"the run failed: {result}"
        raise RuntimeError(message)
    return result.stdout


class Setup(TypedDict, total=False):
    """What a run can be given besides its width and folder; `run` has the defaults."""

    loki_url: str | None
    config: Mapping[str, object] | str | None
    settings: Mapping[str, object] | str | None
    args: tuple[str, ...]
    env: Mapping[str, str]


def run(
    script: Path, stdin: str, *, columns: int, runtime_dir: Path, **setup: Unpack[Setup]
) -> Result:
    """Run a status line script with an isolated runtime, cache, state dir, config and Loki.

    The config file is runtime_dir/config.json, written from `config` when given; the real
    one is never read. Nor are Claude Code's settings: the user's are
    runtime_dir/claude/settings.json, written from `settings`, and an organization's are in
    runtime_dir/managed. `loki_url` sets STATUSLINE_LOKI_URL, by default to an address where
    nothing answers; None leaves the variable unset, so the file's "loki" applies. `args`
    go to the script, and `env` over its environment, into which no variable that
    SET_BY_TESTS matches comes from the one the tests run in.
    """
    cache = runtime_dir / "cache"
    cache.mkdir(exist_ok=True)
    claude = runtime_dir / "claude"
    claude.mkdir(exist_ok=True)
    config_file = runtime_dir / "config.json"
    for file, given in (
        (config_file, setup.get("config")),
        (claude / "settings.json", setup.get("settings")),
    ):
        if given is not None:
            file.write_text(given if isinstance(given, str) else json.dumps(given))
    loki_url = setup.get("loki_url", "http://127.0.0.1:1/unreachable")
    env = {
        **{k: v for k, v in os.environ.items() if not SET_BY_TESTS.match(k)},
        "COLUMNS": str(columns),
        "LINES": "40",
        "XDG_RUNTIME_DIR": str(runtime_dir),
        "XDG_CACHE_HOME": str(cache),
        "XDG_STATE_HOME": str(runtime_dir / "state"),
        "STATUSLINE_CONFIG": str(config_file),
        "STATUSLINE_MANAGED_DIR": str(runtime_dir / "managed"),
        "CLAUDE_CONFIG_DIR": str(claude),
        **({} if loki_url is None else {"STATUSLINE_LOKI_URL": loki_url}),
        **setup.get("env", {}),
    }
    return command("bash", script, *setup.get("args", ()), stdin=stdin, env=env, cwd=runtime_dir)


def render(
    payload: JsonObject, *, columns: int, runtime_dir: Path, **setup: Unpack[Setup]
) -> Result:
    """Run statusline.sh on a payload, in the short wording unless the config names another.

    Rows are fitted with the short wording, and the longer ones only take the room it leaves. So
    it is the one to read figures and widths in; test_wording.py has the others.
    """
    config = setup.get("config")
    if not isinstance(config, str):
        setup["config"] = {"wording": "short", **(config or {})}
    return run(STATUSLINE, json.dumps(payload), columns=columns, runtime_dir=runtime_dir, **setup)


def shown(
    payload: JsonObject, runtime_dir: Path, columns: int = 400, **setup: Unpack[Setup]
) -> list[str]:
    """Render a payload, and return its lines as the terminal shows them."""
    result = render(payload, columns=columns, runtime_dir=runtime_dir, **setup)
    return [visible(line) for line in printed(result).splitlines()]


if __name__ == "__main__":
    import argparse
    import tempfile

    parser = argparse.ArgumentParser(description="Render a payload fixture and show widths.")
    parser.add_argument("fixture", help="a file in tests/payloads, e.g. live-2.1.351.json")
    parser.add_argument("--columns", type=int, default=160)
    parser.add_argument("--wording", choices=["short", "medium", "long"], default="long")
    parser.add_argument(
        "--loki", default=os.environ.get("STATUSLINE_LOKI_URL", "http://127.0.0.1:1/unreachable")
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = render(
            load(args.fixture),
            columns=args.columns,
            runtime_dir=Path(tmp),
            loki_url=args.loki,
            config={"wording": args.wording},
        )
    limit = args.columns - 4
    for line in result.stdout.splitlines():
        w = width(line)
        print(f"{w:4d}{'!' if w > limit else ' '} {line}")
    print(f"exit {result.returncode}; COLUMNS={args.columns}, widest that shows uncut {limit}")
    if result.stderr:
        print("stderr:", result.stderr)
