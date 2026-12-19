from __future__ import annotations

from pathlib import Path

import pytest

from statusline import FakeLoki


@pytest.fixture
def runtime_dir(tmp_path: Path) -> Path:
    """A private XDG_RUNTIME_DIR, so renders never touch the live sessions' state files."""
    d = tmp_path / "run"
    d.mkdir()
    return d


@pytest.fixture
def loki():
    fake = FakeLoki()
    yield fake
    fake.server.shutdown()
