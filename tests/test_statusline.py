"""statusline.sh and subagent-statusline.sh, run on payloads as Claude Code runs them.

Known defects are strict xfails: when a fix lands, the test passes, strict turns that into a
failure, and the marker has to come off with the fix.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import urllib.parse

import pytest

from statusline import STATUSLINE, SUBAGENT_STATUSLINE, load, render, run, visible, width

FIXTURES = ["live-2.1.353.json", "live-2.1.351.json", "startup-2.1.351.json",
            "docs-example.json"]

# What a fake Loki answers: labelled sums as statusline.sh's one query asks for them.
SUMS = [
    ({"w": "today", "query_source": "repl_main_thread"}, 10.5),
    ({"w": "today", "query_source": "sdk"}, 2.25),
    ({"w": "today", "query_source": "agent:custom"}, 1.5),
    ({"w": "today", "query_source": "compact"}, 0.75),
    ({"w": "h1"}, 3.0),
    ({"w": "w5h"}, 6.0),
    ({"w": "w7d"}, 40.0),
    ({"w": "prompt", "query_source": "repl_main_thread"}, 0.9),
    ({"w": "prompt", "query_source": "agent:web-fetch"}, 0.4),
    ({"w": "prompt_n"}, 12),
    ({"w": "err", "status_code": "429"}, 2),
    ({"w": "err", "status_code": "529"}, 1),
]


def with_session(payload: dict, cost: float) -> list:
    return SUMS + [({"w": "session"}, cost)]


@pytest.mark.parametrize("fixture", FIXTURES)
def test_each_payload_renders_four_clean_lines(fixture, runtime_dir, loki):
    payload = load(fixture)
    loki.results = with_session(payload, payload["cost"]["total_cost_usd"])
    result = render(payload, columns=200, runtime_dir=runtime_dir, loki_url=loki.url)
    assert result.returncode == 0
    assert result.stderr == ""
    assert len(result.stdout.splitlines()) == 4
    assert not re.search(r"\b(null|NaN|inf)\b", visible(result.stdout))


def test_documented_fields_reach_the_display(runtime_dir, loki):
    """The docs' full example carries every documented field the script reads."""
    text = visible(render(load("docs-example.json"), columns=400, runtime_dir=runtime_dir,
                          loki_url=loki.url).stdout)
    for expected in ["directory", "anthropics/claude-code", "my-session", " NORMAL ",
                     "wt:my-feature ⇐ main", "PR #1234 pending", "Opus · effort:high · 🧠",
                     "agent:security-reviewer", "v2.1.90", "15k / 200k", "+13k", "$0.012",
                     "cache 91% 1h", "2 misses (tools 2) re-cached 310k", "(tools +2/−0)",
                     "1 rebuild", "+156/-23", "⏱ 45s (api 5%)", "5h:24%(", "7d:41%(",
                     "spend:63%("]:
        assert expected in text, expected


def test_line_4_sums_loki(runtime_dir, loki):
    payload = load("live-2.1.351.json")
    loki.results = with_session(payload, payload["cost"]["total_cost_usd"])
    line4 = visible(render(payload, columns=400, runtime_dir=runtime_dir,
                           loki_url=loki.url).stdout.splitlines()[3])
    for expected in ["prompt $1.30 · 12 req (agents 0.40)", "🔥 $3.00/h",
                     "today $15.00 (headless 2.25 · agents 1.50 · aux 0.75)",
                     "⚠ 3 API errors/1h (429×2 529×1)"]:
        assert expected in line4, (expected, line4)
    # Each limit window carries what was spent in it: used, countdown, spend, allowance
    assert re.search(r"5h:24%\(\d+h\d\dm\) \$6\.00 ≤\d+%/h", line4), line4
    assert re.search(r"7d:71%\(\dd\d\dh\) \$40\.00 ≤[\d.]+%/d", line4), line4


def test_line_4_marks_floors_when_loki_falls_behind(runtime_dir, loki):
    payload = load("live-2.1.351.json")
    loki.results = with_session(payload, payload["cost"]["total_cost_usd"] - 1.0)
    # Behind since 30 s ago: past the 20 s grace that covers the exporter's batching.
    marker = runtime_dir / f"claude-statusline-loki-{payload['session_id']}"
    marker.write_text(f"{int(time.time()) - 30}\n")
    line4 = visible(render(payload, columns=400, runtime_dir=runtime_dir,
                           loki_url=loki.url).stdout.splitlines()[3])
    assert "today ≥$15.00 ⚠ loki −$1.00" in line4
    assert re.search(r"5h:24%\([^)]*\) ≥\$6\.00 ", line4), line4


def test_unreachable_loki_says_so_and_keeps_the_limits(runtime_dir):
    """The rate limits come from the payload, not Loki, so they stay; no dollar figure does."""
    result = render(load("live-2.1.351.json"), columns=200, runtime_dir=runtime_dir)
    lines = result.stdout.splitlines()
    assert result.returncode == 0
    assert len(lines) == 4
    line4 = visible(lines[3])
    assert re.fullmatch(r"⚠ telemetry unreachable │ 5h:24%\(\S+\) ≤\d+%/h out \S+ │ "
                        r"7d:71%\(\S+\) ≤[\d.]+%/d out \S+", line4), line4


@pytest.mark.parametrize("fixture", ["live-2.1.353.json", "live-2.1.351.json",
                                     "docs-example.json"])
def test_rate_limits_sit_on_line_4_not_line_3(fixture, runtime_dir, loki):
    """Line 3 is this session's; the limits are the account's, beside line 4's spend."""
    payload = load(fixture)
    loki.results = with_session(payload, payload["cost"]["total_cost_usd"])
    lines = [visible(line) for line in render(payload, columns=400, runtime_dir=runtime_dir,
                                              loki_url=loki.url).stdout.splitlines()]
    assert "5h:" not in lines[2] and "7d:" not in lines[2], lines[2]
    assert "5h:" in lines[3] and "7d:" in lines[3], lines[3]


@pytest.mark.parametrize("fixture", ["live-2.1.353.json", "live-2.1.351.json",
                                     "docs-example.json"])
def test_only_essentials_ever_reach_claude_codes_cut(fixture, runtime_dir, loki):
    """Claude Code cuts a line wider than COLUMNS - 4 with '…' (measured on 2.1.351 and
    2.1.353, as the statusline docs say). Segments must drop before that, so a line that
    wide may only be its tier-0 essentials, which overflow by design: their width is the
    line's width at COLUMNS=1, where everything else has dropped."""
    payload = load(fixture)
    loki.results = with_session(payload, payload["cost"]["total_cost_usd"])
    floor = [width(line) for line in render(payload, columns=1, runtime_dir=runtime_dir,
                                             loki_url=loki.url).stdout.splitlines()]
    cut = []
    for columns in range(90, 201):
        result = render(payload, columns=columns, runtime_dir=runtime_dir, loki_url=loki.url)
        cut += [(columns, n, width(line))
                for n, line in enumerate(result.stdout.splitlines(), 1)
                if width(line) > max(columns - 4, floor[n - 1])]
    assert not cut, f"(COLUMNS, line, width) cut by Claude Code: {cut}; essentials: {floor}"


def test_a_narrow_terminal_still_exits_0_with_output(runtime_dir, loki):
    """Claude Code shows nothing unless the script exits 0. Essentials overflow rather than
    drop, so even a very narrow terminal gets four lines."""
    payload = load("live-2.1.353.json")
    loki.results = with_session(payload, payload["cost"]["total_cost_usd"])
    for columns in (6, 12, 24, 40):
        result = render(payload, columns=columns, runtime_dir=runtime_dir, loki_url=loki.url)
        assert result.returncode == 0, (columns, result.stderr)
        assert len(result.stdout.splitlines()) == 4, (columns, result.stdout)


@pytest.mark.parametrize("fixture, expected", [
    # 238,210 tokens: 34% of the 700k auto-compact window, 23.8% of the 1M window
    ("live-2.1.351.json", "ctx ███░░░░░░░ 34% 238k / 1M (24% of 1M) +"),
    # 229,555 tokens: 33% (32.8) and 23% (22.96)
    ("live-2.1.353.json", "ctx ███░░░░░░░ 33% 229k / 1M (23% of 1M) +"),
])
def test_context_percent_counts_against_the_auto_compact_window(fixture, expected,
                                                                 runtime_dir, loki):
    """Since 2.1.336 used_percentage counts against the auto-compact window, as /context
    does: the bar, its color and its % follow it, and the share of the whole window
    follows the token count."""
    text = visible(render(load(fixture), columns=200, runtime_dir=runtime_dir,
                          loki_url=loki.url).stdout)
    assert expected in text, text


def test_share_of_the_window_is_left_out_where_it_agrees(runtime_dir, loki):
    """The docs' example: 15,500 of 200k is 7.75%, so used_percentage 8 says it all."""
    text = visible(render(load("docs-example.json"), columns=400, runtime_dir=runtime_dir,
                          loki_url=loki.url).stdout)
    assert "ctx ░░░░░░░░░░ 8% 15k / 200k +" in text, text
    assert "of 200k" not in text


def test_share_of_the_window_drops_first(runtime_dir, loki):
    """It repeats what 238k / 1M says, so it is the first segment to go."""
    payload = load("live-2.1.351.json")
    lines = render(payload, columns=200, runtime_dir=runtime_dir, loki_url=loki.url)
    full = visible(lines.stdout.splitlines()[2])
    assert "(24% of 1M)" in full
    narrower = visible(render(payload, columns=width(full) + 3, runtime_dir=runtime_dir,
                              loki_url=loki.url).stdout.splitlines()[2])
    assert narrower == full.replace(" (24% of 1M)", ""), (full, narrower)


def where(payload, runtime_dir, home="/nonexistent"):
    """Line 1's first segment."""
    return visible(render(payload, columns=400, runtime_dir=runtime_dir,
                          env={"HOME": home}).stdout.splitlines()[0]).split(" │ ")[0]


def test_line_1_shows_the_working_directory(runtime_dir):
    """The path follows Claude's cd, with ~ for $HOME; outside the project, it names it."""
    payload = load("live-2.1.353.json")      # project and cwd: /nonexistent/claude-statusline
    assert where(payload, runtime_dir) == "~/claude-statusline"
    assert where(payload, runtime_dir, home="/elsewhere") == "/nonexistent/claude-statusline"
    payload["workspace"]["current_dir"] = "/nonexistent/claude-statusline/tests"
    assert where(payload, runtime_dir) == "~/claude-statusline/tests"
    payload["workspace"]["current_dir"] = "/nonexistent/other"
    assert where(payload, runtime_dir) == "~/other (project claude-statusline)"
    payload["workspace"]["current_dir"] = "/nonexistent"
    assert where(payload, runtime_dir) == "~ (project claude-statusline)"


def repo_segment(payload, runtime_dir):
    """Line 1's repository segment, as shown, and the link it carries."""
    line1 = render(payload, columns=400, runtime_dir=runtime_dir).stdout.splitlines()[0]
    links = re.findall(r"\x1b\]8;;(https://[^\x07]+)\x07", line1)
    return visible(line1).split(" │ ")[1], links


def test_repo_shows_host_and_owner_even_when_its_name_is_the_directorys(runtime_dir):
    payload = load("live-2.1.353.json")      # directory and repo both claude-statusline
    assert repo_segment(payload, runtime_dir) == (
        "github.com/Machai-Kydoimos/claude-statusline",
        ["https://github.com/Machai-Kydoimos/claude-statusline"])


def test_repo_on_gitlab_shows_its_host_and_group(runtime_dir):
    """A GitLab project, nested group included, shows as host/group/name."""
    payload = load("live-2.1.353.json")
    payload["workspace"]["repo"] = {"host": "gitlab.example.org", "owner": "group/subgroup",
                                    "name": "claude-statusline"}
    assert repo_segment(payload, runtime_dir) == (
        "gitlab.example.org/group/subgroup/claude-statusline",
        ["https://gitlab.example.org/group/subgroup/claude-statusline"])
    payload["workspace"]["repo"]["host"] = "gitlab-work"   # an ssh alias: no web page
    assert repo_segment(payload, runtime_dir) == (
        "gitlab-work/group/subgroup/claude-statusline", [])


GRAFANA_LOKI = "http://127.0.0.1:1/api/datasources/proxy/uid/loki/loki/api/v1/query"


def test_session_id_links_to_its_events_in_grafana(runtime_dir):
    payload = load("live-2.1.353.json")
    out = render(payload, columns=200, runtime_dir=runtime_dir, loki_url=GRAFANA_LOKI).stdout
    line2 = out.splitlines()[1]
    assert visible(line2).startswith("Claude Code statusline development │ id:22222222 │ ")
    url = re.search(r"\x1b\]8;;([^\x07]+)\x07[^\x1b]*\x1b\[2mid:", line2).group(1)
    base, _, query = url.partition("?")
    assert base == "http://127.0.0.1:1/explore"
    params = urllib.parse.parse_qs(query)
    pane = json.loads(params["panes"][0])["sl"]
    assert pane["datasource"] == "loki"
    assert pane["queries"][0]["expr"] == (
        '{service_name="claude-code"} | session_id="22222222-3333-4444-8555-666666666666"')
    # From the session's start: here a week back, as the transcript does not exist
    assert abs(int(pane["range"]["from"]) / 1000 - (time.time() - 604800)) < 60


def test_session_id_is_plain_without_grafana(runtime_dir):
    """Loki reached directly, not through Grafana's proxy, gives no Grafana to link to."""
    out = render(load("live-2.1.353.json"), columns=200, runtime_dir=runtime_dir,
                 loki_url="http://127.0.0.1:1/loki/api/v1/query").stdout
    line2 = out.splitlines()[1]
    assert "id:22222222" in visible(line2)
    assert "\x1b]8;;" not in line2


def test_subagent_rows(runtime_dir):
    now_ms = int(time.time() * 1000)
    payload = {"session_id": "x", "columns": 140, "tasks": [
        {"id": "a1", "name": "web-fetch", "agentType": "web-fetch", "status": "running",
         "label": "Fetching the statusline docs", "startTime": now_ms - 65_000,
         "model": "claude-opus-5-5", "effort": "max", "contextWindowSize": 1_000_000,
         "tokenCount": 50_035, "tokenSamples": [40_000, 45_000, 50_035]},
        {"id": "a2", "status": "completed", "tokenCount": 0},
    ]}
    result = run(SUBAGENT_STATUSLINE, json.dumps(payload), columns=140, runtime_dir=runtime_dir)
    assert result.returncode == 0
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    assert [row["id"] for row in rows] == ["a1", "a2"]
    assert all(row["content"] for row in rows)  # an empty content would hide the row
    first, second = (visible(row["content"]) for row in rows)
    for expected in ["web-fetch", "Opus 5.5 max", "↓50k tok (ctx ≤5% of 1M)", "+1k/s",
                     "1m05s", "│ Fetching the statusline docs"]:
        assert expected in first, (expected, first)
    assert second == "agent · completed"


def test_shellcheck_reports_nothing():
    """ShellCheck comes from the dev group (shellcheck-py), so a missing one fails rather
    than skips: CI must not pass by not looking."""
    scripts = [STATUSLINE, SUBAGENT_STATUSLINE, *sorted(STATUSLINE.parent.glob("tools/*.sh"))]
    assert shutil.which("shellcheck"), "shellcheck missing: run the tests with uv run"
    result = subprocess.run(["shellcheck", *map(str, scripts)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
