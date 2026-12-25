# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""The README's samples of what the status line shows, against what it prints.

They are parts of the session in the pictures, which tools/screenshots.py makes up.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from screenshots import Demo
from statusline import LINES, ROOT

if TYPE_CHECKING:
    from pathlib import Path


def test_the_samples_are_what_the_script_prints(tmp_path: Path) -> None:
    """Each line's samples come from that line, and in its order."""
    readme = (ROOT / "README.md").read_text()
    table = readme.partition("\n## What it shows\n")[2].partition("\n### ")[0]
    parts = re.split(r"^\| \*\*\d\. .*$", table, flags=re.MULTILINE)[1:]
    demo = Demo(tmp_path)
    try:
        shown = [row.plain for row in demo.lines("full", 600)]
    finally:
        demo.close()
    assert len(parts) == len(shown) == len(LINES)
    for part, line in zip(parts, shown, strict=True):
        samples = re.findall(r"^\| `([^`]+)` \|", part, re.MULTILINE)
        assert samples
        rest = line
        for sample in samples:
            assert sample in rest, (sample, line)
            rest = rest.partition(sample)[2]
