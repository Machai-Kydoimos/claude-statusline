# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""The three wordings of each value, the names that are cut, and the icons.

Rows are fitted with their short words, and longer ones take only the room that is left. So no
wording may cost a value its place, and the widths that the script reckons with have to be the
ones on screen, whatever the words and the icons are.
"""

from __future__ import annotations

import copy
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, NamedTuple

import pytest
from wcwidth import wcswidth

from goldens import NOW
from screenshots import LINK, Demo, demo_repo
from statusline import (
    DAY,
    HOUR,
    MINUTE,
    SAVED_700K,
    STATUSLINE,
    FakeLoki,
    command,
    load,
    printed,
    run,
    visible,
    with_session,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from statusline import JsonObject

WORDINGS = ("short", "medium", "long")
LAYOUTS = ("lines", "compact", "columns", "split", "single", "panel", "budget")
ROOMY = 600  # columns in which every row has room for its long words
EDGE = 4  # the columns that Claude Code takes of the terminal's


def rows(
    payload: JsonObject,
    runtime_dir: Path,
    columns: int = ROOMY,
    lines: int = 40,
    script: Path = STATUSLINE,
    **config: object,
) -> list[str]:
    """Render a payload at the fixed clock, and return its rows as the terminal shows them.

    Without a "loki" in the config there is none, and no figures of its.
    """
    result = run(
        script,
        json.dumps(payload),
        columns=columns,
        runtime_dir=runtime_dir,
        loki_url=None,
        config=config,
        settings=SAVED_700K,
        env={
            "LINES": str(lines),
            "STATUSLINE_NOW": str(NOW),
            "STATUSLINE_SESSION_START": str(NOW - HOUR),
        },
    )
    return [visible(row) for row in printed(result).splitlines()]


def layout(runtime_dir: Path, *names: list[str]) -> None:
    """Write the layout `mine`: these rows, and nothing else."""
    folder = runtime_dir / "layouts"
    folder.mkdir(exist_ok=True)
    (folder / "mine.json").write_text(json.dumps({"rows": names}))


def changed(payload: JsonObject, changes: JsonObject) -> JsonObject:
    """Copy a payload with these values in it, by dotted path."""
    payload = copy.deepcopy(payload)
    for path, value in changes.items():
        *parents, last = path.split(".")
        node = payload
        for key in parents:
            node = node.setdefault(key, {})
        node[last] = value
    return payload


class Value(NamedTuple):
    """A segment with its details, and what it reads in each wording."""

    segment: str
    short: str
    medium: str
    long: str
    changes: JsonObject = {}  # noqa: RUF012 (never changed)
    fixture: str = "live-2.1.353.json"


def same(segment: str, text: str, changes: JsonObject | None = None, fixture: str = "") -> Value:
    """Make a value that reads the same in every wording."""
    return Value(segment, text, text, text, changes or {}, fixture or DOCS)


DOCS = "docs-example.json"  # the statusline docs' own payload, with every field that they name
BAR = "███░░░░░░░ 33%"
# What a payload says of a cache that has gone cold, or is about to
COLD = {"prompt_cache.warm": False, "prompt_cache.expires_at": NOW - 5}
SOON = {"prompt_cache.expires_at": NOW + 8 * MINUTE, "prompt_cache.recache_tokens_if_cold": 230_000}

VALUES = {
    "dir": Value(
        "dir",
        "/work/directory (project other) +1 dir",
        "/work/directory (project other) +1 dir",
        "/work/directory (project other) +1 added dir",
        {
            "cwd": "/work/directory",
            "workspace.current_dir": "/work/directory",
            "workspace.project_dir": "/work/other",
            "workspace.added_dirs": ["/srv/shared"],
        },
    ),
    "repo": same("repo", "github.com/anthropics/claude-code"),
    "worktree": Value(
        "worktree",
        "wt:my-feature ⇐ main",
        "worktree my-feature from main",
        "worktree my-feature from main",
        {},
        DOCS,
    ),
    "pr": Value("pr", "PR #1234 pending", "PR #1234 pending", "PR #1234 review pending", {}, DOCS),
    "pr with changes asked for": Value(
        "pr",
        "PR #1234 changes",
        "PR #1234 changes",
        "PR #1234 changes requested",
        {"pr.review_state": "changes_requested"},
        DOCS,
    ),
    "pr approved": same("pr", "PR #1234 approved", {"pr.review_state": "approved"}),
    # GitLab's stands for any open state but a mergeable one, so no review is claimed of it
    "merge request": same("pr", "MR !1234 pending", {"pr.kind": "mr"}),
    "name": Value("name", "my-session", "my-session", "session: my-session", {}, DOCS),
    "id": Value("id", "id:22222222", "session 22222222", "session ID 22222222"),
    "vim": same("vim", " NORMAL "),
    "model": Value(
        "model",
        "Opus 5.5 · effort:max · 🧠",
        "Opus 5.5 · max effort · 🧠",
        "Opus 5.5 · max effort · 🧠 thinking",
    ),
    "fast mode": Value(
        "model",
        "Opus 5.5 · ⚡fast",
        "Opus 5.5 · ⚡fast",
        "Opus 5.5 · ⚡ fast mode",
        {"fast_mode": True, "effort": None, "thinking.enabled": False},
    ),
    "agent": Value(
        "agent",
        "agent:security-reviewer",
        "agent security-reviewer",
        "agent security-reviewer",
        {},
        DOCS,
    ),
    "remote": Value(
        "remote", "remote", "remote control", "remote control on", {"remote.session_id": "x"}
    ),
    "style": Value(
        "style",
        "style:Explanatory",
        "style Explanatory",
        "output style Explanatory",
        {"output_style.name": "Explanatory"},
    ),
    "version": Value("version", "v2.1.353", "CC v2.1.353", "Claude Code 2.1.353"),
    "context": Value(
        "context",
        f"ctx {BAR} 229k / 700k · compacts ~667k (23% of 1M) +7.5k",
        f"context {BAR} · 229k of 700k · compacts at ~667k (23% of 1M) +7.5k",
        f"context {BAR} · 229k of 700k tokens · auto-compacts at ~667k (23% of the 1M window)"
        " · last request +7.5k",
    ),
    "cost": Value(
        "cost",
        "$13.87 · $0.41/h",
        "session $13.87 · avg $0.41/h",
        "session cost $13.87 · avg $0.41/h",
    ),
    "cost from a dollar up, rounded": Value(  # 1 / (3500 / 3600) = 1.0286
        "cost",
        "$1.00 · $1.03/h",
        "session $1.00 · avg $1.03/h",
        "session cost $1.00 · avg $1.03/h",
        {"cost.total_cost_usd": 1, "cost.total_duration_ms": 3_500_000},
    ),
    "cache": Value(
        "cache", "cache 96% 1h", "cache 96% hits · 1h", "prompt cache 96% hits · lasts 1h"
    ),
    "cache with misses": Value(
        "cache",
        "cache 91% 1h · 2 misses (310k) · 1 rebuild",
        "cache 91% hits · 1h · 2 misses re-cached 310k 1m ago · 1 rebuild",
        "prompt cache 91% hits · lasts 1h · 2 misses (tools 2) re-cached 310k, last 1m ago"
        " (tools +2/−0) · 1 rebuild",
        {},
        DOCS,
    ),
    "cache about to be cold": Value(
        "cache",
        "cache 96% cold in 8m (150k)",
        "cache 96% hits · cold in 8m (150k)",
        "prompt cache 96% hits · cold in 8m (re-caches 150k)",
        {
            **SOON,
            "prompt_cache.recache_tokens_if_cold": 150_000,
            "context_window.total_input_tokens": 150_000,
        },
    ),
    "cache about to be compacted": Value(
        "cache",
        "cache 96% compacts in 3m (230k)",
        "cache 96% hits · compacts in 3m (230k)",
        "prompt cache 96% hits · compacts in 3m (230k tokens)",
        SOON,
    ),
    "cache cold": Value(
        "cache",
        "cache COLD (expired) re-caches 230k",
        "cache COLD (expired) re-caches 230k",
        "prompt cache COLD (expired) · next request re-caches 230k",
        {**COLD, "prompt_cache.recache_tokens_if_cold": 230_000},
    ),
    "diff": Value("diff", "+550/-10", "+550/-10 lines", "+550/-10 lines"),
    "duration": Value(
        "duration",
        "⏱ 33h30m (api 2%)",
        "⏱ open 33h30m (api 2%)",
        "⏱ open 33h30m (2% waiting on the API)",
    ),
    "duration with the API's share rounded": Value(  # 2 of 3 is 66.7%
        "duration",
        "⏱ 50m (api 67%)",
        "⏱ open 50m (api 67%)",
        "⏱ open 50m (67% waiting on the API)",
        {"cost.total_duration_ms": 3_000_000, "cost.total_api_duration_ms": 2_000_000},
    ),
    "5h": Value(
        "5h",
        "5h:23%(4h26m) ≤17%/h out 1h53m",
        "5h limit 23% · resets 4h26m · ≤17%/h · out in 1h53m",
        "5-hour limit 23% · resets in 4h26m · lasts at ≤17%/h · runs out in 1h53m",
    ),
    "7d": Value(
        "7d",
        "7d:79%(1d20h) ≤11%/d out 1d08h",
        "7d limit 79% · resets 1d20h · ≤11%/d · out in 1d08h",
        "7-day limit 79% · resets in 1d20h · lasts at ≤11%/d · runs out in 1d08h",
    ),
    "5h with its pace rounded": Value(  # 50% / 3h = 16.7
        "5h",
        "5h:50%(3h00m) ≤17%/h out 2h01m",
        "5h limit 50% · resets 3h00m · ≤17%/h · out in 2h01m",
        "5-hour limit 50% · resets in 3h00m · lasts at ≤17%/h · runs out in 2h01m",
        {
            "rate_limits.five_hour.used_percentage": 50,
            "rate_limits.five_hour.resets_at": NOW + 3 * HOUR,
        },
    ),
    "7d with its pace rounded": Value(  # 20% / 2.2d = 9.09
        "7d",
        "7d:80%(2d04h) ≤9.1%/d out 1d04h",
        "7d limit 80% · resets 2d04h · ≤9.1%/d · out in 1d04h",
        "7-day limit 80% · resets in 2d04h · lasts at ≤9.1%/d · runs out in 1d04h",
        {
            "rate_limits.seven_day.used_percentage": 80,
            "rate_limits.seven_day.resets_at": NOW + 2.2 * DAY,
        },
    ),
    "spend": Value(
        "spend",
        "spend:63%(27d08h)",
        "spend limit 63% · resets 27d08h",
        "spend limit 63% · resets in 27d08h",
        {},
        DOCS,
    ),
}


@pytest.mark.parametrize("value", VALUES.values(), ids=VALUES)
def test_each_value_reads_as_worded(value: Value, runtime_dir: Path) -> None:
    """Short says it in as few letters as it takes, long in plain words, medium between."""
    payload = changed(load(value.fixture, now=NOW), value.changes)
    layout(runtime_dir, [value.segment])
    for wording, text in zip(WORDINGS, value[1:4], strict=True):
        assert rows(payload, runtime_dir, layout="mine", wording=wording) == [text], wording


# Line 4's figures from Loki. The second of each three is what shows once Loki lags behind.
FROM_LOKI = {
    "prompt": (
        "prompt $1.30 · 12 req (agents 0.40)",
        "prompt $1.30 · 12 requests (agents 0.40)",
        "this prompt $1.30 · 12 requests (agents 0.40)",
    ),
    "hour": ("🔥 $3.00/h", "🔥 last hour $3.00", "🔥 last hour $3.00"),
    "5h": (
        "5h:23%(4h26m) $6.00 ≤17%/h out 1h53m",
        "5h limit 23% · resets 4h26m · $6.00 · ≤17%/h · out in 1h53m",
        "5-hour limit 23% · resets in 4h26m · $6.00 spent · lasts at ≤17%/h · runs out in 1h53m",
    ),
    "today": (
        "today $15.00 (headless 2.25 · agents 1.50 · aux 0.75)",
        "today $15.00 (headless 2.25 · agents 1.50 · aux 0.75)",
        "today $15.00 (headless 2.25 · agents 1.50 · background 0.75)",
    ),
    "errors": (
        "⚠ 3 API errors/1h (429×2 529×1)",
        "⚠ 3 API errors/1h (429×2 529×1)",
        "⚠ 3 API errors in the last hour (429×2 529×1)",
    ),
}


@pytest.mark.parametrize("segment", FROM_LOKI)
def test_each_figure_from_loki_reads_as_worded(
    segment: str, runtime_dir: Path, loki: FakeLoki
) -> None:
    """The same of the sums, which are floors, with ≥, while Loki is behind."""
    payload = load("live-2.1.353.json", now=NOW)
    cost: float = payload["cost"]["total_cost_usd"]
    layout(runtime_dir, [segment])
    config: JsonObject = {"layout": "mine", "loki": loki.url}
    for wording, text in zip(WORDINGS, FROM_LOKI[segment], strict=True):
        loki.results = with_session(cost)
        assert rows(payload, runtime_dir, wording=wording, **config) == [text], wording
    loki.results = with_session(cost - 1)
    (runtime_dir / f"claude-statusline-loki-{payload['session_id']}").write_text(f"{NOW - 30}\n")
    behind = {
        "short": "⚠ loki −$1.00",
        "medium": "⚠ loki −$1.00",
        "long": "⚠ Loki is $1.00 behind",
    }
    for wording, text in zip(WORDINGS, FROM_LOKI[segment], strict=True):
        text = re.sub(r"\$\d+\.\d\d", r"≥\g<0>", text)  # noqa: PLW2901 (as it reads now)
        if segment == "today":
            text = text.replace(" (", f" {behind[wording]} (")  # noqa: PLW2901 (likewise)
        assert rows(payload, runtime_dir, wording=wording, **config) == [text], wording


def test_one_of_a_thing_is_not_called_several(runtime_dir: Path, loki: FakeLoki) -> None:
    """One request, one error, one directory, one miss and one rebuild."""
    payload = changed(
        load(DOCS, now=NOW), {"prompt_cache.misses": 1, "prompt_cache.expected_rebuilds": 1}
    )
    loki.results = [
        ({"w": "prompt", "query_source": "repl_main_thread"}, 0.9),
        ({"w": "prompt_n"}, 1),
        ({"w": "err", "status_code": "529"}, 1),
        ({"w": "session"}, payload["cost"]["total_cost_usd"]),
    ]
    layout(runtime_dir, ["prompt", "errors"], ["cache"])
    account, cache = rows(payload, runtime_dir, layout="mine", loki=loki.url)
    assert account == "this prompt $0.90 · 1 request │ ⚠ 1 API error in the last hour (529×1)"
    assert "· 1 miss (tools 2) re-cached 310k" in cache
    assert cache.endswith(" · 1 rebuild")


def test_a_spend_without_its_limit_says_whose_it_is(runtime_dir: Path, loki: FakeLoki) -> None:
    """A fresh session has no limits yet, but a reset that is known gives a sum."""
    unused = {"rate_limits.five_hour.used_percentage": None}
    payload = changed(load("live-2.1.353.json", now=NOW), unused)
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    layout(runtime_dir, ["5h"])
    for wording, text in zip(
        WORDINGS, ("5h $6.00", "5h window $6.00", "5-hour window $6.00 spent"), strict=True
    ):
        config: JsonObject = {"layout": "mine", "wording": wording, "loki": loki.url}
        assert rows(payload, runtime_dir, **config) == [text]


GIT = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    **{f"GIT_{who}_NAME": "demo" for who in ("AUTHOR", "COMMITTER")},
    **{f"GIT_{who}_EMAIL": "demo@example.invalid" for who in ("AUTHOR", "COMMITTER")},
}


def git(project: Path, *args: str) -> str:
    """Run git in a project, and return what it printed."""
    return printed(command("git", *args, cwd=project, env=GIT)).strip()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Make a repository with an uncommitted change, a commit ahead and another behind."""
    made = demo_repo(tmp_path / "home")
    upstream = "refs/remotes/origin/feature/login"
    theirs = git(made, "commit-tree", f"{upstream}^{{tree}}", "-p", upstream, "-m", "Theirs")
    git(made, "update-ref", upstream, theirs)
    return made


def in_project(project: Path) -> JsonObject:
    """Load the live payload with its session at work in this project."""
    where = {"cwd": str(project), "workspace.current_dir": str(project)}
    return changed(
        load("live-2.1.353.json", now=NOW), {**where, "workspace.project_dir": str(project)}
    )


def test_the_branch_reads_as_worded(project: Path, runtime_dir: Path) -> None:
    """Its marks are spelled out: uncommitted changes, and commits to push and to pull."""
    layout(runtime_dir, ["git"])
    payload = in_project(project)
    for wording, text in zip(
        WORDINGS,
        (
            "⎇ feature/login* ↑1 ↓1",
            "⎇ feature/login* ↑1 to push ↓1 to pull",
            "⎇ feature/login · uncommitted changes · ↑1 to push ↓1 to pull",
        ),
        strict=True,
    ):
        assert rows(payload, runtime_dir, layout="mine", wording=wording) == [text]
    git(project, "switch", "-q", "--detach")
    head = git(project, "rev-parse", "HEAD")[:7]
    for wording, text in zip(
        WORDINGS,
        (f"⎇ {head}*", f"⎇ {head}*", f"⎇ detached at {head} · uncommitted changes"),
        strict=True,
    ):
        assert rows(payload, runtime_dir, layout="mine", wording=wording) == [text]


def test_the_wording_is_long_unless_the_config_says_otherwise(runtime_dir: Path) -> None:
    """One that there isn't is named, and the default shows."""
    payload = load("live-2.1.353.json", now=NOW)
    long = rows(payload, runtime_dir, wording="long")
    assert rows(payload, runtime_dir) == long
    first, *others = rows(payload, runtime_dir, wording="loud")
    assert first == f"⚠ config: unknown wording 'loud' │ {long[0]}"
    assert others == long[1:]


def test_words_grow_step_by_step_as_there_is_room(runtime_dir: Path) -> None:
    """All to medium first and then to long, the version before the ID where it fits.

    One column less than a step takes, and the row stays as it was.
    """
    payload = load("live-2.1.353.json", now=NOW)
    layout(runtime_dir, ["id", "version"])
    steps = [
        "id:22222222 │ v2.1.353",
        "id:22222222 │ CC v2.1.353",
        "session 22222222 │ CC v2.1.353",
        "session ID 22222222 │ CC v2.1.353",
        "session 22222222 │ Claude Code 2.1.353",
        "session ID 22222222 │ Claude Code 2.1.353",
    ]
    for step, text in enumerate(steps):
        columns = len(text) + EDGE
        assert rows(payload, runtime_dir, columns, layout="mine") == [text]
        if step:
            assert rows(payload, runtime_dir, columns - 1, layout="mine") == [steps[step - 1]]
    assert rows(payload, runtime_dir, wording="medium", layout="mine") == [steps[2]]
    assert rows(payload, runtime_dir, wording="short", layout="mine") == [steps[0]]


def test_words_wait_until_the_whole_row_has_the_last_step(runtime_dir: Path) -> None:
    """There is room for "review", but not for "worktree" and "from", which come first."""
    payload = load(DOCS, now=NOW)
    layout(runtime_dir, ["worktree", "pr"])
    short = "wt:my-feature ⇐ main │ PR #1234 pending"
    columns = len(short) + len(" review") + EDGE
    assert rows(payload, runtime_dir, columns, layout="mine") == [short]
    medium = "worktree my-feature from main │ PR #1234 pending"
    assert rows(payload, runtime_dir, len(medium) + EDGE, layout="mine") == [medium]


def test_words_get_the_room_of_what_dropped(runtime_dir: Path) -> None:
    """The version, whose words come first in a row that has it, takes none once it is out."""
    payload = load("live-2.1.353.json", now=NOW)
    layout(runtime_dir, ["model", "version"])
    columns = wcswidth("Opus 5.5 · effort:max · 🧠 │ v2.1.353") - 1 + EDGE
    model = "Opus 5.5 · max effort · 🧠 thinking"
    assert rows(payload, runtime_dir, columns, layout="mine") == [model]


def test_the_limits_change_their_words_together(runtime_dir: Path) -> None:
    """Side by side, two ways of putting the same would read as two different things."""
    payload = load(DOCS, now=NOW)
    layout(runtime_dir, ["5h", "7d", "spend"])
    signs = {"short": r"\w:\d", "medium": "resets [0-9]", "long": "resets in"}
    seen: set[str] = set()
    for columns in range(76, 180, 7):
        [row] = rows(payload, runtime_dir, columns, layout="mine")
        forms = {wording for wording, sign in signs.items() if re.search(sign, row)}
        assert len(forms) == 1, (columns, row)
        seen |= forms
    assert seen == set(WORDINGS)


# The made-up session's values, as they read in every wording
SIGNS = {
    "dir": "~/code/my-app", "repo": "you/my-app", "git": "⎇ feature/login", "pr": "PR #42",
    "name": "login flow", "id": "3f9c2a71", "model": "Opus 5.5", "version": "2.1.353",
    "context": "41%", "context.compact": "~367k", "context.share": "(16% of ",
    "context.growth": "+2.4k", "cost": "$4.12", "cache": "96%", "cache.history": "1 miss",
    "diff": "+214/-37", "duration": "1h12m", "prompt": "$0.43", "prompt.parts": "(agents 0.12)",
    "hour": "🔥", "5h": "31%", "5h.spend": "$9.60", "5h.allowance": "≤16%/h", "5h.out": "1h30m",
    "today": "today $18.00", "today.parts": "(headless 1.10", "7d": "22%", "7d.spend": "$61.00",
    "7d.allowance": "≤17%/d",
}  # fmt: skip


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Demo]:
    """Set up the pictures' session, whose rows fill many widths."""
    made = Demo(tmp_path_factory.mktemp("demo"))
    yield made
    made.close()


@pytest.mark.parametrize("name", LAYOUTS)
def test_no_value_gives_way_to_a_longer_word(name: str, demo: Demo) -> None:
    """At any width, the long wording shows the same values as the short one."""
    for columns in (60, 83, 100, 121, 132, 166, 207):
        kept = {}
        for wording in ("short", "long"):
            text = "\n".join(
                row.plain for row in demo.lines("full", columns, layout=name, wording=wording)
            )
            kept[wording] = {segment for segment, sign in SIGNS.items() if sign in text}
        assert kept["long"] == kept["short"], columns


def separators(row: str) -> list[int]:
    """List the screen columns in which a row's separators stand."""
    return [wcswidth(row[:i]) for i, char in enumerate(row) if char == "│"]


def assert_true_widths(shown: list[str], name: str, columns: int) -> None:
    """Check that rows end where the script reckons that they do.

    A row with a side to the right reaches the edge, columns have their separators in line, and
    nothing is over the edge.
    """
    edge = columns - EDGE
    case = (name, columns, shown)
    assert max(map(wcswidth, shown)) <= edge, case
    if name in {"split", "single", "budget"}:
        assert all(wcswidth(row) == edge for row in shown if "    " in row), case
    if name in {"columns", "panel"}:
        assert len({tuple(separators(row)) for row in shown}) == 1, case


@pytest.mark.parametrize("name", ["split", "single", "budget", "columns", "panel"])
def test_every_wording_is_as_wide_as_the_script_thinks(name: str, demo: Demo) -> None:
    """Emoji and CJK take two columns, in the short words as in the long."""
    payload = json.loads(demo.payload)
    payload["session_name"] = "ログイン画面 🔐 を直す"
    payload["agent"] = {"name": "レビュー担当"}
    payload["fast_mode"] = True
    plain, demo.payload = demo.payload, json.dumps(payload)
    try:
        for wording in WORDINGS:
            sides = []  # the rows with a side to the right, which have to reach the edge
            for columns in (142, 187, 230):
                drawn = demo.lines("full", columns, layout=name, wording=wording)
                shown = [row.plain for row in drawn]
                assert_true_widths(shown, name, columns)
                sides += [row for row in shown if "    " in row]
            assert sides or name in {"columns", "panel"}
    finally:
        demo.payload = plain


def test_a_word_does_not_come_and_go_with_a_digit(runtime_dir: Path) -> None:
    """The last request's tokens change all the time: +950 leaves the room that +2.4k needs."""
    payload = load("live-2.1.353.json", now=NOW)
    usage = "context_window.current_usage."
    turns = {
        figure: changed(
            payload, {f"{usage}cache_creation_input_tokens": tokens, f"{usage}input_tokens": 0}
        )
        for tokens, figure in ((950, "+950"), (2_400, "+2.4k"))
    }
    config: JsonObject = {
        "layout": "mine",
        "show": {"context.compact": False, "context.share": False},
    }

    def words(columns: int) -> set[str]:
        folder = runtime_dir / str(columns)  # one each, so that they can render side by side
        folder.mkdir()
        layout(folder, ["context", "cache"])
        texts = set()
        for figure, turn in turns.items():
            [row] = rows(turn, folder, columns, **config)
            assert figure in row, columns
            texts.add(row.replace(figure, "+N"))
        return texts

    # From the width that the short words need, with the longer figure, and at every one: a word
    # that flickers does so at one width alone
    with ThreadPoolExecutor() as pool:
        worded = list(pool.map(words, range(55 + EDGE, 110)))
    assert all(len(texts) == 1 for texts in worded), worded
    assert len(set.union(*worded)) > len(WORDINGS)


# Each name on its own in a row, whole and then cut
CUT = {
    "path": (
        "dir",
        "/srv/platform/services/authentication-service",
        "/srv/…/authentication-service",
        {"workspace.current_dir": "/srv/platform/services/authentication-service"},
    ),
    "path below the project": (
        "dir",
        "/srv/platform/web/src/components/login-form",
        "/srv/…/web/…/login-form",
        {
            "workspace.current_dir": "/srv/platform/web/src/components/login-form",
            "workspace.project_dir": "/srv/platform/web",
        },
    ),
    "repository": (
        "repo",
        "gitlab.example.org/group/subgroup/team/app",
        "group/…/app",
        {
            "workspace.repo.host": "gitlab.example.org",
            "workspace.repo.owner": "group/subgroup/team",
            "workspace.repo.name": "app",
        },
    ),
    "worktree": (
        "worktree",
        "wt:rework-the-token-refresh-after-idle ⇐ main",
        "wt:rework-the-token-refresh-…",
        {
            "worktree.name": "rework-the-token-refresh-after-idle",
            "worktree.original_branch": "main",
        },
    ),
    "session": (
        "name",
        "Investigate intermittent token refresh failures",
        "Investigate intermittent…",
        {"session_name": "Investigate intermittent token refresh failures"},
    ),
    "session in CJK": (
        "name",
        "認証サービスのトークン更新の不具合を調べる",
        "認証サービスのトークン更…",
        {"session_name": "認証サービスのトークン更新の不具合を調べる"},
    ),
}


@pytest.mark.parametrize("name", CUT)
def test_a_long_name_is_cut_when_its_row_is_a_column_short(name: str, runtime_dir: Path) -> None:
    """A path keeps its two ends, and any other name its first 25 columns."""
    segment, whole, cut, changes = CUT[name]
    base = load("live-2.1.353.json", now=NOW)
    if "workspace.current_dir" in changes:
        project = changes.get("workspace.project_dir", changes["workspace.current_dir"])
        changes = {"workspace.project_dir": project, **changes}
    payload = changed(base, changes)
    layout(runtime_dir, [segment])
    config: JsonObject = {"layout": "mine", "wording": "short"}
    columns = wcswidth(whole) + EDGE
    assert rows(payload, runtime_dir, columns, **config) == [whole]
    assert rows(payload, runtime_dir, columns - 1, **config) == [cut]
    assert wcswidth(cut) <= len("wt:") + 26 or segment == "dir"


def test_a_long_branch_is_cut_like_a_path(project: Path, runtime_dir: Path) -> None:
    """Its last part is what tells it apart, and its marks stay."""
    layout(runtime_dir, ["git"])
    payload = in_project(project)
    for branch, cut in (
        ("dependabot/github_actions/actions/checkout-5.0.0", "dependabot/…/checkout-5.0.0"),
        ("fix/the-token-refresh-that-fails-after-an-idle-hour", "fix/the-token-refresh-that-fa…"),
        ("the-token-refresh-that-fails-after-an-idle-hour", "the-token-refresh-that-fa…"),
        ("team/services/api/the-token-refresh-on-login", "team/…/the-token-refresh-on-login"),
    ):
        git(project, "branch", "-m", branch)
        whole = f"⎇ {branch}* ↑1 ↓1"
        for columns, text in ((len(whole), whole), (len(whole) - 1, f"⎇ {cut}* ↑1 ↓1")):
            shown = rows(payload, runtime_dir, columns + EDGE, layout="mine", wording="short")
            assert shown == [text]


def test_a_name_is_cut_before_anything_drops_and_whole_again_where_it_can_be(
    runtime_dir: Path,
) -> None:
    """Once the version is out, there is room for a name that the cut had saved little on."""
    name, cut = "Rework the login form's errors", "Rework the login form's e…"
    payload = changed(load("live-2.1.353.json", now=NOW), {"session_name": name})
    layout(runtime_dir, ["name", "model", "version"])
    model, version = "Opus 5.5 · effort:max · 🧠", "v2.1.353"
    config: JsonObject = {"layout": "mine", "wording": "short"}
    for row, columns in (
        (whole := f"{name} │ {model} │ {version}", wcswidth(whole)),
        (short := f"{cut} │ {model} │ {version}", wcswidth(whole) - 1),
        (short, wcswidth(short)),
        (f"{name} │ {model}", wcswidth(short) - 1),
    ):
        assert rows(payload, runtime_dir, columns + EDGE, **config) == [row], columns


LONG_NAME = "Investigate intermittent token refresh failures"


def test_the_name_that_gains_the_most_is_cut_first(runtime_dir: Path) -> None:
    """Then the repository can keep its host. A row that just fits is left as it is."""
    payload = changed(
        load(DOCS, now=NOW),
        {"session_name": LONG_NAME, "cost.total_cost_usd": 4.89, "cost.total_duration_ms": 1000},
    )
    config: JsonObject = {"layout": "mine", "wording": "short"}
    # The cost keeps some room for its next digits, which is not what a name is cut for
    for segments_after, after in (([], ""), (["cost"], " │ $4.89")):
        layout(runtime_dir, ["repo", "name", *segments_after])
        whole = f"github.com/anthropics/claude-code │ {LONG_NAME}{after}"
        cut = f"github.com/anthropics/claude-code │ Investigate intermittent…{after}"
        assert rows(payload, runtime_dir, len(whole) + EDGE, **config) == [whole]
        assert rows(payload, runtime_dir, len(whole) - 1 + EDGE, **config) == [cut]


def test_the_words_get_the_room_of_a_name_that_stays_cut(runtime_dir: Path) -> None:
    """One column too few for the whole name leaves many for the version."""
    payload = changed(load("live-2.1.353.json", now=NOW), {"session_name": LONG_NAME})
    layout(runtime_dir, ["name", "version"])
    columns = len(f"{LONG_NAME} │ v2.1.353") - 1 + EDGE
    row = "Investigate intermittent… │ Claude Code 2.1.353"
    assert rows(payload, runtime_dir, columns, layout="mine") == [row]


def test_the_misses_drop_before_the_lines_changed(runtime_dir: Path) -> None:
    """They say what is over, so they are the first to go; the cache itself stays."""
    payload = load(DOCS, now=NOW)
    layout(runtime_dir, ["cache", "diff"])
    config: JsonObject = {"layout": "mine", "wording": "short"}
    whole = "cache 91% 1h · 2 misses (310k) · 1 rebuild │ +156/-23"
    assert rows(payload, runtime_dir, len(whole) + EDGE, **config) == [whole]
    fewer = ["cache 91% 1h │ +156/-23"]
    assert rows(payload, runtime_dir, len(whole) - 1 + EDGE, **config) == fewer


def test_essentials_too_long_for_a_row_go_on_in_another(runtime_dir: Path, loki: FakeLoki) -> None:
    """As far as a sixth of the terminal's height goes; with less, the row stays as it is."""
    payload = load("live-2.1.353.json", now=NOW)
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    config: JsonObject = {"level": "lean", "layout": "lines", "wording": "short", "loki": loki.url}
    limits = ["5h:23%(4h26m) out 1h53m", "today $15.00", "7d:79%(1d20h) out 1d08h"]
    errors = "⚠ 3 API errors/1h (429×2 529×1)"
    columns = wcswidth(" │ ".join(limits[:2])) + EDGE
    whole = " │ ".join([*limits, errors])
    assert rows(payload, runtime_dir, columns, 24, **config)[3:] == [whole]
    assert rows(payload, runtime_dir, columns, 41, **config)[3:] == [
        " │ ".join(limits[:2]),
        limits[2],
        errors,
    ]


def test_a_config_problem_gets_a_row_of_its_own_where_it_needs_one(runtime_dir: Path) -> None:
    """It costs line 1 nothing, however long it is and however low the terminal."""
    payload = load("live-2.1.353.json", now=NOW)
    wrong: JsonObject = {"colour": 1, "langauge": 2, "fontsize": 3}
    problem = "⚠ config: unknown key 'colour', unknown key 'langauge', unknown key 'fontsize'"
    first, *others = rows(payload, runtime_dir, 90, 24, **wrong)
    assert first == problem
    assert others == rows(payload, runtime_dir, 90, 24)
    [together, *_] = rows(payload, runtime_dir, 200, **wrong)
    assert together == f"{problem} │ {others[0]}"


# ── The icons ─────────────────────────────────────────────────────────────────

SOURCE = STATUSLINE.read_text()
TABLE = re.compile(r"^declare -A ICON=\((.*)\)$", re.MULTILINE)
MARKS = {"fast", "thinking", "warning"}  # they stand inside a text, not in front of a segment
MORE = {
    "dir": "📁", "repo": "📦", "worktree": "🌳", "pr": "🔀",
    "name": "📛", "id": "🆔", "vim": "🔤", "model": "🤖", "agent": "👮", "remote": "📡",
    "style": "🎨", "version": "◆",
    "context": "📊", "cost": "💰", "cache": "💾", "diff": "📝",
    "prompt": "💬", "5h": "⏳", "today": "📅", "7d": "📆", "spend": "💳", "errors": "🚨",
}  # fmt: skip


def segments(runtime_dir: Path) -> list[str]:
    """Name the script's segments, without their details."""
    args = ("--json",)
    result = run(STATUSLINE, "", columns=80, runtime_dir=runtime_dir, loki_url=None, args=args)
    said = json.loads(printed(result))
    return [segment["name"] for segment in said["segments"] if "." not in segment["name"]]


def test_the_tables_name_segments(runtime_dir: Path) -> None:
    """An icon or a place in the order of words for a name that isn't one would do nothing."""
    names = segments(runtime_dir)
    [icons] = TABLE.findall(SOURCE)
    keys = re.findall(r"\[(\w+)\]=", icons)
    assert set(keys) <= {*names, *MARKS}
    [colors] = re.findall(r"^declare -A ICON_COLOR=\((.*)\)$", SOURCE, re.MULTILINE)
    assert set(re.findall(r"\[(\w+)\]=", colors)) <= set(keys)
    [order] = re.findall(r"^WORD_ORDER=\((.*?)\)$", SOURCE, re.MULTILINE | re.DOTALL)
    ranked = order.replace('"', "").split()
    assert sorted(name for name in ranked if "." not in name) == sorted(
        name for name in names if name != "telemetry" or name in ranked
    )
    assert len(set(ranked)) == len(ranked)


def test_an_icon_in_the_table_shows_in_every_wording_and_layout(
    tmp_path: Path, runtime_dir: Path, loki: FakeLoki
) -> None:
    """One more for each segment, which is all that it takes to have another."""
    script = tmp_path / "statusline.sh"
    added = " ".join(f"[{name}]={icon}" for name, icon in MORE.items())
    script.write_text(TABLE.sub(rf"declare -A ICON=(\1 {added})", SOURCE))
    payload = changed(
        load(DOCS, now=NOW),
        {
            "session_id": "22222222-0000-4000-8000-000000000000",
            "remote.session_id": "x",
            "output_style.name": "Explanatory",
        },
    )
    loki.results = with_session(payload["cost"]["total_cost_usd"])
    in_order = [MORE[name] for name in segments(runtime_dir) if name in MORE]
    for wording in WORDINGS:
        config: JsonObject = {"wording": wording, "loki": loki.url}
        cells = " │ ".join(rows(payload, runtime_dir, script=script, **config)).split(" │ ")
        starts = [cell.split(" ")[0] for cell in cells]
        assert [icon for icon in starts if icon in in_order] == in_order, cells
        for name in ("split", "columns"):
            for columns in (212, 231, 260):
                shown = rows(
                    payload, runtime_dir, columns, 60, script=script, layout=name, **config
                )
                assert_true_widths(shown, name, columns)


# ── What the script does without ──────────────────────────────────────────────


def test_no_text_is_white(runtime_dir: Path, loki: FakeLoki) -> None:
    """A light background would swallow it; Claude Code gives text without a color one."""
    white = re.compile(r"\x1b\[(?:\d+;)*(?:37|97)(?:;\d+)*m")
    assert not re.search(r"\[(?:37|97)m", SOURCE)
    for fixture in (DOCS, "live-2.1.353.json"):
        payload = load(fixture, now=NOW)
        loki.results = with_session(payload["cost"]["total_cost_usd"])
        config: JsonObject = {"loki": loki.url}
        result = run(
            STATUSLINE,
            json.dumps(payload),
            columns=ROOMY,
            runtime_dir=runtime_dir,
            loki_url=None,
            config=config,
        )
        assert not white.search(LINK.sub("", printed(result))), fixture


def test_awk_is_not_needed() -> None:
    """Each call of it took a few milliseconds of every render, and it is one tool less to have."""
    code = [line for line in SOURCE.splitlines() if not line.lstrip().startswith("#")]
    assert not [line for line in code if re.search(r"\bawk\b", line)]
