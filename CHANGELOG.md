# Changelog

Each release is a git tag, such as `v1.0.0`, and a GitHub release whose notes are its entry
here. `statusline.sh --version` names the release a copy belongs to.

The `/sl` plugin, statusline-levels, has a version of its own. It changes only when the
plugin does, since Claude Code updates an installed plugin only when its version changes.
Each entry names the plugin version it ships, and that version is also tagged
`statusline-levels--v<version>`.

Releases follow [semantic versioning](https://semver.org). Only a new major version changes
any of these incompatibly:

- the config file's keys and values;
- the names `show` takes;
- the command-line options, and the fields `--json` prints;
- the `STATUSLINE_*` variables the README names.

What the lines show, and how they look, can change in any release.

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
