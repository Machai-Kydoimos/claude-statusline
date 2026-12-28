# Changelog

Each release is a git tag, such as `v1.0.0`, and a GitHub release whose notes are its entry
here. `statusline.sh --version` names the release a copy belongs to.

The `/sl` plugin, statusline-levels, has a version of its own. It changes only when the
plugin does, since Claude Code updates an installed plugin only when its version changes.
Each entry names the plugin version it ships, and that version is also tagged
`statusline-levels--v<version>`.

Releases follow [semantic versioning](https://semver.org). Only a new major version changes
any of these incompatibly:

- the config file's keys and values, and a layout file's;
- the names that `show` and a layout take;
- the command-line options, and the fields `--json` prints;
- the `STATUSLINE_*` variables the README names.

What the lines show, and how they look, can change in any release.

## 1.4.1 — 2026-12-28

`/sl` says what it did, so that you can be sure of it. It ships the `/sl` plugin as
statusline-levels 1.4.1. The status line itself is as it was.

- **Every answer confirms what you set,** with what it was before, and then gives the level, the
  layout, the wording and the names you show or hide: `✔ wording medium (was long)`. All of it is
  read back from the script. Setting what was so already, as in `/sl wording long`, was answered
  with a bare `full.`, and now with `(as before)`.
- **It says when the status line follows.** Claude Code draws it again only at its next refresh,
  up to 10 s later with the README's setting.
- **A command that is refused says that nothing changed,** after a ✘.
- **Fixed: words that `/sl` passed over.** `/sl hide lean` set the level to lean, `/sl lean show`
  and `/sl lean reset` dropped their last word, and `/sl lean layout` forgot the level. The first
  three are refused now, and the last sets both.
- **Fixed: `/sl level`,** which the hint at the prompt offers, was refused. It picks the level, and
  `/sl level lean` sets it. `/sl reset` takes `level`, `layout` and `wording` too.

## 1.4.0 — 2026-12-28

The status line says what its values are, in plain words where a row has room for them. It ships
the `/sl` plugin as statusline-levels 1.4.0.

- **Three wordings.** The version is `Claude Code 2.1.353`, `CC v2.1.353` or `v2.1.353`; the
  5-hour limit `5-hour limit 31% · resets in 4h20m`, `5h limit 31% · resets 4h20m` or
  `5h:31%(4h20m)`. Rows are still fitted with the shortest, and the words then grow into the room
  that is left, so none of them costs a value its place. The icons stay in front of them.
- **To keep the short words at any width,** set `"wording": "short"`, or type `/sl short`.
  `medium` stops halfway, and `/sl wording` shows an example of each. `--json` has the wording too.
- **Long names are cut before anything drops:** a path or a branch to its two ends,
  `~/…/login`, and any other name to 25 columns. The `columns` layout then fits long names in
  about 20 columns less, and takes the host off the repository before it drops it.
- **Less is cut off in a narrow terminal.** Essentials that are too long for one row go on in
  another, as long as all of them take no more than a sixth of the terminal's height, or four
  rows. With 40 rows, the picture's session is shown whole from 34 columns up, where that took 58.
- **The cache's misses are shorter,** `1 miss (31k)`, where the row has no room for their causes
  and their time, and they now drop before the lines changed and the duration.
- **Fixed on a light background:** the project's name, the dollar figures and a `high` effort were
  white, in the agent panel's rows too, and so could not be read there. They no longer have a color
  of their own, and take one that suits the background: in the status line, Claude Code makes them
  a light gray on dark, and a dark gray on light.
- **Fixed: some emoji in a name,** such as 🆕 and 🟢, counted as one column where they take two, so
  that a full row ran over the edge.
- **Fixed in the README:** `claude --resume` does not take the 8 characters of the session ID that
  line 2 shows, only the whole ID.
- **awk is no longer needed,** which makes a render about 8 ms faster.

## 1.3.0 — 2026-12-27

The `/sl` plugin draws the agent panel's rows, in place of a script and of a setting that Claude
Code has deprecated. It ships the plugin as statusline-levels 1.3.0.

- **The agent panel's rows come with the plugin,** with nothing to set, and with each agent's
  cost. `/config` turns them off.
- **To move over,** update the plugin, take `subagentStatusLine` out of
  `~/.claude/settings.json`, and delete `~/.claude/subagent-statusline.sh`, which this repository
  no longer has. That ends the notice at startup that the setting is deprecated. While it is
  there, the plugin leaves the rows to it.
- **In a narrow terminal** the rows drop their least useful figures first, so that what the agent
  is doing still shows.
- **Fixed in the rows:**
  - An agent waiting for one of its own says `waiting`, where it said `completed`.
  - The effort is the one the agent's requests are sent with, and no longer missing for an agent
    that has the session's.
  - The share of the context is rounded up, since it is the most it can be, and stops at 100%:
    19.1k tokens of 1M are `≤2%`, not `≤1%`.
  - The growth per second leaves out the agent's opening prompt, which made one that had only
    just started seem busy.

## 1.2.1 — 2026-12-25

A row uses the width it has. The `/sl` plugin stays at statusline-levels 1.2.0.

- **Fixed:** a row too wide for the terminal dropped its segments one by one and never looked
  back, so after a long one went, shorter ones stayed out that would have fit again. Now they
  come back, the most useful first. At 166 columns, a busy session's fourth line gets back the
  last hour's cost, the 7-day spend and the agents' share of the prompt. `compact` takes no
  more rows than it did.

## 1.2.0 — 2026-12-25

The context says where Claude Code compacts, and a layout can be a file of your own. It ships
the `/sl` plugin as statusline-levels 1.2.0.

- **The auto-compact window** shows beside the tokens, `148k / 400k` where it was
  `148k / 1M`. The % has counted against that window since Claude Code 2.1.336, so now the
  two agree.
- **Where Claude Code compacts** follows, 33k short of that window: `compacts ~367k`, or
  `auto-compact off`. It is a new detail, `context.compact`, at the standard level and up.
- **A countdown to idle compaction.** Claude Code compacts a conversation of 200k tokens or
  more once it has been left alone for about 55 minutes, just before its one-hour cache
  expires. The cache now counts down to that, as `compacts in 8m`, and not to going cold.
- **Four more layouts.** `split`: two rows, the limits on the right. `single`: one row.
  `panel`: three columns, from about 80 columns. `budget`: money first.
- **A layout of your own** is a file in `~/.config/claude-statusline/layouts/`: rows or columns
  of names, where `fill` pushes the rest of a row to the right edge. `--layout <name>` prints
  any layout as one, to start from or to share.
- **`/sl` takes any layout by its name,** and `/sl layout` shows them all, your own first.
- **Schemas** for both files, in `schemas/`. With a schema's address in the file's `$schema`,
  an editor such as VS Code completes the names, says what each shows, and marks a mistake. In
  the config file, `$schema` used to be an unknown key.
- **Token counts under 10k have a decimal:** the last request's growth is `+3.8k`, not `+3k`.
- **It reads Claude Code's settings files** for the context, and takes three values from them.
  `SECURITY.md` has the details.
- **`--json`** says what each layout is for (`layouts_about`), where the files go
  (`layout_dir`), and whether the layout has a place for a segment (`placed`).

## 1.1.0 — 2026-12-22

A third layout. It ships the `/sl` plugin as statusline-levels 1.1.1.

- **Columns:** `"layout": "columns"` stands the four lines side by side, a segment to a row,
  with the separators lined up. In a terminal about 120 columns wide or more it shows more
  than lines do, for a row or two more. Where it doesn't fit, the level's own layout shows.
- **`/sl` takes a layout by its name,** as it does a level: `/sl columns`, or
  `/sl lean compact`. It needs this release's `statusline.sh` for columns, and says so if
  the one installed is older.
- **`--json`** lists the layouts, as `layouts`.
- **Fixed:** a name in Chinese, Japanese or Korean, or with emoji, counted as narrower than it
  is, so its line could end cut off with `…`. One with decomposed accents counted as wider,
  so a segment could drop too soon.
- **Fixed:** where the `statusLine` command itself sets `STATUSLINE_CONFIG`, `/sl` changed the
  default config file instead of the one named there, so nothing changed on screen.

## 1.0.0 — 2026-12-21

The first release. It ships the `/sl` plugin as statusline-levels 1.0.0.

- **Four lines, one question each:** where you are; the session; this session's context,
  cost and prompt cache; and use across sessions, with the 5-hour and 7-day limits.
- **Any width.** A line too wide for the terminal drops its least useful segments first, so
  it never ends in a cut-off one.
- **Configurable** in `~/.config/claude-statusline/config.json`:
  - four levels and a compact layout;
  - `show` keys for any line, group or segment;
  - `--list`, `--json`, `--set` and `--version` from a shell;
  - `/sl` from Claude Code's prompt, with an arrow-key picker.
- **Dollar figures from Loki,** summed from Claude Code's OpenTelemetry events, when the
  config names a Loki. The limits come from Claude Code itself, so they stay when Loki is
  down.
- **Agent panel rows,** drawn by `subagent-statusline.sh`.
- **Platforms:** Linux and macOS, with bash 5 or later and jq 1.6 or later. CI tests the
  latest Ubuntu, Debian 12 and macOS 26.
- **Install:** `tools/install.sh` installs from a clone or a release download. It checks that
  both scripts render before installing, and keeps the copies it replaces.
- **The plugin** needs Claude Code 2.1.353 or later.

### From before 1.0.0

The plugin's marketplace is now `machai-kydoimos-statusline`. It was `statusline`, a name
other projects could also use, and a user can add only one marketplace of a name. If you
added `/sl` before 1.0.0, move it over; removing the old marketplace uninstalls its copy:

```sh
claude plugin marketplace remove statusline
claude plugin install statusline-levels --marketplace Machai-Kydoimos/claude-statusline
```
