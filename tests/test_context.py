# Copyright (c) 2026 Richard Graham. MIT License: see LICENSE.
"""Line 3's context: the window it counts against, where Claude Code compacts, and its growth.

The payload gives the tokens, a whole-number % and the model's whole window. The auto-compact
window that the % counts against, and whether auto-compaction is on, come from Claude Code's
settings files and variables, so each test sets those. Every payload keeps the two in step, as
Claude Code does.

The rules were read from /context on 2.1.358, which names the window and an "Autocompact buffer"
of 33k, or neither: on Haiku 4.5, Sonnet 4.5, Opus 4.5, Sonnet 4.6 at 200k and at 1M, Opus 4.6 at
1M, Haiku 5.5, Opus 5.6 and an unknown model, and at windows from 100k to 1M.
"""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Unpack

import pytest

from statusline import MINUTE, SAVED_700K, load, shown, width

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from statusline import FakeLoki, JsonObject, Setup

MILLION = 1_000_000
NOW = 1_798_000_000  # the clock, as STATUSLINE_NOW


def at(
    tokens: int, window: int, *, whole: int = MILLION, model: str = "claude-opus-5-5"
) -> JsonObject:
    """Load a live payload whose context holds `tokens`, counted against `window`."""
    payload = load("live-2.1.353.json", now=NOW)
    payload["model"]["id"] = model
    percent = (tokens * 200 + window) // (window * 2)  # rounded, halves up
    payload["context_window"] |= {
        "total_input_tokens": tokens,
        "context_window_size": whole,
        "used_percentage": percent,
        "remaining_percentage": 100 - percent,
    }
    return payload


def context(payload: JsonObject, runtime_dir: Path, **setup: Unpack[Setup]) -> str:
    """Return line 3's first segment, the context with its details."""
    setup["env"] = {"STATUSLINE_NOW": str(NOW), **setup.get("env", {})}
    return shown(payload, runtime_dir, **setup)[2].split(" │ ")[0]


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        # 238,210 tokens: 34% of the 700k auto-compact window, 23.8% of the 1M window
        (
            "live-2.1.351.json",
            "ctx ███░░░░░░░ 34% 238k / 700k · compacts ~667k (24% of 1M) +1.1k",
        ),
        # 229,555 tokens: 33% (32.8) and 23% (22.96)
        (
            "live-2.1.353.json",
            "ctx ███░░░░░░░ 33% 229k / 700k · compacts ~667k (23% of 1M) +7.5k",
        ),
    ],
)
def test_context_percent_counts_against_the_auto_compact_window(
    fixture: str, expected: str, runtime_dir: Path
) -> None:
    """Since 2.1.336 used_percentage counts against the auto-compact window, as /context does.

    The bar, its color, its % and the window beside the tokens follow it, and the share of
    the whole window follows the token count.
    """
    assert context(load(fixture), runtime_dir, settings=SAVED_700K) == expected


def test_share_of_the_window_is_left_out_where_it_agrees(runtime_dir: Path, loki: FakeLoki) -> None:
    """The docs' example: 15,500 of 200k is 7.75%, so used_percentage 8 says it all."""
    text = "\n".join(shown(load("docs-example.json"), runtime_dir, loki_url=loki.url))
    assert "ctx ░░░░░░░░░░ 8% 15k / 200k +" in text, text
    assert "of 200k" not in text


def test_share_of_the_window_drops_first(runtime_dir: Path, loki: FakeLoki) -> None:
    """It repeats what the tokens say, so it goes as soon as the line is a column too wide."""
    payload = load("live-2.1.351.json")

    def line3(columns: int) -> str:
        setup: Setup = {"loki_url": loki.url, "settings": SAVED_700K}
        return shown(payload, runtime_dir, columns=columns, **setup)[2]

    full = line3(200)
    assert "(24% of 1M)" in full
    assert line3(width(full) + 4) == full
    assert line3(width(full) + 3) == full.replace(" (24% of 1M)", "")


@pytest.mark.parametrize(
    ("window", "settings", "label"),
    [
        (400_000, {}, "compacts ~367k"),
        (MILLION, {"autoCompactEnabled": False}, "auto-compact off"),
    ],
)
def test_the_point_drops_before_the_cost_and_the_cache(
    window: int, settings: Mapping[str, object], label: str, runtime_dir: Path
) -> None:
    """It shows with them, from the standard level, but it hardly ever changes, and they do."""
    payload = at(150_000, window)

    def line3(columns: int) -> str:
        setup: Setup = {
            "config": {"level": "standard", "layout": "lines"},
            "settings": settings,
            "env": {"STATUSLINE_NOW": str(NOW)},
        }
        return shown(payload, runtime_dir, columns=columns, **setup)[2]

    whole = line3(200)
    assert f" · {label} │ $" in whole
    assert whole.endswith(" │ cache 96% 1h")
    assert line3(width(whole) + 4) == whole
    assert line3(width(whole) + 3) == whole.replace(f" · {label}", "")


@pytest.mark.parametrize(
    ("window", "shows", "settings", "env"),
    [
        # Nothing set: Claude Code's own 400k for a model with a 1M window
        (400_000, "/ 400k · compacts ~367k", {}, {}),
        # Set in the settings: for every model, or for this one, which goes first
        (250_000, "/ 250k · compacts ~217k", {"autoCompactWindow": 250_000}, {}),
        (700_000, "/ 700k · compacts ~667k", {"autoCompactWindow": 250_000, **SAVED_700K}, {}),
        # Back to auto for this model, whatever is set for the others
        (
            400_000,
            "/ 400k · compacts ~367k",
            {
                "autoCompactWindow": 250_000,
                "modelSettings": {"claude-opus-5-5": {"autoCompactWindow": "auto"}},
            },
            {},
        ),
        # Another model's window, though it would agree (15% too), and an effort level alone
        (
            400_000,
            "/ 400k · compacts ~367k",
            {
                "modelSettings": {
                    "claude-sonnet-5": {"autoCompactWindow": 404_000},
                    "claude-opus-5-5": {"effortLevel": "high"},
                }
            },
            {},
        ),
        # The variable goes over the settings; k and M work since 2.1.304
        (200_000, "/ 200k · compacts ~167k", SAVED_700K, {"W": "200000"}),
        (350_000, "/ 350k · compacts ~317k", SAVED_700K, {"W": "350k"}),
        (1_000_000, "/ 1M · compacts ~967k", SAVED_700K, {"W": "1M"}),
        (202_000, "/ 202k · compacts ~169k", {"autoCompactWindow": 200_000}, {"W": "202k"}),
        # Less than 100k counts as 100k, more than the model's window as that window
        (100_000, "/ 100k · compacts ~67k", {}, {"W": "200"}),
        (1_000_000, "/ 1M · compacts ~967k", {}, {"W": "5M"}),
        # A value that Claude Code can't use is ignored
        (700_000, "/ 700k · compacts ~667k", SAVED_700K, {"W": "lots"}),
        # A share of the window, to compact sooner; one too high for that changes nothing
        (400_000, "/ 400k · compacts ~200k", {}, {"W": "400000", "PCT": "50"}),
        (400_000, "/ 400k · compacts ~367k", {}, {"W": "400000", "PCT": "95"}),
        (1_000_000, "/ 1M · compacts ~600k", {}, {"PCT": "60"}),  # which makes the default 1M
        (400_000, "/ 400k · compacts ~367k", {}, {"W": "400000", "PCT": "0"}),
    ],
)
def test_the_window_is_the_one_claude_code_goes_by(
    window: int,
    shows: str,
    settings: Mapping[str, object],
    env: Mapping[str, str],
    runtime_dir: Path,
) -> None:
    """The size and the point follow the settings and the variables, in Claude Code's order.

    Where two sizes agree with the %, as 200k and 202k do at 60k tokens, that order decides.
    """
    names = {"W": "CLAUDE_CODE_AUTO_COMPACT_WINDOW", "PCT": "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"}
    line = context(
        at(60_000, window),
        runtime_dir,
        settings=settings,
        env={names[k]: v for k, v in env.items()},
    )
    assert f" 60k {shows} " in f"{line} ", line


@pytest.mark.parametrize(
    ("model", "whole", "window", "shows"),
    [
        # Other forms of a model's ID find the 700k saved for it in the settings
        ("claude-opus-5-5[1m]", 1_000_000, 700_000, "/ 700k · compacts ~667k"),
        ("claude-opus-5-5-20260115", 1_000_000, 700_000, "/ 700k · compacts ~667k"),
        ("us.anthropic.claude-opus-5-5-v1:0", 1_000_000, 700_000, "/ 700k · compacts ~667k"),
        ("claude-opus-5-5@20260115", 1_000_000, 700_000, "/ 700k · compacts ~667k"),
        # A 1M model held to 200k by CLAUDE_CODE_DISABLE_1M_CONTEXT, and one unknown to it
        ("claude-sonnet-5", 200_000, 200_000, "/ 200k · compacts ~167k"),
        ("my-gateway-model", 1_000_000, 1_000_000, "/ 1M · compacts ~967k"),
        ("claude-sonnet-4-6", 200_000, 200_000, "/ 200k · compacts ~167k"),
        # These run to the model's limit, so there is no point short of it to show
        ("claude-sonnet-4-6[1m]", 1_000_000, 1_000_000, "/ 1M +"),
        ("claude-opus-4-6[1m]", 1_000_000, 1_000_000, "/ 1M +"),
        ("claude-haiku-4-5-20251001", 200_000, 200_000, "/ 200k +"),
        ("claude-sonnet-4-5", 200_000, 200_000, "/ 200k +"),
        ("claude-opus-4-1-20250805", 200_000, 200_000, "/ 200k +"),
        ("claude-sonnet-4-20250514", 200_000, 200_000, "/ 200k +"),
        ("claude-3-5-haiku-20241022", 200_000, 200_000, "/ 200k +"),
        # Newer models don't, whatever numbers they carry
        ("claude-opus-4-7", 1_000_000, 400_000, "/ 400k · compacts ~367k"),
        ("claude-opus-5-4-20270101", 200_000, 200_000, "/ 200k · compacts ~167k"),
    ],
)
def test_each_model_compacts_where_its_context_shows(
    model: str, whole: int, window: int, shows: str, runtime_dir: Path
) -> None:
    """Models before 4.6, and 4.6 with a 1M window, compact only once the context is full."""
    payload = at(60_000, window, whole=whole, model=model)
    line = context(payload, runtime_dir, settings=SAVED_700K)
    assert shows in line, line


def test_a_window_set_for_an_older_model_gives_it_a_point(runtime_dir: Path) -> None:
    """Haiku 4.5 then compacts 33k short of it, even when it is cut to the model's own 200k."""
    for size, window, shows in (
        ("150k", 150_000, "/ 150k · compacts ~117k"),
        ("400k", 200_000, "/ 200k · compacts ~167k"),
    ):
        payload = at(60_000, window, whole=200_000, model="claude-haiku-4-5")
        line = context(payload, runtime_dir, env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": size})
        assert shows in line, line


def test_a_window_that_the_percent_rules_out_is_not_shown(runtime_dir: Path) -> None:
    """One launch's --autocompact 500k: no file or variable has it, so nothing is claimed."""
    line = context(at(150_000, 500_000), runtime_dir, settings=SAVED_700K)
    assert line.startswith("ctx ███░░░░░░░ 30% 150k / 1M (15% of 1M) +"), line


@pytest.mark.parametrize("version", ["2.1.335", "2.0.400", "1.9.9", "", None])
def test_before_2_1_336_the_percent_says_nothing_of_the_window(
    version: str | None, runtime_dir: Path
) -> None:
    """It counted against the whole window, so 1M would agree whatever Claude Code went by."""
    payload = at(150_000, MILLION)
    payload["version"] = version
    line = context(payload, runtime_dir, settings=SAVED_700K)
    assert line.startswith("ctx █░░░░░░░░░ 15% 150k / 1M +"), line


@pytest.mark.parametrize("version", ["2.1.336", "2.2.0", "3.0.0"])
def test_from_2_1_336_it_does(version: str, runtime_dir: Path) -> None:
    """Each part of the version counts as a number: 2.2.0 comes after 2.1.336."""
    payload = at(150_000, 700_000)
    payload["version"] = version
    line = context(payload, runtime_dir, settings=SAVED_700K)
    assert " 21% 150k / 700k · compacts ~667k " in line, line


def test_a_resumed_session_has_no_point_until_its_first_reply(runtime_dir: Path) -> None:
    """Until then, Claude Code counts it against the whole window and sends no prompt_cache."""
    payload = at(150_000, MILLION)
    del payload["prompt_cache"]
    line = context(payload, runtime_dir)
    assert line.startswith("ctx █░░░░░░░░░ 15% 150k / 1M +"), line


@pytest.mark.parametrize(
    ("settings", "env", "label"),
    [
        ({"autoCompactEnabled": False}, {}, "auto-compact off"),
        ({"autoCompactEnabled": False, **SAVED_700K}, {}, "auto-compact off"),
        ({}, {"DISABLE_AUTO_COMPACT": "1"}, "auto-compact off"),
        ({"autoCompactEnabled": True}, {"DISABLE_AUTO_COMPACT": "true"}, "auto-compact off"),
        ({}, {"DISABLE_COMPACT": "1"}, "auto-compact off"),
        ({}, {"DISABLE_AUTO_COMPACT": "0", "DISABLE_COMPACT": ""}, "compacts ~967k"),
        ({"autoCompactEnabled": True}, {}, "compacts ~967k"),
    ],
)
def test_auto_compaction_turned_off_says_so(
    settings: Mapping[str, object], env: Mapping[str, str], label: str, runtime_dir: Path
) -> None:
    """Claude Code then counts against the whole window, and nothing in the payload differs."""
    line = context(at(150_000, MILLION), runtime_dir, settings=settings, env=env)
    assert line.startswith(f"ctx █░░░░░░░░░ 15% 150k / 1M · {label} +"), line


def write(file: Path, settings: Mapping[str, object]) -> None:
    """Write a settings file, and the folders it needs."""
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(settings))


def test_settings_files_rank_as_claude_code_ranks_them(runtime_dir: Path, tmp_path: Path) -> None:
    """Managed settings win, the last drop-in over them all; then the project's; then the user's.

    Each file sets a window of its own, and goes once it has been seen to win.
    """
    project = tmp_path / "project"
    managed = runtime_dir / "managed"
    windows = {
        managed / "managed-settings.d" / "20-more.json": 200_000,
        managed / "managed-settings.d" / "10-base.json": 250_000,
        managed / "managed-settings.json": 300_000,
        project / ".claude" / "settings.local.json": 350_000,
        project / ".claude" / "settings.json": 450_000,
        runtime_dir / "claude" / "settings.json": 500_000,
    }
    for file, window in windows.items():
        write(file, {"autoCompactWindow": window})
    for file, window in windows.items():
        payload = at(100_000, window)
        line = context(payload, runtime_dir, env={"CLAUDE_PROJECT_DIR": str(project)})
        assert f"/ {window // 1000}k · compacts ~{window // 1000 - 33}k " in line, (file, line)
        file.unlink()


def test_a_file_that_leaves_a_setting_out_passes_it_on(runtime_dir: Path, tmp_path: Path) -> None:
    """Each setting comes from the first file that has it, `false` included."""
    project = tmp_path / "project"
    write(project / ".claude" / "settings.local.json", {"model": "opus"})
    write(project / ".claude" / "settings.json", {"autoCompactEnabled": False})
    user = {"autoCompactEnabled": True, "autoCompactWindow": 700_000}
    env = {"CLAUDE_PROJECT_DIR": str(project)}
    payload = at(150_000, MILLION)
    assert "· auto-compact off" in context(payload, runtime_dir, settings=user, env=env)
    write(project / ".claude" / "settings.local.json", {"autoCompactEnabled": True})
    line = context(at(150_000, 700_000), runtime_dir, settings=user, env=env)
    assert "/ 700k · compacts ~667k " in line, line


@pytest.mark.parametrize(
    ("started_in", "git_file"),
    [
        ("repo", None),
        ("repo/src/app", None),
        ("trees/one", "gitdir: {repo}/.git/worktrees/one\n"),
        ("trees/one/src", "gitdir: ../../repo/.git/worktrees/one\n"),
    ],
)
def test_the_local_file_is_at_the_repositorys_root(
    started_in: str, git_file: str | None, runtime_dir: Path, tmp_path: Path
) -> None:
    """Started in a subfolder, or in a worktree, Claude Code reads the main checkout's."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    write(repo / ".claude" / "settings.local.json", {"autoCompactWindow": 250_000})
    project = tmp_path / started_in
    project.mkdir(parents=True, exist_ok=True)
    if git_file is not None:
        (tmp_path / "trees" / "one" / ".git").write_text(git_file.format(repo=repo))
    line = context(at(100_000, 250_000), runtime_dir, env={"CLAUDE_PROJECT_DIR": str(project)})
    assert "/ 250k · compacts ~217k " in line, line


def test_a_submodules_local_file_is_its_own(runtime_dir: Path, tmp_path: Path) -> None:
    """Its .git is a file too, but it names no worktree."""
    module = tmp_path / "repo" / "module"
    write(module / ".claude" / "settings.local.json", {"autoCompactWindow": 250_000})
    (module / ".git").write_text("gitdir: ../.git/modules/module\n")
    line = context(at(100_000, 250_000), runtime_dir, env={"CLAUDE_PROJECT_DIR": str(module)})
    assert "/ 250k · compacts ~217k " in line, line


@pytest.mark.parametrize("project", ["", "/", "relative/path", "/nonexistent/project"])
def test_a_project_folder_that_is_not_there_changes_nothing(
    project: str, runtime_dir: Path
) -> None:
    """The search for the repository's root ends, and the user's settings still count."""
    payload = at(150_000, 700_000)
    line = context(payload, runtime_dir, settings=SAVED_700K, env={"CLAUDE_PROJECT_DIR": project})
    assert "/ 700k · compacts ~667k " in line, line


@pytest.mark.parametrize("broken", ["{not json", "", "[]", "null", '{"modelSettings": 3}'])
def test_a_settings_file_that_cannot_be_used_is_skipped(
    broken: str, runtime_dir: Path, tmp_path: Path
) -> None:
    """The line stays whole, and the next file's settings count."""
    project = tmp_path / "project"
    local = project / ".claude" / "settings.local.json"
    write(local, {})
    local.write_text(broken)
    env = {"CLAUDE_PROJECT_DIR": str(project)}
    line = context(at(150_000, 700_000), runtime_dir, settings=SAVED_700K, env=env)
    assert "/ 700k · compacts ~667k " in line, line


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_a_settings_file_that_cannot_be_read_is_skipped(runtime_dir: Path) -> None:
    """Handed to jq, it would fail the call that reads the payload, and blank every line."""
    write(runtime_dir / "claude" / "settings.json", SAVED_700K)
    (runtime_dir / "claude" / "settings.json").chmod(0)
    line = context(at(150_000, 400_000), runtime_dir)
    assert "/ 400k · compacts ~367k " in line, line


def test_a_long_settings_file_is_read_whole(runtime_dir: Path) -> None:
    """Linux takes 128 KiB per argument at most, so the file cannot travel as one."""
    settings = {"permissions": {"allow": ["Bash(ls:*)"] * 20_000}, **SAVED_700K}
    line = context(at(150_000, 700_000), runtime_dir, settings=settings)
    assert "/ 700k · compacts ~667k " in line, line


def cache(
    minutes_left: float, tokens: int, runtime_dir: Path, ttl: str = "1h", **setup: Unpack[Setup]
) -> str:
    """Return line 3's cache segment when its cache expires in `minutes_left`."""
    payload = at(tokens, 400_000)
    payload["prompt_cache"] |= {
        "ttl": ttl,
        "expires_at": NOW + int(minutes_left * MINUTE),
        "recache_tokens_if_cold": tokens,
    }
    setup["env"] = {"STATUSLINE_NOW": str(NOW), **setup.get("env", {})}
    return shown(payload, runtime_dir, **setup)[2].split(" │ ")[2]


def test_a_long_conversation_counts_down_to_its_idle_compaction(runtime_dir: Path) -> None:
    """It comes about 5 minutes before a 1-hour cache expires, if the context is 200k or more.

    Of the 31 in one user's transcripts, each came 54 to 56 minutes after the last request.
    """
    for minutes, shows in (
        (55, "cache 96% 1h"),
        (15, "cache 96% 1h"),
        (14.5, "cache 96% compacts in 9m (300k)"),
        (6, "cache 96% compacts in 1m (300k)"),
        (4.5, "cache 96% cold in 4m (300k)"),  # it should have come by now: back to the cache
    ):
        assert cache(minutes, 300_000, runtime_dir) == shows, minutes


@pytest.mark.parametrize(
    ("tokens", "ttl", "settings", "env"),
    [
        (199_999, "1h", {}, {}),  # too short a conversation
        (300_000, "5m", {}, {}),
        (300_000, "1h", {"idleCompaction": False}, {}),
        (300_000, "1h", {"autoCompactEnabled": False}, {}),
        (300_000, "1h", {}, {"DISABLE_AUTO_COMPACT": "1"}),
        (300_000, "1h", {}, {"CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS": "300001"}),
        (99_999, "1h", {}, {"CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS": "50000"}),  # 100k at least
        (150_000, "1h", {}, {"CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS": "150k"}),  # not a number
    ],
)
def test_without_an_idle_compaction_the_cache_counts_down_to_cold(
    tokens: int,
    ttl: str,
    settings: Mapping[str, object],
    env: Mapping[str, str],
    runtime_dir: Path,
) -> None:
    """Where Claude Code won't compact it, the cache going cold is what comes next."""
    line = cache(9.5, tokens, runtime_dir, ttl, settings=settings, env=env)
    assert line == f"cache 96% cold in 9m ({tokens // 1000}k)"


def test_a_lower_threshold_brings_the_idle_compaction_to_shorter_ones(runtime_dir: Path) -> None:
    """Claude Code compacts from as many tokens as CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS says."""
    env = {"CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS": "150000"}
    assert cache(9.5, 150_000, runtime_dir, env=env) == "cache 96% compacts in 4m (150k)"


@pytest.mark.parametrize(
    ("added", "shows"),
    [
        (950, "+950"),
        (1_000, "+1.0k"),
        (3_849, "+3.8k"),
        (9_999, "+9.9k"),
        (10_000, "+10k"),
        (148_151, "+148k"),
    ],
)
def test_growth_under_10k_has_a_decimal(added: int, shows: str, runtime_dir: Path) -> None:
    """Most requests add 1k to 10k, where a whole number hides up to half of it."""
    payload = at(150_000, 400_000)
    payload["context_window"]["current_usage"] |= {
        "input_tokens": 2,
        "cache_creation_input_tokens": added - 2,
    }
    assert context(payload, runtime_dir).endswith(f" {shows}")


def test_the_levels_show_the_window_and_the_point(runtime_dir: Path) -> None:
    """The window is part of the context, so lean has it; the point comes with standard."""
    payload = at(150_000, 400_000)
    for level, shows in (
        ("minimal", "ctx ███░░░░░░░ 38% 150k / 400k"),
        ("lean", "ctx ███░░░░░░░ 38% 150k / 400k"),
        ("standard", "ctx ███░░░░░░░ 38% 150k / 400k · compacts ~367k"),
        ("full", "ctx ███░░░░░░░ 38% 150k / 400k · compacts ~367k (15% of 1M) +7.5k"),
    ):
        config = {"level": level, "layout": "lines"}
        lines = shown(payload, runtime_dir, config=config, env={"STATUSLINE_NOW": str(NOW)})
        [line] = [text for text in lines if text.startswith("ctx ")]
        assert line.split(" │ ")[0] == shows, level


def test_the_point_can_be_hidden_alone(runtime_dir: Path) -> None:
    """`show` takes its name, as for any detail."""
    line = context(at(150_000, 400_000), runtime_dir, config={"show": {"context.compact": False}})
    assert line == "ctx ███░░░░░░░ 38% 150k / 400k (15% of 1M) +7.5k"
