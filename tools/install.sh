#!/usr/bin/env bash
# Install statusline.sh and subagent-statusline.sh from this repository into Claude
# Code's config folder, keeping each file it replaces as <name>.bak-<date>.
#
# usage: tools/install.sh [-n] [-f]
#   -n  show what would change (a diff per file) and change nothing
#   -f  install even with uncommitted changes to the scripts (in a clone; a release
#       download has no git to ask)
#
# Every session runs the installed statusline.sh every 10 s, and bash reads a script
# while it runs it. So no file is rewritten in place: the new copy is written beside
# the old one and renamed over it, and a render already running keeps the old file.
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
files=(statusline.sh subagent-statusline.sh)
cd "$repo"

# Install what a commit holds, so the installed copies can always be traced back: to their
# release, and in a clone to their commit too. A release download (the "Source code"
# archive) has no .git, nor any commit to name; its release says what it holds.
version=$(sed -n 's/^VERSION=//p' statusline.sh)
if [ -e .git ]; then
  dirty=$(git status --porcelain -- "${files[@]}")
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
for f in "${files[@]}"; do bash -n "$f"; done
for p in tests/payloads/*.json; do
  if ! out=$(jq .payload "$p" | COLUMNS=120 XDG_RUNTIME_DIR="$scratch" XDG_STATE_HOME="$scratch" \
             STATUSLINE_CONFIG="$scratch/none.json" STATUSLINE_LEVEL="" \
             STATUSLINE_LOKI_URL=http://127.0.0.1:1/unreachable bash statusline.sh); then
    echo "install.sh: statusline.sh failed on $p" >&2; exit 1
  fi
  if [ "$(printf '%s\n' "$out" | wc -l)" -ne 4 ]; then
    printf 'install.sh: statusline.sh printed this for %s:\n%s\n' "$p" "$out" >&2; exit 1
  fi
done
if ! printf '%s' '{"columns":100,"tasks":[{"id":"a","name":"check","status":"running"}]}' |
     bash subagent-statusline.sh | jq -e 'select(.id == "a") | .content != ""' > /dev/null; then
  echo "install.sh: subagent-statusline.sh failed its check" >&2; exit 1
fi

# A Claude Code that has never run, or a CLAUDE_CONFIG_DIR not made yet, has no folder
if [ ! -d "$dest" ]; then
  if [ "$dry" -eq 1 ]; then echo "would create $dest"; else mkdir -p "$dest"; fi
fi

stamp=$(date +%F)
for f in "${files[@]}"; do
  target=$dest/$f
  if [ -f "$target" ] && cmp -s "$f" "$target"; then
    echo "$f: already installed"; continue
  fi
  backup=""
  if [ -f "$target" ]; then
    backup=$target.bak-$stamp
    [ -e "$backup" ] && backup=$target.bak-$stamp-$(date +%H%M%S)
  fi
  if [ "$dry" -eq 1 ]; then
    echo "$f: would install $rev${backup:+, keeping the old one as ${backup##*/}}"
    [ -f "$target" ] && { diff -u "$target" "$f" || true; }
    continue
  fi
  [ -n "$backup" ] && cp -p "$target" "$backup"
  tmp=$(mktemp "$dest/.$f.XXXXXX")
  cp "$f" "$tmp"
  chmod 755 "$tmp"
  mv -f "$tmp" "$target"
  echo "$f: installed $rev${backup:+, old one kept as ${backup##*/}}"
done

# Every render reads the config file; say if there is none, or if it has problems (a
# render shows them too, at the start of line 1)
cfg=${STATUSLINE_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/claude-statusline/config.json}
if [ ! -f "$cfg" ]; then
  echo "note: no $cfg, so every default: level full, and no Loki figures (see the README)" >&2
elif ! listing=$(bash statusline.sh --list 2>&1); then
  printf 'note: %s: %s\n' "$cfg" "$(sed -n 's/^problems: //p' <<< "$listing")" >&2
fi

# The settings point Claude Code at the installed copies. Compare each key with the
# fragment, which writes the home folder as ~ (a path spelled out matches it too): say
# how to start when there is no status line, and say so if one no longer matches. The
# agent rows are optional, so only a subagentStatusLine that is set gets compared.
settings=$dest/settings.json
setting() {   # <file> <key>: the key's value, sorted, with ~/ for the home folder
  jq -S --arg key "$2" --arg home "$HOME/" \
     '.[$key] // empty | (.. | strings) |= (split($home) | join("~/"))' "$1" 2>/dev/null ||
    true      # no file, or not JSON: no value, rather than an exit under set -e
}
for key in statusLine subagentStatusLine; do
  have=$(setting "$settings" "$key")
  if [ -z "$have" ]; then
    if [ "$key" = statusLine ]; then
      echo "note: Claude Code runs no status line yet: add the statusLine key in settings-fragment.json to $settings" >&2
    fi
  elif [ "$have" != "$(setting settings-fragment.json "$key")" ]; then
    echo "note: the $key setting in $settings differs from settings-fragment.json" >&2
  fi
done
