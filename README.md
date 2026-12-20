# claude-statusline

A dense, four-line status line for [Claude Code](https://code.claude.com/docs/en/statusline),
plus custom rows for its agent panel. Bash and jq; line 4 reads Claude Code's own
per-request cost from a local Loki. How much shows is configurable, from one line of
essentials to everything (see Configuration).

| File | Run by Claude Code as |
| --- | --- |
| `statusline.sh` | the `statusLine` command: reads the session JSON on stdin, prints up to four lines |
| `subagent-statusline.sh` | the `subagentStatusLine` command (deprecated, see below): one `{"id","content"}` JSON line per agent-panel row |
| `settings-fragment.json` | the two settings keys as they stand in `~/.claude/settings.json` |
| `mod/` | `statusline-levels`, a Claude Code mod that adds `/sl` (below) |

## What it shows

1. **Where:** the working directory, which follows Claude's `cd` (+ added dirs; the project,
   when it is outside it) · repo, as host/owner/name (`github.com/owner/name`, or a GitLab
   project's host/group/name), linked to its page · git branch, dirty, ahead/behind ·
   worktree · PR/MR.
2. **Session:** name · ID · vim mode · model · effort · fast mode · thinking · agent · remote ·
   output style · version. The ID (`id:2ae4fe77`, the start of the one that `claude --resume`,
   the transcript's file name and Loki use) links to Grafana Explore, showing the session's
   events from its start.
3. **This session:** context bar and % of the auto-compact window (as `/context` counts it),
   tokens / window, share of the whole window, the last request's growth · session cost and
   burn rate · prompt cache (hit ratio, TTL, cold warning, misses by cause) · lines ± ·
   duration and API share.
4. **Across sessions:** this prompt · last hour · the 5-hour limit · today, by source · the
   7-day limit · API errors in the last hour · the otel-lgtm update notice. Each limit shows
   its use, countdown, spend, allowance and run-out projection, as in
   `5h:31%(4h20m) $11.91 ≤16%/h out 1h29m`. Dollar figures come from Loki; the limits come
   from the payload, so they stay when Loki is down.

Each segment has a tier (0 essential, 1 useful, 2 extra, 3 redundant). Claude Code cuts a line
wider than `COLUMNS` − 4 with `…` (measured on 2.1.351 and 2.1.353), so a line that would be
wider drops its least valuable segment first instead.

## Configuration

What shows is set in `~/.config/claude-statusline/config.json` (or the file named by
`STATUSLINE_CONFIG`). Every key is optional; with no file, everything above shows, except
line 4's Loki figures:

```json
{
  "level": "standard",
  "layout": "compact",
  "show": { "money": false, "version": true, "5h.allowance": true },
  "loki": "http://127.0.0.1:3000/api/datasources/proxy/uid/loki/loki/api/v1/query"
}
```

| Key | Values |
| --- | --- |
| `level` | `lean` shows tier 0, `standard` tiers 0–1, `full` every tier (the default). `minimal` is `lean` without the where line and today. |
| `layout` | `lines`, one per question, or `compact`: the lines packed into as few as fit, with `┃` between them. `lean` and `minimal` are compact unless this says otherwise. |
| `show` | `true` or `false` for a name, whatever the level: a line (`where`, `session`, `usage`, `account`), a group (`money`: every dollar figure; `limits`: the 5-hour, 7-day and spend limits), a segment (`cache`), or a segment's detail (`5h.spend`). |
| `loki` | the Loki query endpoint that line 4 sums. Without it, those figures are left out. Through Grafana's datasource proxy, line 2's session ID also links to that Grafana. |

A segment's own key decides first, then its parent's (`5h` for `5h.spend`), then its
line's and groups' (where `false` wins), then the level. A detail never shows without its
segment. A mistake in the file (bad JSON, a misspelled name) shows as a warning at the
start of line 1, with the defaults in force, never as a blank status line. Only the Loki
sums that something shown needs are asked for; with none, no request is made.

| Line | lean | standard adds | full adds |
| --- | --- | --- | --- |
| `where` | `dir` `git` | `worktree` `pr` | `dir.project` `dir.added` `repo` |
| `session` | `vim` `model` `agent` | `name` `remote` `version` | `id` `style` |
| `usage` | `context`; `cache` when cold, `cost` without rate limits | `cost` `cache` | `context.growth` `context.share` `cache.history` `diff` `duration` |
| `account` | `telemetry` `5h` `5h.out` `today` `7d` `7d.out` `spend` `errors`; `notice` for a security or pending fix | `prompt` `5h.spend` `today.parts` `7d.spend`; `notice` when the check is stale | `prompt.parts` `hour` `5h.allowance` `7d.allowance` `notice` |

Without rate limits in the payload (API billing), the session cost counts as essential.

```sh
statusline.sh --list                          # every name, the level that shows it, and whether it shows now
statusline.sh --set level=lean cache=false    # write the file; name= removes a key
STATUSLINE_LEVEL=lean claude                  # one session's level, over the file's
```

A change shows at the status line's next refresh, every 10 s with `refreshInterval: 10`.
Without a `refreshInterval`, Claude Code reruns the command only as the conversation moves.

## The `/sl` command

`mod/` holds `statusline-levels`, a Claude Code mod that adds `/sl`, the configuration
above from Claude Code's prompt. It runs without a model turn, works while Claude is
busy, and nothing it prints reaches the model.

```text
/sl                       pick a level with the arrow keys
/sl lean                  set the level: minimal, lean, standard or full
/sl show cost version     show names, whatever the level (or: +cost +version)
/sl hide today money      hide names (or: -today -money)
/sl reset cost            back to the level's choice; /sl reset alone: all of them, after asking
/sl layout compact        lines, compact, or default (the level's own); bare, it asks
/sl list                  what each line shows and hides; /sl list all: the full table
```

Bare `/sl` opens Claude Code's own question dialog over the four levels, each with a line on
what it shows and the current one marked. Its last option, "Type something else", takes
arguments (`lean +cost`). A misspelled name gets the nearest one suggested.

`/sl` changes nothing itself: it runs the statusline script's `--json` and `--set`, so the
names, the checks and the file stay the script's. The script is the one the `statusLine`
setting runs (in this folder, the working copy), else `~/.claude/statusline.sh`;
`STATUSLINE_SCRIPT` names another.

To install it, at the prompt of a terminal session (the repository is private, so git
needs a credential for github.com):

```text
/plugin install statusline-levels --marketplace Machai-Kydoimos/claude-statusline
```

To develop it: `claude plugin validate mod` checks the manifest and type-checks the module,
`claude plugin test mod` runs its tests (`mod/tests/`) against Claude Code's own test kit,
and `claude --plugin-dir mod` starts a session with this folder's copy loaded, reloaded on
every save.

## Agent rows

`subagent-statusline.sh` draws each row of the agent panel: name · model and effort · tokens
(with the context share they bound) · tokens per second · elapsed · status │ what the agent is
doing. Claude Code still runs it, every 5 s while an agent works (measured on 2.1.353), but
`subagentStatusLine` is deprecated "in favor of mods and will stop working in a future
release", and a notice at startup says so. When it stops, the rows fall back to Claude Code's
own. The plan, then or before: rebuild it as a mod that hooks `ui.render` for `AgentRow`,
which also carries each agent's own cost. The main status line stays a command.

## Installing

Claude Code runs `~/.claude/statusline.sh` and `~/.claude/subagent-statusline.sh`, which
`settings-fragment.json` points at. This repository is where they are developed.

```sh
tools/install.sh -n   # what would change, as a diff per file
tools/install.sh      # install
```

The script installs only committed versions (`-f` overrides that), and first checks the
syntax and renders every payload fixture with the default config, since a broken status line
blanks every session at once. Afterwards it says if the config file is missing or has
problems. It keeps each file it replaces as `<name>.bak-<date>` and renames the new copy into
place rather than overwriting the old one, because bash reads a script while running it, and
every session runs this one every 10 s. It also says if `~/.claude/settings.json` no longer
matches `settings-fragment.json`.

### Trying changes in this folder first

`.claude/settings.json` points the sessions started in this folder at the working copies, via
`$CLAUDE_PROJECT_DIR`, so a change shows here at once while other sessions keep the installed
version. Claude Code picks up edits to the scripts at the next render, with no restart.

## Requirements

- bash 5 (`$EPOCHSECONDS`, namerefs), jq (tested with 1.8.1), git, curl, awk, GNU coreutils
  (`stat -c`).
- For line 4's dollar figures and API errors, a Loki, named by the config's `loki`: here the
  local otel-lgtm stack, whose Grafana on `127.0.0.1:3000` proxies Loki.
  `STATUSLINE_LOKI_URL` overrides it, and set empty turns Loki off. Without one, line 4
  shows the limits alone; with one that does not answer, it says `telemetry unreachable`,
  and the other lines are unaffected.

## State files

These are kept in `$XDG_RUNTIME_DIR`, which a reboot clears:

| File | Holds |
| --- | --- |
| `claude-statusline-w7d` | the 7-day sum, reused for 60 s across sessions |
| `claude-statusline-prompt-<session>` | the live prompt id and when a render first saw it (`-` before the first prompt) |
| `claude-statusline-loki-<session>` | when Loki first fell behind line 3's cost |

One is kept in `$XDG_STATE_HOME` (`~/.local/state`), because it must outlive reboots:
`claude-statusline/session-<session>` holds a boundary an hour back and the session's Loki
sum up to it, in micro-dollars. Each render then asks Loki only for the time since, so a
session resumed months later costs no more than a new one; summing from the start took
1.55 s at 180 days, past the 1 s timeout. A background run of the script fills the file
for a session first seen when over two hours old, and moves the boundary forward once it
is two hours back. Beside it, `.try` limits that to once every five minutes and `.lock`
to one run at a time.

Running the script by hand with an old payload writes that payload's `prompt_id` into the
session's prompt file. Point `XDG_RUNTIME_DIR` and `XDG_STATE_HOME` at a scratch directory,
and `STATUSLINE_CONFIG` at a scratch file, when testing. `STATUSLINE_SESSION_START` (epoch
seconds) stands in for the transcript's birth time, and `STATUSLINE_NOW` fixes the clock.

## History

`git log` replays the dated backups `~/.claude/statusline.sh.bak-*`, from the single-line
version of June 2026 onward. Each imported commit's author date is its backup's modification
time.

## Tests

```sh
uv run pytest                                                  # all checks, ~50 s
uv run python tests/statusline.py live-2.1.353.json --columns 120   # one render, with line widths
```

The tests feed the payloads in `tests/payloads/` to the scripts. Each run gets its own
`XDG_RUNTIME_DIR`, config file and fake Loki, so the real config never reaches a test.
`tests/golden.json` holds the full level's output, byte for byte, for every payload at five
widths with Loki up and down, at a fixed clock; it was first recorded from the script as it
stood before levels existed. After an intended change, rewrite it with
`uv run python tests/goldens.py` and review the diff. ShellCheck checks every script and should keep reporting
nothing; it comes from the dev group's `shellcheck-py`, so local runs and CI use the same
version. Known defects are strict xfails, so each marker has to come off with its fix.

CI (`.github/workflows/ci.yml`) runs the same `uv run pytest` on every push to `main` and
every pull request, on the runner's own bash, jq and awk. The mod's tests need Claude Code
itself, which the runner lacks: run `claude plugin test mod` and `claude plugin validate .`
before pushing a change to `mod/`.

Dependabot (`.github/dependabot.yml`) proposes updates to the pinned actions and to `uv.lock`
every Monday morning, one PR per update, each tested by CI. Dependabot alerts and security
updates are switched on for the repository, so a published vulnerability is reported, and
fixed by PR, without waiting for Monday.

| Payload | From |
| --- | --- |
| `live-2.1.353.json` | a live 2.1.353 session after a restart: under 200k tokens, `workspace.repo` present |
| `live-2.1.351.json` | a live 2.1.351 session: prompt cache, rate limits, 1M window |
| `startup-2.1.351.json` | a fresh 2.1.351 session before its first prompt: nulls and absences |
| `docs-example.json` | the full example in the statusline docs: every documented field |

## Capturing a payload

To see what Claude Code sends, capture a render. From 2.1.351 the binary carries bytecode,
so the payload builder can no longer be read from it. Create `.claude/settings.local.json`
in this folder (it is gitignored, and overrides `.claude/settings.json`):

```json
{"statusLine": {"type": "command", "refreshInterval": 10,
  "command": "bash \"$CLAUDE_PROJECT_DIR/tools/capture.sh\" /tmp/payloads \"$CLAUDE_PROJECT_DIR/statusline.sh\""}}
```

Claude Code applies it at once, to the sessions in this folder only. Each render saves its
payload and still draws the working copy; leave out the last argument to draw the installed
copy. Delete the file when done.
