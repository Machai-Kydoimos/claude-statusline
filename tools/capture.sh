#!/usr/bin/env bash
# Save each payload Claude Code sends to the status line, then render it as usual.
#
# usage, as the statusLine command: bash /path/to/tools/capture.sh OUTDIR [SCRIPT]
#   OUTDIR  where to write payload-<nanoseconds>.json, one per render
#   SCRIPT  the status line to hand the payload on to (default ~/.claude/statusline.sh)
out=${1:?usage: capture.sh OUTDIR [SCRIPT]}
script=${2:-$HOME/.claude/statusline.sh}
mkdir -p "$out"
input=$(cat)
printf '%s' "$input" > "$out/payload-$(date +%s%N).json"
printf '%s' "$input" | exec bash "$script"
