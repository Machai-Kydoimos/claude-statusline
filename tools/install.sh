#!/usr/bin/env bash
# Install statusline.sh from this repository into Claude Code's config folder, keeping the
# copy it replaces as statusline.sh.bak-<date>.
#
# usage: tools/install.sh [-n] [-f]
#   -n  show what would change (a diff) and change nothing
#   -f  install even with uncommitted changes to the script (in a clone; a release
#       download has no git to ask)
#
# Every session runs the installed copy every 10 s, and bash reads a script while it runs
# it. So the file is not rewritten in place: the new copy is written beside the old one and
# renamed over it, and a render already running keeps the old file.
set -euo pipefail

usage() { sed -n '5,8s/^# \{0,1\}//p' "$0" >&2; exit 2; }
dry=0 force=0
while getopts nf opt; do
  case $opt in
    n) dry=1 ;;
    f) force=1 ;;
    *) usage ;;
  esac
done
[ "$OPTIND" -gt "$#" ] || usage

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
dest=${CLAUDE_CONFIG_DIR:-$HOME/.claude}
script=statusline.sh
cd "$repo"

# Install what a commit holds, so the installed copy can always be traced back: to its
# release, and in a clone to its commit too. A release download (the "Source code"
# archive) has no .git, nor any commit to name; its release says what it holds.
version=$(sed -n 's/^VERSION=//p' "$script")
if [ -e .git ]; then
  dirty=$(git status --porcelain -- "$script")
  if [ -n "$dirty" ] && [ "$force" -eq 0 ]; then
    printf 'install.sh: uncommitted changes:\n%s\ncommit them first, or use -f\n' "$dirty" >&2
    exit 1
  fi
  rev="$version ($(git rev-parse --short HEAD)${dirty:+ + uncommitted changes})"
else
  rev=$version
fi

# A broken status line blanks every session at once, so check first: the syntax, then
# one render of each payload fixture with scratch state, the default config (not the
# real one, nor a STATUSLINE_LEVEL from this shell) and an unreachable Loki.
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
bash -n "$script"
for p in tests/payloads/*.json; do
  if ! out=$(jq .payload "$p" | COLUMNS=120 XDG_RUNTIME_DIR="$scratch" XDG_STATE_HOME="$scratch" \
             STATUSLINE_CONFIG="$scratch/none.json" STATUSLINE_LEVEL="" \
             STATUSLINE_LOKI_URL=http://127.0.0.1:1/unreachable bash "$script"); then
    echo "install.sh: $script failed on $p" >&2; exit 1
  fi
  if [ "$(printf '%s\n' "$out" | wc -l)" -ne 4 ]; then
    printf 'install.sh: %s printed this for %s:\n%s\n' "$script" "$p" "$out" >&2; exit 1
  fi
done

# A Claude Code that has never run, or a CLAUDE_CONFIG_DIR not made yet, has no folder
if [ ! -d "$dest" ]; then
  if [ "$dry" -eq 1 ]; then echo "would create $dest"; else mkdir -p "$dest"; fi
fi

target=$dest/$script
backup=""
if [ -f "$target" ]; then
  backup=$target.bak-$(date +%F)
  [ -e "$backup" ] && backup+=-$(date +%H%M%S)
fi
if [ -f "$target" ] && cmp -s "$script" "$target"; then
  echo "$script: already installed"
elif [ "$dry" -eq 1 ]; then
  echo "$script: would install $rev${backup:+, keeping the old one as ${backup##*/}}"
  [ -f "$target" ] && { diff -u "$target" "$script" || true; }
else
  [ -n "$backup" ] && cp -p "$target" "$backup"
  tmp=$(mktemp "$dest/.$script.XXXXXX")
  cp "$script" "$tmp"
  chmod 755 "$tmp"
  mv -f "$tmp" "$target"
  echo "$script: installed $rev${backup:+, old one kept as ${backup##*/}}"
fi

# Every render reads the config file; say if there is none, or if it has problems (a
# render shows them too, at the start of line 1)
cfg=${STATUSLINE_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/claude-statusline/config.json}
if [ ! -f "$cfg" ]; then
  echo "note: no $cfg, so every default: level full, and no Loki figures (see the README)" >&2
elif ! listing=$(bash "$script" --list 2>&1); then
  printf 'note: %s: %s\n' "$cfg" "$(sed -n 's/^problems: //p' <<< "$listing")" >&2
fi

# The settings point Claude Code at the installed copy. Compare the key with the fragment,
# which writes the home folder as ~ (a path spelled out matches it too): say how to start
# when there is no status line, and say so if it no longer matches.
settings=$dest/settings.json
setting() {   # <file> <key>: the key's value, sorted, with ~/ for the home folder
  jq -S --arg key "$2" --arg home "$HOME/" \
     '.[$key] // empty | (.. | strings) |= (split($home) | join("~/"))' "$1" 2>/dev/null ||
    true      # no file, or not JSON: no value, rather than an exit under set -e
}
have=$(setting "$settings" statusLine)
if [ -z "$have" ]; then
  echo "note: Claude Code runs no status line yet: add the statusLine key in settings-fragment.json to $settings" >&2
elif [ "$have" != "$(setting settings-fragment.json statusLine)" ]; then
  echo "note: the statusLine setting in $settings differs from settings-fragment.json" >&2
fi

# Before 1.3.0 a second script drew the agent rows. The /sl plugin does now, but it leaves
# them to that script for as long as the setting that runs it is there.
if [[ $(setting "$settings" subagentStatusLine) == *subagent-statusline.sh* ]]; then
  echo "note: $settings still runs subagent-statusline.sh for the agent rows, which the /sl plugin draws now: see \"Agent panel rows\" in the README" >&2
fi
