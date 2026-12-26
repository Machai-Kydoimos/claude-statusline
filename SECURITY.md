# Security

How to report a vulnerability, which versions get fixes, and what the scripts run, read,
write and send.

## Reporting

Use GitHub's **private vulnerability reporting**: the *Report a vulnerability* button on
this repository's [Security
tab](https://github.com/Machai-Kydoimos/claude-statusline/security/advisories/new). Do not
open a public issue for anything with a security dimension.

## Supported versions

Fixes go to `main` and into the next release. Report against the latest release, or
`main`; `~/.claude/statusline.sh --version` says which release is installed.

## What runs, and what it reaches

A status line runs often and unattended: every render, every 10 seconds with
`refreshInterval: 10`, in every session. So this is what the script, its installer and its plugin
do with what they are given.

- **`git status` in Claude's working directory.** The status line runs it to show the
  branch, as Claude Code itself runs git there. A repository's own git configuration can
  make `git status` run programs (`core.fsmonitor`, a clean filter), so a repository you do
  not trust is as risky here as anywhere else git runs.
- **Claude Code's settings files.** To say when Claude Code compacts, the status line reads
  the user's, the project's and the organization's, for three values: the auto-compact
  window, and whether auto-compaction and idle compaction are on. jq opens the files itself
  and gives back those three alone, so nothing else in them, such as a key under `env`,
  reaches a shell variable, a command line or the screen.
- **A layout file from someone else** can place segments and name a separator, whose control
  characters are stripped. It can't run a command, name a Loki or add a link.
- **What reaches the shell and the terminal.** Every value from Claude Code's payload and
  from the config and layout files reaches the shell only as an `@sh`-quoted string, and has its
  control characters stripped first, since it ends up printed to the terminal: a session
  name cannot add terminal escapes of its own (and git allows no control characters in a branch
  name). The plugin strips an agent's name, label and model in the same way. A repository
  gets a link only when its host and path match a strict pattern, and a Loki URL is used
  only when it is an http(s) URL without spaces.
- **The network.** Nothing, unless the config names a Loki. Then that URL alone: at most
  one query a render, and none when nothing shown needs a sum, plus a background query, at
  most every five minutes, that keeps a long session's sum current. The queries carry the
  session's ID.
- **otel-lgtm.** Its Grafana lets anyone in as an admin, with no login, so publish its
  ports on 127.0.0.1 only, as the README's command does.
- **`tools/install.sh`** writes `statusline.sh`, and a backup of the copy it replaces, into
  `~/.claude/` (or `$CLAUDE_CONFIG_DIR`). It reads `settings.json` and never writes it.
- **The `/sl` plugin** runs the status line script with `--json`, `--list` and `--set`, through
  Claude Code's process API, and `--set` writes only the config file. It reads the `statusLine`
  setting to find the script. When it is installed, Claude Code warns that a hook "may
  approve or rewrite every tool call": that is its warning for a module it cannot analyze.
  `claude plugin validate mod` reads the module and lists what it hooks: `session.start`;
  `command.run` for `/sl`; and `ui.render` for question dialogs, of which it changes only
  the one `/sl` opens, and for the agent panel's rows, which it draws from what Claude Code
  says of each agent. It hooks no tool call.
