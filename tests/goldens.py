"""Golden renders of the full level, the default: what statusline.sh prints, byte for byte,
for each payload fixture at several widths, with Loki up and down, at a fixed clock. The
test compares the script's renders with tests/golden.json. To accept an intended change,
rewrite the file and review its diff:

    uv run python tests/goldens.py                            # from statusline.sh
    uv run python tests/goldens.py OLD.sh --loki-via env      # from a script without config

golden.json was first written from main's statusline.sh at 5bab313, before levels existed,
with only its clock made settable (STATUSLINE_NOW), so it holds the output they must keep.
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from pathlib import Path

from statusline import STATUSLINE, SUMS, FakeLoki, load, run

GOLDEN = Path(__file__).resolve().parent / "golden.json"
FIXTURES = ["live-2.1.353.json", "live-2.1.351.json", "startup-2.1.351.json", "docs-example.json"]
COLUMNS = [400, 166, 120, 90, 60]
NOW = 1_798_000_000  # the clock, as STATUSLINE_NOW
PROXY = "/api/datasources/proxy/uid/loki/loki/api/v1/query"  # via Grafana: line 2 links
PORT = re.compile(r"127\.0\.0\.1:\d+")


def renders(script: Path = STATUSLINE, loki_via: str = "config") -> dict[str, str]:
    """Every golden case as `script` renders it, by case name. Loki's URL reaches the script
    through its config file, or through STATUSLINE_LOKI_URL for a script that reads none."""
    out: dict[str, str] = {}
    fake = FakeLoki()
    try:
        for fixture in FIXTURES:
            payload = load(fixture, now=NOW)
            fake.results = SUMS + [({"w": "session"}, payload["cost"]["total_cost_usd"])]
            for state, url in (
                ("up", f"http://127.0.0.1:{fake.server.server_port}{PROXY}"),
                ("down", f"http://127.0.0.1:1{PROXY}"),
            ):
                via = (
                    {"loki_url": url}
                    if loki_via == "env"
                    else {"loki_url": None, "config": {"loki": url}}
                )
                for columns in COLUMNS:
                    with tempfile.TemporaryDirectory() as tmp:
                        result = run(
                            script,
                            json.dumps(payload),
                            columns=columns,
                            runtime_dir=Path(tmp),
                            env={
                                "STATUSLINE_NOW": str(NOW),
                                "STATUSLINE_SESSION_START": str(NOW - 3600),
                            },
                            **via,
                        )
                    assert result.returncode == 0 and not result.stderr, (fixture, result)
                    out[f"{fixture} {columns} loki {state}"] = PORT.sub(
                        "127.0.0.1:PORT", result.stdout
                    )
    finally:
        fake.server.shutdown()
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("script", nargs="?", type=Path, default=STATUSLINE)
    parser.add_argument("--loki-via", choices=["config", "env"], default="config")
    args = parser.parse_args()
    cases = renders(args.script, args.loki_via)
    GOLDEN.write_text(json.dumps(cases, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"wrote {len(cases)} cases to {GOLDEN}")
