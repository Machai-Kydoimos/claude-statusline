from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


@pytest.fixture
def runtime_dir(tmp_path: Path) -> Path:
    """A private XDG_RUNTIME_DIR, so renders never touch the live sessions' state files."""
    d = tmp_path / "run"
    d.mkdir()
    return d


class FakeLoki:
    """Answers every query the way Loki's instant query does, from `results`: a list of
    (labels, value) pairs, `w` naming the sum each belongs to."""

    def __init__(self) -> None:
        self.results: list[tuple[dict[str, str], float]] = []
        self.queries: list[str] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 (http.server's name)
                fake.queries.append(self.path)
                body = json.dumps({"status": "success", "data": {
                    "resultType": "vector",
                    "result": [{"metric": labels, "value": [0, str(value)]}
                               for labels, value in fake.results]}}).encode()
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


@pytest.fixture
def loki():
    fake = FakeLoki()
    yield fake
    fake.server.shutdown()
