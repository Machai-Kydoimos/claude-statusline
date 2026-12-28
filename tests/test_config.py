# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""The configuration: levels, the compact layout, show keys, Loki's URL, and --list / --set.

Every render gets its own config file (runtime_dir/config.json), so the real one is never
read; `config=` writes it.
"""

from __future__ import annotations

import json
import re
import stat
import time
import urllib.parse
from typing import TYPE_CHECKING

import pytest

from goldens import GOLDEN, renders
from statusline import (
    DAY,
    LINES,
    STATUSLINE,
    load,
    printed,
    render,
    run,
    shown,
    visible,
    width,
    with_session,
)

if TYPE_CHECKING:
    from pathlib import Path

    from statusline import FakeLoki, JsonObject, Result

FIXTURES = ["live-2.1.353.json", "live-2.1.351.json", "startup-2.1.351.json", "docs-example.json"]

REFUSED = 2  # --set's exit status for an argument it does not take


def live(loki: FakeLoki | None = None) -> JsonObject:
    """Load the live 2.1.353 payload, and have a fake Loki, if given, agree with its cost."""
    payload = load("live-2.1.353.json")
    if loki is not None:
        loki.results = with_session(payload["cost"]["total_cost_usd"])
    return payload


def asked(loki: FakeLoki) -> set[str]:
    """Name the labeled sums the fake Loki was asked for."""
    found: set[str] = set()
    for path in loki.queries:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("query", [""])[0]
        found |= set(re.findall(r'"w", "(\w+)"', query))
    return found


def test_the_full_level_renders_byte_for_byte_as_recorded() -> None:
    """With the defaults, and Loki's URL in the config file, nothing changes unnoticed.

    To accept an intended change, see tests/goldens.py.
    """
    expected = json.loads(GOLDEN.read_text())
    actual = renders()
    assert actual.keys() == expected.keys()
    changed = [case for case in expected if actual[case] != expected[case]]
    assert not changed, (
        f"{len(changed)} of {len(expected)} differ; first, {changed[0]}:\n"
        f"{expected[changed[0]]!r}\n{actual[changed[0]]!r}"
    )


# A segment of each tier, as the live 2.1.353 payload and the fake Loki show it
SAMPLES = {
    "ctx ███░░░░░░░ 33% 229k / 1M": 0,
    "5h:23%(": 0,
    "today $15.00": 0,
    "v2.1.353": 1,
    "$13.87 · $0.41/h": 1,
    "prompt $1.30": 1,
    "id:22222222": 2,
    "⏱ ": 2,
    "🔥 $3.00/h": 2,
    "(23% of 1M)": 3,
}


@pytest.mark.parametrize(("level", "highest"), [("lean", 0), ("standard", 1), ("full", 3)])
def test_a_level_shows_the_tiers_up_to_its_own(
    level: str, highest: int, runtime_dir: Path, loki: FakeLoki
) -> None:
    """Each sample shows exactly when the level reaches its tier."""
    text = "\n".join(shown(live(loki), runtime_dir, loki_url=loki.url, config={"level": level}))
    for sample, tier in SAMPLES.items():
        assert (sample in text) == (tier <= highest), (level, sample, text)


def test_minimal_is_lean_without_where_and_today_on_one_line(
    runtime_dir: Path, loki: FakeLoki
) -> None:
    """What is left, above all the model, the context and the limits, fits 166 columns."""
    [line] = shown(
        live(loki), runtime_dir, columns=166, loki_url=loki.url, config={"level": "minimal"}
    )
    assert line.startswith("Opus 5.5 · effort:max · 🧠 ┃ ctx ███░░░░░░░ 33% 229k / 1M ┃ 5h:23%(")
    assert "claude-statusline" not in line
    assert "today" not in line


def test_compact_packs_whole_lines_while_they_fit(runtime_dir: Path, loki: FakeLoki) -> None:
    """At any width the packed rows are the four lines in order, split only where they meet.

    Lean makes that exact: it holds only essentials, which never drop. Every row fits: a line
    too long for one goes on in another.
    """
    payload = live(loki)
    four = shown(
        payload, runtime_dir, loki_url=loki.url, config={"level": "lean", "layout": "lines"}
    )
    assert len(four) == len(LINES)
    longest = max(map(width, four))
    for columns in (400, 166, 120, 90, 60):
        rows = shown(
            payload, runtime_dir, columns=columns, loki_url=loki.url, config={"level": "lean"}
        )
        packed, lines = (" ┃ ".join(lines) for lines in (rows, four))
        if longest <= columns - 4:
            assert packed == lines, columns
        assert packed.replace("┃", "│") == lines.replace("┃", "│"), columns
        assert all(width(row) <= columns - 4 for row in rows), (columns, rows)
    assert len(shown(payload, runtime_dir, loki_url=loki.url, config={"level": "lean"})) == 1


@pytest.mark.parametrize(
    ("config", "present", "absent"),
    [
        (
            {"level": "lean", "show": {"version": True, "cost": True}},
            ["v2.1.353", "$13.87"],
            ["id:22222222"],
        ),
        ({"show": {"cache": False, "duration": False}}, ["v2.1.353"], ["cache 96%", "⏱"]),
        ({"show": {"money": False}}, ["5h:23%(", "≤"], ["$"]),
        ({"show": {"money": False, "cost": True}}, ["$13.87"], ["today", "prompt", "🔥"]),
        ({"show": {"account": False, "5h": True}}, ["5h:23%(", "$6.00"], ["today", "7d:"]),
        ({"level": "lean", "show": {"account": True, "money": False}}, ["≤"], ["today", "🔥"]),
        ({"show": {"5h": False, "5h.spend": True}}, ["7d:79%("], ["5h:", "$6.00"]),
        ({"show": {"5h.allowance": False}}, ["5h:23%(", "$6.00"], ["%/h"]),
    ],
)
def test_show_keys(
    config: dict[str, object],
    present: list[str],
    absent: list[str],
    runtime_dir: Path,
    loki: FakeLoki,
) -> None:
    """A segment's own key wins, then its parent's, then its line's and groups', then the level.

    Between its line and its groups, false wins. A detail never shows without its segment.
    """
    text = "\n".join(shown(live(loki), runtime_dir, loki_url=loki.url, config=config))
    for sample in present:
        assert sample in text, (config, sample, text)
    for sample in absent:
        assert sample not in text, (config, sample, text)


def test_a_hidden_line_takes_its_row_with_it(runtime_dir: Path, loki: FakeLoki) -> None:
    """The other lines move up: no blank row is left where it was."""
    lines = shown(live(loki), runtime_dir, loki_url=loki.url, config={"show": {"where": False}})
    assert len(lines) == len(LINES) - 1
    assert lines[0].startswith("Claude Code statusline development │ ")


def test_hiding_every_line_prints_nothing_and_still_exits_0(runtime_dir: Path) -> None:
    """An empty status line is a choice here, not a failure."""
    assert shown(live(), runtime_dir, config={"show": dict.fromkeys(LINES, False)}) == []


def test_a_broken_file_says_so_and_keeps_the_defaults(runtime_dir: Path, loki: FakeLoki) -> None:
    """The warning goes in front of line 1; everything else is as with no file."""
    payload = live(loki)
    default = shown(payload, runtime_dir, loki_url=loki.url, config={"wording": "long"})
    broken = shown(payload, runtime_dir, loki_url=loki.url, config="{not json")
    assert broken[0] == "⚠ config: not valid JSON │ " + default[0]
    assert broken[1:] == default[1:]


def test_mistakes_are_named(runtime_dir: Path) -> None:
    """One warning lists them all, each by the key or value that is wrong."""
    lines = shown(
        live(),
        runtime_dir,
        config={
            "levle": "lean",
            "layout": "wide",
            "wording": "loud",
            "show": {"cahce": False, "cost": "no"},
            "loki": True,
        },
    )
    assert lines[0].startswith(
        "⚠ config: unknown key 'levle', unknown layout 'wide', unknown wording 'loud', unknown"
        " name 'cahce', cost must be true or false, loki is not an http(s) URL │ "
    ), lines[0]


def test_statusline_level_overrides_the_file_for_one_session(runtime_dir: Path) -> None:
    """The variable wins over the file, unless it names no level: then a warning says so."""
    payload = live()
    assert "v2.1.353" not in "\n".join(
        shown(payload, runtime_dir, config={"level": "full"}, env={"STATUSLINE_LEVEL": "lean"})
    )
    lines = shown(payload, runtime_dir, config={"level": "lean"}, env={"STATUSLINE_LEVEL": "loud"})
    assert lines[0].startswith("⚠ STATUSLINE_LEVEL: unknown level 'loud' │ ")
    assert "v2.1.353" not in "\n".join(lines)  # the file's level stands


def test_without_a_loki_url_line_4_holds_the_limits_alone(
    runtime_dir: Path, loki: FakeLoki
) -> None:
    """No URL: no Loki figures, no warning, no request, and no Grafana to link the ID to."""
    payload = live(loki)
    for loki_url, config in (
        (None, None),  # none anywhere
        ("", {"loki": loki.url}),  # one in the file, turned off
    ):
        result = render(
            payload, columns=400, runtime_dir=runtime_dir, loki_url=loki_url, config=config
        )
        line4 = visible(result.stdout.splitlines()[3])
        assert re.fullmatch(
            r"5h:23%\(\S+\) ≤\d+%/h out \S+ │ 7d:79%\(\S+\) ≤[\d.]+%/d out \S+", line4
        ), line4
        assert "127.0.0.1" not in result.stdout
    assert loki.queries == []


def test_loki_is_asked_only_for_what_shows(runtime_dir: Path, loki: FakeLoki) -> None:
    """A hidden figure's sum is left out of the query, and with none left there is no query."""
    payload = live(loki)
    render(
        payload,
        columns=400,
        runtime_dir=runtime_dir,
        loki_url=loki.url,
        config={"level": "minimal", "show": {"errors": False}},
    )
    assert loki.queries == []  # nothing it feeds shows: not asked
    render(
        payload, columns=400, runtime_dir=runtime_dir, loki_url=loki.url, config={"level": "lean"}
    )
    assert asked(loki) == {"today", "err", "session"}  # the session sum checks today's
    loki.queries.clear()
    render(payload, columns=400, runtime_dir=runtime_dir, loki_url=loki.url, config={})
    assert asked(loki) == {"today", "h1", "w5h", "w7d", "session", "prompt", "prompt_n", "err"}


def test_a_cached_7_day_spend_shows_with_nothing_asked(runtime_dir: Path) -> None:
    """The 7-day sum is reused for a minute, so it can show with nothing asked of Loki.

    That happens when it is the only Loki figure shown and an old session's self-check runs
    in the background.
    """
    payload = live()
    reset = payload["rate_limits"]["seven_day"]["resets_at"]
    (runtime_dir / "claude-statusline-w7d").write_text(f"{reset} {int(time.time())} 99.5\n")
    [line] = shown(
        payload,
        runtime_dir,
        columns=200,
        loki_url="http://127.0.0.1:1/q",
        config={"level": "minimal", "show": {"errors": False, "7d.spend": True}},
        env={"STATUSLINE_SESSION_START": str(int(time.time()) - 200 * DAY)},
    )
    assert "7d:79%(" in line
    assert "$99.50" in line
    assert "telemetry" not in line


def test_without_rate_limits_the_cost_is_essential(runtime_dir: Path) -> None:
    """API billing: no limits to watch, so the cost is what counts, and lean shows it."""
    payload = live()
    assert "$13.87" not in "\n".join(shown(payload, runtime_dir, config={"level": "lean"}))
    del payload["rate_limits"]
    assert "$13.87" in "\n".join(shown(payload, runtime_dir, config={"level": "lean"}))


@pytest.mark.parametrize("level", ["minimal", "lean", "standard", "full"])
def test_every_level_renders_every_fixture(level: str, runtime_dir: Path, loki: FakeLoki) -> None:
    """From 6 columns to 166, each says something, with no warning and no unknown segment."""
    for fixture in FIXTURES:
        payload = load(fixture)
        loki.results = with_session(payload["cost"]["total_cost_usd"])
        for columns in (6, 80, 166):
            result = render(
                payload,
                columns=columns,
                runtime_dir=runtime_dir,
                loki_url=loki.url,
                config={"level": level},
            )
            assert (result.returncode, result.stderr) == (0, ""), (fixture, columns)
            assert result.stdout.strip(), (fixture, columns)
            assert "⚠ config" not in result.stdout, (fixture, columns)
            assert "unregistered" not in result.stdout, (fixture, columns)


def test_every_segment_drawn_has_its_name_line_and_tier_in_the_list() -> None:
    """Every `seg` call in the script names a segment that its SEGMENTS list has.

    The config and --list go by that list. A name it lacks shows as a problem at runtime;
    this finds one the fixtures never draw.
    """
    src = STATUSLINE.read_text()
    [block] = re.findall(r"^SEGMENTS=\(\n(.*?)^\)", src, re.DOTALL | re.MULTILINE)
    listed = {n: (line, int(t)) for n, line, t in re.findall(r"([\w.]+):(\w+):(\d)", block)}
    tiers: dict[str, set[str]] = {}
    for number, tier, quoted in re.findall(r'\bseg ([1-4]) (\S+) ("[^"]+"|[\w.]+)', src):
        name = quoted.strip('"')
        names = [name.replace("${label}", w).replace("$label", w) for w in ("5h", "7d")]
        if name == "$label":
            names.append("spend")  # the gateway's limit: no details
        for n in names if "label" in name else [name]:
            assert n in listed, (n, number)
            assert listed[n][0] == LINES[int(number) - 1], (n, number)
            tiers.setdefault(n, set()).add(tier)
    assert tiers.keys() == listed.keys(), set(listed) ^ set(tiers)
    for n, called in tiers.items():
        literal = {int(t) for t in called if t.isdigit()}
        assert not literal or listed[n][1] in literal, (n, called, listed[n])


def cli(runtime_dir: Path, *args: str) -> Result:
    """Run statusline.sh with options, as from a shell: no payload comes in."""
    return run(STATUSLINE, "", columns=100, runtime_dir=runtime_dir, loki_url=None, args=args)


def test_set_writes_the_file_and_list_reads_it(runtime_dir: Path) -> None:
    """The list says which key decided each segment; `name=` takes a key out again."""
    config = runtime_dir / "config.json"
    result = cli(runtime_dir, "--set", "level=lean", "money=false", "version=true")
    assert result.returncode == 0, result.stderr
    assert json.loads(config.read_text()) == {
        "level": "lean",
        "show": {"money": False, "version": True},
    }
    assert "level   lean (config) · layout compact · wording long · loki none" in result.stdout
    listing = cli(runtime_dir, "--list")
    assert listing.returncode == 0, listing.stderr
    for row in [
        r"cost +usage +standard +hidden \(show\.money\) +lean too",
        r"version +session +standard +shown \(show\.version\)",
        r"vim +session +lean +shown",
        r"id +session +full +hidden",
    ]:
        assert re.search(
            rf"^{row}$" if "lean too" not in row else rf"^{row}", listing.stdout, re.MULTILINE
        ), row
    cli(runtime_dir, "--set", "money=", "level=")
    assert json.loads(config.read_text()) == {"show": {"version": True}}
    cli(runtime_dir, "--set", "version=")
    assert json.loads(config.read_text()) == {}


def test_set_refuses_what_it_cannot_write_and_leaves_the_file(runtime_dir: Path) -> None:
    """A mistaken argument, or a file that is not JSON to start with, changes nothing."""
    config = runtime_dir / "config.json"
    config.write_text('{"level": "standard"}\n')
    for arg in [
        "level=huge",
        "cahce=false",
        "cache=maybe",
        "layout=wide",
        "layout=lines compact",
        "wording=longer",
        "loki=ftp://x",
        "nokey",
    ]:
        result = cli(runtime_dir, "--set", arg)
        assert result.returncode == REFUSED, arg
        assert result.stderr, arg
    assert config.read_text() == '{"level": "standard"}\n'
    config.write_text("{not json")
    result = cli(runtime_dir, "--set", "level=lean")
    assert result.returncode == 1
    assert "not valid JSON" in result.stderr
    assert config.read_text() == "{not json"
    listing = cli(runtime_dir, "--list")
    assert listing.returncode == 1
    assert "problems: config: not valid JSON" in listing.stdout


def test_set_takes_every_layout_that_json_lists(runtime_dir: Path) -> None:
    """The /sl command offers the layouts --json names, so the script has to know them all."""
    layouts = json.loads(printed(cli(runtime_dir, "--json")))["layouts"]
    for layout in layouts:
        assert f" · layout {layout} · " in printed(cli(runtime_dir, "--set", f"layout={layout}"))
        doc = json.loads(printed(cli(runtime_dir, "--json")))
        assert (doc["layout"], doc["layout_from"], doc["problems"]) == (layout, "config", [])
    listing = printed(cli(runtime_dir, "--list"))
    for layout in layouts:
        assert re.search(rf"^(?:layouts)? +{layout} +\S", listing, re.MULTILINE), listing


def test_set_takes_every_wording_that_json_lists(runtime_dir: Path) -> None:
    """The /sl command offers the wordings --json names; `wording=` goes back to the default."""
    for wording in json.loads(printed(cli(runtime_dir, "--json")))["wordings"]:
        listing = printed(cli(runtime_dir, "--set", f"wording={wording}"))
        assert f" · wording {wording} · " in listing
        assert json.loads((runtime_dir / "config.json").read_text()) == {"wording": wording}
        doc = json.loads(printed(cli(runtime_dir, "--json")))
        assert (doc["wording"], doc["problems"]) == (wording, [])
    assert " · wording long · " in printed(cli(runtime_dir, "--set", "wording="))
    assert json.loads((runtime_dir / "config.json").read_text()) == {}


def test_set_keeps_a_linked_file_linked(runtime_dir: Path, tmp_path: Path) -> None:
    """A config linked into a dotfiles folder is changed there, and stays a link here."""
    real = tmp_path / "dotfiles" / "statusline.json"
    real.parent.mkdir()
    real.write_text('{"layout": "compact"}')
    (runtime_dir / "config.json").symlink_to(real)
    assert cli(runtime_dir, "--set", "level=lean").returncode == 0
    assert (runtime_dir / "config.json").is_symlink()
    assert json.loads(real.read_text()) == {"layout": "compact", "level": "lean"}


def test_set_keeps_the_files_mode(runtime_dir: Path) -> None:
    """The file --set writes takes the old one's mode; a first file is 644, not mktemp's 600.

    It does so quietly, on macOS too, whose chmod has no --reference.
    """
    chosen, first = 0o640, 0o644
    config = runtime_dir / "config.json"
    config.write_text('{"layout": "compact"}\n')
    config.chmod(chosen)
    result = cli(runtime_dir, "--set", "level=lean")
    assert (result.returncode, result.stderr) == (0, "")
    assert json.loads(config.read_text()) == {"layout": "compact", "level": "lean"}
    assert stat.S_IMODE(config.stat().st_mode) == chosen
    config.unlink()
    result = cli(runtime_dir, "--set", "level=lean")
    assert (result.returncode, result.stderr) == (0, "")
    assert stat.S_IMODE(config.stat().st_mode) == first
    assert not list(runtime_dir.glob("config.json.*"))


def test_json_says_what_list_says_for_programs(runtime_dir: Path) -> None:
    """The /sl command reads --json, which is --list for programs.

    It has the config, and each segment with its line, its tier, the level that shows it,
    whether it shows now and which key decided.
    """
    (runtime_dir / "config.json").write_text(
        json.dumps({"level": "lean", "show": {"money": False, "version": True, "verison": True}})
    )
    doc = json.loads(printed(cli(runtime_dir, "--json")))
    # The release, as --version and --list's first line name it
    release = cli(runtime_dir, "--version").stdout
    assert release == f"claude-statusline {doc['version']}\n"
    assert cli(runtime_dir, "--list").stdout.startswith(release)
    apart = ("segments", "groups", "version", "layouts_about")
    assert {k: v for k, v in doc.items() if k not in apart} == {
        "config": str(runtime_dir / "config.json"),
        "exists": True,
        "level": "lean",
        "level_from": "config",
        "layout": "compact",
        "layout_from": "level",
        "wording": "long",
        "loki": None,
        "show": {"money": False, "version": True},
        "levels": ["minimal", "lean", "standard", "full"],
        "layouts": ["lines", "compact", "columns", "split", "single", "panel", "budget"],
        "layout_dir": str(runtime_dir / "layouts"),
        "wordings": ["short", "medium", "long"],
        "lines": ["where", "session", "usage", "account"],
        "problems": ["config: unknown name 'verison'"],
    }
    assert list(doc["layouts_about"]) == doc["layouts"]
    assert all(doc["layouts_about"].values())
    assert doc["groups"] == {
        "money": ["cost", "prompt", "hour", "today", "5h.spend", "7d.spend"],
        "limits": ["5h", "7d", "spend"],
    }
    segments = {s["name"]: s for s in doc["segments"]}
    assert segments["cost"] == {
        "name": "cost",
        "line": "usage",
        "tier": 1,
        "at": "standard",
        "shown": False,
        "placed": True,
        "by": "money",
        "note": "lean too without rate limits (API billing)",
    }
    assert segments["version"]["shown"]
    assert segments["version"]["by"] == "version"
    assert segments["dir"] == {
        "name": "dir",
        "line": "where",
        "tier": 0,
        "at": "lean",
        "shown": True,
        "placed": True,
        "by": None,
        "note": None,
    }
    # Row for row, what --list says
    listing = cli(runtime_dir, "--list").stdout
    for name, segment in segments.items():
        row = re.search(rf"^{re.escape(name)} +(\S+) +(\S+) +(shown|hidden)", listing, re.MULTILINE)
        assert row, name
        assert row.groups() == (
            segment["line"],
            segment["at"],
            "shown" if segment["shown"] else "hidden",
        ), name
    assert len(segments) == len(
        re.findall(r"^\S+ +(?:where|session|usage|account) ", listing, re.MULTILINE)
    )


def test_json_on_no_config_file_says_so(runtime_dir: Path) -> None:
    """The defaults stand then, and `exists` tells them from a file that says the same."""
    doc = json.loads(cli(runtime_dir, "--json").stdout)
    assert (doc["exists"], doc["level"], doc["level_from"], doc["show"], doc["problems"]) == (
        False,
        "full",
        "default",
        {},
        [],
    )
