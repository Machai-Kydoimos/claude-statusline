# claude-statusline

A dense, three-line status line for [Claude Code](https://code.claude.com/docs/en/statusline),
plus custom rows for its agent panel. Bash and jq; line 3 reads Claude Code's own
per-request cost from a local Loki.

| File | Run by Claude Code as |
| --- | --- |
| `statusline.sh` | the `statusLine` command: reads the session JSON on stdin, prints three lines |
| `subagent-statusline.sh` | the `subagentStatusLine` command: one `{"id","content"}` JSON line per agent-panel row |
| `settings-fragment.json` | the two settings keys as they stand in `~/.claude/settings.json` |

## What it shows

1. **Identity:** project (+ added dirs) · repo · session name · vim mode · git branch, dirty,
   ahead/behind · worktree · PR/MR · model · effort · fast mode · thinking · agent · remote ·
   output style · version.
2. **Telemetry:** context bar, exact % and tokens, the last request's growth · session cost and
   burn rate · prompt cache (hit ratio, TTL, cold warning, misses by cause) · lines ± · duration
   and API share · 5-hour, 7-day and spend limits with countdown, allowance and run-out
   projection.
3. **Cost across sessions**, from Loki: this prompt · last hour · this 5-hour window · today, by
   source · this 7-day window · API errors in the last hour · the otel-lgtm update notice.

Each segment has a tier (0 essential, 1 useful, 2 extra). A line wider than `$COLUMNS` drops
its least valuable segment first, instead of being cut at the right edge.

## Installed copies

Claude Code runs `~/.claude/statusline.sh` and `~/.claude/subagent-statusline.sh`, which
`settings-fragment.json` points at. This repository is where they are developed. Copy a
version there to install it.

## Requirements

- bash 5 (`$EPOCHSECONDS`, namerefs), jq (tested with 1.8.1), git, curl, awk, GNU coreutils
  (`stat -c`).
- For line 3, the local otel-lgtm stack: Grafana on `127.0.0.1:3000`, which proxies Loki. Set
  `STATUSLINE_LOKI_URL` to query a different endpoint. Without it, line 3 says
  `telemetry unreachable` and the other lines are unaffected.

## State files

These are kept in `$XDG_RUNTIME_DIR`:

| File | Holds |
| --- | --- |
| `claude-statusline-w7d` | the 7-day sum, reused for 60 s across sessions |
| `claude-statusline-prompt-<session>` | the live prompt id and when a render first saw it |
| `claude-statusline-loki-<session>` | when Loki first fell behind line 2's cost |

Running the script by hand with an old payload writes that payload's `prompt_id` into the
session's prompt file. Point `XDG_RUNTIME_DIR` at a scratch directory when testing.

## History

`git log` replays the dated backups `~/.claude/statusline.sh.bak-*`, from the single-line
version of June 2026 onward. Each imported commit's author date is its backup's modification
time.

## Tests

```sh
uv run pytest                                                  # all checks, ~20 s
uv run python tests/statusline.py live-2.1.351.json --columns 120   # one render, with line widths
```

The tests feed the payloads in `tests/payloads/` to the scripts. Each run gets its own
`XDG_RUNTIME_DIR` and a fake Loki, and ShellCheck runs as well; `shellcheck statusline.sh`
reports nothing and should keep reporting nothing. Known defects are strict xfails, so each
marker has to come off with its fix.

| Payload | From |
| --- | --- |
| `live-2.1.351.json` | a live 2.1.351 session: prompt cache, rate limits, 1M window |
| `startup-2.1.351.json` | a fresh 2.1.351 session before its first prompt: nulls and absences |
| `docs-example.json` | the full example in the statusline docs: every documented field |

## Capturing a payload

To see what Claude Code sends, capture a render. From 2.1.351 the binary carries bytecode,
so the payload builder can no longer be read from it. Create `.claude/settings.local.json`
in this folder (it is gitignored):

```json
{"statusLine": {"type": "command", "refreshInterval": 10,
  "command": "bash /home/rick/Projects/Claude_statusline/tools/capture.sh /tmp/payloads"}}
```

Claude Code applies it at once, to the sessions in this folder only. Each render saves its
payload and still draws the installed status line. Delete the file when done.
