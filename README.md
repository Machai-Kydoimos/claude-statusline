# claude-statusline

A dense, four-line status line for [Claude Code](https://code.claude.com/docs/en/statusline),
plus custom rows for its agent panel. Bash and jq; line 4 reads Claude Code's own
per-request cost from a local Loki.

| File | Run by Claude Code as |
| --- | --- |
| `statusline.sh` | the `statusLine` command: reads the session JSON on stdin, prints four lines |
| `subagent-statusline.sh` | the `subagentStatusLine` command (deprecated, see below): one `{"id","content"}` JSON line per agent-panel row |
| `settings-fragment.json` | the two settings keys as they stand in `~/.claude/settings.json` |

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
syntax and renders every payload fixture, since a broken status line blanks every session at
once. It keeps each file it replaces as `<name>.bak-<date>` and renames the new copy into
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
- For line 4, the local otel-lgtm stack: Grafana on `127.0.0.1:3000`, which proxies Loki. Set
  `STATUSLINE_LOKI_URL` to query a different endpoint; when it goes through a Grafana
  datasource proxy, line 2's session ID links to that Grafana. Without Loki, line 4 says
  `telemetry unreachable` and the other lines are unaffected.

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
session's prompt file. Point `XDG_RUNTIME_DIR` and `XDG_STATE_HOME` at a scratch directory
when testing; `STATUSLINE_SESSION_START` (epoch seconds) stands in for the transcript's
birth time.

## History

`git log` replays the dated backups `~/.claude/statusline.sh.bak-*`, from the single-line
version of June 2026 onward. Each imported commit's author date is its backup's modification
time.

## Tests

```sh
uv run pytest                                                  # all checks, ~25 s
uv run python tests/statusline.py live-2.1.353.json --columns 120   # one render, with line widths
```

The tests feed the payloads in `tests/payloads/` to the scripts. Each run gets its own
`XDG_RUNTIME_DIR` and a fake Loki. ShellCheck checks every script and should keep reporting
nothing; it comes from the dev group's `shellcheck-py`, so local runs and CI use the same
version. Known defects are strict xfails, so each marker has to come off with its fix.

CI (`.github/workflows/ci.yml`) runs the same `uv run pytest` on every push to `main` and
every pull request, on the runner's own bash, jq and awk.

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
