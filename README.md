# claude-statusline

[![CI][ci-badge]][ci]
[![Latest release][release-badge]][release]
[![License][license-badge]](LICENSE)

[![ShellCheck: checked][shellcheck-badge]][linters]
[![Ruff][ruff-badge]][linters]
[![mypy: checked][mypy-badge]][linters]
[![rumdl: checked][rumdl-badge]][linters]
[![Oxlint: checked][oxlint-badge]][linters]
[![actionlint: checked][actionlint-badge]][linters]
[![zizmor][zizmor-badge]][linters]

A status line for [Claude Code](https://code.claude.com/docs/en/statusline) that answers
four questions at a glance: where you are, which session this is, how the session is going,
and how close you are to your usage limits. It shows as much as you ask for, in one of seven
layouts or one of your own, set from Claude Code's prompt with `/sl` or in a config file. It
fits the terminal's width: in plain words where there is room, in shorter ones where there
isn't, and then without its least useful parts. It is Bash and jq, with optional dollar figures
from Claude Code's own telemetry.

An unofficial project, not affiliated with Anthropic.

![Claude Code's prompt with the status line under it, at 132 columns: the directory,
repository, branch and pull request; the session's name, ID and model; the context bar, cost,
prompt cache, lines changed and duration; this prompt's cost, the 5-hour limit, today's spend
and the 7-day limit](docs/statusline.svg)

*A made-up session, drawn from the script's own output by `tools/screenshots.py`.*

**[Install](#install)** · [Configure](#configuration) · [Layouts](#layouts) ·
[The /sl command](#the-sl-command) · [Agent rows](#agent-panel-rows) ·
[What it reads and sends](#what-it-reads-writes-and-sends)

## What it shows

Four lines, each answering one question. This is all of the session pictured above, in plain
words and in the short ones for a row that has no room for more. The 132 columns of the picture
leave out a few parts:

| You see | In short | It means |
| --- | --- | --- |
| **1. Where you are** | | |
| `~/code/my-app` | | Claude's working directory, which follows its `cd`. After it come any directories you added, and the project when Claude is outside it. |
| `github.com/you/my-app` | | The repository, on GitHub, GitLab or elsewhere, linked to its page. |
| `⎇ feature/login · uncommitted changes · ↑1 to push` | `⎇ feature/login* ↑1` | The git branch, with what isn't committed, pushed (`↑`) or pulled (`↓`) yet. |
| `PR #42 review pending` | `PR #42 pending` | The branch's pull or merge request, colored by its review state. |
| **2. Which session this is** | | |
| `session: login flow` | `login flow` | Its name. |
| `session ID 3f9c2a71` | `id:3f9c2a71` | The first 8 characters of its ID, to tell sessions apart (`claude --resume` takes only the whole ID). With Loki, a link to the session's events in Grafana. |
| `Opus 5.5 · high effort · 🧠 thinking` | `Opus 5.5 · effort:high · 🧠` | The model, its effort, and `🧠` when it thinks. In fast mode, `⚡` too. |
| `Claude Code 2.1.353` | `v2.1.353` | Claude Code's version. |
| **3. How it is going** | | |
| `context ████░░░░░░ 41% · 164k of 400k tokens` | `ctx ████░░░░░░ 41% 164k / 400k` | The context: 164k tokens, 41% of the 400k auto-compact window, as `/context` counts them. |
| `· auto-compacts at ~367k` | `· compacts ~367k` | [Where Claude Code compacts](#when-claude-code-compacts) the conversation. |
| `(16% of the 1M window) · last request +2.4k` | `(16% of 1M) +2.4k` | The share of the model's whole context, and what the last request added. |
| `session cost $4.12 · avg $3.43/h` | `$4.12 · $3.43/h` | The session's cost, and its cost per hour. |
| `prompt cache 96% hits · lasts 1h` | `cache 96% 1h` | The prompt cache: how much of the input comes from it, and how long it lasts unused. It counts down as that runs out, then warns `COLD`. |
| `· 1 miss (ttl-1h 1) re-cached 31k, last 25m ago` | `· 1 miss (31k)` | The times it missed, by cause, and the tokens written again for that. |
| `+214/-37 lines` | `+214/-37` | Lines added and removed. |
| `⏱ open 1h12m (27% waiting on the API)` | `⏱ 1h12m (api 27%)` | How long the session has run, and the share of that spent waiting for the API. |
| **4. Use across sessions** | | |
| `this prompt $0.43 · 7 requests (agents 0.12)` | `prompt $0.43 · 7 req (agents 0.12)` | This prompt's cost and requests, and how much of it was agents. |
| `🔥 last hour $2.85` | `🔥 $2.85/h` | The cost of the last hour. |
| `5-hour limit 31% · resets in 4h20m` | `5h:31%(4h20m)` | The 5-hour limit: 31% used, and 4h20m until it resets. |
| `· $9.60 spent · lasts at ≤16%/h · runs out in 1h30m` | `$9.60 ≤16%/h out 1h30m` | What was spent in it, the pace that would last until the reset, and when it runs out at the current pace. |
| `today $18.00 (headless 1.10 · agents 2.30 · background 0.40)` | `today $18.00 (headless 1.10 · agents 2.30 · aux 0.40)` | Today's cost, and how much of it was `claude -p` runs, agents and background requests. |
| `7-day limit 22% · resets in 4d15h · $61.00 spent · lasts at ≤17%/d` | `7d:22%(4d15h) $61.00 ≤17%/d` | The 7-day limit, read the same way. |

Some parts show only when there is something to say: the worktree, the vim mode, the agent,
remote control, an output style other than the default, API errors in the last hour, a
gateway's spend limit, and an update notice.

Line 4's costs and API errors come from [a Loki](#dollar-figures-from-loki), if you have one.
The rest needs none, the limits included. Claude Code 2.1.353 and later send all that it takes;
what an older one doesn't send is left out.

A mistake in the configuration is named in front of line 1, or on a row above it, and a Loki
that doesn't answer gets a warning on line 4: a problem never leaves the status line blank. A
render takes about 40 ms on a desktop, or 60 ms with Loki.

### Fitting the width

Claude Code cuts off a status line that is wider than the terminal less four columns, and ends
it with `…`. So each row is made to fit, in short words first. Where even those are too long for
all of it:

- **Long names are cut.** A path or a branch keeps its two ends, as in `~/…/login`, and any
  other name its first 25 columns.
- **Then the least useful parts drop.** Every segment has a tier: 0 essential, 1 useful, 2 extra,
  3 redundant. The highest tier goes first, rightmost first, and a detail, such as a limit's
  spend, before the segment it belongs to. The compaction point goes with the extras, and the
  cache's misses with the redundant. One long part can leave room for several short ones, so
  whatever still fits then comes back, lowest tier first.
- **The essentials never drop.** Under about 60 columns they can be too long for one row. They
  then go on in another, as long as all of them take no more than a sixth of the terminal's
  height, or four rows. Under about 35 columns, one value alone can be too long.

The words then grow into the room that is left, so none of them costs a value its place, and the
icons stay in front of them. `wording`, in [the configuration](#configuration), says how far they
may go:

| Wording | Claude Code's version | The 5-hour limit |
| --- | --- | --- |
| `long` (the default) | `Claude Code 2.1.353` | `5-hour limit 31% · resets in 4h20m` |
| `medium` | `CC v2.1.353` | `5h limit 31% · resets 4h20m` |
| `short` | `v2.1.353` | `5h:31%(4h20m)` |

![The full level at 140, 100 and 64 columns. At 140 the first two lines are in plain words and
the last two in short ones. At 100 the share of the whole context, the lines changed, the
duration and today's breakdown go; at 64 the repository, the session ID, the compaction point,
the cache, this prompt and the 7-day spend go too](docs/widths.svg)

## Install

Two steps: a script to install, and a setting that points Claude Code at it. The `/sl` command
and the dollar figures are optional, and can come later.

### Requirements

- bash 5 or later, jq 1.6 or later and git, plus curl for Loki.
- Linux or macOS. CI runs the tests on the latest Ubuntu (bash 5.3, jq 1.8), on Debian 12
  (bash 5.2, jq 1.6), and on macOS 26 with Homebrew's bash and the system's own BSD tools; the
  scripts are developed on Fedora 43. On Windows, WSL is Linux too, but untested.
- On macOS, `brew install bash`. The system's bash is 3.2, so a status line run by it
  shows only a hint to install a newer one. macOS 26 includes jq; an older one may need
  `brew install jq`.
- Python and [uv](https://docs.astral.sh/uv/), only to run the tests and linters.

### The status line

```sh
git clone https://github.com/Machai-Kydoimos/claude-statusline.git
cd claude-statusline && tools/install.sh
```

That installs `main`, which CI tests on every change. To install a release instead, check
out its tag first (`git checkout v1.4.1`), or download its source from the [releases
page](https://github.com/Machai-Kydoimos/claude-statusline/releases) and run its
`tools/install.sh`. [CHANGELOG.md](CHANGELOG.md) says what each release changed.

`install.sh` copies `statusline.sh` into `~/.claude/` (or `$CLAUDE_CONFIG_DIR`), after
checking that it renders its test input, and says what else is needed. Then point Claude Code
at the copy in `~/.claude/settings.json`, in place of any `statusLine` there (the same key is
in `settings-fragment.json`):

```json
{
  "statusLine": {
    "type": "command",
    "command": "bash ~/.claude/statusline.sh",
    "refreshInterval": 10,
    "hideVimModeIndicator": true
  }
}
```

`refreshInterval` reruns it every 10 seconds, so countdowns and spend move while Claude is
idle; without it, Claude Code reruns it only as the conversation moves.
`hideVimModeIndicator` hides Claude Code's own `-- INSERT --`, since line 2 shows the vim
mode. Open sessions pick up the change by themselves. `~/.claude/statusline.sh --list` says what
shows, and names any mistake in the configuration.

On macOS, `bash` in that command is Homebrew's when Homebrew's `bin` comes before `/bin`
on Claude Code's PATH, as `brew shellenv` arranges in a terminal. If the status line shows
the hint instead, name Homebrew's bash: `"command": "/opt/homebrew/bin/bash
~/.claude/statusline.sh"` (`/usr/local/bin/bash` on an Intel Mac).

### Adding /sl

A plugin adds `/sl`, which changes the configuration from Claude Code's prompt (see [The `/sl`
command](#the-sl-command)), and rows for the agent panel that say more (see [Agent panel
rows](#agent-panel-rows)). At the prompt of a session:

```text
/plugin install statusline-levels --marketplace Machai-Kydoimos/claude-statusline
```

Or from a shell, `claude plugin install statusline-levels --marketplace
Machai-Kydoimos/claude-statusline`. New sessions have it; `/reload-plugins` adds it to one
already open. It comes from this repository's marketplace, `machai-kydoimos-statusline`, and
needs Claude Code 2.1.353 or later; it is tested with that version, and every week with the
newest.

### Dollar figures from Loki

Line 4's dollar figures and API errors, and line 2's link, come from the events Claude Code
exports with OpenTelemetry, kept in a Loki. The simplest Loki is the
[`grafana/otel-lgtm`](https://github.com/grafana/docker-otel-lgtm) image, which bundles an
OpenTelemetry collector, Loki and Grafana:

```sh
docker run -d --name otel-lgtm -p 127.0.0.1:3000:3000 \
  -p 127.0.0.1:4317:4317 -p 127.0.0.1:4318:4318 grafana/otel-lgtm
```

Publish its ports on 127.0.0.1, as above: its Grafana lets anyone in as an admin, with no
login.

That is enough to try it, but the data goes when the container is removed. For a stack to keep,
under Podman and systemd, [otel-lgtm-tools](https://github.com/Machai-Kydoimos/otel-lgtm-tools)
has an example, updates with a backup and a way back, and a Grafana dashboard. Use its settings
for Claude Code rather than those below: they add the metrics that the dashboard needs.

Then have Claude Code export its events there, in `~/.claude/settings.json`, which new sessions
read at their start:

```json
{
  "env": {
    "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
    "OTEL_LOGS_EXPORTER": "otlp",
    "OTEL_EXPORTER_OTLP_PROTOCOL": "grpc",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4317"
  }
}
```

Then tell the status line where to ask: through Grafana's datasource proxy, which also
makes line 2's session ID a link into Grafana.

```sh
~/.claude/statusline.sh --set loki=http://127.0.0.1:3000/api/datasources/proxy/uid/loki/loki/api/v1/query
```

The figures are sums of each API request's `cost_usd`, an estimate at API prices: on a Pro
or Max plan, a measure of use rather than a charge. Claude Code's [monitoring
docs](https://code.claude.com/docs/en/monitoring-usage) say what the events hold. With
Loki down, line 4 says `telemetry unreachable` and keeps the limits.

## Configuration

![The same session at each level, at 120 columns: minimal is one line; lean packs the
essentials into two; standard has four lines without the extras; full has
everything](docs/levels.svg)

What shows is set in `~/.config/claude-statusline/config.json` (or the file named by
`STATUSLINE_CONFIG`). Every key is optional; with no file, everything shows, at the full
level, except line 4's Loki figures:

```json
{
  "$schema": "https://raw.githubusercontent.com/Machai-Kydoimos/claude-statusline/main/schemas/config.schema.json",
  "level": "standard",
  "layout": "compact",
  "wording": "medium",
  "show": { "money": false, "version": true, "5h.allowance": true },
  "loki": "http://127.0.0.1:3000/api/datasources/proxy/uid/loki/loki/api/v1/query"
}
```

| Key | Values |
| --- | --- |
| `level` | `lean` shows tier 0, `standard` tiers 0–1, `full` every tier (the default). `minimal` is `lean` without the where line and today. |
| `layout` | where it stands: `lines`, `compact`, `columns`, `split`, `single`, `panel` or `budget` (see [Layouts](#layouts)), or the name of [a layout of your own](#a-layout-of-your-own). Unless this says otherwise, `lean` and `minimal` are `compact` and the other levels `lines`. |
| `wording` | how far the words go where a row has room for them: `short`, `medium` or `long`, the default (see [Fitting the width](#fitting-the-width)). |
| `show` | `true` or `false` for a name, whatever the level: a line (`where`, `session`, `usage`, `account`), a group (`money`: every dollar figure; `limits`: the 5-hour, 7-day and spend limits), a segment (`cache`), or a segment's detail (`5h.spend`). |
| `$schema` | the address of [the file's schema](schemas/config.schema.json), as above. An editor that reads JSON schemas, such as VS Code, then completes the names, says what each shows, and marks a mistake as you type. The status line ignores it. |
| `loki` | the Loki query endpoint that line 4 sums. Without it, those figures are left out. Through Grafana's datasource proxy, line 2's session ID also links to that Grafana. |

A segment's own key decides first, then its parent's (`5h` for `5h.spend`), then its
line's and groups' (where `false` wins), then the level. A detail never shows without its
segment. Only the Loki sums that something shown needs are asked for; with none, no
request is made.

| Line | lean | standard adds | full adds |
| --- | --- | --- | --- |
| `where` | `dir` `git` | `worktree` `pr` | `dir.project` `dir.added` `repo` |
| `session` | `vim` `model` `agent` | `name` `remote` `version` | `id` `style` |
| `usage` | `context`; `cache` when cold, `cost` without rate limits | `context.compact` `cost` `cache` | `context.growth` `context.share` `cache.history` `diff` `duration` |
| `account` | `telemetry` `5h` `5h.out` `today` `7d` `7d.out` `spend` `errors`; `notice` for a security or pending fix | `prompt` `5h.spend` `today.parts` `7d.spend`; `notice` when the check is stale | `prompt.parts` `hour` `5h.allowance` `7d.allowance` `notice` |

Without rate limits in the payload (API billing), the session cost counts as essential.

From a shell:

```sh
~/.claude/statusline.sh --list                         # every name, its level, and if it shows now
~/.claude/statusline.sh --set level=lean cache=false   # write the file; name= removes a key
~/.claude/statusline.sh --set wording=short            # the fewest letters, at any width
~/.claude/statusline.sh --layout split                 # a layout as a file, to start your own from
~/.claude/statusline.sh --version                      # the release installed
STATUSLINE_LEVEL=lean claude                           # one session's level, over the file's
```

A change shows at the status line's next refresh: within 10 seconds with
`refreshInterval: 10`.

### Layouts

A layout places what the level and `show` let through:

| Layout | How it stands |
| --- | --- |
| `lines` | a line per question: where, session, usage, account |
| `compact` | the lines packed into as few as fit, with `┃` between them |
| `columns` | the lines side by side (see [Columns](#columns)) |
| `split` | two rows, the work on the left, the model and the limits on the right |
| `single` | one row, the model and the context on the left, the limits on the right |
| `panel` | three columns: the work, this session, the limits |
| `budget` | three rows, money first |

![The split, single, panel and budget layouts at 120 columns: two rows and one row, each with a
left part and a right part; three columns; and three rows that open with the
costs](docs/layouts.svg)

`budget` and `panel` fit in about 80 columns, `split` in 95 and `single` in 110. In a narrower
terminal, a row with a right side breaks in two before it.

### Columns

![The columns layout at 132 columns: four columns, for the directory, the session, its usage
and the account, with their separators lined up. Standard takes five rows and full
six](docs/columns.svg)

With `"layout": "columns"`, the lines stand side by side: a column per question, a segment to
a row. It suits `standard` and `full` in a terminal about 120 columns wide or more:

- **It shows more.** Lines leave space empty beside the short ones. At 132 columns, the full
  level leaves out 7 of this session's segments as lines and 1 as columns.
- **It takes a row or two more,** usually four to six where lines take four. `lean` and
  `minimal` would be mostly blank cells, so `compact` suits them better.

Columns have to fit the terminal's height too: they take up to a sixth of its rows, or four
if that is more. Where they are too wide, long names are cut first. Then a segment's details
move to the row below it, as today's breakdown does above, the repository goes without its host,
and the highest tier drops, as it does from lines. The essentials alone need 100 to 135 columns,
depending on the names and on any warning; in a narrower terminal, the level's own layout shows
instead.

### A layout of your own

A layout is a small JSON file in `~/.config/claude-statusline/layouts/`, or in the folder
`layouts` beside whatever file `STATUSLINE_CONFIG` names. Start from one of the script's own:

```sh
mkdir -p ~/.config/claude-statusline/layouts
~/.claude/statusline.sh --layout split > ~/.config/claude-statusline/layouts/mine.json
~/.claude/statusline.sh --set layout=mine
```

Then edit it. A change shows at the next refresh:

```json
{
  "$schema": "https://raw.githubusercontent.com/Machai-Kydoimos/claude-statusline/main/schemas/layout.schema.json",
  "description": "The context and the limits, then the branch and the model",
  "separator": "•",
  "rows": [
    ["context", "cache", "fill", "5h", "7d"],
    ["git", "fill", "model"]
  ]
}
```

- **`rows`** are lists of names, from the left. `fill` pushes what follows it to the right
  edge, and leaves at least 3 columns.
- **`columns`**, in place of `rows`, are lists of names from the top, side by side. Where they
  don't fit, each shows as a row.
- **A name** is a segment (`--list` has them all), which brings its details: `5h` its spend
  and its pace. A line's name, such as `usage`, stands for those of its segments that no list
  names.
- **What no list has does not show,** warnings included: `telemetry` is the one that Loki is
  down.
- **`"pack": true`** joins the rows into as few as fit, as `compact` does. `separator` stands
  between two segments in place of `│`.

A mistake in the file is named in front of the first row, or above the columns. An unknown name
is skipped, and a file that can't be used gives way to the level's own layout. With `$schema`
in it, an editor finds most mistakes as you type.

To share a layout, share the file. One from someone else is safe to try: it can place segments
and name a separator, and nothing more. The script's own are files too, in
[layouts/](layouts).

## The /sl command

![The /sl icon: the command over a status line of four colored segments](docs/icon.svg)

![Claude Code's question dialog opened by /sl: the four levels, each with a line on what
it shows, the current one marked "(now)", and a fifth option to type
arguments](docs/sl-picker.svg)

`statusline-levels`, a Claude Code plugin in `mod/`, adds `/sl`: the configuration above,
from the prompt. It runs without a model turn, at once even while Claude is working, and
nothing it prints reaches the model.

```text
/sl                       pick a level with the arrow keys
/sl lean                  set the level: minimal, lean, standard or full
/sl split                 set the layout, one of the script's or your own
/sl medium                set the wording: long, medium or short
/sl show cost version     show names, whatever the level (or: +cost +version)
/sl hide today money      hide names (or: -today -money)
/sl reset cost            back to the level's choice; /sl reset alone: all of them, after asking
/sl layout                pick the layout; /sl layout default: back to the level's own
/sl wording               pick the wording, with an example of each
/sl list                  what each line shows and hides; /sl list all: the full table
```

Bare `/sl` opens Claude Code's own question dialog over the four levels. Its last option,
"Type something else", takes arguments (`lean +cost`), and several can go together, such as
`/sl standard columns`. A misspelled name gets the nearest one suggested. `/sl layout` opens
the same dialog over the layouts, your own first, three to a page.

Each command is answered with what it set and how everything now stands:

```text
> /sl medium
✔ wording medium (was long)
Status line within 10 s: level full · layout columns · wording medium
```

The ✔ is for what the script reports back as set, `(as before)` if it was so already. A ✘ means
that nothing changed, and says why: a command is carried out whole or not at all. Claude Code
draws the status line again only at its next refresh, so a change shows within the
`refreshInterval` of its setting.

`/sl` changes nothing itself: it runs the status line script's `--json` and `--set`, so
the names, the checks and the file stay the script's. The script is the one the
`statusLine` setting runs, else `~/.claude/statusline.sh`; `STATUSLINE_SCRIPT` names
another. Any `STATUSLINE_*` variable set in that setting's command goes with it, so if a
`STATUSLINE_CONFIG` there names a config file, that is the file `/sl` changes. `/sl` runs
the script with the first `bash` on Claude Code's PATH, so on macOS it needs Homebrew's
`bin` on that PATH, even where the setting names Homebrew's bash.

## When Claude Code compacts

```text
context ███░░░░░░░ 37% · 148k of 400k tokens · auto-compacts at ~367k (15% of the 1M window)
```

Claude Code compacts a conversation by itself, 33k tokens short of its auto-compact window.
For a current model with a 1M context that window is 400k, unless you set another with
`/autocompact`. The % and the bar count against it, so the bar turns red 29k tokens before a
400k window compacts. A 200k window compacts first, on yellow.

- **With auto-compaction off,** the line says `auto-compact off`, and the % counts against
  the model's whole window.
- **A conversation left alone** is compacted sooner, after about 55 minutes, if it holds
  200k tokens or more and its cache lasts an hour. The cache then counts down to that:
  `prompt cache 97% hits · compacts in 8m (300k tokens)`.
- **Models before 4.6,** and 4.6 with a 1M window, compact only once their context is full, so
  no point shows, unless you set a window for them.
- **A resumed conversation** counts against the whole window until its first reply, and has
  no point until then.

Claude Code sends the % but neither the window nor the point. The script finds them in Claude
Code's settings files and variables, and shows a window only if it agrees with the %. It
can't see a flag or a policy that a server sends. So with `--autocompact 500k` the line
shows `of 1M` and no point, and where such a flag or policy has turned auto-compaction off,
it still names a point near the window's end. Before Claude Code 2.1.336 the % counted
against the whole window, so no point shows there.

## Agent panel rows

The plugin that [adds `/sl`](#adding-sl) also draws the rows of Claude Code's agent panel, which
shows under the prompt while agents work:

```text
scout · Haiku 5.5 medium · ↓33k tok (ctx ≤4% of 1M) · +1.3k/s · $0.04 · 1m05s │ Reading the tests
```

| You see | It means |
| --- | --- |
| `scout` | The agent's name, or its type when it has none. |
| `Haiku 5.5 medium` | Its model, and the effort its last request was sent with. |
| `↓33k tok (ctx ≤4% of 1M)` | The tokens it has used, and the most of its context they can fill. |
| `+1.3k/s` | How fast those tokens grow, over the last minute or so. |
| `$0.04` | What it has cost, by Claude Code's estimate. Agents it starts are not in it. |
| `1m05s` | How long ago it started. |
| `Reading the tests` | What it is doing. |

An agent that isn't running says so before the `│`, such as `waiting` (for one it started) or
`idle`. The figures refresh every 5 seconds. In a narrow terminal the growth goes first, then the
share of the context, the effort and the cost, so that what the agent is doing still shows.

To keep Claude Code's own rows, turn *Agent rows* off in `/config`. The plugin draws them in the
terminal alone: the desktop app and VS Code keep their own.

Before 1.3.0 a script drew them, `subagent-statusline.sh`, for the `subagentStatusLine` setting,
which Claude Code has deprecated. The plugin leaves the rows to that setting for as long as it is
there. So take it out of `~/.claude/settings.json`, and delete the script from `~/.claude/`.

## What it reads, writes and sends

- **Reads** the session JSON Claude Code pipes to it, its config and layout files, `git
  status` in Claude's working directory, when the session's transcript was made (not what is
  in it), and three values from Claude Code's settings files: the auto-compact window, and
  whether auto-compaction and idle compaction are on.
- **Writes** small state files in `$XDG_RUNTIME_DIR`, or in `/tmp` where there is none, as on
  macOS. A reboot clears them. With Loki, it also keeps each session's cost, summed up to an
  hour ago, in `~/.local/state/claude-statusline/`, so that a session resumed months later
  costs no more to sum than a new one.
- **Sends** nothing anywhere, unless `loki` is set; then it queries that URL alone.
- **The update notice** at the end of line 4 is read from
  `~/.cache/otel-lgtm-updates/notice`, one line `<level>|<text>|<detail>`. The daily check of
  [otel-lgtm-tools](https://github.com/Machai-Kydoimos/otel-lgtm-tools) writes it; none ships
  here. A `security` or `pending` level is essential; a file older than three days shows as a
  stale check.

[SECURITY.md](SECURITY.md) has the details, and how to report a vulnerability.

## Updating and removing

In your clone:

```sh
git pull && tools/install.sh
claude plugin marketplace update machai-kydoimos-statusline
claude plugin update statusline-levels@machai-kydoimos-statusline
```

`install.sh` keeps the copy it replaces as `statusline.sh.bak-<date>`, and moves the new one into
place by renaming it, so a session never reads a half-written script. The plugin updates only
when its version goes up, and new sessions get the update. To stay on a release
rather than follow `main`, check out its tag in your clone (`git checkout v1.4.1`) before
`tools/install.sh`, and add the marketplace at that tag:
`claude plugin marketplace add Machai-Kydoimos/claude-statusline#v1.4.1`.

Added `/sl` before 1.0.0? Its marketplace was renamed then: see the
[changelog](CHANGELOG.md#from-before-100) to move it over.

To remove it all: take the `statusLine` key out of `~/.claude/settings.json`; delete
`statusline.sh` and its backups from `~/.claude/`, then `~/.config/claude-statusline/` and
`~/.local/state/claude-statusline/`; and run
`claude plugin marketplace remove machai-kydoimos-statusline`, which uninstalls the plugin too.

## Contributing

Found a mistake, or something missing? [Open an
issue](https://github.com/Machai-Kydoimos/claude-statusline/issues), with your version of Claude
Code and what `~/.claude/statusline.sh --list` prints. That names your config file and your
Loki, so take out what is private.

[CONTRIBUTING.md](CONTRIBUTING.md) covers trying a change, the tests and linters, the golden
renders, the pictures, capturing a payload and making a release.

## License

[MIT](LICENSE).

<!-- rumdl has no badge of its own, so this one carries its small-size mark, favicon.svg from
     its repository, as data in the URL. -->

[actionlint-badge]: https://img.shields.io/badge/actionlint-checked-2088FF?logo=githubactions&logoColor=white
[ci]: https://github.com/Machai-Kydoimos/claude-statusline/actions/workflows/ci.yml?query=branch%3Amain
[ci-badge]: https://github.com/Machai-Kydoimos/claude-statusline/actions/workflows/ci.yml/badge.svg?branch=main
[license-badge]: https://img.shields.io/github/license/Machai-Kydoimos/claude-statusline
[linters]: CONTRIBUTING.md#linters
[mypy-badge]: https://www.mypy-lang.org/static/mypy_badge.svg
[oxlint-badge]: https://img.shields.io/badge/Oxlint-checked-007F7B?logo=oxc
[release]: https://github.com/Machai-Kydoimos/claude-statusline/releases/latest
[release-badge]: https://img.shields.io/github/v/release/Machai-Kydoimos/claude-statusline
[ruff-badge]: https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json
[rumdl-badge]: https://img.shields.io/badge/rumdl-checked-2A6DB2?logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA2NCA2NCI%2BPGcgZmlsbD0ibm9uZSIgc3Ryb2tlPSIjRjA0QjUwIiBzdHJva2Utd2lkdGg9IjEwIiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiPjxwYXRoIGQ9Ik0yNyA4IDE1IDU2Ii8%2BPHBhdGggZD0iTTQ4IDggMzYgNTYiLz48cGF0aCBkPSJNMTAgMjVoNDQiLz48cGF0aCBkPSJNNyA0M2g0NCIvPjwvZz48L3N2Zz4%3D
[shellcheck-badge]: https://img.shields.io/badge/ShellCheck-checked-4EAA25?logo=gnubash&logoColor=white
[zizmor-badge]: https://img.shields.io/badge/%F0%9F%8C%88-zizmor-white?labelColor=white
