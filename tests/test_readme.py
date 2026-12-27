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
    """Each line's samples come from that line, and in its order.

    The first column has the long wording and the second the short one, left empty where the
    two are the same.
    """
    readme = (ROOT / "README.md").read_text()
    table = readme.partition("\n## What it shows\n")[2].partition("\n### ")[0]
    parts = re.split(r"^\| \*\*\d\. .*$", table, flags=re.MULTILINE)[1:]
    demo = Demo(tmp_path)
    try:
        shown = {
            wording: [row.plain for row in demo.lines("full", 600, wording=wording)]
            for wording in ("long", "short")
        }
    finally:
        demo.close()
    assert len(parts) == len(LINES)
    for part, *lines in zip(parts, shown["long"], shown["short"], strict=True):
        samples = re.findall(r"^\| `([^`]+)` \| (?:`([^`]+)` )?\|", part, re.MULTILINE)
        assert len(samples) == part.count("\n| ")
        rest = lines
        for sample, short in samples:
            assert short != sample
            pair = list(zip((sample, short or sample), rest, strict=True))
            assert all(text in line for text, line in pair), pair
            rest = [line.partition(text)[2] for text, line in pair]


def test_the_wordings_are_what_the_script_prints(tmp_path: Path) -> None:
    """The three of "Fitting the width": two values in each."""
    readme = (ROOT / "README.md").read_text()
    section = readme.partition("\n### Fitting the width\n")[2].partition("\n## ")[0]
    rows = re.findall(r"^\| `(\w+)`[^|]* \| `([^`]+)` \| `([^`]+)` \|$", section, re.MULTILINE)
    assert [wording for wording, *_ in rows] == ["long", "medium", "short"]
    demo = Demo(tmp_path)
    try:
        for wording, version, limit in rows:
            _, session, _, account = demo.lines("full", 600, wording=wording)
            assert session.plain.endswith(f" │ {version}")
            assert f" │ {limit} " in account.plain
    finally:
        demo.close()


def test_the_agent_row_is_the_one_the_plugins_tests_expect() -> None:
    """The plugin's tests run inside Claude Code, so here the row is only looked up in them."""
    readme = (ROOT / "README.md").read_text()
    section = readme.partition("\n## Agent panel rows\n")[2].partition("\n## ")[0]
    [row] = re.findall(r"^```text\n(.*)\n```$", section, re.MULTILINE)
    assert f"\n  '{row}'\n" in (ROOT / "mod" / "tests" / "agent-row.test.ts").read_text()
    parts = re.findall(r"^\| `([^`]+)` \|", section, re.MULTILINE)
    assert " · ".join(parts[:-1]) + f" │ {parts[-1]}" == row
