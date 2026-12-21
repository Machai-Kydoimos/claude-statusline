#!/usr/bin/env bash
# Print the newest entry of CHANGELOG.md, or of the file given, as GitHub release notes.
# GitHub shows each newline in release notes as a line break, so each wrapped paragraph and
# list item is joined onto one line. Headings, blank lines and code blocks stay as they are.
#
#   notes=$(tools/release-notes.sh) && gh release create ... --notes "$notes"
set -euo pipefail

changelog=${1:-"$(dirname "$0")/../CHANGELOG.md"}
# n counts "## " entries; only the first one is printed. Lines go to out[] so the blank
# lines around the entry can be dropped at the end.
notes=$(awk '
  function emit(s) { out[++k] = s }
  function flush() { if (buf != "") emit(buf); buf = "" }
  /^```/ { fence = !fence; if (n == 1) { flush(); emit($0) }; next }
  fence { if (n == 1) emit($0); next }
  /^## / { flush(); n++; next }
  n != 1 { next }
  /^[ \t]*$/ { flush(); emit(""); next }
  /^#/ { flush(); emit($0); next }
  /^[ \t]*([-*+]|[0-9]+\.)[ \t]/ { flush(); buf = $0; next }
  { if (buf == "") buf = $0; else { sub(/^[ \t]+/, ""); buf = buf " " $0 } }
  END {
    flush()
    first = 1; while (first <= k && out[first] == "") first++
    last = k; while (last >= first && out[last] == "") last--
    for (i = first; i <= last; i++) print out[i]
  }' "$changelog")
if [ -z "$notes" ]; then
  printf 'release-notes.sh: no "## " entry in %s\n' "$changelog" >&2
  exit 1
fi
printf '%s\n' "$notes"
