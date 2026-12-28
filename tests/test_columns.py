# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""The columns layout: the lines side by side, a segment to a row, separators lined up.

Each row is read as Claude Code draws it, trimmed at both ends (measured on 2.1.354), and at
a fixed clock, so that one render can be compared with another.
"""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

import pytest
from wcwidth import wcswidth

from goldens import FIXTURES, NOW
from statusline import HOUR, LINES, load, printed, render, visible, with_session

if TYPE_CHECKING:
    from pathlib import Path

    from statusline import FakeLoki, JsonObject

LEVELS = ("minimal", "lean", "standard", "full")

ROOMY = (400, 120)  # columns and lines in which every fixture shows whole
ESSENTIALS_FIT = 130  # columns that hold any fixture's essentials side by side


def session(fixture: str, loki: FakeLoki) -> JsonObject:
    """Load a payload at the fixed clock, and have the fake Loki agree with its cost."""
    payload = load(fixture, now=NOW)
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    return payload


def drawn(
    payload: JsonObject, runtime_dir: Path, loki: FakeLoki, size: tuple[int, int], **config: object
) -> list[str]:
    """Render a payload in a terminal of `size`, and return its rows as Claude Code draws them."""
    columns, lines = size
    clock = {"STATUSLINE_NOW": str(NOW), "STATUSLINE_SESSION_START": str(NOW - HOUR)}
    result = render(
        payload,
        columns=columns,
        runtime_dir=runtime_dir,
        loki_url=loki.url,
        config=config,
        env={"LINES": str(lines), **clock},
    )
    return [visible(row.strip()) for row in printed(result).splitlines()]


def bars(row: str) -> list[int]:
    """List the screen columns in which a row's separators stand."""
    return [wcswidth(row[:i]) for i, char in enumerate(row) if char == "│"]


def words(rows: list[str]) -> list[str]:
    """Sort everything the rows say, wherever it stands."""
    return sorted(word for word in " ".join(rows).split() if word not in "│┃")


def cells(row: str) -> list[str]:
    """Split a row, or a line, at its separators."""
    return [cell.strip() for cell in row.split("│")]


@pytest.mark.parametrize("fixture", FIXTURES)
def test_columns_are_the_lines_turned_on_their_side(
    fixture: str, runtime_dir: Path, loki: FakeLoki
) -> None:
    """Given room, each column holds its line's segments in order, their details beside them."""
    payload = session(fixture, loki)
    lines = drawn(payload, runtime_dir, loki, ROOMY, layout="lines")
    rows = drawn(payload, runtime_dir, loki, ROOMY, layout="columns")
    columns = [[cell for cell in column if cell] for column in zip(*map(cells, rows), strict=True)]
    assert columns == [cells(line) for line in lines]


@pytest.mark.parametrize("level", LEVELS)
def test_columns_line_up_and_fit(level: str, runtime_dir: Path, loki: FakeLoki) -> None:
    """The separators stand in the same columns on every row, within the width and the height.

    Where not even the essentials fit side by side, the level's own layout shows, which
    happens only in a narrow terminal.
    """
    for fixture in FIXTURES:
        payload = session(fixture, loki)
        for size in ((200, 60), (ESSENTIALS_FIT, 41), (112, 24)):
            case = (fixture, size)
            rows = drawn(payload, runtime_dir, loki, size, level=level, layout="columns")
            if size[0] < ESSENTIALS_FIT and rows == drawn(
                payload, runtime_dir, loki, size, level=level
            ):
                continue
            assert len({tuple(bars(row)) for row in rows}) == 1, (case, rows)
            assert "┃" not in "".join(rows), case  # compact's sign: not columns at all
            assert max(map(wcswidth, rows)) <= size[0] - 4, (case, rows)
            assert len(rows) <= max(len(LINES), size[1] // 6), (case, rows)


@pytest.mark.parametrize("level", LEVELS)
def test_a_terminal_too_narrow_for_columns_gets_the_levels_own_layout(
    level: str, runtime_dir: Path, loki: FakeLoki
) -> None:
    """It is the same render, byte for byte, as with no layout set."""
    payload = session("live-2.1.353.json", loki)
    own = drawn(payload, runtime_dir, loki, (60, 41), level=level)
    assert drawn(payload, runtime_dir, loki, (60, 41), level=level, layout="columns") == own


def test_columns_take_a_sixth_of_the_height_or_four_rows(runtime_dir: Path, loki: FakeLoki) -> None:
    """The docs' example has seven segments on one line, so its columns could take seven rows."""
    payload = session("docs-example.json", loki)
    for lines, most in ((12, 4), (24, 4), (36, 6), (60, 7)):
        rows = drawn(payload, runtime_dir, loki, (400, lines), layout="columns")
        assert len(rows) == most, (lines, rows)


def test_details_go_under_their_segment_before_anything_drops(
    runtime_dir: Path, loki: FakeLoki
) -> None:
    """One column short, the widest row hands its details to the row below, two columns in."""
    payload = session("live-2.1.353.json", loki)
    payload["session_name"] = "statusline"  # a long one would be cut first
    whole = drawn(payload, runtime_dir, loki, ROOMY, layout="columns")
    room = max(map(wcswidth, whole)) + 4
    assert drawn(payload, runtime_dir, loki, (room, 60), layout="columns") == whole
    short = drawn(payload, runtime_dir, loki, (room - 1, 60), layout="columns")
    details = "(headless 2.25 · agents 1.50 · aux 0.75)"
    assert any(row.endswith(f"│ today $15.00 {details}") for row in whole), whole
    assert any(
        above.endswith("│ today $15.00") and row.endswith(f"│   {details}")
        for above, row in itertools.pairwise(short)
    ), short
    assert words(short) == words(whole)


@pytest.mark.parametrize("fixture", ["live-2.1.353.json", "live-2.1.351.json", "docs-example.json"])
def test_the_essentials_never_drop_from_columns(
    fixture: str, runtime_dir: Path, loki: FakeLoki
) -> None:
    """Whatever the full level loses to fit, all that lean shows is still there."""
    payload = session(fixture, loki)
    payload["workspace"] |= {"current_dir": "/srv/app", "project_dir": "/srv/app"}  # as it is, cut
    lean = set(words(drawn(payload, runtime_dir, loki, ROOMY, level="lean")))
    for columns in range(100, 181, 8):
        rows = drawn(payload, runtime_dir, loki, (columns, 41), layout="columns")
        assert lean <= set(words(rows)), (columns, rows)


def test_a_mistake_in_the_config_goes_on_a_row_above_the_columns(
    runtime_dir: Path, loki: FakeLoki
) -> None:
    """The columns stay as they were; without room for them, it leads line 1 as it always does."""
    payload = session("live-2.1.353.json", loki)
    mistake = {"layout": "columns", "show": {"cahce": False}}
    rows = drawn(payload, runtime_dir, loki, (166, 41), layout="columns")
    assert drawn(payload, runtime_dir, loki, (166, 41), **mistake) == [
        "⚠ config: unknown name 'cahce'",
        *rows,
    ]
    [first, *_] = drawn(payload, runtime_dir, loki, (80, 41), **mistake)
    assert first.startswith("⚠ config: unknown name 'cahce' │ ")


@pytest.mark.parametrize("name", ["登录流程的超时处理", "🚀 ship it ✅", "re\u0301sume\u0301 v2"])
def test_a_wide_name_leaves_the_columns_lined_up(
    name: str, runtime_dir: Path, loki: FakeLoki
) -> None:
    """Its cell is padded by the columns it takes on screen, not by its characters."""
    payload = session("live-2.1.353.json", loki)
    payload["session_name"] = name
    rows = drawn(payload, runtime_dir, loki, (166, 41), layout="columns")
    assert name in "\n".join(rows)
    assert len({tuple(bars(row)) for row in rows}) == 1, rows


def test_a_hidden_line_takes_its_column_with_it(runtime_dir: Path, loki: FakeLoki) -> None:
    """The others close up, and with every line hidden nothing is printed."""
    payload = session("live-2.1.353.json", loki)
    rows = drawn(payload, runtime_dir, loki, (166, 41), layout="columns", show={"where": False})
    assert rows[0].startswith("Claude Code statusline development │ ")
    assert {len(cells(row)) for row in rows} == {len(LINES) - 1}
    nothing = dict.fromkeys(LINES, False)
    assert drawn(payload, runtime_dir, loki, (166, 41), layout="columns", show=nothing) == []
