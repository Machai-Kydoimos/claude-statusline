# Contributing

This file is for changing the scripts: how to try a change, the tests and the checks CI
runs, the state the script keeps, and how the fixtures and the README's pictures were made.
The [README](README.md) is for using them.

## Trying a change

`.claude/settings.json` points the sessions started in this folder at the working copy,
via `$CLAUDE_PROJECT_DIR`, so a change shows here at once while other sessions keep the
installed version. Claude Code picks up edits to the script at the next render, with no
restart. For the plugin, start the session with `claude --plugin-dir mod` (see [The `/sl`
mod](#the-sl-mod)).

```sh
tools/install.sh -n   # what would change, as a diff
tools/install.sh      # install for every session
```

The installer installs only committed versions (`-f` overrides that), and names what it
installed by its release and commit; a release download has no `.git`, so it names the
release alone. It first checks the syntax and renders every payload fixture with the
default config, since a broken status line blanks every session at once. Afterwards it
says if the config file is missing or has problems, and if `settings.json` runs no status
line, or one other than `settings-fragment.json`'s (`~/` there matches the home folder
spelled out). It keeps the copy it replaces as `statusline.sh.bak-<date>` and renames the
new one into place rather than overwriting it, because bash reads a script while running it,
and every session runs this one every 10 s.

## Tests

```sh
uv run pytest                                                       # all checks, about a minute
uv run python tests/statusline.py live-2.1.353.json --columns 120   # one render, with line widths
```

The render takes `--wording short` too. That is the wording the tests ask for unless they are
about the others, since rows are fitted with it; `tests/test_wording.py` covers the three.

The tests feed the payloads in `tests/payloads/` to `statusline.sh`. Each run gets its own
`XDG_RUNTIME_DIR`, config file, Claude Code settings and fake Loki, and none of the variables
that the script reads, so nothing of yours reaches a test.
`tests/golden.json` holds the full level's output, byte for byte, for every payload at five
widths with Loki up and down, at a fixed clock; it was first recorded from the script as it
stood before levels existed. After an intended change, rewrite it with
`uv run python tests/goldens.py` and review the diff. Known defects are strict xfails, so
each marker has to come off with its fix.

| Payload | From |
| --- | --- |
| `live-2.1.353.json` | a live 2.1.353 session after a restart: under 200k tokens, `workspace.repo` present |
| `live-2.1.351.json` | a live 2.1.351 session: prompt cache, rate limits, 1M window |
| `startup-2.1.351.json` | a fresh 2.1.351 session before its first prompt: nulls and absences |
| `docs-example.json` | the full example in the statusline docs: every documented field |

The live payloads had their IDs and paths replaced before they were committed. Do the same
with any payload you add: a capture holds your session ID, your paths and your project's
name.

A new level, layout, wording or segment goes into the files in `schemas/` as well, with a line
on what it shows, which editors display. `tests/test_schema.py` checks that the schemas have the
script's names, and flag the mistakes that the script does.

`layouts/` holds the script's own layouts as files to copy, each printed by
`bash statusline.sh --layout <name>`. After changing one in `LAYOUT_SPEC`, print its file
again; `tests/test_layouts.py` checks that they agree. The samples in the README's "What it
shows" are from the pictures' session, and `tests/test_readme.py` checks that it still prints
them. A new segment shows in `lines`,
`compact` and `columns` by itself; the other layouts show it only where they list it.

### Words and icons

`statusline.sh` says each value in three wordings, side by side, and then keeps them as one
segment:

```sh
cc_version=2.1.353   # from what Claude Code sends
say s "$DIM" "v"; say m "$DIM" "CC v"; say l "$DIM" "Claude Code "; say sml "$DIM" "$cc_version"
seg 2 1 version
```

`say` adds a text, in a color, to the wordings that its first argument names: `s` short, `m`
medium, `l` long. A name that can be long has a cut form too, `c`. `seg` takes the line, the tier
and the segment's name.

- **Say all of `s`, `m` and `l`,** alike or not. Rows are fitted with the short one, so it
  decides what shows; the others take the room that is left.
- **Give no white.** A light background swallows it. A text without a color gets one from Claude
  Code's theme, which suits the background.
- **A new segment** also goes into `SEGMENTS`, with its line and tier, and into `WORD_ORDER`,
  which says whose words grow first.

Every icon is in one table, `ICON`, by the segment that it stands in front of, or as a mark
inside a text (`fast`, `thinking`, `warning`). To give a segment an icon, or another one, change
that table: the script measures it, colors it (`ICON_COLOR`, for a sign that is drawn as text)
and keeps it at every wording and in every layout.

### Linters

`tests/test_lint.py` runs six linters over the whole repository, so a finding fails the
tests, here and in CI:

| Linter | Checks |
| --- | --- |
| [ShellCheck](https://www.shellcheck.net) | the scripts |
| [ruff](https://docs.astral.sh/ruff/) | the Python, and its formatting |
| [mypy](https://mypy.readthedocs.io/en/stable/) | the Python's types |
| [rumdl](https://rumdl.dev) | the docs: their Markdown, links and anchors, and the shell and JSON in their code blocks |
| [actionlint](https://github.com/rhysd/actionlint) | the GitHub workflows: their keys, their expressions and the shell in their steps |
| [zizmor](https://docs.zizmor.sh) | the security of the workflows and of Dependabot's settings |

They come from the dev group, so local runs and CI use the versions `uv.lock` pins. ruff
and rumdl can fix some findings themselves; review what they changed, as you would any other
diff:

```sh
uv run ruff check --fix
uv run ruff format
uv run rumdl fmt
uv run pytest tests/test_lint.py   # what is left, in a few seconds
```

Every stable rule of ruff, mypy and rumdl is on, the opt-in ones included, and
`pyproject.toml` gives the reason beside each exception. zizmor runs at its strictest. So
fix a finding rather than silence it, and where a rule is wrong for one line, say why on
that line. An update can bring new rules, so the Dependabot PR for a linter may fail until
what they find is fixed.

A seventh, [Oxlint](https://oxc.rs/docs/guide/usage/linter.html), checks the `/sl` plugin's
TypeScript for mistakes that `claude plugin validate` lets through, such as a forgotten
`await`. It is not among the tests, because it needs [Bun](https://bun.com) and the types of
Claude Code's plugin API. `tools/check-plugin.sh` fetches both types and Oxlint, and runs it
after the plugin's other checks (see [The `/sl` mod](#the-sl-mod)); from then on, `bun run lint`
runs it alone. `.oxlintrc.json` turns on its default rules, the `suspicious` and `perf` ones,
and a few more; the rest are mostly taste, and some contradict others.

### CI and Dependabot

CI (`.github/workflows/ci.yml`) runs `uv run pytest` on every push to `main` and every pull
request, three times: on the runner's own bash, jq and awk; in a Debian 12 container, whose
bash 5.2 and jq 1.6 are the oldest versions the README names, and whose awk is mawk; and on
macOS, with Homebrew's bash and the system's BSD `awk`, `stat`, `sort`, `paste` and `mktemp`,
and no `flock` or `setsid`. Of awk, only `tools/release-notes.sh` has any: the status line does
without, since each call takes a few milliseconds of every render. Keep the scripts to what all
three accept: jq 1.6, for one, takes no
jq keyword as a variable name (`$label`), BSD `stat` has no `-c`, BSD `paste` wants `-`
for its stdin, and BSD `chmod` has no `--reference`. BSD tools also stop reading options
at the first operand, so `--` goes before it: `chmod -- 644 file`, not `chmod 644 -- file`.
Where macOS's `/bin/bash` is 3.2, a test runs the script with it, to check that it shows
the hint to install bash 5.

A fourth job, `/sl plugin`, runs `tools/check-plugin.sh` with two versions of Claude Code: the
oldest that the plugin supports, and a newer one that the workflow pins. Raise that one now
and then, since Claude Code updates itself and most users have a recent one. On a pull request
the job also fails when `mod/.claude-plugin` or `mod/hooks` changed and the plugin's version
did not (see [The `/sl` mod](#the-sl-mod)).

A second workflow, `newest-claude-code.yml`, runs the same script every Monday with the newest
Claude Code, which has a new release on most weekdays. No merge waits for it. If it fails,
GitHub mails whoever last changed its `cron` line, and running the script here shows why. It
can't tell whether Claude Code still sends the status line what it reads: that takes a session,
and so a login. `gh workflow run newest-claude-code.yml` starts it at any time. After 60 days
without activity in the repository GitHub switches it off, and
`gh workflow enable newest-claude-code.yml` switches it back on.

A new push to a pull request cancels the run it replaces. On `main` every commit's run
finishes.

The `main` ruleset requires checks by their job names, so renaming a job means changing
the ruleset too.

Dependabot (`.github/dependabot.yml`) proposes updates to the pinned actions, `uv.lock` and
`bun.lock` every Monday morning, one PR per update, each tested by CI. It leaves out
versions less than a week old, by when a broken or hijacked release has usually been found.
Dependabot alerts and security updates are switched on for the repository, so a published
vulnerability is reported, and fixed by PR, without waiting for either; for Bun's packages
Dependabot has no security updates.

## The /sl mod

`mod/` holds `statusline-levels`, and `.claude-plugin/marketplace.json` makes the repository
its marketplace, `machai-kydoimos-statusline`. In `mod/hooks`, `register.ts` is the module that
Claude Code loads, and all of `/sl`; `agent-row.ts` writes a row of the agent panel. The README
shows the row that `mod/tests/agent-row.test.ts` expects. `claude plugin validate mod` checks the
manifest and type-checks the module, `claude plugin test mod` runs its tests (`mod/tests/`)
against Claude Code's own test kit, and `claude --plugin-dir mod` starts a session with this
folder's copy loaded, reloaded on every save.

`tools/check-plugin.sh` does what CI does: both checks, strictly, and Oxlint. It takes Claude
Code from npm into a scratch folder, so any version can be tried without touching the installed
one:

```sh
tools/check-plugin.sh           # the newest release
tools/check-plugin.sh oldest    # the oldest that the plugin supports
tools/check-plugin.sh 2.1.358   # any version on npm
```

A change reaches installed copies only with a new `version` in
`mod/.claude-plugin/plugin.json`: Claude Code keeps an installed plugin until its version
changes, however many commits land. So a pull request that changes `mod/.claude-plugin` or
`mod/hooks` raises the version, which CI checks, and the release that ships it names it in
its CHANGELOG entry (`statusline-levels X.Y.Z`), which the tests check. The plugin's tests
and `tsconfig.json` reach no user, so a change to them alone needs no new version.
`engines` in the manifest names the oldest Claude Code the plugin supports. It goes up
only when the plugin comes to need something newer, which makes it a plugin change like
any other.

### The plugin's icon

`docs/icon.svg` is the icon, at the size the README shows it, and `mod/assets/icon.png` is
the plugin's copy, drawn from it. After changing the SVG, redraw the PNG:

```sh
rsvg-convert -w 1024 -h 1024 docs/icon.svg -o mod/assets/icon.png
```

`rsvg-convert` is in `librsvg2-tools` on Fedora, `librsvg2-bin` on Debian and `librsvg` in
Homebrew. Only redrawing the icon needs it: the tests and CI don't.

Only a listing in Anthropic's plugin directory shows the PNG, and `/sl` isn't listed there: it
needs `statusline.sh`, which the plugin doesn't carry. No installed copy uses the PNG, so it
sits in `mod/assets`, outside the folders whose changes raise the plugin's version.

The directory takes a square PNG, 512 to 2048 px a side and under 2 MB. Claude Code's
validator finds the icon but skips its dimensions, so `tests/test_release.py` checks them.

The directory reads the icon once, when the plugin is first saved or submitted in its
developer portal, and ignores later changes. So before that, settle the icon and name it in
`plugin.json` as `"icon": "./assets/icon.png"`.

## Releasing

A release is a tag on `main`, `vX.Y.Z`, and a GitHub release; `VERSION` in `statusline.sh`
names it. The CHANGELOG's header says what a major, minor or patch release may change.

1. In a pull request, set `VERSION` in `statusline.sh`, use the new tag in the README's
   examples, and add the release's entry at the top of `CHANGELOG.md`, as
   `## X.Y.Z — YYYY-MM-DD`. If the plugin's version went up since the last release, the
   entry names it. `tests/test_release.py` checks that the newest entry and the README's
   examples are `VERSION`, and that the CHANGELOG names the plugin's version.

2. After merging, on an up-to-date `main`:

   ```sh
   git tag -a vX.Y.Z -m "claude-statusline X.Y.Z" && git push origin vX.Y.Z
   notes=$(tools/release-notes.sh) &&
     gh release create vX.Y.Z --verify-tag --draft --title "claude-statusline X.Y.Z" \
       --notes "$notes"
   gh release view vX.Y.Z           # the draft: check its tag and its notes
   gh release edit vX.Y.Z --draft=false
   claude plugin tag mod --push     # only when the plugin's version went up
   tools/install.sh
   ```

The release starts as a draft because a published one is immutable: its tag and assets
can't change, and deleting it retires the tag's name for good. Change a draft only with
`gh release edit`, which keeps its tag. An API call that leaves out `tag_name` moves the
draft to a placeholder tag, `untagged-…`, and publishing then creates that tag.
`tools/release-notes.sh` prints the newest CHANGELOG entry with each wrapped paragraph and
list item on one line, because GitHub shows each newline in release notes as a line break.

If `gh release view vX.Y.Z` says `release not found`, the draft has lost its tag:
`gh release list` shows it on an `untagged-…` tag, and the draft gets its tag back with
`gh release edit untagged-… --tag vX.Y.Z`. If a release went out on the wrong tag, delete
the release, then the tag it made, and publish again from a new draft; the wrong tag's
name can't be used again.

`claude plugin tag` tags the plugin as `statusline-levels--vX.Y.Z`, after checking that its
manifest and the marketplace entry agree. Release tags are never moved: a fix is a new
release. A tag ruleset holds `v*` and `statusline-levels--v*` tags to that: they can be
created, but not moved or deleted.

## The README's pictures

```sh
uv run tools/screenshots.py
```

redraws `docs/*.svg`, all but [the icon](#the-plugins-icon). The status line's pictures come
from `statusline.sh` itself, run on a made-up session (a scratch git repository, invented
figures and a fake Loki, at a fixed clock), so they change only when its output does; review
their diff like the goldens'. rich draws them; the script names it in its own header, so
`uv run` fetches it for the script alone. The dev group has rich too, only for mypy to check
the script against.

`docs/sl-picker.svg` is drawn from `docs/sl-picker.ans`, a capture of Claude Code's own
dialog. To capture it again after a change to the picker: in a tmux pane 104 columns wide,
start `claude` in a scratch folder with `STATUSLINE_CONFIG` naming a scratch config whose
level is `full`; type `/sl`; save the screen with `tmux capture-pane -e -p`; keep the lines
from `❯ /sl` to the picker's last as `docs/sl-picker.ans`, and check that they hold nothing
of yours; then rerun the script.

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
seconds) stands in for the transcript's birth time, `STATUSLINE_NOW` fixes the clock, and
`STATUSLINE_MANAGED_DIR` stands in for the folder of an organization's settings,
`/etc/claude-code` on Linux.

## History

The history starts with the single-line version of June 2026. The commits before the
repository existed were imported from dated backups of the installed script, each
commit's author date being its backup's modification time.
