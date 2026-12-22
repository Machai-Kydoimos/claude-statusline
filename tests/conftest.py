# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""The fixtures every test can ask for: a private runtime folder and a fake Loki."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from statusline import FakeLoki

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture
def runtime_dir(tmp_path: Path) -> Path:
    """Make a private XDG_RUNTIME_DIR, so renders never touch the live sessions' state files."""
    d = tmp_path / "run"
    d.mkdir()
    return d


@pytest.fixture
def loki() -> Iterator[FakeLoki]:
    """Serve a fake Loki for the length of one test."""
    fake = FakeLoki()
    yield fake
    fake.server.shutdown()
