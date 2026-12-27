# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""Layouts: the script's own, and those in files, which place segments by name.

Rows are read as Claude Code draws them, trimmed at both ends, but for a row that opens with an
escape, which it leaves alone (measured on 2.1.354).
"""

from __future__ import annotations

import json
import re
import urllib.parse
from typing import TYPE_CHECKING, Unpack

import pytest
from wcwidth import wcswidth

from goldens import FIXTURES, NOW
from statusline import (
    HOUR,
    ROOT,
    SAVED_700K,
    STATUSLINE,
    load,
    printed,
    render,
    run,
    visible,
    with_session,
)

if TYPE_CHECKING:
    from pathlib import Path

    from statusline import FakeLoki, JsonObject, Setup

GALLERY = ROOT / "layouts"
OWN = ["lines", "compact", "columns", "split", "single", "panel", "budget"]
REFUSED = 2  # the exit status for an argument an option does not take
GAP = 3  # the least columns a fill leaves


def cli(runtime_dir: Path, *args: str) -> str:
    """Return what statusline.sh prints for some options."""
    result = run(STATUSLINE, "", columns=100, runtime_dir=runtime_dir, loki_url=None, args=args)
    return printed(result)


def write(runtime_dir: Path, layout: object, name: str = "mine") -> None:
    """Put a layout file beside the config file, as text or as what it holds."""
    folder = runtime_dir / "layouts"
    folder.mkdir(exist_ok=True)
    text = layout if isinstance(layout, str) else json.dumps(layout)
    (folder / f"{name}.json").write_text(text)


def drawn(
    payload: JsonObject, runtime_dir: Path, columns: int = 200, **setup: Unpack[Setup]
) -> list[str]:
    """Render a payload at the fixed clock, by default in the layout `mine`; return its rows."""
    setup["env"] = {
        "STATUSLINE_NOW": str(NOW),
        "STATUSLINE_SESSION_START": str(NOW - HOUR),
        **setup.get("env", {}),
    }
    setup["config"] = setup.get("config", {"layout": "mine"})
    setup["settings"] = SAVED_700K
    rows = printed(render(payload, columns=columns, runtime_dir=runtime_dir, **setup)).splitlines()
    return [visible(row if row.startswith("\x1b[0m ") else row.strip()) for row in rows]


@pytest.fixture
def payload(loki: FakeLoki) -> JsonObject:
    """Load the live 2.1.353 payload at the fixed clock, the fake Loki agreeing with its cost."""
    live = load("live-2.1.353.json", now=NOW)
    live["session_name"] = NAME
    loki.results = with_session(live["cost"]["total_cost_usd"])
    return live


# The live payload's segments, at the full level and with room for all their details
CONTEXT = "ctx ███░░░░░░░ 33% 229k / 700k · compacts ~667k (23% of 1M) +7.5k"
COST = "$13.87 · $0.41/h"
CACHE = "cache 96% 1h"
DIFF = "+550/-10"
NAME = "Claude Code statusline design"  # as long as a name can be and is never cut
MODEL = "Opus 5.5 · effort:max · 🧠"
VERSION = "v2.1.353"


def test_the_gallery_is_the_scripts_own_layouts(runtime_dir: Path) -> None:
    """layouts/ shows each as a file to start from, which `--layout` prints the same."""
    said = json.loads(cli(runtime_dir, "--json"))
    assert said["layouts"] == OWN
    assert sorted(file.stem for file in GALLERY.glob("*.json")) == sorted(OWN)
    for name in OWN:
        file = (GALLERY / f"{name}.json").read_text()
        assert cli(runtime_dir, "--layout", name) == file, name
        assert json.loads(file)["description"] == said["layouts_about"][name], name


@pytest.mark.parametrize("fixture", FIXTURES)
@pytest.mark.parametrize("name", OWN)
def test_a_gallery_file_draws_what_its_layout_does(
    name: str, fixture: str, runtime_dir: Path, loki: FakeLoki
) -> None:
    """So a copy of one is a true start for a layout of your own, at every level and width."""
    session = load(fixture, now=NOW)
    loki.results = with_session(session["cost"]["total_cost_usd"])
    write(runtime_dir, (GALLERY / f"{name}.json").read_text())
    for level, columns in (("full", 200), ("full", 100), ("standard", 130), ("minimal", 70)):
        own, copy = (
            drawn(
                session,
                runtime_dir,
                columns,
                loki_url=loki.url,
                config={"level": level, "layout": layout},
            )
            for layout in (name, "mine")
        )
        assert copy == own, (level, columns)


def test_a_list_is_a_row_and_a_segment_brings_its_details(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """The segments stand in the file's order, and what it leaves out does not show."""
    write(runtime_dir, {"rows": [["cost", "context"], ["model"]]})
    assert drawn(payload, runtime_dir) == [f"{COST} │ {CONTEXT}", MODEL]


def test_a_lines_name_stands_for_its_segments_that_no_list_has(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """Here the usage line keeps its order around the context, which has gone up."""
    write(runtime_dir, {"rows": [["context"], ["model", "usage"]]})
    first, second = drawn(payload, runtime_dir)
    assert first == CONTEXT
    assert second.startswith(f"{MODEL} │ {COST} │ {CACHE} │ {DIFF} │ ⏱ ")


def test_the_level_and_show_still_decide_what_shows(payload: JsonObject, runtime_dir: Path) -> None:
    """A layout only places what they let through, a segment's details included."""
    write(runtime_dir, {"rows": [["context", "cost"]]})
    bare = "ctx ███░░░░░░░ 33% 229k / 700k"
    for config, row in (
        ({"level": "lean"}, bare),
        ({"level": "lean", "show": {"cost": True}}, f"{bare} │ {COST}"),
        ({"level": "standard"}, f"{bare} · compacts ~667k │ {COST}"),
        ({"show": {"context.compact": False, "cost": False}}, f"{bare} (23% of 1M) +7.5k"),
    ):
        assert drawn(payload, runtime_dir, config={"layout": "mine", **config}) == [row], config


def test_a_fill_pushes_the_rest_to_the_right_edge(payload: JsonObject, runtime_dir: Path) -> None:
    """The edge is the last column that Claude Code shows whole, whatever the width."""
    write(runtime_dir, {"rows": [["cost", "fill", "cache", "model"]]})
    for columns in (100, 137, 200):
        [row] = drawn(payload, runtime_dir, columns)
        assert row.startswith(f"{COST}   "), row
        assert row.endswith(f"   {CACHE} │ {MODEL}"), row
        assert wcswidth(row) == columns - 4, row


def test_fills_share_what_a_row_leaves_over(payload: JsonObject, runtime_dir: Path) -> None:
    """Two make a left part, a middle and a right one; one that ends a row pushes nothing."""
    write(runtime_dir, {"rows": [["cost", "fill", "cache", "fill", "model", "fill"]]})
    [row] = drawn(payload, runtime_dir, 120)
    left, right = (len(gap) for gap in re.findall(r" {3,}", row))
    assert row.replace(" " * left, "|", 1) != row
    assert abs(left - right) <= 1, row
    assert wcswidth(row) == 120 - 4


def test_a_row_can_stand_wholly_to_the_right(payload: JsonObject, runtime_dir: Path) -> None:
    """Claude Code trims the blanks that open a row, unless an escape comes before them."""
    write(runtime_dir, {"rows": [["fill", "cost"]]})
    result = render(payload, columns=100, runtime_dir=runtime_dir, config={"layout": "mine"})
    row = printed(result).rstrip("\n")
    assert row.startswith("\x1b[0m ")
    assert visible(row) == COST.rjust(100 - 4)


def test_a_fill_leaves_three_columns_before_anything_drops(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """A separator's width; a column less, and the row drops as any row does."""
    write(runtime_dir, {"rows": [["cost", "fill", "cache"]]})
    whole = f"{COST}{' ' * GAP}{CACHE}"
    assert drawn(payload, runtime_dir, len(whole) + 4) == [whole]
    assert drawn(payload, runtime_dir, len(whole) + 3) == [COST]


def test_a_row_too_wide_for_its_essentials_breaks_at_its_fill(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """Each part then has a row's width, and holds what it can of what it had dropped."""
    write(runtime_dir, {"rows": [["context", "cost", "fill", "model"], ["cache"]]})
    bare = "ctx ███░░░░░░░ 33% 229k / 700k"
    fits = wcswidth(bare) + GAP + wcswidth(MODEL) + 4
    assert drawn(payload, runtime_dir, fits) == [f"{bare}{' ' * GAP}{MODEL}", CACHE]
    assert drawn(payload, runtime_dir, fits - 1) == [f"{bare} +7.5k │ {COST}", MODEL, CACHE]
    # Packing sees each part with its details, not as short as the whole row had made it
    write(runtime_dir, {"pack": True, "rows": [["model", "fill", "context"], ["cost"]]})
    context = f"{bare} · compacts ~667k +7.5k"
    assert drawn(payload, runtime_dir, fits - 1) == [MODEL, context, COST]


def test_what_dropped_comes_back_where_a_longer_segment_left_room(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """The version drops before the name, being to its right, and fits again without it."""
    write(runtime_dir, {"rows": [["name", "model", "version"]]})
    whole, without = f"{NAME} │ {MODEL} │ {VERSION}", f"{NAME} │ {MODEL}"
    back = f"{MODEL} │ {VERSION}"
    for row, columns in (
        (whole, wcswidth(whole) + 4),
        (without, wcswidth(whole) + 3),
        (without, wcswidth(without) + 4),
        (back, wcswidth(without) + 3),
        (back, wcswidth(back) + 4),
        (MODEL, wcswidth(back) + 3),
    ):
        assert drawn(payload, runtime_dir, columns) == [row], columns


def test_the_most_useful_comes_back_first_each_to_its_own_place(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """The cost has a lower tier than the lines changed, which stand to its left."""
    write(runtime_dir, {"rows": [["diff", "name", "model", "cost"]]})
    both = f"{DIFF} │ {MODEL} │ {COST}"
    cost, diff = f"{MODEL} │ {COST}", f"{DIFF} │ {MODEL}"
    for row, columns in (
        (both, wcswidth(both) + 4),
        (cost, wcswidth(both) + 3),
        (cost, wcswidth(cost) + 4),
        (diff, wcswidth(cost) + 3),
    ):
        assert drawn(payload, runtime_dir, columns) == [row], columns


def test_a_detail_comes_back_only_beside_its_segment(
    payload: JsonObject, runtime_dir: Path, loki: FakeLoki
) -> None:
    """The agents' share of a prompt would fit where the prompt does not, but says nothing alone."""
    write(runtime_dir, {"rows": [["model", "prompt"]]})
    prompt = f"{MODEL} │ prompt $1.30 · 12 req"
    whole = f"{prompt} (agents 0.40)"
    for row, columns in (
        (whole, wcswidth(whole) + 4),
        (prompt, wcswidth(whole) + 3),
        (prompt, wcswidth(prompt) + 4),
        (MODEL, wcswidth(prompt) + 3),
    ):
        assert drawn(payload, runtime_dir, columns, loki_url=loki.url) == [row], columns


def test_a_row_without_essentials_shows_what_fits_of_it(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """The lines changed have room, even where the name, worth more, is too long by itself."""
    write(runtime_dir, {"rows": [["name", "diff"], ["model"]]})
    assert drawn(payload, runtime_dir, wcswidth(NAME) + 4) == [NAME, MODEL]
    assert drawn(payload, runtime_dir, wcswidth(NAME) + 3) == [DIFF, MODEL]


def test_a_fill_takes_what_is_left_over_after_that(payload: JsonObject, runtime_dir: Path) -> None:
    """It has nothing to push until the version comes back, and then the row reaches the edge."""
    write(runtime_dir, {"rows": [["name", "model", "fill", "version"]]})
    columns = wcswidth(f"{NAME} │ {MODEL}") + 3
    edge = columns - 4 - wcswidth(MODEL)
    assert drawn(payload, runtime_dir, columns) == [f"{MODEL}{VERSION.rjust(edge)}"]


def test_packed_rows_join_while_they_fit(payload: JsonObject, runtime_dir: Path) -> None:
    """A row with a fill takes the whole width, so it stays by itself."""
    write(runtime_dir, {"pack": True, "rows": [["cost"], ["cache"], ["model"]]})
    assert drawn(payload, runtime_dir) == [f"{COST} ┃ {CACHE} ┃ {MODEL}"]
    assert drawn(payload, runtime_dir, 40) == [f"{COST} ┃ {CACHE}", MODEL]
    write(runtime_dir, {"pack": True, "rows": [["cost"], ["cache", "fill", "model"]]})
    first, second = drawn(payload, runtime_dir)
    assert (first, second[: len(CACHE) + 3]) == (COST, f"{CACHE}   ")


def test_what_comes_back_never_costs_a_packed_row_its_place(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """The rows are packed first; the version then needs room beside the cost as well."""
    write(runtime_dir, {"pack": True, "rows": [["name", "model", "version"], ["cost"]]})
    packed, filled = f"{MODEL} ┃ {COST}", f"{MODEL} │ {VERSION} ┃ {COST}"
    assert drawn(payload, runtime_dir, wcswidth(filled) + 4) == [filled]
    assert drawn(payload, runtime_dir, wcswidth(filled) + 3) == [packed]


def test_columns_stand_side_by_side_or_show_as_rows(payload: JsonObject, runtime_dir: Path) -> None:
    """Where they don't fit, each is a row: packed at the levels whose own layout is."""
    write(runtime_dir, {"columns": [["cost", "cache"], ["model"]]})
    assert drawn(payload, runtime_dir) == [f"{COST} │ {MODEL}", f"{CACHE}     │"]
    write(runtime_dir, {"columns": [["context"], ["cost"], ["model"]]})
    details = dict.fromkeys(("context.compact", "context.share", "context.growth"), False)
    config = {"layout": "mine", "show": {"cost": True, **details}}
    bare = "ctx ███░░░░░░░ 33% 229k / 700k"
    fits = wcswidth(bare) + 3 + wcswidth(MODEL) + 4  # the essentials, side by side
    assert drawn(payload, runtime_dir, fits, config=config) == [f"{bare} │ {MODEL}"]
    for level, rows in (
        ("full", [bare, COST, MODEL]),
        ("lean", [f"{bare} ┃ {COST}", MODEL]),
    ):
        narrower = {**config, "level": level}
        assert drawn(payload, runtime_dir, fits - 1, config=narrower) == rows, level


@pytest.mark.parametrize(
    ("separator", "between"),
    [("•", " • "), ("", "  "), ("::", " :: "), ("⚡", " ⚡ "), ("\x1b[31m|\x07", " [31m| ")],
)
def test_a_separator_of_ones_own(
    separator: str, between: str, payload: JsonObject, runtime_dir: Path
) -> None:
    """It counts as the columns it takes, and cannot bring terminal escapes with it."""
    write(runtime_dir, {"separator": separator, "rows": [["cost", "cache", "model"]]})
    row = between.join([COST, CACHE, MODEL])
    assert drawn(payload, runtime_dir) == [row]
    assert drawn(payload, runtime_dir, wcswidth(row) + 4) == [row]
    assert drawn(payload, runtime_dir, wcswidth(row) + 3) == [between.join([COST, MODEL])]


@pytest.mark.parametrize(
    ("layout", "problem"),
    [
        ("{not json", "not valid JSON"),
        (" \n", "not valid JSON"),
        ([["cost"]], "not a JSON object"),
        ({}, "no rows and no columns"),
        ({"rows": [["cost"]], "columns": [["cost"]]}, "both rows and columns"),
        ({"rows": ["cost"]}, "not a list of lists"),
        ({"rows": []}, "not a list of lists"),
    ],
)
def test_a_file_that_cannot_be_used_leaves_the_levels_own_layout(
    layout: object, problem: str, payload: JsonObject, runtime_dir: Path
) -> None:
    """It says what is wrong in front of the first row; the rest is as with no layout set."""
    write(runtime_dir, layout)
    for level in ("full", "lean"):
        [first, *rest] = drawn(payload, runtime_dir, 400, config={"level": level})
        assert drawn(payload, runtime_dir, 400, config={"level": level, "layout": "mine"}) == [
            f"⚠ layout mine: {problem} │ {first}",
            *rest,
        ], level


@pytest.mark.parametrize(
    ("layout", "problem"),
    [
        ({"rows": [["cost", "contxt"]]}, "unknown name 'contxt'"),
        ({"rows": [["Cost", "cost", 3]]}, "unknown name 'Cost', unknown name '3'"),
        ({"rows": [["cost", "5h.spend"]]}, "5h.spend comes with 5h"),
        ({"rows": [["cost"], ["cost"]]}, "cost is listed twice"),
        ({"rows": [["cost"]], "color": "red"}, "unknown key 'color'"),
        ({"rows": [["cost"]], "separator": 5}, "separator is not text"),
        ({"rows": [["cost"]], "pack": "yes"}, "pack must be true or false"),
    ],
)
def test_a_mistake_in_a_file_is_named_and_the_rest_drawn(
    layout: JsonObject, problem: str, payload: JsonObject, runtime_dir: Path
) -> None:
    """A name from a newer release is skipped in the same way."""
    write(runtime_dir, layout)
    assert drawn(payload, runtime_dir) == [f"⚠ layout mine: {problem} │ {COST}"]


def test_what_only_rows_can_have_is_named_in_columns(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """Columns have no right edge to push to, and are not packed."""
    write(runtime_dir, {"pack": True, "columns": [["cost", "fill"], ["cache"]]})
    problem = "⚠ layout mine: pack is for rows, fill is for rows"
    assert drawn(payload, runtime_dir) == [problem, f"{COST} │ {CACHE}"]


def test_a_layout_without_a_file_is_an_unknown_one(payload: JsonObject, runtime_dir: Path) -> None:
    """So a file taken away, or a config copied without it, says so."""
    [first, *_] = drawn(payload, runtime_dir, 400)
    assert first.startswith("⚠ config: unknown layout 'mine' │ ")


def test_a_file_goes_before_the_scripts_own_layout_of_its_name(
    payload: JsonObject, runtime_dir: Path
) -> None:
    """As `lines`, it is also what a level with no layout set shows."""
    write(runtime_dir, {"rows": [["cost"]]}, "lines")
    assert drawn(payload, runtime_dir, config={"layout": "lines"}) == [COST]
    assert drawn(payload, runtime_dir, config={}) == [COST]
    assert cli(runtime_dir, "--layout", "lines") == '{"rows": [["cost"]]}'


def test_loki_is_asked_only_for_what_the_layout_has(
    payload: JsonObject, runtime_dir: Path, loki: FakeLoki
) -> None:
    """A figure with no place needs no sum."""

    def asked(rows: list[list[str]]) -> set[str]:
        write(runtime_dir, {"rows": rows})
        loki.queries.clear()
        drawn(payload, runtime_dir, loki_url=loki.url)
        found: set[str] = set()
        for path in loki.queries:
            query = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)["query"][0]
            found |= set(re.findall(r'"w", "(\w+)"', query))
        return found

    assert asked([["context", "cost"]]) == set()
    assert asked([["errors"]]) == {"err"}
    assert asked([["today"]]) == {"today", "session"}  # the session's own sum checks today's


def test_a_spend_drawn_before_its_limit_exists_comes_with_it(
    runtime_dir: Path, loki: FakeLoki
) -> None:
    """Before the first reply there is no 5-hour limit, only what Loki has for its window."""
    session = load("startup-2.1.351.json", now=NOW)
    loki.results = with_session(session["cost"]["total_cost_usd"])
    write(runtime_dir, {"rows": [["model", "5h"]]})
    [row] = drawn(session, runtime_dir, loki_url=loki.url)
    assert row == "Opus 5.5 · effort:xhigh · 🧠 │ 5h $6.00"
    [narrower] = drawn(session, runtime_dir, wcswidth(row) + 3, loki_url=loki.url)
    assert narrower == "Opus 5.5 · effort:xhigh · 🧠"


def test_the_options_know_the_files(runtime_dir: Path) -> None:
    """`--set` takes a file's name, and --json and --list tell programs and people of it."""
    write(runtime_dir, {"description": "Money\x07 only", "rows": [["cost", "account"]]})
    assert " · layout mine · " in cli(runtime_dir, "--set", "layout=mine")
    said = json.loads(cli(runtime_dir, "--json"))
    assert said["layouts"] == [*OWN, "mine"]
    assert said["layout_dir"] == str(runtime_dir / "layouts")
    assert said["layouts_about"]["mine"] == "Money only"
    assert (said["layout"], said["layout_from"], said["problems"]) == ("mine", "config", [])
    segments = {segment["name"]: segment for segment in said["segments"]}
    for name, placed in (("cost", True), ("5h.spend", True), ("cache", False), ("dir", False)):
        segment = segments[name]
        assert (segment["placed"], segment["shown"], segment["by"]) == (placed, placed, None), name
    listing = cli(runtime_dir, "--list")
    assert re.search(r"^ +mine +Money only$", listing, re.MULTILINE), listing
    assert re.search(
        r"^cache +usage +standard +hidden \(not in layout\) +lean", listing, re.MULTILINE
    )


@pytest.mark.parametrize("name", ["nope", "../mine", "a b", ""])
def test_the_options_refuse_a_layout_that_is_not_there(name: str, runtime_dir: Path) -> None:
    """A name is a file's, never a path; the ones there are come with the refusal."""
    write(runtime_dir, {"rows": [["cost"]]})
    write(runtime_dir, {"rows": [["cost"]]}, "a b")
    (runtime_dir / "mine.json").write_text('{"rows": [["cost"]]}')  # ../mine, from layouts/
    for args in (("--layout", name), ("--set", f"layout={name}")):
        if args == ("--set", "layout="):
            continue  # an empty value takes the key out
        result = run(STATUSLINE, "", columns=100, runtime_dir=runtime_dir, loki_url=None, args=args)
        assert (result.returncode, result.stdout) == (REFUSED, ""), args
        assert " ".join([*OWN, "mine"]) in result.stderr, result.stderr
