# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""Run statusline.sh on payloads, as Claude Code runs it.

Known defects are strict xfails: when a fix lands, the test passes, strict turns that into a
failure, and the marker has to come off with the fix.
"""

from __future__ import annotations

import itertools
import json
import os
import platform
import re
import time
import unicodedata
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import pytest

from goldens import NOW
from statusline import (
    DAY,
    HOUR,
    LINES,
    MINUTE,
    STATUSLINE,
    SUMS,
    command,
    load,
    printed,
    render,
    shown,
    visible,
    width,
    with_session,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from statusline import FakeLoki, JsonObject

FIXTURES = ["live-2.1.353.json", "live-2.1.351.json", "startup-2.1.351.json", "docs-example.json"]

# Numbers that are only shown, as they come: nothing is worked out from them in Bash
SHOWN_AS_THEY_COME = {"number", "tools_added", "tools_removed", "system_char_delta"}
# Numbers that are added up: if one is not a number, neither is the sum
ADDED_UP = {"input_tokens", "cache_creation_input_tokens"}


def numbers(node: JsonObject, *path: str) -> Iterator[tuple[str, ...]]:
    """Yield where the payload has a number that may be worked with."""
    for key, value in node.items():
        if isinstance(value, dict):
            yield from numbers(value, *path, key)
        elif type(value) in (int, float) and key not in SHOWN_AS_THEY_COME:
            yield (*path, key)


def replaced(payload: JsonObject, path: tuple[str, ...], value: object) -> JsonObject:
    """Return the payload with another value at a path."""
    node = payload
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return payload


@pytest.mark.parametrize("fixture", FIXTURES)
def test_each_payload_renders_four_clean_lines(
    fixture: str, runtime_dir: Path, loki: FakeLoki
) -> None:
    """What a payload leaves out never shows as jq's null, NaN or inf."""
    payload = load(fixture)
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    lines = shown(payload, runtime_dir, columns=200, loki_url=loki.url)
    assert len(lines) == len(LINES)
    assert not re.search(r"\b(null|NaN|inf)\b", "\n".join(lines))


@pytest.mark.parametrize(
    ("path", "odd"),
    list(zip(numbers(load("docs-example.json")), itertools.cycle(["x", "1e9", []]), strict=False)),
    ids=lambda part: ".".join(part) if isinstance(part, tuple) else repr(part),
)
def test_a_number_that_is_not_one_reads_as_missing(
    path: tuple[str, ...], odd: object, runtime_dir: Path
) -> None:
    """No calculation fails halfway, which would print an error and leave half a value."""
    missing = path[:-1] if path[-1] in ADDED_UP else path
    odd_one, without = (
        shown(
            replaced(load("docs-example.json", now=NOW), where, value),
            runtime_dir,
            env={"STATUSLINE_NOW": str(NOW)},
        )
        for where, value in ((path, odd), (missing, None))
    )
    assert odd_one == without


def test_a_whole_number_may_come_with_decimals(runtime_dir: Path) -> None:
    """JSON has one kind of number, and Bash works with whole ones."""
    clock = {"STATUSLINE_NOW": str(NOW)}
    payload = load("docs-example.json", now=NOW)
    whole = shown(payload, runtime_dir, env=clock)
    for *parents, field in (
        ("rate_limits", "five_hour", "resets_at"),
        ("prompt_cache", "expires_at"),
        ("prompt_cache", "miss_recache_tokens"),
        ("context_window", "total_input_tokens"),
        ("cost", "total_duration_ms"),
        ("cost", "total_lines_added"),
    ):
        node = payload
        for key in parents:
            node = node[key]
        node[field] += 0.5
    assert shown(payload, runtime_dir, env=clock) == whole


def test_documented_fields_reach_the_display(runtime_dir: Path, loki: FakeLoki) -> None:
    """The docs' full example carries every documented field the script reads."""
    text = "\n".join(shown(load("docs-example.json"), runtime_dir, loki_url=loki.url))
    for expected in [
        "directory",
        "anthropics/claude-code",
        "my-session",
        " NORMAL ",
        "wt:my-feature ⇐ main",
        "PR #1234 pending",
        "Opus · effort:high · 🧠",
        "agent:security-reviewer",
        "v2.1.90",
        "15k / 200k",
        "+13k",
        "$0.012",
        "cache 91% 1h",
        "· 2 misses (310k) · 1 rebuild",
        "+156/-23",
        "⏱ 45s (api 5%)",
        "5h:24%(",
        "7d:41%(",
        "spend:63%(",
    ]:
        assert expected in text, expected


def test_line_4_sums_loki(runtime_dir: Path, loki: FakeLoki) -> None:
    """Each sum shows in its own segment, today's and the prompt's with their parts."""
    payload = load("live-2.1.351.json")
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    line4 = shown(payload, runtime_dir, loki_url=loki.url)[3]
    for expected in [
        "prompt $1.30 · 12 req (agents 0.40)",
        "🔥 $3.00/h",
        "today $15.00 (headless 2.25 · agents 1.50 · aux 0.75)",
        "⚠ 3 API errors/1h (429×2 529×1)",
    ]:
        assert expected in line4, (expected, line4)
    # Each limit window carries what was spent in it: used, countdown, spend, allowance
    assert re.search(r"5h:24%\(\d+h\d\dm\) \$6\.00 ≤\d+%/h", line4), line4
    assert re.search(r"7d:71%\(\dd\d\dh\) \$40\.00 ≤[\d.]+%/d", line4), line4


def test_line_4_marks_floors_when_loki_falls_behind(runtime_dir: Path, loki: FakeLoki) -> None:
    """Loki a dollar short of line 3's cost is missing events, so its sums are marked ≥."""
    payload = load("live-2.1.351.json")
    loki.results = with_session(payload["cost"]["total_cost_usd"] - 1.0)
    # Behind since 30 s ago: past the 20 s grace that covers the exporter's batching.
    marker = runtime_dir / f"claude-statusline-loki-{payload['session_id']}"
    marker.write_text(f"{int(time.time()) - 30}\n")
    line4 = shown(payload, runtime_dir, loki_url=loki.url)[3]
    assert "today ≥$15.00 ⚠ loki −$1.00" in line4
    assert re.search(r"5h:24%\([^)]*\) ≥\$6\.00 ", line4), line4


def test_unreachable_loki_says_so_and_keeps_the_limits(runtime_dir: Path) -> None:
    """The rate limits come from the payload, not Loki, so they stay; no dollar figure does."""
    lines = shown(load("live-2.1.351.json"), runtime_dir, columns=200)
    assert len(lines) == len(LINES)
    assert re.fullmatch(
        r"⚠ telemetry unreachable │ 5h:24%\(\S+\) ≤\d+%/h out \S+ │ "
        r"7d:71%\(\S+\) ≤[\d.]+%/d out \S+",
        lines[3],
    ), lines[3]


@pytest.mark.parametrize("fixture", ["live-2.1.353.json", "live-2.1.351.json", "docs-example.json"])
def test_rate_limits_sit_on_line_4_not_line_3(
    fixture: str, runtime_dir: Path, loki: FakeLoki
) -> None:
    """Line 3 is this session's; the limits are the account's, beside line 4's spend."""
    payload = load(fixture)
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    _, _, line3, line4 = shown(payload, runtime_dir, loki_url=loki.url)
    for limit in ("5h:", "7d:"):
        assert limit not in line3
        assert limit in line4


@pytest.mark.parametrize("fixture", ["live-2.1.353.json", "live-2.1.351.json", "docs-example.json"])
def test_no_line_reaches_claude_codes_cut(fixture: str, runtime_dir: Path, loki: FakeLoki) -> None:
    """Claude Code cuts a line wider than COLUMNS - 4 with '…', so none may be, down to 60.

    That width was measured on 2.1.351 and 2.1.353, and is the one the statusline docs give.
    """
    payload = load(fixture)
    loki.results = with_session(payload["cost"]["total_cost_usd"])

    def cut(columns: int) -> list[tuple[int, str]]:
        folder = runtime_dir / str(columns)  # one each, so that they can render side by side
        folder.mkdir()
        lines = shown(payload, folder, columns=columns, loki_url=loki.url)
        return [(columns, line) for line in lines if width(line) > columns - 4]

    with ThreadPoolExecutor() as pool:
        assert not [line for lines in pool.map(cut, range(60, 201)) for line in lines]


@pytest.mark.parametrize(
    "name",
    [
        "login flow",
        "登录流程的超时处理",
        "ログインの修正",
        "로그인 흐름",
        unicodedata.normalize("NFD", "résumé für ČVUT"),  # each accent a character of its own
        unicodedata.normalize("NFD", "ガギの修正 로그인"),  # the voicing marks and jamo too
        "🚀 ship it ✅",
        "🆕 build 🟢 🈁",
        "👩‍💻 dev 👍🏽 🇨🇿",  # one emoji of three characters, then two of two
        "❤️ and ⚠️",  # narrow symbols that a variation selector makes emoji
    ],
)
def test_a_name_counts_as_the_columns_it_takes(name: str, runtime_dir: Path) -> None:
    """A line of exactly the width that shows stays whole; a column less, and a segment drops.

    So the script counts every one of these names as wcwidth does: neither by characters nor
    by bytes.
    """
    payload = load("live-2.1.353.json")
    payload["session_name"] = name
    whole = shown(payload, runtime_dir)[1]
    assert name in whole
    assert shown(payload, runtime_dir, columns=width(whole) + 4)[1] == whole
    assert width(shown(payload, runtime_dir, columns=width(whole) + 3)[1]) < width(whole)


def test_a_narrow_terminal_still_exits_0_with_output(runtime_dir: Path, loki: FakeLoki) -> None:
    """Essentials overflow rather than drop, so even a very narrow terminal gets its four lines.

    They go on in more rows, up to a sixth of the terminal's 40. The status matters as much:
    Claude Code shows nothing unless the script exits 0.
    """
    payload = load("live-2.1.353.json")
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    for columns in (6, 12, 24, 40):
        lines = shown(payload, runtime_dir, columns=columns, loki_url=loki.url)
        assert len(LINES) <= len(lines) <= 40 // 6, (columns, lines)


def where(payload: JsonObject, runtime_dir: Path, home: str = "/nonexistent") -> str:
    """Return line 1's first segment."""
    return shown(payload, runtime_dir, env={"HOME": home})[0].split(" │ ")[0]


def test_line_1_shows_the_working_directory(runtime_dir: Path) -> None:
    """The path follows Claude's cd, with ~ for $HOME; outside the project, it names it."""
    payload = load("live-2.1.353.json")  # project and cwd: /nonexistent/claude-statusline
    assert where(payload, runtime_dir) == "~/claude-statusline"
    assert where(payload, runtime_dir, home="/elsewhere") == "/nonexistent/claude-statusline"
    payload["workspace"]["current_dir"] = "/nonexistent/claude-statusline/tests"
    assert where(payload, runtime_dir) == "~/claude-statusline/tests"
    payload["workspace"]["current_dir"] = "/nonexistent/other"
    assert where(payload, runtime_dir) == "~/other (project claude-statusline)"
    payload["workspace"]["current_dir"] = "/nonexistent"
    assert where(payload, runtime_dir) == "~ (project claude-statusline)"


def repo_segment(payload: JsonObject, runtime_dir: Path) -> tuple[str, list[str]]:
    """Return line 1's repository segment as shown, and the web links the line carries."""
    line1 = printed(render(payload, columns=400, runtime_dir=runtime_dir)).splitlines()[0]
    links = re.findall(r"\x1b\]8;;(https://[^\x07]+)\x07", line1)
    return visible(line1).split(" │ ")[1], links


def test_repo_shows_host_and_owner_even_when_its_name_is_the_directorys(runtime_dir: Path) -> None:
    """Leaving the segment out when the name repeats would hide whose repository it is."""
    payload = load("live-2.1.353.json")  # directory and repo both claude-statusline
    assert repo_segment(payload, runtime_dir) == (
        "github.com/Machai-Kydoimos/claude-statusline",
        ["https://github.com/Machai-Kydoimos/claude-statusline"],
    )


def test_repo_on_gitlab_shows_its_host_and_group(runtime_dir: Path) -> None:
    """A GitLab project, nested group included, shows as host/group/name."""
    payload = load("live-2.1.353.json")
    payload["workspace"]["repo"] = {
        "host": "gitlab.example.org",
        "owner": "group/subgroup",
        "name": "claude-statusline",
    }
    assert repo_segment(payload, runtime_dir) == (
        "gitlab.example.org/group/subgroup/claude-statusline",
        ["https://gitlab.example.org/group/subgroup/claude-statusline"],
    )
    payload["workspace"]["repo"]["host"] = "gitlab-work"  # an ssh alias: no web page
    assert repo_segment(payload, runtime_dir) == (
        "gitlab-work/group/subgroup/claude-statusline",
        [],
    )


GRAFANA_LOKI = "http://127.0.0.1:1/api/datasources/proxy/uid/loki/loki/api/v1/query"


def test_session_id_links_to_its_events_in_grafana(runtime_dir: Path) -> None:
    """The link opens Grafana's Explore on this session's events, from its start."""
    start = int(time.time()) - 5000
    result = render(
        load("live-2.1.353.json"),
        columns=200,
        runtime_dir=runtime_dir,
        loki_url=GRAFANA_LOKI,
        env={"STATUSLINE_SESSION_START": str(start)},
    )
    line2 = printed(result).splitlines()[1]
    assert visible(line2).startswith("Claude Code statusline development │ id:22222222 │ ")
    [url] = re.findall(r"\x1b\]8;;([^\x07]+)\x07[^\x1b]*\x1b\[2mid:", line2)
    base, _, query = url.partition("?")
    assert base == "http://127.0.0.1:1/explore"
    params = urllib.parse.parse_qs(query)
    pane = json.loads(params["panes"][0])["sl"]
    assert pane["datasource"] == "loki"
    assert pane["queries"][0]["expr"] == (
        '{service_name="claude-code"} | session_id="22222222-3333-4444-8555-666666666666"'
    )
    assert pane["range"]["from"] == f"{start}000"  # from the session's start


def test_session_id_is_plain_without_grafana(runtime_dir: Path) -> None:
    """Loki reached directly, not through Grafana's proxy, gives no Grafana to link to."""
    result = render(
        load("live-2.1.353.json"),
        columns=200,
        runtime_dir=runtime_dir,
        loki_url="http://127.0.0.1:1/loki/api/v1/query",
    )
    line2 = printed(result).splitlines()[1]
    assert "id:22222222" in visible(line2)
    assert "\x1b]8;;" not in line2


SUM = re.compile(r'\[(\d+)s\](?: offset (\d+)s)?\)\), "w", "(\w+)"')


def sums(loki: FakeLoki) -> dict[str, list[tuple[int, int]]]:
    """List every sum the fake Loki was asked for, by label, as (range, offset) in seconds."""
    found: dict[str, list[tuple[int, int]]] = {}
    for path in loki.queries:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("query", [""])[0]
        for rng, off, label in SUM.findall(query):
            found.setdefault(label, []).append((int(rng), int(off or 0)))
    return found


def test_each_figure_covers_the_time_it_says(runtime_dir: Path, loki: FakeLoki) -> None:
    """The last hour, each limit's window so far, and today since midnight, the local one."""
    payload = load("live-2.1.353.json", now=NOW)
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    env = {
        "STATUSLINE_NOW": str(NOW),
        "STATUSLINE_SESSION_START": str(NOW - HOUR),
        "TZ": "IST-5:30",  # 09:56:40, where it is 04:26:40 in UTC
    }
    shown(payload, runtime_dir, loki_url=loki.url, env=env)
    limits = payload["rate_limits"]
    for label, start in (
        ("h1", NOW - HOUR),
        ("err", NOW - HOUR),
        ("w5h", limits["five_hour"]["resets_at"] - 5 * HOUR),
        ("w7d", limits["seven_day"]["resets_at"] - 7 * DAY),
        ("today", NOW - (9 * HOUR + 56 * MINUTE + 40)),
    ):
        assert sums(loki)[label] == [(NOW - start, 0)], label


# The session sum: from the session's start while it is young, then from a boundary an
# hour back whose closed part is kept on disk, filled and moved by a background run.


def session_file(runtime_dir: Path, payload: JsonObject) -> Path:
    """Return the path where the script keeps a session's boundary and its sum up to it."""
    name = f"session-{payload['session_id']}"
    return runtime_dir / "state" / "claude-statusline" / name


def wait_for(path: Path, timeout: float = 10.0) -> str:
    """Return a file's text as soon as the background run has written it."""
    end = time.time() + timeout
    while time.time() < end:
        if path.exists():
            return path.read_text()
        time.sleep(0.05)
    pytest.fail(f"{path} never appeared")


def shown_at(payload: JsonObject, runtime_dir: Path, loki: FakeLoki, started: int) -> list[str]:
    """Render a payload whose session began at `started`, and return its lines as shown."""
    env = {"STATUSLINE_SESSION_START": str(started)}
    return shown(payload, runtime_dir, loki_url=loki.url, env=env)


def test_a_young_session_sums_from_its_start(runtime_dir: Path, loki: FakeLoki) -> None:
    """It is cheap to sum whole, so nothing is kept on disk and no background run starts."""
    payload = load("live-2.1.353.json")
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    shown_at(payload, runtime_dir, loki, int(time.time()) - HOUR)
    [(rng, off)] = sums(loki)["session"]
    assert HOUR + MINUTE <= rng <= HOUR + MINUTE + 5  # the hour, plus a minute's margin
    assert off == 0
    assert not session_file(runtime_dir, payload).parent.exists()  # nothing kept, no job


def birth_time_recorded(path: Path) -> bool:
    """Tell whether the filesystem keeps a file's birth time: macOS's does; Linux's may not."""
    if platform.system() == "Darwin":
        return True
    born = command("stat", "-c", "%W", path).stdout.strip()
    return born.isdigit() and int(born) > 0


def test_a_session_starts_when_its_transcript_was_made(runtime_dir: Path, loki: FakeLoki) -> None:
    """Without STATUSLINE_SESSION_START, the start is the transcript's birth time.

    GNU stat reads it on Linux, /usr/bin/stat on macOS. Unread, it would be a week back.
    """
    transcript = runtime_dir / "transcript.jsonl"
    transcript.write_text("{}\n")
    if not birth_time_recorded(transcript):
        pytest.skip("this filesystem records no birth time")
    payload = load("live-2.1.353.json")
    payload["transcript_path"] = str(transcript)
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    shown(payload, runtime_dir, loki_url=loki.url)
    [(rng, off)] = sums(loki)["session"]
    assert MINUTE <= rng <= MINUTE + 30  # made just now, plus a minute's margin
    assert off == 0


def test_an_old_session_asks_loki_only_since_its_boundary(
    runtime_dir: Path, loki: FakeLoki
) -> None:
    """The sum on disk and the short tail Loki adds stand in for the session's 200 days."""
    payload = load("live-2.1.353.json")
    cost = payload["cost"]["total_cost_usd"]
    state = session_file(runtime_dir, payload)
    state.parent.mkdir(parents=True)
    state.write_text(f"{int(time.time()) - 30 * MINUTE} 4000000\n")  # $4.00 up to half an hour ago
    loki.results = with_session(cost - 4.0)
    line4 = shown_at(payload, runtime_dir, loki, int(time.time()) - 200 * DAY)[3]
    assert "≥" not in line4  # $4.00 on disk + the tail = line 3's cost
    for label, ranges in sums(loki).items():  # 200 days old, yet no sum reaches back
        assert all(rng <= 7 * DAY + MINUTE for rng, _ in ranges), (label, ranges)
    [(rng, _)] = sums(loki)["session"]
    assert 30 * MINUTE <= rng <= 30 * MINUTE + 5
    # A dollar short of line 3, for longer than the grace period: the floors show
    loki.results = with_session(cost - 5.0)
    marker = runtime_dir / f"claude-statusline-loki-{payload['session_id']}"
    marker.write_text(f"{int(time.time()) - 30}\n")
    line4 = shown_at(payload, runtime_dir, loki, int(time.time()) - 200 * DAY)[3]
    assert "today ≥$15.00 ⚠ loki −$1.00" in line4


def test_an_old_session_without_its_sum_fills_it_in_the_background(
    runtime_dir: Path, loki: FakeLoki
) -> None:
    """The first render starts one run that sums all but the last hour, and doesn't wait."""
    payload = load("live-2.1.353.json")
    started = int(time.time()) - 200 * DAY
    loki.results = [*SUMS, ({"w": "session_closed"}, 7.25)]
    line4 = shown_at(payload, runtime_dir, loki, started)[3]
    assert "≥" not in line4
    assert "session" not in sums(loki)  # no self-check until it lands
    boundary, total = wait_for(session_file(runtime_dir, payload)).split()
    assert int(boundary) == pytest.approx(time.time() - HOUR, abs=30)
    assert total == "7250000"
    [(rng, off)] = sums(loki)["session_closed"]  # the session up to an hour ago, once
    assert off == HOUR
    assert rng == pytest.approx(time.time() - HOUR - (started - MINUTE), abs=30)
    loki.results = with_session(payload["cost"]["total_cost_usd"] - 7.25)
    line4 = shown_at(payload, runtime_dir, loki, started)[3]
    assert "≥" not in line4
    [(rng, _)] = sums(loki)["session"]  # and from then on, only the last hour
    assert HOUR <= rng <= HOUR + 30


def test_the_boundary_moves_forward_once_two_hours_back(runtime_dir: Path, loki: FakeLoki) -> None:
    """A background run adds what lies between the old boundary and an hour ago to the sum."""
    payload = load("live-2.1.353.json")
    state = session_file(runtime_dir, payload)
    state.parent.mkdir(parents=True)
    state.write_text(f"{int(time.time()) - 3 * HOUR} 1000000\n")
    loki.results = [*SUMS, ({"w": "session_closed"}, 2.5)]
    shown_at(payload, runtime_dir, loki, int(time.time()) - 200 * DAY)
    assert "session" not in sums(loki)  # the tail would be three hours: moved first
    end = time.time() + 10
    while state.read_text().split()[1] == "1000000" and time.time() < end:
        time.sleep(0.05)
    boundary, total = state.read_text().split()
    assert int(boundary) == pytest.approx(time.time() - HOUR, abs=30)
    assert total == "3500000"
    [(rng, off)] = sums(loki)["session_closed"]
    assert off == HOUR
    assert rng == pytest.approx(2 * HOUR, abs=5)  # from the old boundary to an hour ago


def test_a_failing_loki_is_asked_again_only_after_five_minutes(runtime_dir: Path) -> None:
    """The background run fails at once against an unreachable Loki, so nothing lands."""
    payload = load("live-2.1.353.json")
    env = {"STATUSLINE_SESSION_START": str(int(time.time()) - 200 * DAY)}
    attempt = session_file(runtime_dir, payload).with_suffix(".try")
    shown(payload, runtime_dir, env=env)
    assert int(attempt.read_text()) == pytest.approx(time.time(), abs=5)
    attempt.write_text(f"{int(time.time()) - 100}\n")
    shown(payload, runtime_dir, env=env)
    assert int(attempt.read_text()) == pytest.approx(time.time() - 100, abs=5)  # not again yet
    attempt.write_text(f"{int(time.time()) - 400}\n")
    shown(payload, runtime_dir, env=env)
    assert int(attempt.read_text()) == pytest.approx(time.time(), abs=5)  # again


def test_the_first_prompt_after_a_resume_is_bounded(runtime_dir: Path, loki: FakeLoki) -> None:
    """Not summed from the session's start, 200 days back, but from when it appeared."""
    payload = load("live-2.1.353.json")
    started = int(time.time()) - 200 * DAY
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    waiting = {k: v for k, v in payload.items() if k != "prompt_id"}  # resumed, no prompt yet
    shown_at(waiting, runtime_dir, loki, started)
    shown_at(payload, runtime_dir, loki, started)
    prompt = [rng for rng, _ in sums(loki)["prompt"]]
    assert all(rng <= 2 * MINUTE + 5 for rng in prompt), prompt
    # With no render on record at all, the fallback stops a day back
    (runtime_dir / f"claude-statusline-prompt-{payload['session_id']}").unlink()
    loki.queries.clear()
    shown_at(payload, runtime_dir, loki, started)
    prompt = [rng for rng, _ in sums(loki)["prompt"]]
    assert all(rng == pytest.approx(DAY + 2 * MINUTE, abs=5) for rng in prompt), prompt


def update_notice(runtime_dir: Path, text: str, age: float = 0) -> None:
    """Write the update checker's notice file, dated `age` seconds ago."""
    path = runtime_dir / "cache" / "otel-lgtm-updates" / "notice"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (time.time() - age,) * 2)


def test_an_update_notice_shows_at_the_end_of_line_4(runtime_dir: Path) -> None:
    """Its text shows, marked as urgent as its level says; its details stay out."""
    update_notice(runtime_dir, "security|otel-lgtm 0.45 fixes CVE-2026-1234|details\n")
    line4 = shown(load("live-2.1.353.json"), runtime_dir)[3]
    assert line4.endswith("⚠ otel-lgtm 0.45 fixes CVE-2026-1234"), line4


def test_an_update_check_older_than_three_days_says_it_is_stale(runtime_dir: Path) -> None:
    """The notice file's mtime is the last good check, read by file_time on either OS."""
    update_notice(runtime_dir, "info|otel-lgtm 0.45 is out|details\n", age=4 * DAY + MINUTE)
    line4 = shown(load("live-2.1.353.json"), runtime_dir)[3]
    assert line4.endswith("update check stale (4d)"), line4
    assert "0.45 is out" not in line4


BASH_NEEDED = 5


def bash_before_5() -> str | None:
    """Return /bin/bash when it predates 5, as macOS's 3.2 does, or None where it is newer."""
    try:
        major = command("/bin/bash", "-c", "echo ${BASH_VERSINFO[0]}").stdout.strip()
    except OSError:
        return None
    return "/bin/bash" if major.isdigit() and int(major) < BASH_NEEDED else None


@pytest.mark.skipif(bash_before_5() is None, reason="/bin/bash is 5 or later (macOS has 3.2)")
def test_a_bash_before_5_shows_how_to_get_one() -> None:
    """On macOS the system's bash runs the script when nothing newer is first on the PATH.

    The status line then says what to install; /sl, which runs --json, gets it on stderr.
    --version still answers, so a report can say which release it is.
    """
    old = bash_before_5()
    assert old, "skipped where there is none"
    hint = command(old, STATUSLINE, stdin=json.dumps(load("live-2.1.353.json")))
    assert hint.returncode == 0
    assert hint.stdout.startswith("claude-statusline needs bash 5 or later")
    listed = command(old, STATUSLINE, "--json")
    assert listed.returncode == 1
    assert listed.stdout == ""
    assert "brew install bash" in listed.stderr
    version = command(old, STATUSLINE, "--version")
    assert version.returncode == 0
    assert re.fullmatch(r"claude-statusline \d+\.\d+\.\d+\n", version.stdout), version
