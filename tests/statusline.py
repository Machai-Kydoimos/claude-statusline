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


# What a fake Loki answers: labelled sums as statusline.sh's one query asks for them.
SUMS = [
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


class FakeLoki:
    """Answers every query the way Loki's instant query does, from `results`: a list of
    (labels, value) pairs, `w` naming the sum each belongs to. Any path answers, so a URL
    shaped like Grafana's datasource proxy works too."""

    def __init__(self) -> None:
        self.results: list[tuple[dict[str, str], float]] = []
        self.queries: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 (http.server's name)
                fake.queries.append(self.path)
                body = json.dumps(
                    {
                        "status": "success",
                        "data": {
                            "resultType": "vector",
                            "result": [
                                {"metric": labels, "value": [0, str(value)]}
                                for labels, value in fake.results
                            ],
                        },
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/loki/api/v1/query"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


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


def run(
    script: Path,
    stdin: str,
    *,
    columns: int,
    runtime_dir: Path,
    loki_url: str | None = "http://127.0.0.1:1/unreachable",
    config: dict | str | None = None,
    args: tuple[str, ...] = (),
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a status line script with an isolated runtime, cache, state dir, config and Loki.

    The config file is runtime_dir/config.json, written from `config` when given; the real
    one is never read. loki_url=None leaves STATUSLINE_LOKI_URL unset, so the file's "loki"
    applies. No STATUSLINE_* variable comes in from the environment the tests run in."""
    cache = runtime_dir / "cache"
    cache.mkdir(exist_ok=True)
    config_file = runtime_dir / "config.json"
    if config is not None:
        config_file.write_text(config if isinstance(config, str) else json.dumps(config))
    full_env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("STATUSLINE_")},
        "COLUMNS": str(columns),
        "LINES": "40",
        "XDG_RUNTIME_DIR": str(runtime_dir),
        "XDG_CACHE_HOME": str(cache),
        "XDG_STATE_HOME": str(runtime_dir / "state"),
        "STATUSLINE_CONFIG": str(config_file),
        **({} if loki_url is None else {"STATUSLINE_LOKI_URL": loki_url}),
        **(env or {}),
    }
    return subprocess.run(
        ["bash", str(script), *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=full_env,
        cwd=runtime_dir,
        timeout=20,
    )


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
    parser.add_argument(
        "--loki", default=os.environ.get("STATUSLINE_LOKI_URL", "http://127.0.0.1:1/unreachable")
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = render(
            load(args.fixture), columns=args.columns, runtime_dir=Path(tmp), loki_url=args.loki
        )
    limit = args.columns - 4
    for line in result.stdout.splitlines():
        w = width(line)
        print(f"{w:4d}{'!' if w > limit else ' '} {line}")
    print(f"exit {result.returncode}; COLUMNS={args.columns}, widest that shows uncut {limit}")
    if result.stderr:
        print("stderr:", result.stderr)
