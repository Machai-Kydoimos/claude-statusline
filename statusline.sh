#!/usr/bin/env bash
# Claude Code status line script
# Receives JSON via stdin; outputs up to four lines, one question each, or the same
# segments in another layout, as the configuration below selects (by default all of it as
# lines, Loki's figures given a Loki):
#   1: where     — working directory (+ added dirs; the project, when outside it) · repo ·
#                  git branch, dirty, ahead/behind · worktree (+ the branch it came
#                  from) · PR/MR
#   2: session   — name · ID (a link to its events in Grafana) · vim · model, effort,
#                  fast, thinking · agent · remote · output style · version
#   3: this session — context (bar and % of the auto-compact window, tokens / that window,
#                  where Claude Code compacts, share of the whole window, last request's
#                  growth) · cost + burn · prompt cache (state, then misses by cause,
#                  tokens re-cached, rebuilds) · lines ± · duration
#   4: across sessions, narrow to wide — this prompt (requests; agents, aux) · last
#                  hour · the 5-hour limit (used, countdown, spend, allowance, run-out
#                  projection) · today (headless, agents, aux) · the 7-day limit (the
#                  same) · API errors in the last hour · otel-lgtm update notice. Dollar
#                  figures come from Loki, and a self-check against line 3's cost marks
#                  them as floors when Loki falls behind. The limits come from the
#                  payload, so they stay when Loki is down.
#
# Segments carry a tier (0 essential, 1 useful, 2 extra, 3 redundant). If a line
# does not fit the width Claude Code shows, its highest tier drops first (see admit),
# so overflow eats the least valuable segment rather than truncating whatever happens
# to be last. A glued segment (seg's 6th argument) joins the one before it with a space
# instead of a separator: a detail that drops on its own, so its tier is never below its
# anchor's. Columns drop by tier too, to fit the terminal's height as well (see
# emit_columns). The config's level shows the tiers up to its own, and its "show" turns
# named segments on or off (Configuration). A 7th argument is the tier to drop with,
# where that is not the tier to show with.
#
# Source and history: https://github.com/Machai-Kydoimos/claude-statusline, whose git
# log goes back to the single-line version of June 2026. Its tools/install.sh copies
# this file here and keeps the copy it replaces as statusline.sh.bak-<date>.
#
# `shellcheck statusline.sh` reports nothing, and should keep reporting nothing.

# The release this file belongs to, as CHANGELOG.md names it. --version answers before
# the bash check below, so a copy can say which release it is under any bash.
VERSION=1.3.0
if [ "${1:-}" = --version ]; then printf 'claude-statusline %s\n' "$VERSION"; exit 0; fi

# bash 5 or later, which macOS does not ship (its bash is 3.2). This runs before
# anything newer is parsed, and says so where it will be read: in the status line,
# or on stderr for the options below, which /sl shows.
if [ "${BASH_VERSINFO[0]:-0}" -lt 5 ]; then
  need="claude-statusline needs bash 5 or later, not ${BASH_VERSION%%(*} (on macOS: brew install bash)"
  if [ -z "${1:-}" ]; then printf '%s\n' "$need"; exit 0; fi
  printf '%s\n' "$need" >&2; exit 1
fi

# ${#s} must count CHARACTERS (UTF-8 ctype) for text_width below, while printf/awk
# must keep a "." decimal point. LC_ALL=C would give bytes, so set the two apart.
# The ctype is the first UTF-8 one that works, of the caller's own, C.UTF-8, the
# caller's LANG, en_US.UTF-8 and UTF-8: not every system has C.UTF-8 (macOS 26 does),
# and bash warns on stderr of a locale it lacks, which the braces keep quiet.
unset LC_ALL
export LC_NUMERIC=C
utf8_probe='é'
for ctype in "${LC_CTYPE:-}" C.UTF-8 "${LANG:-}" en_US.UTF-8 UTF-8; do
  case $ctype in *[Uu][Tt][Ff]*) ;; *) continue ;; esac
  { export LC_CTYPE="$ctype"; } 2> /dev/null
  [ "${#utf8_probe}" -eq 1 ] && break
done

# Background run, started by the session sum on line 4: sums one stretch of this
# session's cost in Loki with a long timeout, and moves the session's closed sum (kept
# on disk) forward by it. Arguments: the state file, Loki's URL, the query, the time to
# evaluate it at, the new boundary, and the sum so far in micro-dollars.
if [ "${1:-}" = --advance-session ]; then
  f=$2 url=$3 q=$4 at=$5 t=$6 s=$7
  # One run at a time. Without flock(1), as on macOS, two runs can overlap: both start
  # from the same boundary and sum, so the one that lands last still leaves a matching
  # pair, and the five-minute throttle keeps that rare.
  if command -v flock > /dev/null; then
    exec 9> "$f.lock" || exit 0
    flock -n 9 || exit 0
  fi
  r=$(curl -s -m 30 --get "$url" --data-urlencode "query=$q" --data-urlencode "time=$at") || exit 0
  u=$(jq -r 'if .status == "success" then [.data.result[] | select(.metric.w == "session_closed")
             | .value[1] | tonumber] | (add // 0) * 1000000 | round else empty end' <<< "$r" 2>/dev/null)
  [[ $u =~ ^[0-9]+$ && $s =~ ^[0-9]+$ ]] || exit 0
  printf '%s %s\n' "$t" "$(( s + u ))" > "$f.tmp" && mv -f "$f.tmp" "$f"
  exit 0
fi

# ── Configuration ─────────────────────────────────────────────────────────────
# What shows is set in ~/.config/claude-statusline/config.json ($XDG_CONFIG_HOME, or
# the file STATUSLINE_CONFIG names). Every key is optional:
#   {"level": "standard", "layout": "compact", "show": {"money": false, "version": true},
#    "loki": "http://127.0.0.1:3000/api/datasources/proxy/uid/loki/loki/api/v1/query"}
# level   lean shows tier 0, standard tiers 0-1, full every tier (the default); minimal
#         is lean without the where line and today. STATUSLINE_LEVEL, set where Claude
#         Code starts, overrides it for that session: STATUSLINE_LEVEL=lean claude
# layout  where it stands: a layout of LAYOUTS below, or one of your own, a file in the
#         folder layouts beside this one (see LAYOUT_JQ). lines: one per question;
#         compact: the lines packed into as few as fit, ┃ between them; columns: the lines
#         side by side, a segment to a row. Unless this says otherwise, lean and minimal
#         are compact and the rest lines.
# show    true or false for a line (where, session, usage, account), a group of
#         segments across lines (money, limits), a segment or a segment's detail
#         ("5h.spend"), whatever the level. A segment's own key decides, else its
#         parent's ("5h" for "5h.spend"), else its line's and groups' (false wins), else
#         the level. A detail never shows without its segment.
# loki    the Loki query endpoint line 4 sums; without one, those figures are left out.
#         Through Grafana's datasource proxy, it also links line 2's session ID.
# A "$schema" is for editors, which complete and check the file by it; it is ignored here.
# A new name goes into schemas/config.schema.json too.
# `statusline.sh --list` shows every name and what the config does with it, and
# `--json` the same for programs (the /sl command); `statusline.sh --set level=lean
# cache=false` writes the file (name= removes a key).

# Every segment as name:line:tier, in drawing order. The tier is the usual one: the
# cache is tier 0 when cold, the cost tier 0 without rate limits (API billing), and the
# update notice's tier follows its urgency (SEG_NOTE).
SEGMENTS=(
  dir:where:0 dir.project:where:2 dir.added:where:2 repo:where:2 git:where:0
  worktree:where:1 pr:where:1
  name:session:1 id:session:2 vim:session:0 model:session:0 agent:session:0
  remote:session:1 style:session:2 version:session:1
  context:usage:0 context.compact:usage:1 context.share:usage:3 context.growth:usage:2
  cost:usage:1 cache:usage:1 cache.history:usage:2 diff:usage:2 duration:usage:2
  telemetry:account:0 prompt:account:1 prompt.parts:account:2 hour:account:2
  5h:account:0 5h.spend:account:1 5h.allowance:account:2 5h.out:account:0
  today:account:0 today.parts:account:1 7d:account:0 7d.spend:account:1
  7d.allowance:account:2 7d.out:account:0 spend:account:0 errors:account:0 notice:account:2
)
declare -A SEG_NOTE=(
  [cost]="lean too without rate limits (API billing)"
  [cache]="lean too when cold"
  [notice]="lean for security and pending fixes, standard when the check is stale"
)
LINE_NAMES=(- where session usage account)
SCHEMAS=https://raw.githubusercontent.com/Machai-Kydoimos/claude-statusline/main/schemas
declare -A GROUP=([money]="cost prompt hour today 5h.spend 7d.spend" [limits]="5h 7d spend")
LEVELS=(minimal lean standard full)
declare -A LEVEL_TIER=([minimal]=0 [lean]=0 [standard]=1 [full]=3)
# The layouts, each as its kind and its lists, | between them. The kinds: rows; pack, rows
# joined into as few as fit; and columns. A list has segments, each with its details; lines
# (where…), for those of its segments that no list names; and fill, in rows, the space that
# pushes what follows it to the right. What no list has does not show.
LAYOUTS=(lines compact columns split single panel budget)
declare -A LAYOUT_SPEC=(
  [lines]="rows|where|session|usage|account"
  [compact]="pack|where|session|usage|account"
  [columns]="columns|where|session|usage|account"
  [split]="rows|dir git worktree pr fill vim agent model|context cache cost fill telemetry errors today 5h 7d spend"
  [single]="rows|vim agent model context cache cost fill telemetry 5h 7d spend"
  [panel]="columns|dir git worktree pr model agent|context cost cache duration|telemetry 5h 7d spend today errors"
  [budget]="rows|cost prompt hour today fill telemetry errors spend|context cache duration fill 5h 7d|dir git pr fill vim agent model"
)
declare -A LAYOUT_ABOUT=(
  [lines]="One line per question: where, session, usage, account."
  [compact]="The lines packed into as few as fit, ┃ between them."
  [columns]="The lines side by side, a segment to a row; from about 120 columns."
  [split]="Two rows: the work on the left, the model and the limits on the right."
  [single]="One row: the model and the context on the left, the limits on the right."
  [panel]="Three columns: the work, this session, the limits; from about 80 columns."
  [budget]="Three rows, money first: this session, this prompt, the last hour, today."
)
declare -A LEVEL_LAYOUT=([minimal]=compact [lean]=compact [standard]=lines [full]=lines)
declare -A LEVEL_SHOW=([minimal]="where=false today=false")
declare -A SEG_LINE=() SEG_TIER=() SHOW=() PLACED=()
for _s in "${SEGMENTS[@]}"; do
  _n=${_s%%:*} _s=${_s#*:}; SEG_LINE[$_n]=${_s%%:*} SEG_TIER[$_n]=${_s#*:}
done

cfg_file=${STATUSLINE_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/claude-statusline/config.json}
case $cfg_file in */*) LAYOUT_DIR=${cfg_file%/*}/layouts ;; *) LAYOUT_DIR=layouts ;; esac
cfg_text=""
[ -f "$cfg_file" ] && { IFS= read -r -d '' cfg_text < "$cfg_file" || true; }

# The file as shell assignments. A render runs this inside its payload jq call, so the
# config costs no process of its own; --list and --set run it alone. A value that is
# not a boolean comes through as "?", and so does a character no name can hold.
# shellcheck disable=SC2016  # the $c, $cfg and \(…) are jq's
CFG_JQ='
  def cfgvars:
    def clean: tostring | gsub("[[:cntrl:]]"; "");
    ($cfg | if test("^\\s*$") then {} else (try fromjson catch "\u0000") end) as $c
    | if $c == "\u0000" then "cfg_probs=" + ("not valid JSON" | @sh)
      elif ($c | type) != "object" then "cfg_probs=" + ("not a JSON object" | @sh)
      else
        "cfg_level=" + ($c.level // "" | clean | @sh),
        "cfg_layout=" + ($c.layout // "" | clean | @sh),
        "cfg_loki=" + ($c.loki // "" | clean | @sh),
        "cfg_show=" + ($c.show // {} | if type == "object" then to_entries
                       | map("\(.key | gsub("[^A-Za-z0-9._-]"; "?"))=\(.value
                             | if type == "boolean" then tostring else "?" end)") | join(" ")
                       else "" end | @sh),
        "cfg_probs=" + ([($c.show // {} | select(type != "object") | "show is not an object"),
                         ($c | keys_unsorted - ["$schema", "level", "layout", "show", "loki"] | .[]
                          | "unknown key \u0027\(clean)\u0027")] | join(", ") | @sh)
      end;'
cfg_parse() {   # the file's text → cfg_* (a render gets them from its payload call)
  cfg_level="" cfg_layout="" cfg_loki="" cfg_show="" cfg_probs=""
  eval "$(jq -nr --arg cfg "$cfg_text" "$CFG_JQ cfgvars" 2>/dev/null)"
}
known() {       # <name>: a segment, a group or a line
  [ -n "${SEG_TIER[$1]+x}${GROUP[$1]+x}" ] || [[ " ${LINE_NAMES[*]:1} " == *" $1 "* ]]
}
is_layout() {   # <name>: one of the script's own, or a file's
  [[ $1 =~ ^[a-z0-9][a-z0-9_-]*$ ]] && { [ -n "${LAYOUT_SPEC[$1]+x}" ] || [ -f "$LAYOUT_DIR/$1.json" ]; }
}
# A layout file as shell assignments: {"rows": [["git", "fill", "model"], …]}, or "columns"
# in place of "rows", with "pack", "separator" and "description" if wanted. The lists come
# out as LAYOUT_SPEC has them. What leaves nothing to draw is lay_fault, the rest lay_probs.
# shellcheck disable=SC2016  # the $l and \(…) are jq's
LAYOUT_JQ='
  def clean: tostring | gsub("[[:cntrl:]]"; "");
  def is_name: type == "string" and test("^[a-z0-9.]+$");
  (if test("^\\s*$") then "\u0000" else (try fromjson catch "\u0000") end) as $l
  | (if $l == "\u0000" then "not valid JSON" elif ($l | type) != "object" then "not a JSON object"
     elif $l.rows != null and $l.columns != null then "both rows and columns"
     elif $l.rows == null and $l.columns == null then "no rows and no columns"
     else ($l.rows // $l.columns)
          | if type == "array" and length > 0 and all(.[]; type == "array") then ""
            else "not a list of lists" end end) as $fault
  | "lay_fault=" + ($fault | @sh),
    if $fault != "" then empty else
      ($l.rows // $l.columns) as $lists
      | "lay_kind=" + (if $l.columns != null then "columns" elif $l.pack == true then "pack"
                       else "rows" end | @sh),
        "lay_lists=" + ($lists | map(map(select(is_name)) | join(" ")) | join("|") | @sh),
        "lay_sep=" + ($l.separator | if type == "string" then clean else "│" end | @sh),
        "lay_probs=" + ([($lists[][] | select(is_name | not) | "unknown name \u0027\(clean)\u0027"),
          ($l.separator | select(. != null and type != "string") | "separator is not text"),
          ($l.pack | select(. != null and type != "boolean") | "pack must be true or false"),
          ($l | select(.columns != null and .pack == true) | "pack is for rows"),
          ($l | keys_unsorted - ["$schema", "description", "rows", "columns", "pack", "separator"]
           | .[] | "unknown key \u0027\(clean)\u0027")] | join(", ") | @sh)
    end'
# The layout chosen → KIND, LISTS, SEPARATOR, and PLACED, the names its lists have. A file
# goes before a layout of the script's own of that name. One that can't be used gives way
# to the level's own layout.
layout_load() {
  local spec=${LAYOUT_SPEC[$layout]:-} probs=() n i kept joined
  declare lay_fault lay_kind lay_lists lay_sep lay_probs        # from the jq call
  SEPARATOR="│" PLACED=()
  if [ -f "$LAYOUT_DIR/$layout.json" ]; then
    lay_fault="not readable" lay_probs=""
    eval "$(jq -Rrs "$LAYOUT_JQ" < "$LAYOUT_DIR/$layout.json" 2> /dev/null)"
    if [ -n "$lay_fault" ]; then
      probs+=("$lay_fault"); spec=${LAYOUT_SPEC[${LEVEL_LAYOUT[$level]}]}
    else
      spec="$lay_kind|$lay_lists" SEPARATOR=$lay_sep
      [ -z "$lay_probs" ] || probs+=("$lay_probs")
    fi
  fi
  IFS='|' read -r -a LISTS <<< "$spec"
  KIND=${LISTS[0]}; LISTS=("${LISTS[@]:1}")
  for i in "${!LISTS[@]}"; do
    kept=""
    for n in ${LISTS[i]}; do
      if [ "$n" = fill ]; then
        [ "$KIND" != columns ] || { probs+=("fill is for rows"); continue; }
      elif [ -z "${SEG_TIER[$n]+x}" ] && [[ " ${LINE_NAMES[*]:1} " != *" $n "* ]]; then
        probs+=("unknown name '$n'"); continue
      elif [[ $n == *.* ]]; then probs+=("$n comes with ${n%%.*}"); continue
      elif [ -n "${PLACED[$n]+x}" ]; then probs+=("$n is listed twice"); continue
      else PLACED[$n]=1
      fi
      kept+=" $n"
    done
    LISTS[i]=$kept
  done
  if [ "${#probs[@]}" -gt 0 ]; then
    printf -v joined '%s, ' "${probs[@]}"; PROBLEMS+=("layout ${layout}: ${joined%, }")
  fi
}
placed() { [ -n "${PLACED[${1%%.*}]+x}${PLACED[$2]+x}" ]; }   # <segment> <its line>
# cfg_* → level, MAX_TIER, layout, SHOW and LOKI_URL. Whatever is wrong goes to PROBLEMS,
# which lead line 1: a broken file shows the defaults and says so, never a blank line.
PROBLEMS=()
cfg_load() {
  local kv k v joined probs=() unknown=() nonbool=() kvs=()
  [ -n "${cfg_probs:-}" ] && probs+=("$cfg_probs")
  level=${cfg_level:-full} level_from=config
  [ -n "${cfg_level:-}" ] || level_from=default
  if [ -z "${LEVEL_TIER[$level]+x}" ]; then
    probs+=("unknown level '${level}'"); level=full level_from=default
  fi
  if [ -n "${STATUSLINE_LEVEL:-}" ]; then
    if [ -n "${LEVEL_TIER[$STATUSLINE_LEVEL]+x}" ]; then
      level=$STATUSLINE_LEVEL level_from=STATUSLINE_LEVEL
    else
      PROBLEMS+=("STATUSLINE_LEVEL: unknown level '${STATUSLINE_LEVEL//[[:cntrl:]]/}'")
    fi
  fi
  MAX_TIER=${LEVEL_TIER[$level]}
  layout=${cfg_layout:-${LEVEL_LAYOUT[$level]}}
  if ! is_layout "$layout"; then
    probs+=("unknown layout '${layout}'"); layout=${LEVEL_LAYOUT[$level]}
  fi
  SHOW=()
  read -ra kvs <<< "${LEVEL_SHOW[$level]:-} ${cfg_show:-}"
  for kv in "${kvs[@]}"; do
    k=${kv%%=*} v=${kv#*=}
    if [[ ! $k =~ ^[A-Za-z0-9._-]+$ ]] || ! known "$k"; then unknown+=("'${k}'"); continue; fi
    case $v in
      true|false) SHOW[$k]=$v ;;
      *) nonbool+=("$k") ;;
    esac
  done
  if [ "${#unknown[@]}" -gt 0 ]; then
    printf -v joined '%s, ' "${unknown[@]}"; probs+=("unknown name ${joined%, }")
  fi
  if [ "${#nonbool[@]}" -gt 0 ]; then
    printf -v joined '%s, ' "${nonbool[@]}"; probs+=("${joined%, } must be true or false")
  fi
  if [ -n "${cfg_loki:-}" ] && [[ ! $cfg_loki =~ ^https?://[^[:space:]]+$ ]]; then
    probs+=("loki is not an http(s) URL"); cfg_loki=""
  fi
  if [ "${#probs[@]}" -gt 0 ]; then
    printf -v joined '%s, ' "${probs[@]}"; PROBLEMS+=("config: ${joined%, }")
  fi
  SHOW_N=${#SHOW[@]}
  layout_load
  LOKI_URL=${STATUSLINE_LOKI_URL-${cfg_loki:-}}
}
# Whether the config shows a segment, the width aside: <name> <tier> <line>. DECIDED_BY
# names the show key that decided, empty when the level did, or a layout with no place for it.
decide() {
  local x=$1 v g show=""
  DECIDED_BY=""
  placed "$1" "$3" || return 1
  if [ "$SHOW_N" -gt 0 ]; then
    while :; do                                    # its own key, then its parent's
      v=${SHOW[$x]-}
      if [ -n "$v" ]; then DECIDED_BY=$x; [ "$v" = true ]; return; fi
      [[ $x == *.* ]] || break
      x=${x%.*}
    done
    for g in "$3" "${!GROUP[@]}"; do               # its line's and groups': false wins
      v=${SHOW[$g]-}
      [ -n "$v" ] || continue
      if [ "$g" != "$3" ]; then
        x=$1
        until [[ " ${GROUP[$g]} " == *" $x "* ]]; do
          [[ $x == *.* ]] || continue 2
          x=${x%.*}
        done
      fi
      if [ "$v" = false ]; then DECIDED_BY=$g; return 1; fi
      show=$g
    done
    if [ -n "$show" ]; then DECIDED_BY=$show; return 0; fi
  fi
  [ "$2" -le "$MAX_TIER" ]
}
shown() { decide "$1" "${SEG_TIER[$1]}" "${SEG_LINE[$1]}"; }   # <name>: by its usual tier

# --list and --set: the config from the command line; no payload is read.
cli_usage() {
  printf '%s\n' 'usage: statusline.sh --list | --json | --version' \
    '       statusline.sh --layout name         print a layout as a file, to start your own from' \
    '       statusline.sh --set name=value...   name: level, layout, loki or a show name;' \
    '                                           name= removes it' >&2
}
cli_header() {
  local f=$cfg_file k keys=""
  [ -f "$f" ] || f+=" (none yet: every default)"
  printf 'config  %s\nlevel   %s (%s) · layout %s · loki %s\n' "$f" "$level" "$level_from" \
    "$layout" "${LOKI_URL:-none}"
  if [ "$SHOW_N" -gt 0 ]; then
    for k in "${!SHOW[@]}"; do keys+="${k}=${SHOW[$k]}"$'\n'; done
    printf 'show    %s\n' "$(LC_ALL=C sort <<< "${keys%$'\n'}" | paste -sd ' ' -)"
  fi
}
# Every layout's name, the files' after the script's own, → NAMES
layout_names() {
  local f n
  NAMES=("${LAYOUTS[@]}")
  for f in "$LAYOUT_DIR"/*.json; do
    n=${f##*/} n=${n%.json}
    is_layout "$n" && [ -z "${LAYOUT_SPEC[$n]+x}" ] && NAMES+=("$n")
  done
}
layout_about() {   # <name>: what it says of itself
  if [ -f "$LAYOUT_DIR/$1.json" ]; then
    jq -r '.description | strings | gsub("[[:cntrl:]]"; "")' "$LAYOUT_DIR/$1.json" 2> /dev/null
  else printf '%s\n' "${LAYOUT_ABOUT[$1]}"; fi
}
cli_layout() {   # <name>: with every segment named, since the point is to move them
  local spec list s n
  if [ "$#" -ne 1 ] || ! is_layout "$1"; then
    layout_names; printf 'statusline.sh --layout: a layout is one of %s\n' "${NAMES[*]}" >&2; return 2
  fi
  if [ -f "$LAYOUT_DIR/$1.json" ]; then cat -- "$LAYOUT_DIR/$1.json"; return; fi
  spec=""
  IFS='|' read -r -a LISTS <<< "${LAYOUT_SPEC[$1]}"
  for list in "${LISTS[@]:1}"; do
    spec+="|"
    for n in $list; do
      if [ -n "${SEG_TIER[$n]+x}" ] || [ "$n" = fill ]; then spec+=" $n"; continue; fi
      for s in "${SEGMENTS[@]%%:*}"; do
        [[ $s == *.* || ${SEG_LINE[$s]} != "$n" ]] || spec+=" $s"
      done
    done
  done
  jq -nr --arg kind "${LISTS[0]}" --arg lists "${spec#|}" --arg about "${LAYOUT_ABOUT[$1]}" \
    --arg schema "${SCHEMAS}/layout.schema.json" '
    def row: "    [" + (split(" ") | map(select(. != "") | tojson) | join(", ")) + "]";
    "{", "  \"$schema\": \($schema | tojson),", "  \"description\": \($about | tojson),",
    (if $kind == "pack" then "  \"pack\": true," else empty end),
    "  \"\(if $kind == "columns" then "columns" else "rows" end)\": [",
    ($lists | split("|") | map(row) | join(",\n")), "  ]", "}"'
}
cli_list() {
  local s n tier at now
  printf 'claude-statusline %s\n' "$VERSION"
  cli_header
  printf '\n%-15s %-8s %-9s %s\n' name line 'shown at' now
  for s in "${SEGMENTS[@]}"; do
    n=${s%%:*}; tier=${SEG_TIER[$n]}
    case $tier in 0) at=lean ;; 1) at=standard ;; *) at=full ;; esac
    if decide "$n" "$tier" "${SEG_LINE[$n]}"; then now=shown; else now=hidden; fi
    if [ -n "$DECIDED_BY" ]; then now+=" (show.${DECIDED_BY})"
    elif ! placed "$n" "${SEG_LINE[$n]}"; then now+=" (not in layout)"; fi
    if [ -n "${SEG_NOTE[$n]:-}" ]; then
      printf '%-15s %-8s %-9s %-24s%s\n' "$n" "${SEG_LINE[$n]}" "$at" "$now" "${SEG_NOTE[$n]}"
    else
      printf '%-15s %-8s %-9s %s\n' "$n" "${SEG_LINE[$n]}" "$at" "$now"
    fi
  done
  printf '\ngroups  money: %s\n        limits: %s\n' "${GROUP[money]}" "${GROUP[limits]}"
  printf 'levels  minimal: lean without where and today, compact · lean: tier 0, compact\n'
  printf '        standard: tiers 0-1 · full: every tier\n'
  layout_names
  s=layouts
  for n in "${NAMES[@]}"; do printf '%-8s%-8s %s\n' "$s" "$n" "$(layout_about "$n")"; s=""; done
  printf '        your own: %s/<name>.json, from --layout <name>\n' "$LAYOUT_DIR"
  [ "${#PROBLEMS[@]}" -eq 0 ] || { printf '\nproblems: %s\n' "${PROBLEMS[*]}"; return 1; }
}
# --list for programs: the config, and each segment with whether it shows and why
cli_json() {
  local s n tier shown at k shows="" listed="" exists="" layout_from=level abouts=""
  layout_names
  for n in "${NAMES[@]}"; do abouts+="${n}=$(layout_about "$n")"$'\n'; done
  for k in "${!SHOW[@]}"; do shows+="${k}=${SHOW[$k]}"$'\n'; done
  [ "${#PROBLEMS[@]}" -gt 0 ] && printf -v listed '%s\n' "${PROBLEMS[@]}"
  [ -f "$cfg_file" ] && exists=1
  [ -n "${cfg_layout:-}" ] && [ "$layout" = "$cfg_layout" ] && layout_from=config
  for s in "${SEGMENTS[@]}"; do
    n=${s%%:*}; tier=${SEG_TIER[$n]}
    if decide "$n" "$tier" "${SEG_LINE[$n]}"; then shown=true; else shown=false; fi
    if placed "$n" "${SEG_LINE[$n]}"; then at=true; else at=false; fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$n" "${SEG_LINE[$n]}" "$tier" "$shown" "$DECIDED_BY" \
      "${SEG_NOTE[$n]:-}" "$at"
  done | jq -R -s --arg version "$VERSION" --arg config "$cfg_file" --arg exists "$exists" \
    --arg level "$level" --arg level_from "$level_from" --arg layout "$layout" \
    --arg layout_from "$layout_from" --arg loki "${LOKI_URL:-}" --arg shows "$shows" \
    --arg problems "$listed" --arg levels "${LEVELS[*]}" --arg lines "${LINE_NAMES[*]:1}" \
    --arg layouts "${NAMES[*]}" --arg abouts "$abouts" --arg layout_dir "$LAYOUT_DIR" \
    --arg money "${GROUP[money]}" --arg limits "${GROUP[limits]}" '
    def rows($t): $t | split("\n") | map(select(. != ""));
    def blank: if . == "" then null else . end;
    { version: $version, config: $config, exists: ($exists == "1"),
      level: $level, level_from: $level_from, layout: $layout, layout_from: $layout_from,
      loki: ($loki | blank),
      show: (rows($shows) | map(split("=") | {key: .[0], value: (.[1] == "true")}) | from_entries),
      levels: ($levels | split(" ")), layouts: ($layouts | split(" ")), layout_dir: $layout_dir,
      layouts_about: (rows($abouts) | map(capture("^(?<key>[^=]*)=(?<value>.*)$")) | from_entries),
      lines: ($lines | split(" ")),
      groups: {money: ($money | split(" ")), limits: ($limits | split(" "))},
      segments: (rows(.) | map(split("\t") | {
        name: .[0], line: .[1], tier: (.[2] | tonumber),
        at: (if .[2] == "0" then "lean" elif .[2] == "1" then "standard" else "full" end),
        shown: (.[3] == "true"), placed: (.[6] == "true"), by: (.[4] | blank),
        note: (.[5] | blank)})),
      problems: rows($problems) }'
}
cli_set() {
  local kv k v base new target tmp ops=()
  [ "$#" -gt 0 ] || { cli_usage; return 2; }
  case ${cfg_probs:-} in
    *"not valid JSON"*|*"not a JSON object"*|*"show is not an object"*)
      printf 'statusline.sh: %s: %s; fix or remove it first\n' "$cfg_file" "$cfg_probs" >&2
      return 1 ;;
  esac
  for kv in "$@"; do
    [[ $kv == *=* ]] || { printf 'statusline.sh --set: not name=value: %s\n' "$kv" >&2; return 2; }
    k=${kv%%=*} v=${kv#*=}
    case $k in
      level)  [ -z "$v" ] || [ -n "${LEVEL_TIER[$v]+x}" ] ||
                { echo "statusline.sh --set: level is minimal, lean, standard or full" >&2; return 2; } ;;
      layout) [ -z "$v" ] || is_layout "$v" ||
                { layout_names; printf 'statusline.sh --set: no layout %s, only %s; your own go in %s\n' \
                    "$v" "${NAMES[*]}" "$LAYOUT_DIR" >&2; return 2; } ;;
      loki)   [ "$v" = false ] && v=""
              [ -z "$v" ] || [[ $v =~ ^https?://[^[:space:]]+$ ]] ||
                { echo "statusline.sh --set: loki is an http(s) URL, or empty for none" >&2; return 2; } ;;
      *)      if [[ ! $k =~ ^[A-Za-z0-9._-]+$ ]] || ! known "$k"; then
                printf 'statusline.sh --set: no name %s (see --list)\n' "$k" >&2; return 2
              fi
              case $v in ''|true|false) ;;
                *) printf 'statusline.sh --set: %s is true, false, or empty for the level\n' "$k" >&2
                   return 2 ;; esac ;;
    esac
    ops+=("$k=$v")
  done
  base=$cfg_text
  [[ $base =~ ^[[:space:]]*$ ]] && base='{}'
  new=$(jq 'reduce ($ARGS.positional[] | capture("^(?<k>[^=]*)=(?<v>.*)$"; "s")) as $o (.;
              if ($o.k | IN("level", "layout", "loki")) then
                (if $o.v == "" then del(.[$o.k]) else .[$o.k] = $o.v end)
              elif $o.v == "" then del(.show[$o.k])
              else .show[$o.k] = ($o.v == "true") end)
            | if .show == {} then del(.show) else . end' --args "${ops[@]}" <<< "$base") || return 1
  target=$(readlink -f -- "$cfg_file" 2>/dev/null) || target=$cfg_file   # a link stays one
  mkdir -p -- "${target%/*}" && tmp=$(mktemp -- "$target.XXXXXX") || return 1
  # The file keeps its mode (a new one gets 644, not mktemp's 600). cp -p copies the mode on
  # macOS too, where chmod has no --reference, and writing the new text over the copy keeps it.
  # chmod's -- goes before the mode: macOS stops reading options at the mode, so a -- after it
  # names a file.
  if ! { if [ -f "$target" ]; then cp -p -- "$target" "$tmp"; else chmod -- 644 "$tmp"; fi &&
         printf '%s\n' "$new" > "$tmp" && mv -f -- "$tmp" "$target"; }; then
    rm -f -- "$tmp"; return 1
  fi
  cfg_text=$new; cfg_parse; PROBLEMS=(); cfg_load; cli_header
  [ "${#PROBLEMS[@]}" -eq 0 ] || printf 'still wrong: %s\n' "${PROBLEMS[*]}" >&2
}
case ${1:-} in
  "") ;;
  --list) cfg_parse; cfg_load; cli_list; exit ;;
  --json) cfg_parse; cfg_load; cli_json; exit ;;
  --layout) shift; cli_layout "$@"; exit ;;
  --set) shift; cfg_parse; cfg_load; cli_set "$@"; exit ;;
  *) cli_usage; exit 2 ;;
esac

input=$(cat)

# ── ANSI colors, as real escape bytes ────────────────────────────────────────
# Lines are printed with %s, never %b: %b also interprets backslashes in payload
# text, and a session title containing "\c" cut line 1 short.
ESC=$'\033'
BEL=$'\a'
RESET="${ESC}[0m"
BOLD="${ESC}[1m"
DIM="${ESC}[2m"

FG_GREEN="${ESC}[32m"
FG_YELLOW="${ESC}[33m"
FG_RED="${ESC}[31m"
FG_CYAN="${ESC}[36m"
FG_MAGENTA="${ESC}[35m"
FG_BLUE="${ESC}[34m"
FG_WHITE="${ESC}[37m"
FG_BRIGHT_WHITE="${ESC}[97m"

BG_RED="${ESC}[41m"
BG_YELLOW="${ESC}[43m"
BG_GREEN="${ESC}[42m"

HSEP="${DIM}┃${RESET}"        # between two rows packed into one, 3 columns with its spaces
DOT="${DIM}·${RESET}"
# Claude Code indents each line 2 columns and cuts one wider than COLUMNS - 4 with "…"
# (measured on 2.1.351 and 2.1.353, as the statusline docs say). A statusLine "padding"
# of p in settings.json takes 2p more; this one sets none.
LIMIT=$(( ${COLUMNS:-200} - 4 ))
# Columns trade width for height, so they get a limit there too: a sixth of the
# terminal, or the four rows that lines take, whichever is more.
MAX_ROWS=$(( ${LINES:-40} / 6 ))
[ "$MAX_ROWS" -ge 4 ] || MAX_ROWS=4

# ── Helper: color by percentage (low=green, mid=yellow, high=red) ────────────
color_by_pct() {
  local pct="$1"
  local int_pct
  int_pct=$(printf "%.0f" "$pct" 2>/dev/null) || int_pct=0
  if   [ "$int_pct" -ge 85 ]; then printf "%s" "$FG_RED"
  elif [ "$int_pct" -ge 60 ]; then printf "%s" "$FG_YELLOW"
  else                              printf "%s" "$FG_GREEN"
  fi
}

# ── Helper: inverse coloring (high=green) for "more is better" metrics ───────
color_by_pct_inv() {
  local pct="$1"
  local int_pct
  int_pct=$(printf "%.0f" "$pct" 2>/dev/null) || int_pct=0
  if   [ "$int_pct" -ge 80 ]; then printf "%s" "$FG_GREEN"
  elif [ "$int_pct" -ge 50 ]; then printf "%s" "$FG_YELLOW"
  else                              printf "%s" "$FG_RED"
  fi
}

# ── Helper: progress bar (10 cells) ─────────────────────────────────────────
progress_bar() {
  local pct="$1"
  local width=10 int_pct filled empty i bar="" color
  int_pct=$(printf "%.0f" "$pct" 2>/dev/null) || int_pct=0
  filled=$(( int_pct * width / 100 ))
  [ "$filled" -gt "$width" ] && filled=$width
  [ "$filled" -lt 0 ] && filled=0
  empty=$(( width - filled ))
  color=$(color_by_pct "$pct")
  for (( i=0; i<filled; i++ )); do bar="${bar}█"; done
  for (( i=0; i<empty;  i++ )); do bar="${bar}░"; done
  printf '%s%s%s' "$color" "$bar" "$RESET"
}

# ── Helper: humanize milliseconds → "1h32m" / "12m" / "45s" ─────────────────
humanize_ms() {
  awk -v ms="$1" 'BEGIN {
    t = ms / 1000
    if      (t >= 3600) printf "%dh%02dm", t/3600, (t%3600)/60
    else if (t >= 60)   printf "%dm",      t/60
    else                printf "%ds",      t
  }'
}

# ── Helper: humanize a future unix timestamp → "2h50m" / "43m" / "1d21h" ────
# Days keep their hours: a 7-day countdown of "1d" read the same at 25 h and 47 h.
humanize_until() {
  local secs=$(( $1 - now ))
  [ "$secs" -le 0 ] && return 1
  if   [ "$secs" -ge 86400 ]; then printf "%dd%02dh" $(( secs / 86400 )) $(( secs % 86400 / 3600 ))
  elif [ "$secs" -ge 3600 ];  then printf "%dh%02dm" $(( secs / 3600 )) $(( secs % 3600 / 60 ))
  else                             printf "%dm" $(( secs / 60 ))
  fi
}

# ── Helper: humanize a past unix timestamp → "45s" / "14m" / "2h05m" / "3d" ──
humanize_ago() {
  local secs=$(( now - $1 ))
  [ "$secs" -lt 0 ] && secs=0
  if   [ "$secs" -ge 86400 ]; then printf "%dd" $(( secs / 86400 ))
  elif [ "$secs" -ge 3600 ];  then printf "%dh%02dm" $(( secs / 3600 )) $(( secs % 3600 / 60 ))
  elif [ "$secs" -ge 60 ];    then printf "%dm" $(( secs / 60 ))
  else                             printf "%ds" "$secs"
  fi
}

# ── Helper: token count → "950" / "3.8k" / "122k" / "1.2M" ────────────────────
humanize_tokens() {
  local n=$1
  if   [ "$n" -ge 1000000 ]; then printf '%d.%dM' $(( n / 1000000 )) $(( n % 1000000 / 100000 ))
  elif [ "$n" -ge 10000 ];   then printf '%dk' $(( n / 1000 ))
  elif [ "$n" -ge 1000 ];    then printf '%d.%dk' $(( n / 1000 )) $(( n % 1000 / 100 ))
  else                            printf '%d' "$n"
  fi
}

# ── Helper: a window's size → "400k" / "1M" / "1.5M", into a variable ─────────
window_label() {   # <var> <tokens>
  local n unit=k
  if (( $2 >= 1000000 )); then
    unit=M; printf -v n '%d.%06d' $(( $2 / 1000000 )) $(( $2 % 1000000 ))
  else
    printf -v n '%d.%03d' $(( $2 / 1000 )) $(( $2 % 1000 ))
  fi
  printf -v "$1" '%g%s' "$n" "$unit"
}

# ── Helper: the columns a text takes on screen, as TEXT_W ────────────────────
# ${#text} counts characters, but an emoji or a CJK character fills two columns, and a
# mark drawn into the character before it fills none: an accent stored apart, as in the
# file names macOS decomposes, or what follows the joiner in an emoji such as 👩‍💻. This
# covers what names and paths are likely to hold, not all of Unicode; the tests compare
# it with wcwidth. Most segments are ASCII and the one-column signs drawn here, so they
# skip the loop.
WIDE_SYMBOLS=⌚⌛⏩⏪⏫⏬⏰⏳◽◾☔☕♈♉♊♋♌♍♎♏♐♑♒♓♿⚓⚡⚪⚫⚽⚾⛄⛅⛎⛔⛪⛲⛳⛵⛺⛽✅✊✋✨❌❎❓❔❕❗➕➖➗➰➿⬛⬜⭐⭕
text_width() {
  TEXT_W=${#1}
  [[ $1 == *[![:ascii:]·⎇↑↓⇐≤≥×−⏱⚠]* ]] || return 0
  local rest=$1 ascii char c w=1 joined=""         # w: the width of the character before
  while ascii=${rest%%[![:ascii:]]*}; rest=${rest:${#ascii}}; [ -n "$rest" ]; do
    [ -z "$ascii" ] || w=1 joined=""
    char=${rest:0:1} rest=${rest:1}
    printf -v c '%d' "'$char"
    if (( c < 0x300 )); then w=1 joined=""
    elif [ -n "$joined" ]; then joined="" TEXT_W=$(( TEXT_W - 1 ))
    elif (( c == 0x200D )); then joined=1 TEXT_W=$(( TEXT_W - 1 ))
    elif (( c == 0xFE0F )); then TEXT_W=$(( TEXT_W - w + 1 )) w=2    # makes an emoji of it
    elif (( c <= 0x36F || (c >= 0x1160 && c <= 0x11FF) || (c >= 0x200B && c <= 0x200F) ||
            (c >= 0x20D0 && c <= 0x20FF) || c == 0x3099 || c == 0x309A ||
            (c >= 0x1F3FB && c <= 0x1F3FF && w == 2) )); then TEXT_W=$(( TEXT_W - 1 ))
    elif (( (c >= 0x1100 && c <= 0x115F) || (c >= 0x2E80 && c <= 0xA4CF && c != 0x303F) ||
            (c >= 0xAC00 && c <= 0xD7A3) || (c >= 0xF900 && c <= 0xFAFF) ||
            (c >= 0xFE30 && c <= 0xFE6F) || (c >= 0xFF01 && c <= 0xFF60) ||
            (c >= 0xFFE0 && c <= 0xFFE6) || (c >= 0x1F18E && c <= 0x1F19A) ||
            (c >= 0x1F200 && c <= 0x1F265) || (c >= 0x1F300 && c <= 0x1F64F) ||
            (c >= 0x1F680 && c <= 0x1F6FF) || (c >= 0x1F7E0 && c <= 0x1F7F0) ||
            (c >= 0x1F900 && c <= 0x1FAFF) ||
            (c >= 0x20000 && c <= 0x3FFFD) )) || [[ $WIDE_SYMBOLS == *"$char"* ]]; then
      TEXT_W=$(( TEXT_W + 1 )) w=2
    else w=1
    fi
  done
}

# ── Segment collection: seg <line> <tier> <name> <visible-text> <rendered-text> [glue] [drop]
# A non-empty 6th argument glues the segment to the one before it, and a 7th is the tier it
# drops with (see the header). The config decides first, by name and tier, and a glued
# detail goes when its anchor does.
# What is kept, by name: its rendered text, its width, the tier it drops with and whether it
# is glued; each line's segments in drawing order; and each segment's parts, itself and its
# details. A detail can stand alone, as the 5-hour spend does before there is a limit.
declare -A S_TEXT=() S_WIDE=() S_DROP=() S_GLUE=() DRAWN=() PARTS=()
ANCHOR=""                     # whether the last unglued segment was kept
seg() {
  local line=${LINE_NAMES[$1]} tier=$2 name=$3 of=${3%%.*}
  [ -n "${SEG_TIER[$name]+x}" ] || PROBLEMS+=("unregistered segment '${name}'")
  if [ -z "${6:-}" ]; then ANCHOR=""; elif [ -z "$ANCHOR" ]; then return 0; fi
  if [ "$SHOW_N" -gt 0 ]; then decide "$name" "$tier" "$line" || return 0
  elif [ "$tier" -gt "$MAX_TIER" ]; then return 0; fi
  text_width "$4"
  S_TEXT[$name]=$5 S_WIDE[$name]=$TEXT_W S_DROP[$name]=${7:-$tier} S_GLUE[$name]=${6:-}
  [ -n "${6:-}" ] || ANCHOR=1
  [ -n "${PARTS[$of]+x}" ] || DRAWN[$line]+=" $of"
  PARTS[$of]+=" $name"
}

# ── Measure a row, or a line of packed ones, as ROW_W ─────────────────────────
# Takes its names, a segment's details after it, and skips those in GONE. A detail costs one
# column of joint, any other segment a separator, and a fill at least a separator's width.
# ROW_FILLS is how many of its fills push something. A + stands between packed rows, for ┃.
declare -A GONE=()            # the segments without room in their row, by name
measure() {
  local name fill="" first=1
  ROW_W=0 ROW_FILLS=0
  for name in $1; do
    [ -z "${GONE[$name]:-}" ] || continue
    if [ "$name" = fill ]; then fill=1; continue; fi        # one at the end pushes nothing
    if [ "$name" = + ]; then ROW_W=$(( ROW_W + 3 )) fill="" first=1; continue; fi
    if [ -n "$fill" ]; then ROW_FILLS=$(( ROW_FILLS + 1 )); fi
    if [ -n "$first" ]; then first=""
    elif [ -z "$fill" ] && [ -n "${S_GLUE[$name]}" ]; then ROW_W=$(( ROW_W + 1 ))
    else ROW_W=$(( ROW_W + SEP_W )); fi
    ROW_W=$(( ROW_W + S_WIDE[$name] )) fill=""
  done
}

# ── Let the segments in GONE back into their row, as far as LIMIT allows ──────
# One at a time, the most useful first: the lowest tier, leftmost within a tier, and a
# detail only beside its segment. So a row too long for them all goes without its highest
# tier, from the right, and not without a whole tier at once. It stops at the first that
# does not fit or, given a 2nd argument, goes on to any shorter one that does.
admit() {
  local name tier need
  measure "$1"
  for tier in 1 2 3; do
    for name in $1; do
      if [ -z "${GONE[$name]:-}" ] || [ "${S_DROP[$name]}" -ne "$tier" ]; then continue; fi
      if [ -z "${S_GLUE[$name]}" ]; then need=$(( ROW_W ? SEP_W : 0 ))
      elif [ -z "${GONE[${name%%.*}]:-}" ]; then need=1
      else continue; fi
      need=$(( ROW_W + need + S_WIDE[$name] ))
      if [ "$need" -le "$LIMIT" ]; then ROW_W=$need GONE[$name]=""
      elif [ -z "${2:-}" ]; then break 2; fi
    done
  done
  measure "$1"                                              # its fills can have more to push
}

# ── Fit a row to LIMIT by itself ───────────────────────────────────────────────
# All of it, or its essentials (tier 0, which never drop, so they can overflow) and the most
# useful of the rest. Where even the first of those is too long, a shorter one may do.
fit() {
  local name
  for name in $1; do GONE[$name]=""; done
  measure "$1"
  [ "$ROW_W" -gt "$LIMIT" ] || return 0
  for name in $1; do [ "${S_DROP[$name]:-0}" -eq 0 ] || GONE[$name]=1; done
  admit "$1"
  [ "$ROW_W" -gt 0 ] || admit "$1" any
}

# ── Draw a line as LINE, a row or several packed into one ─────────────────────
# One long segment can leave room for several short ones, so whatever still fits comes back
# first. What the line leaves over after that goes to its fills.
draw() {
  local name fills spare gap fill="" first=1
  admit "$1" any
  fills=$ROW_FILLS spare=$(( ROW_FILLS && ROW_W < LIMIT ? LIMIT - ROW_W : 0 ))
  LINE=""
  for name in $1; do
    [ -z "${GONE[$name]:-}" ] || continue
    if [ "$name" = fill ]; then fill=1; continue; fi
    if [ "$name" = + ]; then LINE+=" ${HSEP} " fill="" first=1; continue; fi
    if [ -n "$fill" ]; then
      # A row that opens with blanks starts with a reset, or Claude Code trims them
      gap=$(( spare / fills )) spare=$(( spare - spare / fills )) fills=$(( fills - 1 ))
      if [ -n "$first" ]; then LINE+=$RESET; else gap=$(( gap + SEP_W )); fi
      printf -v gap '%*s' "$gap" ''
      LINE+=$gap fill=""
    elif [ -n "$first" ]; then :
    elif [ -n "${S_GLUE[$name]}" ]; then LINE+=" "
    else LINE+=" ${SEP} "; fi
    LINE+=${S_TEXT[$name]} first=""
  done
}

# ── Draw ROWS as columns, side by side, the result as COL_OUT ──────────────────
# Each list becomes a column, a segment to a row with its details beside it, and every
# cell is padded to its column's widest, so that the separators line up. While they are
# too tall, the tallest column drops its last segment of the highest tier it has. While
# they are too wide, the widest row's details move to a row of their own under it, 2
# columns in, as long as that column may grow; then the highest tier drops, but only from
# a column's widest row, since dropping from any other gains nothing. Fails when the
# essentials alone do not fit.
emit_columns() {
  # The segments left, list after list; a detail's anchor is the segment it belongs to
  local -a s_text=() s_wide=() s_tier=() s_col=() s_anchor=() s_cell=()
  local -a col_w col_h from to        # a column's width and rows; its widest row's ends
  local -a cell=() cell_w below=()    # by column * 100 + row; anchors with details under them
  local n i r k wide total tall pick best top out gap name last=${#ROWS[@]}
  for (( n = 1; n <= last; n++ )); do
    for name in ${ROWS[n-1]}; do
      if [ -n "${S_GLUE[$name]}" ]; then s_anchor+=("${s_anchor[-1]}")
      else s_anchor+=("${#s_anchor[@]}"); fi
      s_text+=("${S_TEXT[$name]}") s_wide+=("${S_WIDE[$name]}") s_tier+=("${S_DROP[$name]}") s_col+=("$n")
    done
  done
  while :; do
    # Measure: a row starts at an anchor, or at the first of the details under one
    col_w=() col_h=() from=() to=() cell_w=() r=-1 wide=0
    for i in "${!s_text[@]}"; do
      n=${s_col[i]}
      if (( s_anchor[i] == i )); then
        r=$i wide=${s_wide[i]} col_h[n]=$(( col_h[n] + 1 ))
      elif (( s_anchor[i] == r && below[r] )); then
        r=$i wide=$(( s_wide[i] + 2 )) col_h[n]=$(( col_h[n] + 1 ))
      else
        wide=$(( wide + 1 + s_wide[i] ))
      fi
      k=$(( n * 100 + col_h[n] )); s_cell[i]=$k cell_w[k]=$wide
      if (( wide >= col_w[n] )); then col_w[n]=$wide from[n]=$r to[n]=$i; fi
    done
    total=-$SEP_W tall=0
    for (( n = 1; n <= last; n++ )); do
      (( col_h[n] )) || continue
      total=$(( total + col_w[n] + SEP_W ))
      if (( col_h[n] > tall )); then tall=${col_h[n]}; fi
    done
    (( tall > MAX_ROWS || total > LIMIT )) || break
    pick=-1 best=0
    if (( tall <= MAX_ROWS )); then    # too wide: details go under, in the widest column first
      for (( n = 1; n <= last; n++ )); do
        r=${from[n]:--1}
        if (( r >= 0 && to[n] > r && s_anchor[r] == r && col_h[n] < MAX_ROWS && col_w[n] > best )); then
          pick=$r best=${col_w[n]}
        fi
      done
      if (( pick >= 0 )); then below[pick]=1; continue; fi
    fi
    top=1                              # else drop: tier 0 never, and the highest first
    for i in "${!s_text[@]}"; do
      n=${s_col[i]}
      if (( tall > MAX_ROWS )); then (( s_anchor[i] == i && col_h[n] == tall )) || continue
      else (( i >= from[n] && i <= to[n] )) || continue; fi
      if (( s_tier[i] > top || (s_tier[i] == top && col_w[n] >= best) )); then
        pick=$i top=${s_tier[i]} best=${col_w[n]}
      fi
    done
    (( pick >= 0 )) || return 1
    for i in "${!s_text[@]}"; do       # an anchor takes its details with it
      if (( i == pick || s_anchor[i] == pick )); then unset "s_text[$i]"; fi
    done
  done
  for i in "${!s_text[@]}"; do
    k=${s_cell[i]}
    if [ -n "${cell[k]:-}" ]; then cell[k]+=" ${s_text[i]}"
    elif (( s_anchor[i] == i )); then cell[k]=${s_text[i]}
    else cell[k]="  ${s_text[i]}"; fi
  done
  COL_OUT=()
  for (( r = 1; r <= tall; r++ )); do
    # Claude Code trims each row, and a blank first cell with it, which would move the rest
    # left. A reset ahead of the blanks stops that (measured on 2.1.354).
    out=$RESET gap=""
    for (( n = 1; n <= last; n++ )); do
      (( col_h[n] )) || continue
      k=$(( n * 100 + r ))
      out+="${gap}${cell[k]:-}"
      printf -v gap '%*s %s ' $(( col_w[n] - ${cell_w[k]:-0} )) '' "$SEP"
    done
    COL_OUT+=("$out")
  done
}

# ── Claude Code's settings files, for line 3's compaction point ──────────────
# The payload says neither when Claude Code compacts nor whether it does, but its settings
# files do. They are listed here as Claude Code ranks them, the one that wins first: the
# managed settings (each drop-in over the ones before it, and all of them over the main
# file), the project's local file, its shared file, and the user's. The local file sits at
# the repository's root, or for a worktree at the main checkout's. jq reads them from disk
# and hands back three values, so nothing else in them reaches a command line or a variable.
# No file shows a flag (--settings, --autocompact) or a policy sent by a server or by MDM.
settings=() drop_ins=()
managed=/etc/claude-code
case $OSTYPE in darwin*) managed="/Library/Application Support/ClaudeCode" ;; esac
managed=${STATUSLINE_MANAGED_DIR-$managed}               # for tests
for f in "$managed"/managed-settings.d/*.json; do drop_ins=("$f" "${drop_ins[@]}"); done
project=${CLAUDE_PROJECT_DIR:-} root=${CLAUDE_PROJECT_DIR:-}
while [[ $root == /* && ! -e $root/.git ]]; do root=${root%/*}; done
if [ -f "$root/.git" ] && IFS= read -r f < "$root/.git" && [[ $f == "gitdir: "*/.git/worktrees/* ]]; then
  f=${f#gitdir: } f=${f%/.git/worktrees/*}
  [[ $f == /* ]] || f=$root/$f
  root=$f
fi
for f in "${drop_ins[@]}" "$managed/managed-settings.json" \
         "${root:-$project}/.claude/settings.local.json" "$project/.claude/settings.json" \
         "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json"; do
  [ -f "$f" ] && [ -r "$f" ] && settings+=(--rawfile "settings$(( 1000 + ${#settings[@]} ))" "$f")
done

# ── Parse all JSON fields in a single jq call ────────────────────────────────
# The variables it sets, declared because ShellCheck cannot see inside eval. A name
# missing here is flagged where it is used unguarded (SC2154); one nothing uses any
# more is flagged here (SC2034).
declare model_name model_id session_id prompt_id transcript cc_version session_name vim_mode \
        current_dir project_dir added_dirs wt_name wt_from repo_host repo_owner repo_name \
        effort thinking fast_mode agent_name out_style remote_sid \
        pr_num pr_state pr_kind pr_url used_pct ctx_tokens ctx_size ctx_new \
        cost_usd dur_ms api_ms lines_add lines_del \
        pc_observed pc_warm pc_ttl pc_hit pc_misses pc_rebuilds pc_miss_tok pc_miss_at \
        pc_causes pc_cause pc_detail pc_expires pc_recache \
        five_pct five_reset week_pct week_reset spend_pct spend_reset \
        ac_counts ac_on ac_saved ac_idle \
        cfg_level cfg_layout cfg_loki cfg_show cfg_probs
# NOTE: (x // "") would turn `false` into "" — jq's // treats false as absent,
# so fast_mode / prompt_cache.warm would read as unset exactly when they matter.
# Only null may collapse to "". v() takes x's first output and turns an error or
# no output into "" too, so one odd field cannot stop the fields after it. Control
# characters are stripped: this text is printed to the terminal.
# Cache-miss causes are Claude Code's 18 names, shortened; a name added later
# passes through unchanged. Of Claude Code's settings, a file that is not JSON is skipped.
eval "$(printf '%s' "$input" | jq -r --arg cfg "$cfg_text" "${settings[@]}" "$CFG_JQ"'
  def v(x): [try x catch null][0] | (if . == null then "" else . end) | tostring
            | gsub("[[:cntrl:]]"; "") | @sh;
  def cause: {ttl_expired_5m: "ttl-5m", ttl_expired_1h: "ttl-1h", tools_changed: "tools",
              system_prompt_changed: "system", model_changed: "model",
              fast_mode_changed: "fast", effort_changed: "effort",
              thinking_mode_changed: "thinking", thinking_display_changed: "thinking-display",
              cache_scope_or_ttl_changed: "scope/ttl", betas_changed: "betas",
              auto_mode_changed: "auto-mode", overage_changed: "overage",
              extra_body_changed: "extra-body", defer_loading_changed: "defer-loading",
              messages_rewritten: "rewritten", likely_server_side: "server-side"}[.] // .;
  # What changed, when the miss was tools or the system prompt: "tools +3/−1",
  # "system +1.2k chars"
  def tools: "tools +\(.tools_added)/−\(.tools_removed // 0)";
  def system: .system_char_delta | (if . > 0 then "+" elif . < 0 then "−" else "" end)
              + (if . < 0 then 0 - . else . end | if . >= 1000 then "\(. / 100 | round / 10)k"
                 else tostring end) | "system \(.) chars";
  # A setting, from the first file that has it. A model is looked up by its canonical name,
  # without a provider, a date or [1m] around it, as Claude Code does.
  ($ARGS.named | [to_entries | sort_by(.key)[] | select(.key | startswith("settings"))
                  | .value | fromjson? | objects]) as $files
  | def setting(f): [$files[] | f | values][0];
    def canon: [match("claude-[a-z]+-[0-9]+(-[0-9]{1,2})?(?![0-9])").string][0] // .;
  "model_name="    + v(.model.display_name),
  "model_id="      + v(.model.id),
  "session_id="    + v(.session_id),
  "prompt_id="     + v(.prompt_id),
  "transcript="    + v(.transcript_path),
  "cc_version="    + v(.version),
  "session_name="  + v(.session_name),
  "vim_mode="      + v(.vim.mode),
  "current_dir="   + v(.workspace.current_dir // .cwd),
  "project_dir="   + v(.workspace.project_dir),
  "added_dirs="    + v(.workspace.added_dirs | arrays | length),
  "wt_name="       + v(.worktree.name // .workspace.git_worktree),
  "wt_from="       + v(.worktree.original_branch),
  "repo_owner="    + v(.workspace.repo.owner),
  "repo_host="     + v(.workspace.repo.host),
  "repo_name="     + v(.workspace.repo.name),
  "effort="        + v(.effort.level),
  "thinking="      + v(.thinking.enabled),
  "fast_mode="     + v(.fast_mode),
  "agent_name="    + v(.agent.name),
  "out_style="     + v(.output_style.name),
  "remote_sid="    + v(.remote.session_id),
  "pr_num="        + v(.pr.number),
  "pr_state="      + v(.pr.review_state),
  "pr_kind="       + v(.pr.kind),
  "pr_url="        + v(.pr.url),
  "used_pct="      + v(.context_window.used_percentage),
  "ctx_tokens="    + v(.context_window.total_input_tokens),
  "ctx_size="      + v(.context_window.context_window_size),
  "ctx_new="       + v(.context_window.current_usage | .input_tokens + .cache_creation_input_tokens),
  "cost_usd="      + v(.cost.total_cost_usd),
  "dur_ms="        + v(.cost.total_duration_ms),
  "api_ms="        + v(.cost.total_api_duration_ms),
  "lines_add="     + v(.cost.total_lines_added),
  "lines_del="     + v(.cost.total_lines_removed),
  "pc_observed="   + v(.prompt_cache.caching_observed),
  "pc_warm="       + v(.prompt_cache.warm),
  "pc_ttl="        + v(.prompt_cache.ttl),
  "pc_hit="        + v(.prompt_cache.hit_ratio),
  "pc_misses="     + v(.prompt_cache.misses),
  "pc_rebuilds="   + v(.prompt_cache.expected_rebuilds),
  "pc_miss_tok="   + v(.prompt_cache.miss_recache_tokens),
  "pc_miss_at="    + v(.prompt_cache.last_miss_at),
  "pc_causes="     + v(.prompt_cache.miss_causes | to_entries | sort_by(-.value, .key)
                       | map("\(.key | cause) \(.value)") | join(", ")),
  "pc_cause="      + v(.prompt_cache.last_miss_cause as $l | $l.causes | map(
                       if . == "tools_changed" and $l.tools_added != null then $l | tools
                       elif . == "system_prompt_changed" and $l.system_char_delta != null
                       then $l | system else cause end) | join(", ")),
  "pc_detail="     + v(.prompt_cache.last_miss_cause
                       | [(select(.tools_added != null) | tools),
                          (select(.system_char_delta != null) | system)] | join(", ")),
  "pc_expires="    + v(.prompt_cache.expires_at),
  "pc_recache="    + v(.prompt_cache.recache_tokens_if_cold),
  "five_pct="      + v(.rate_limits.five_hour.used_percentage),
  "five_reset="    + v(.rate_limits.five_hour.resets_at),
  "week_pct="      + v(.rate_limits.seven_day.used_percentage),
  "week_reset="    + v(.rate_limits.seven_day.resets_at),
  "spend_pct="     + v(.rate_limits.spend_limit.used_percentage),
  "spend_reset="   + v(.rate_limits.spend_limit.resets_at),
  # ac_counts: whether used_percentage counts against the auto-compact window, as it has
  # since 2.1.336
  "ac_counts="     + v(.version | [split(".")[] | tonumber] >= [2, 1, 336]),
  "ac_on="         + v(setting(.autoCompactEnabled)),
  "ac_idle="       + v(setting(.idleCompaction)),
  "ac_saved="      + v((.model.id | canon) as $m
                       | setting((.modelSettings | objects | to_entries[]
                                  | select(.key | canon == $m) | .value | objects
                                  | .autoCompactWindow), .autoCompactWindow) | numbers),
  cfgvars
' 2>/dev/null)"
cfg_load
SEP="${DIM}${SEPARATOR}${RESET}"
text_width "$SEPARATOR"; SEP_W=$(( TEXT_W + 2 ))
now=${STATUSLINE_NOW:-$EPOCHSECONDS}       # STATUSLINE_NOW (epoch seconds): a fixed clock, for tests
[[ $now =~ ^[0-9]+$ ]] || now=$EPOCHSECONDS

# A file's birth or modification time in epoch seconds, by one stat process: GNU
# stat's -c on Linux; on macOS and the BSDs, the system's own stat by its path. Not
# one after the other: GNU stat takes BSD's -f for its file-system mode, and prints
# from that even as it fails, and a GNU stat may come first on a Mac's PATH.
file_time() {   # <birth|mtime> <file>
  local gnu=W bsd=B
  if [ "$1" = mtime ]; then gnu=Y bsd=m; fi
  case $OSTYPE in
    darwin* | *bsd*) /usr/bin/stat -f "%$bsd" "$2" 2> /dev/null ;;
    *)               stat -c "%$gnu" "$2" 2> /dev/null ;;
  esac
}

# Session start: the transcript's birth time. No transcript yet means a new session; a
# filesystem that records no birth time gets a week back. STATUSLINE_SESSION_START
# overrides it, for tests. Line 2's link and line 4's session sum reach back to it.
born=${STATUSLINE_SESSION_START:-}
if [[ ! $born =~ ^[1-9][0-9]*$ ]]; then
  if [ -n "$transcript" ] && [ -e "$transcript" ]; then
    born=$(file_time birth "$transcript")
    [[ $born =~ ^[1-9][0-9]*$ ]] || born=$(( now - 604800 ))
  else
    born=$(( now - 60 ))
  fi
fi
span=$(( now - born + 60 ))

# Loki, which line 4 sums: the config's "loki", which STATUSLINE_LOKI_URL overrides (set
# empty, it turns Loki off). Reached through a Grafana datasource proxy, it also gives
# line 2's session ID a link into that Grafana.
grafana_url="" grafana_ds=""
case $LOKI_URL in
  */api/datasources/proxy/uid/*/*)
    grafana_url=${LOKI_URL%%/api/datasources/proxy/uid/*}
    grafana_ds=${LOKI_URL#*/api/datasources/proxy/uid/}; grafana_ds=${grafana_ds%%/*} ;;
esac
[[ $grafana_ds =~ ^[A-Za-z0-9_-]+$ ]] || grafana_url=""

# ══ LINE 1: where ═════════════════════════════════════════════════════════

# Working directory: where Claude's shell is now (it follows cd), with ~ for $HOME.
# Inside the project the project's name is bold; outside it, the project follows in
# parentheses. Git, below, reads the same directory.
tilde_path() {   # <var> <path>: the path with ~ for $HOME
  if [ -n "${HOME:-}" ] && [ "$HOME" != / ]; then
    case $2 in
      "$HOME")   printf -v "$1" '%s' '~'; return ;;
      "$HOME"/*) printf -v "$1" '~%s' "${2#"$HOME"}"; return ;;
    esac
  fi
  printf -v "$1" '%s' "$2"
}
declare where_t                  # set by tilde_path, which ShellCheck cannot follow
project_basename=${project_dir##*/}
[ -z "$project_basename" ] && project_basename=${current_dir##*/}
where_dir=${current_dir:-$project_dir}
if [ -n "$where_dir" ]; then
  in_project=""
  if [ -n "$project_dir" ] && { [ "$where_dir" = "$project_dir" ] || [[ $where_dir == "$project_dir"/* ]]; }; then
    in_project=1
    tilde_path where_t "$project_dir"; where_name=$project_basename; where_rest=${where_dir#"$project_dir"}
  else
    tilde_path where_t "$where_dir"; where_name=${where_dir##*/}; where_rest=""
  fi
  if [ "$where_t" = '~' ]; then where_head=""; where_name='~'
  else where_head=${where_t%"$where_name"}; fi
  seg 1 0 dir "${where_t}${where_rest}" \
    "${DIM}${where_head}${RESET}${BOLD}${FG_BRIGHT_WHITE}${where_name}${RESET}${where_rest}"
  if [ -z "$in_project" ] && [ -n "$project_dir" ]; then
    seg 1 2 dir.project "(project ${project_basename})" "${DIM}(project ${project_basename})${RESET}" glue
  fi
fi

# Directories added with /add-dir: Claude reads and edits there too
if [ "${added_dirs:-0}" -gt 0 ] 2>/dev/null; then
  dirs_label="+${added_dirs} dir"; [ "$added_dirs" -gt 1 ] && dirs_label="${dirs_label}s"
  seg 1 2 dir.added "$dirs_label" "${FG_CYAN}${dirs_label}${RESET}" glue
fi

# Repository: host/owner/name as Claude Code reads it from the remote, so GitHub and
# GitLab look alike (github.com/owner/name, gitlab.example.org/group/name). Shown
# even when the name repeats the directory's, since the host and owner are news. A
# host that is a domain (not an ssh alias) also gives a link to the web page.
if [ -n "$repo_name" ]; then
  repo_path="${repo_owner:+$repo_owner/}${repo_name}"
  repo_label="${repo_host:+$repo_host/}${repo_path}"
  repo_ren="${DIM}${repo_label}${RESET}"
  if [[ $repo_host =~ ^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$ && $repo_path =~ ^[A-Za-z0-9._/-]+$ ]]; then
    repo_ren="${ESC}]8;;https://${repo_host}/${repo_path}${BEL}${repo_ren}${ESC}]8;;${BEL}"
  fi
  seg 1 2 repo "$repo_label" "$repo_ren"
fi

# Git branch + dirty + ahead/behind — one `git status` instead of five commands
if [ -n "$current_dir" ] && command -v git >/dev/null 2>&1; then
  if gitout=$(git -C "$current_dir" status --porcelain=v2 --branch --untracked-files=no 2>/dev/null); then
    branch=""; goid=""; ahead=0; behind=0; dirty=""
    while IFS= read -r gline; do
      case "$gline" in
        "# branch.head "*) branch=${gline#\# branch.head } ;;
        "# branch.oid "*)  goid=${gline#\# branch.oid } ;;
        "# branch.ab "*)   gab=${gline#\# branch.ab }
                           ahead=${gab%% *}; ahead=${ahead#+}
                           behind=${gab##* }; behind=${behind#-} ;;
        "#"*) ;;
        ?*) dirty="*" ;;
      esac
    done <<< "$gitout"
    [ "$branch" = "(detached)" ] && branch="${goid:0:7}"
    if [ -n "$branch" ]; then
      ab_vis=""
      [ "${ahead:-0}" -gt 0 ] 2>/dev/null && ab_vis="${ab_vis} ↑${ahead}"
      [ "${behind:-0}" -gt 0 ] 2>/dev/null && ab_vis="${ab_vis} ↓${behind}"
      seg 1 0 git "⎇ ${branch}${dirty}${ab_vis}" \
        "${FG_MAGENTA}${BOLD}⎇ ${branch}${dirty}${RESET}${FG_YELLOW}${ab_vis}${RESET}"
    fi
  fi
fi

# Worktree marker (--worktree sessions or any linked git worktree); a --worktree
# session also names the branch it was made from
if [ -n "$wt_name" ]; then
  wt_label="wt:${wt_name}${wt_from:+ ⇐ ${wt_from}}"
  seg 1 1 worktree "$wt_label" "${DIM}${wt_label}${RESET}"
fi

# Open PR (GitHub) or MR (GitLab), colored by review state, linked when possible
if [ -n "$pr_num" ]; then
  if [ "$pr_kind" = "mr" ]; then pr_sym="MR !"; else pr_sym="PR #"; fi
  case "$pr_state" in
    approved)          pr_color="$FG_GREEN";  pr_suffix=" approved" ;;
    changes_requested) pr_color="$FG_RED";    pr_suffix=" changes" ;;
    pending)           pr_color="$FG_YELLOW"; pr_suffix=" pending" ;;
    draft)             pr_color="$DIM";       pr_suffix=" draft" ;;
    *)                 pr_color="$FG_CYAN";   pr_suffix="" ;;
  esac
  pr_label="${pr_sym}${pr_num}${pr_suffix}"
  if [ -n "$pr_url" ]; then
    # OSC-8 hyperlink, BEL-terminated
    seg 1 1 pr "$pr_label" "${ESC}]8;;${pr_url}${BEL}${pr_color}${pr_label}${RESET}${ESC}]8;;${BEL}"
  else
    seg 1 1 pr "$pr_label" "${pr_color}${pr_label}${RESET}"
  fi
fi

# ══ LINE 2: session ═══════════════════════════════════════════════════════

# Session name (if set via --name or /rename)
[ -n "$session_name" ] && \
  seg 2 1 name "$session_name" "${BOLD}${FG_CYAN}${session_name}${RESET}"

# Session ID: the first 8 characters of the ID that the transcript's file name and Loki's
# session_id label use, enough to tell sessions apart, though claude --resume takes only the
# whole ID. With Loki behind Grafana's datasource proxy it is a link to Grafana Explore,
# showing this session's events from its start.
if [[ $session_id =~ ^[0-9a-f-]{8,}$ ]]; then
  sid_ren="${DIM}id:${RESET}${FG_CYAN}${session_id:0:8}${RESET}"
  if [ -n "$grafana_url" ]; then
    explore="${grafana_url}/explore?schemaVersion=1&orgId=1&panes=%7B%22sl%22%3A%7B%22datasource%22%3A%22${grafana_ds}%22%2C%22queries%22%3A%5B%7B%22refId%22%3A%22A%22%2C%22expr%22%3A%22%7Bservice_name%3D%5C%22claude-code%5C%22%7D%20%7C%20session_id%3D%5C%22${session_id}%5C%22%22%2C%22queryType%22%3A%22range%22%2C%22editorMode%22%3A%22code%22%2C%22datasource%22%3A%7B%22type%22%3A%22loki%22%2C%22uid%22%3A%22${grafana_ds}%22%7D%7D%5D%2C%22range%22%3A%7B%22from%22%3A%22${born}000%22%2C%22to%22%3A%22now%22%7D%7D%7D"
    sid_ren="${ESC}]8;;${explore}${BEL}${sid_ren}${ESC}]8;;${BEL}"
  fi
  seg 2 2 id "id:${session_id:0:8}" "$sid_ren"
fi

# Vim mode (if active). settings.json sets hideVimModeIndicator so this is the
# only place it is drawn.
if [ -n "$vim_mode" ]; then
  case "$vim_mode" in
    INSERT) vim_color="${BG_GREEN}${ESC}[30m" ;;
    NORMAL) vim_color="${BG_YELLOW}${ESC}[30m" ;;
    *)      vim_color="${BG_RED}${ESC}[30m" ;;
  esac
  seg 2 0 vim " ${vim_mode} " "${vim_color} ${vim_mode} ${RESET}"
fi

# Model · effort · fast mode · thinking
if [ -n "$model_name" ]; then
  model_vis="$model_name"
  model_ren="${FG_BLUE}${model_name}${RESET}"
  if [ -n "$effort" ]; then
    case "$effort" in
      max)        effort_color="$FG_RED" ;;
      xhigh)      effort_color="$FG_YELLOW" ;;
      high)       effort_color="$FG_WHITE" ;;
      medium|low) effort_color="$FG_GREEN" ;;
      *)          effort_color="$FG_WHITE" ;;
    esac
    model_vis="${model_vis} · effort:${effort}"
    model_ren="${model_ren} ${DOT} ${effort_color}effort:${effort}${RESET}"
  fi
  if [ "$fast_mode" = "true" ]; then
    model_vis="${model_vis} · ⚡fast"
    model_ren="${model_ren} ${DOT} ${FG_YELLOW}⚡fast${RESET}"
  fi
  if [ "$thinking" = "true" ]; then
    model_vis="${model_vis} · 🧠"
    model_ren="${model_ren} ${DOT} 🧠"
  fi
  seg 2 0 model "$model_vis" "$model_ren"
fi

# Agent name (when running with --agent)
[ -n "$agent_name" ] && seg 2 0 agent "agent:${agent_name}" "${FG_CYAN}agent:${agent_name}${RESET}"

# Remote control active
[ -n "$remote_sid" ] && seg 2 1 remote "remote" "${FG_MAGENTA}remote${RESET}"

# Output style (only when non-default)
[ -n "$out_style" ] && [ "$out_style" != "default" ] && \
  seg 2 2 style "style:${out_style}" "${DIM}style:${out_style}${RESET}"

# Claude Code version
[ -n "$cc_version" ] && seg 2 1 version "v${cc_version}" "${DIM}v${cc_version}${RESET}"

# ══ LINE 3: this session ══════════════════════════════════════════════════

# Auto-compaction: on or off, the window it goes by, and the point where it comes, which is
# 33,000 tokens short of that window (what /context calls the autocompact buffer: the same
# at 100k, 200k, 400k and 1M on 2.1.358, and compactions while working came at 368k to 377k
# of 400k). The payload has none of these. The window is the first of these sizes that
# agrees with used_percentage: the one CLAUDE_CODE_AUTO_COMPACT_WINDOW sets, the one saved
# in the settings, the 400k that Claude Code picks by itself for a 1M model, the whole
# window. If none agrees (a size given with --autocompact, say), it stays unknown.
truthy() { [[ ${1,,} =~ ^(1|true|yes|on)$ ]]; }
ac_off=""
if [ "$ac_on" = false ] || truthy "${DISABLE_AUTO_COMPACT:-}" || truthy "${DISABLE_COMPACT:-}"; then
  ac_off=1
fi
win="" compact_at=""
find_window() {   # <used %, a whole number> → win and compact_at, empty when unknown
  local pct=$1 size=${CLAUDE_CODE_AUTO_COMPACT_WINDOW:-} trigger lo hi i w sizes
  [[ $ac_counts == true && $pct =~ ^[1-9][0-9]*$ && $ctx_tokens =~ ^[1-9][0-9]*$ &&
     $ctx_size =~ ^[1-9][0-9]*$ ]] || return 0
  case $size in *[kK]) size=${size%?}000 ;; *[mM]) size=${size%?}000000 ;; esac
  sizes=("$size" "$ac_saved" 400000 "$ctx_size")
  # The sizes that round to this %: over lo, up to hi
  lo=$(( ctx_tokens * 200 / (2 * pct + 1) )) hi=$(( ctx_tokens * 200 / (2 * pct - 1) ))
  for i in "${!sizes[@]}"; do
    w=${sizes[i]}
    [[ $w =~ ^[1-9][0-9]{0,9}$ ]] || continue
    (( w >= 100000 )) || w=100000                        # as Claude Code takes a smaller one
    (( w <= ctx_size )) || w=$ctx_size
    if (( w > lo && w <= hi )); then win=$w; break; fi
  done
  [ -n "$win" ] || return 0
  # With no window set, models before 4.6, and 4.6 with 1M, run to their limit instead
  if (( i > 1 && win == ctx_size )); then
    [[ $model_id =~ claude-(3|[a-z]+-4([^-]|-[0-5]|$)) ]] && return 0
    [[ $model_id =~ claude-[a-z]+-4-6 ]] && (( ctx_size > 200000 )) && return 0
  fi
  (( compact_at = win - 33000 ))
  trigger=${CLAUDE_AUTOCOMPACT_PCT_OVERRIDE:-}           # % of the window, to compact sooner
  if [[ $trigger =~ ^[1-9][0-9]?$ ]] && (( win * trigger / 100 < compact_at )); then
    (( compact_at = win * trigger / 100 ))
  fi
  (( compact_at > 0 )) || compact_at=""
}

# Context window: bar and % of the auto-compact window, tokens / that window, where Claude
# Code compacts, share of the whole window, growth. Since 2.1.336 used_percentage counts
# total_input_tokens (input + cache writes + cache reads of the last request) against the
# auto-compact window, as /context does, so the bar turns red before Claude Code compacts:
# 29k before on a 400k window, 75k on 700k. (A window under 213k compacts first, on yellow.)
# It is a whole number; the token count beside it is exact. The share of the whole window
# is a redundant tier-3 detail, the first to drop, and left out where the two agree
# (a window that compacts at full size). No 200k marker: Claude 4.6 and later price
# the whole 1M window at the standard rate.
declare win_h full_h             # set by window_label, which ShellCheck cannot follow
if [ -n "$used_pct" ]; then
  bar=$(progress_bar "$used_pct")
  color=$(color_by_pct "$used_pct")
  printf -v pct_str '%.0f' "$used_pct" 2>/dev/null || pct_str=$used_pct
  ctx_vis="ctx $(printf '%*s' 10 '') ${pct_str}%"
  ctx_ren="${DIM}ctx${RESET} ${bar} ${color}${pct_str}%${RESET}"
  if [ "${ctx_tokens:-0}" -gt 0 ] 2>/dev/null; then
    tok_h=$(humanize_tokens "$ctx_tokens")
    ctx_vis="${ctx_vis} ${tok_h}"
    ctx_ren="${ctx_ren} ${color}${tok_h}${RESET}"
  fi
  [ -n "$ac_off" ] || find_window "$pct_str"
  if [[ $ctx_size =~ ^[1-9][0-9]*$ ]]; then
    window_label full_h "$ctx_size"
    window_label win_h "${win:-$ctx_size}"
    ctx_vis="${ctx_vis} / ${win_h}"
    ctx_ren="${ctx_ren}${DIM} / ${win_h}${RESET}"
  fi
  seg 3 0 context "$ctx_vis" "$ctx_ren"
  # A resumed session counts against the whole window until its first reply, which is also
  # when prompt_cache appears, so its compaction point waits for that. It hardly ever
  # changes, so on a narrow line it drops with the extras, ahead of the cost and the cache.
  if [ -n "$ac_off" ]; then
    seg 3 1 context.compact "· auto-compact off" "${DOT} ${DIM}auto-compact off${RESET}" glue 2
  elif [ -n "$compact_at" ] && [ -n "$pc_observed" ]; then
    at_h=$(humanize_tokens "$compact_at")
    seg 3 1 context.compact "· compacts ~${at_h}" "${DOT} ${DIM}compacts${RESET} ~${at_h}" glue 2
  fi
  if [ "${ctx_tokens:-0}" -gt 0 ] 2>/dev/null && [ "${ctx_size:-0}" -gt 0 ] 2>/dev/null; then
    full_pct=$(( (ctx_tokens * 100 + ctx_size / 2) / ctx_size ))   # rounded, like used_percentage
    [ "$full_pct" != "$pct_str" ] &&
      seg 3 3 context.share "(${full_pct}% of ${full_h})" "${DIM}(${full_pct}% of ${full_h})${RESET}" glue
  fi
  # Growth: what the last request added, the tokens it sent uncached or wrote to the
  # cache. A tool result that bloats the context shows here first. After a cache miss
  # or a compaction it is the whole context, which the cache segment explains.
  if [ "${ctx_new:-0}" -gt 0 ] 2>/dev/null; then
    new_h=$(humanize_tokens "$ctx_new")
    seg 3 2 context.growth "+${new_h}" "${DIM}+${new_h}${RESET}" glue
  fi
fi

# Session cost + burn rate (Claude Code's own per-model-priced figure)
if [ -n "$cost_usd" ]; then
  cost_str=$(awk -v c="$cost_usd" 'BEGIN { if (c < 1) printf "$%.3f", c; else printf "$%.2f", c }')
  cost_vis="$cost_str"; cost_ren="${BOLD}${FG_WHITE}${cost_str}${RESET}"
  # Burn rate only once the session is >5 min old (avoids silly extrapolation)
  if [ -n "$dur_ms" ] && awk -v d="$dur_ms" 'BEGIN { exit !(d >= 300000) }'; then
    burn=$(awk -v c="$cost_usd" -v d="$dur_ms" 'BEGIN { printf "$%.2f/h", c / (d / 3600000) }')
    cost_vis="${cost_vis} · ${burn}"
    cost_ren="${cost_ren} ${DOT} ${FG_YELLOW}${burn}${RESET}"
  fi
  # Tier 1 beside a subscription's limits; with none (API billing), the cost is what counts
  cost_tier=1; [ -z "${five_pct}${week_pct}${spend_pct}" ] && cost_tier=0
  seg 3 "$cost_tier" cost "$cost_vis" "$cost_ren"
fi

# Prompt cache health: session hit ratio, TTL, and a loud warning when cold.
# A cold prefix re-bills the whole context at write price on the next request.
# Its history follows as a glued detail: misses by cause, the tokens they made
# Claude Code write again, when the last one was (and what changed, when tools or
# the system prompt did), then expected rebuilds — compaction and tool-result
# clearing — which are not misses.
pc_shown=""
idle_min=${CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS:-}        # the context that idle compaction needs
[[ $idle_min =~ ^[1-9][0-9]{0,9}$ ]] || idle_min=200000
(( idle_min >= 100000 )) || idle_min=100000
if [ "$pc_observed" = "true" ]; then
  if [ "$pc_warm" = "false" ]; then
    # Cold because the TTL ran out (expires_at in the past) or because the last
    # response carried no cache tokens (expires_at null). last_miss_cause is about
    # the previous miss, so it only explains the second case.
    if [ -n "$pc_expires" ] && [ "$pc_expires" -le "$now" ] 2>/dev/null; then cause="expired"
    elif [ -n "$pc_cause" ]; then cause=$pc_cause; pc_detail=""   # shown here, not again below
    else cause="no cache tokens"; fi
    pc_vis="cache COLD (${cause})"; pc_ren="${BOLD}${FG_RED}cache COLD${RESET} ${DIM}(${cause})${RESET}"
    # What it costs: the next turn re-caches this many tokens
    if [ -n "$pc_recache" ] && [ "$pc_recache" -gt 0 ] 2>/dev/null; then
      rc_h=$(humanize_tokens "$pc_recache")
      pc_vis="${pc_vis} re-caches ${rc_h}"; pc_ren="${pc_ren} ${FG_YELLOW}re-caches ${rc_h}${RESET}"
    fi
    seg 3 0 cache "$pc_vis" "$pc_ren"; pc_shown=1
  elif [ -n "$pc_hit" ]; then
    hit_pct=$(awk -v h="$pc_hit" 'BEGIN { printf "%.0f", h * 100 }')
    hcolor=$(color_by_pct_inv "$hit_pct")
    pc_vis="cache ${hit_pct}%"; pc_ren="${DIM}cache${RESET} ${hcolor}${hit_pct}%${RESET}"
    # Under 10 minutes of TTL left, the countdown matters more than the TTL label. A long
    # conversation left alone is compacted first, about 5 minutes before a 1-hour TTL runs
    # out (31 times, 54 to 56 minutes after the last request), so it counts down to that.
    warn="" warn_of="cold in"
    if [ -n "$pc_expires" ]; then
      left=$(( pc_expires - now ))
      if [ "$pc_ttl" = 1h ] && [ "$left" -gt 300 ] && [ "$left" -lt 900 ] &&
         [ "$ac_counts" = true ] && [ -z "$ac_off" ] && [ "$ac_idle" != false ] &&
         [ "${ctx_tokens:-0}" -ge "$idle_min" ] 2>/dev/null; then
        warn=$(humanize_until $(( pc_expires - 300 ))) warn_of="compacts in"
      elif [ "$left" -gt 0 ] && [ "$left" -lt 600 ]; then
        warn=$(humanize_until "$pc_expires")
      fi
    fi
    if [ -n "$warn" ]; then
      if [ -n "$pc_recache" ] && [ "$pc_recache" -gt 0 ] 2>/dev/null; then
        warn="${warn} ($(humanize_tokens "$pc_recache"))"     # what going cold would re-cache
      fi
      pc_vis="${pc_vis} ${warn_of} ${warn}"; pc_ren="${pc_ren} ${FG_YELLOW}${warn_of} ${warn}${RESET}"
    elif [ -n "$pc_ttl" ]; then
      pc_vis="${pc_vis} ${pc_ttl}"; pc_ren="${pc_ren} ${DIM}${pc_ttl}${RESET}"
    fi
    seg 3 1 cache "$pc_vis" "$pc_ren"; pc_shown=1
  fi
fi
if [ -n "$pc_shown" ]; then
  hist_vis=""; hist_ren=""
  if [ "${pc_misses:-0}" -gt 0 ] 2>/dev/null; then
    word="misses"; [ "$pc_misses" -eq 1 ] && word="miss"
    hist_vis="· ${pc_misses} ${word}"; hist_ren="${DOT} ${FG_YELLOW}${pc_misses} ${word}${RESET}"
    if [ -n "$pc_causes" ]; then
      hist_vis="${hist_vis} (${pc_causes})"; hist_ren="${hist_ren} ${DIM}(${pc_causes})${RESET}"
    fi
    if [ "${pc_miss_tok:-0}" -gt 0 ] 2>/dev/null; then
      mt_h=$(humanize_tokens "$pc_miss_tok")
      hist_vis="${hist_vis} re-cached ${mt_h}"; hist_ren="${hist_ren} ${FG_YELLOW}re-cached ${mt_h}${RESET}"
    fi
    if [ "${pc_miss_at:-0}" -gt 0 ] 2>/dev/null; then
      ago="last $(humanize_ago "$pc_miss_at") ago${pc_detail:+ (${pc_detail})}"
      hist_vis="${hist_vis}, ${ago}"; hist_ren="${hist_ren}${DIM}, ${ago}${RESET}"
    fi
  fi
  if [ "${pc_rebuilds:-0}" -gt 0 ] 2>/dev/null; then
    word="rebuilds"; [ "$pc_rebuilds" -eq 1 ] && word="rebuild"
    hist_vis="${hist_vis:+${hist_vis} }· ${pc_rebuilds} ${word}"
    hist_ren="${hist_ren:+${hist_ren} }${DOT} ${DIM}${pc_rebuilds} ${word}${RESET}"
  fi
  [ -n "$hist_vis" ] && seg 3 2 cache.history "$hist_vis" "$hist_ren" glue
fi

# Lines added/removed this session
if [ "${lines_add:-0}" != "0" ] || [ "${lines_del:-0}" != "0" ]; then
  seg 3 2 diff "+${lines_add:-0}/-${lines_del:-0}" \
    "${FG_GREEN}+${lines_add:-0}${RESET}${DIM}/${RESET}${FG_RED}-${lines_del:-0}${RESET}"
fi

# Session duration + share of wall time spent waiting on the API
if [ -n "$dur_ms" ] && [ "$dur_ms" != "0" ]; then
  dur_str=$(humanize_ms "$dur_ms")
  dur_vis="⏱ ${dur_str}"; dur_ren="${FG_CYAN}⏱ ${dur_str}${RESET}"
  if [ -n "$api_ms" ] && [ "$api_ms" != "0" ]; then
    api_pct=$(awk -v a="$api_ms" -v d="$dur_ms" 'BEGIN { printf "%.0f", a * 100 / d }')
    dur_vis="${dur_vis} (api ${api_pct}%)"; dur_ren="${dur_ren} ${DIM}(api ${api_pct}%)${RESET}"
  fi
  seg 3 2 duration "$dur_vis" "$dur_ren"
fi

# ══ LINE 4: across sessions — cost from Loki, rate limits ═════════════════
# The api_request events Claude Code exports carry its own per-request cost, so
# they add up to what line 3 shows for this session, and they include headless
# (claude -p) runs. One request returns labelled sums: this prompt (by query
# source, plus its request count), the last hour, this 5-hour limit window, today
# since local midnight (by query source), this 7-day limit window and this session
# (since a boundary kept on disk, see below), plus the last hour's API errors by
# status code. The session sum is a self-check: staying below line 3's cost for 20 s
# means events are not arriving (collector down, or this session not exporting), so
# every sum is only a floor; the grace period covers Claude Code's 5-second export
# batches. A failure never shows as $0: unreachable, a query error, and falling
# behind each say so.
#
# Query sources group as on the Grafana dashboard, with sdk split out:
# repl_main_thread… → main, sdk → headless (claude -p), agent:… and hook_agent →
# agents, anything else (prompt suggestions, away and agent summaries, compaction,
# titles) → aux. Subagent requests carry their parent's prompt_id, so a prompt's
# sum includes its agents.
LOKI_REQ='{service_name="claude-code"} | event_name="api_request"'
LOKI_ERR='{service_name="claude-code"} | event_name="api_error"'
loki_sum() {     # <label> <extra filter> <range in seconds> [label to split by] [offset in s]
  printf 'label_replace(sum%s(sum_over_time(%s%s | unwrap cost_usd [%ss]%s)), "w", "%s", "", "")' \
    "${4:+ by ($4) }" "$LOKI_REQ" "$2" "$3" "${5:+ offset ${5}s}" "$1"
}
loki_count() {   # <label> <selector and filters> <range in seconds> [label to split by]
  printf 'label_replace(sum%s(count_over_time(%s [%ss])), "w", "%s", "", "")' \
    "${4:+ by ($4) }" "$2" "$3" "$1"
}
# Turns the response into "l_<label>=<sum>" lines, "l_<label>_<group>=<sum>" for the
# split sums, and "err_codes=429×2 529×1"; "error=" when the query failed.
# shellcheck disable=SC2016  # the $r and \(…) are jq's, not the shell's
LOKI_JQ='
  def group: if test("^sdk") then "headless" elif test("^repl_main_thread") then "main"
             elif test("^(agent:|hook_agent)") then "agents" else "aux" end;
  if .status != "success" then "error=" else
    [.data.result[] | {w: .metric.w, s: (.metric.query_source // ""),
                       code: (.metric.status_code // "?"), v: (.value[1] | tonumber)}] as $r
    | ($r | group_by(.w)[] | "l_\(.[0].w)=\(map(.v) | add)"),
      ($r | map(select(.w == "today" or .w == "prompt") | .g = (.s | group))
          | group_by([.w, .g])[] | "l_\(.[0].w)_\(.[0].g)=\(map(.v) | add)"),
      ($r | map(select(.w == "err")) | sort_by(-.v) | map("\(.code)×\(.v)") | join(" ")
          | select(. != "") | "err_codes=\(.)")
  end'
window_range() {   # <reset epoch> <window seconds>: seconds since the window opened
  local r=$(( now - ($1 - $2) ))
  [ "$r" -ge 1 ] || r=1
  printf '%s' "$r"
}
printf -v tz '%(%z)T' "$now"                # "+0200": local midnight without forking date
since_midnight=$(( (now + (10#${tz:1:2} * 3600 + 10#${tz:3:2} * 60) * ${tz:0:1}1) % 86400 ))
l_today=0 l_h1=0 l_w5h="" l_w7d="" l_session="" l_prompt="" l_prompt_n=0 l_err=0
l_today_headless=0 l_today_agents=0 l_today_aux=0 l_prompt_agents=0 l_prompt_aux=0
err_codes="" loki_err="" behind="" w7d_fresh=""
# Each sum is asked for only when the config shows what it feeds, and none without a URL.
want() { [ -n "$LOKI_URL" ] && shown "$1"; }
q_parts=()
want today && q_parts+=("$(loki_sum today '' $(( since_midnight > 0 ? since_midnight : 1 )) query_source)")
want hour && q_parts+=("$(loki_sum h1 '' 3600)")
if want 5h.spend && [ -n "$five_reset" ] && [ "$five_reset" -gt "$now" ] 2>/dev/null; then
  l_w5h=0
  q_parts+=("$(loki_sum w5h '' "$(window_range "$five_reset" 18000)")")
fi
# A sum's cost grows with its range: about 8 ms for an hour, 15 for a day, 40 for a
# week. So the 7-day sum is reused for a minute, by every session, until its window
# resets; the rest stay live.
w7d_file="${XDG_RUNTIME_DIR:-/tmp}/claude-statusline-w7d"
if want 7d.spend && [ -n "$week_reset" ] && [ "$week_reset" -gt "$now" ] 2>/dev/null; then
  c_reset="" c_at="" c_val=""
  [ -f "$w7d_file" ] && read -r c_reset c_at c_val < "$w7d_file"
  if [ "$c_reset" = "$week_reset" ] && [[ $c_at =~ ^[0-9]+$ ]] && [ $(( now - c_at )) -lt 60 ] \
     && [[ $c_val =~ ^[0-9.eE+-]+$ ]]; then
    l_w7d=$c_val
  else
    l_w7d=0; w7d_fresh=1
    q_parts+=("$(loki_sum w7d '' "$(window_range "$week_reset" 604800)")")
  fi
fi
# This session's sum, for the self-check below. Summed from the session's start it
# costs about 11 ms per day of age (344 ms at 30 days, 1.55 s at 180; measured
# 2026-12-19), and with transcripts kept 274 days a session resumed months later
# would outlast the 1 s timeout and blank this line. So the sum up to an hour ago (a
# boundary late events rarely cross) is kept per session where reboots leave it, and
# a render asks Loki only for the time since. Once that boundary is two hours back, or
# for a session first seen when older than that, a background run of this script
# moves it forward with a 30 s timeout; until that lands, the self-check waits. It runs
# only when a dollar figure shows, since those are what it marks as floors.
sess_dir="${XDG_STATE_HOME:-$HOME/.local/state}/claude-statusline"
sess_file="" sess_T=$(( born - 60 )) sess_S=0   # boundary (epoch s), sum before it (µ$)
sess_advance() {
  local t_new=$(( now - 3600 )) tried=""
  [ "$t_new" -gt "$sess_T" ] || return 0
  [ -f "$sess_file.try" ] && read -r tried < "$sess_file.try"
  [[ $tried =~ ^[0-9]+$ ]] && [ $(( now - tried )) -lt 300 ] && return 0  # once per 5 min
  mkdir -p "$sess_dir" || return 0
  printf '%s\n' "$now" > "$sess_file.try" || return 0
  # With this bash, which on a Mac need not be the first on PATH, and in a session of
  # its own, so that whatever ends the status line does not end it too. macOS has no
  # setsid(1): there, it is a background job of a subshell that exits at once.
  local adv_args=("$BASH" "${BASH_SOURCE[0]}" --advance-session "$sess_file" "$LOKI_URL"
    "$(loki_sum session_closed " | session_id=\"$session_id\"" $(( t_new - sess_T )) "" 3600)"
    "$now" "$t_new" "$sess_S")
  if command -v setsid > /dev/null; then
    setsid -f "${adv_args[@]}" < /dev/null > /dev/null 2>&1
  else
    ("${adv_args[@]}" < /dev/null > /dev/null 2>&1 &)
  fi
}
if [[ $session_id =~ ^[0-9a-f-]+$ ]] &&
   { want prompt || want hour || want today || want 5h.spend || want 7d.spend; }; then
  sess_file="$sess_dir/session-$session_id"
  if [ -f "$sess_file" ]; then
    read -r st ss < "$sess_file"
    if [[ $st =~ ^[0-9]+$ && $ss =~ ^[0-9]+$ ]] && [ "$st" -ge "$sess_T" ] && [ "$st" -le "$now" ]; then
      sess_T=$st sess_S=$ss
    fi
  fi
  if [ $(( now - sess_T )) -le 7200 ]; then
    l_session=0
    q_parts+=("$(loki_sum session " | session_id=\"$session_id\"" $(( now - sess_T )))")
  else
    sess_advance
  fi
fi
# A prompt's requests all come after it was sent, so its sums reach back only to
# when it was sent, not to the session's start. A prompt_id that differs from the
# one the last render saw was sent since then, within 10 s (refreshInterval), so
# that render's time, less two minutes, bounds it. prompt_id is absent until the
# process's first prompt; such a render is recorded as "-", so after a resume the
# first prompt is bounded too, not summed from the session's start. With no render
# on record at all (the script installed mid-prompt), the session start bounds it,
# but never more than a day back.
prompt_file=""
[[ $session_id =~ ^[0-9a-f-]+$ ]] && prompt_file="${XDG_RUNTIME_DIR:-/tmp}/claude-statusline-prompt-${session_id}"
if [[ $prompt_id =~ ^[0-9a-f-]+$ ]]; then
  p_fallback=$(( born > now - 86400 ? born : now - 86400 ))
  p_seen=""
  if [ -n "$prompt_file" ]; then
    p_id=""
    if [ -f "$prompt_file" ]; then
      read -r p_id p_seen < "$prompt_file"
      [ "$p_id" != "$prompt_id" ] && p_seen=$now
    fi
    [[ $p_seen =~ ^[0-9]+$ ]] || p_seen=$p_fallback
    [ "$p_id" = "$prompt_id" ] || printf '%s %s\n' "$prompt_id" "$p_seen" > "$prompt_file"
  fi
  [[ $p_seen =~ ^[0-9]+$ ]] || p_seen=$p_fallback
  p_span=$(( now - p_seen + 120 ))
  [ "$p_span" -gt "$span" ] && p_span=$span
  if want prompt; then
    l_prompt=0
    q_parts+=("$(loki_sum prompt " | prompt_id=\"$prompt_id\"" "$p_span" query_source)")
    q_parts+=("$(loki_count prompt_n "$LOKI_REQ | prompt_id=\"$prompt_id\"" "$p_span")")
  fi
elif [ -n "$prompt_file" ] && [ ! -f "$prompt_file" ]; then
  printf '%s %s\n' - "$now" > "$prompt_file"
fi
want errors && q_parts+=("$(loki_count err "$LOKI_ERR" 3600 status_code)")
loki_resp="" loki_rc=none                   # none: nothing to ask, so not asked
if [ "${#q_parts[@]}" -gt 0 ]; then
  printf -v q '%s or ' "${q_parts[@]}"
  loki_resp=$(curl -s -m 1 --get "$LOKI_URL" --data-urlencode "query=${q% or }" \
    --data-urlencode "time=$now" -w $'\n%{http_code}' 2>/dev/null)
  loki_rc=$?
fi
loki_code=${loki_resp##*$'\n'}
case $loki_rc in
  none) ;;
  0) if [ "$loki_code" != 200 ]; then loki_err="loki error ${loki_code}"
     else
       while IFS='=' read -r k val; do
         case $k in
           error) loki_err="loki error" ;;
           err_codes) [[ $val =~ ^[[:alnum:]?×\ ]+$ ]] && err_codes=$val ;;
           l_today|l_h1|l_w5h|l_w7d|l_session|l_prompt|l_prompt_n|l_err| \
           l_today_headless|l_today_agents|l_today_aux|l_prompt_agents|l_prompt_aux)
             [[ $val =~ ^[0-9.eE+-]+$ ]] && printf -v "$k" '%s' "$val" ;;
         esac
       done < <(printf '%s' "${loki_resp%$'\n'*}" | jq -r "$LOKI_JQ" 2>/dev/null || echo "error=")
     fi ;;
  28) loki_err="telemetry timed out" ;;
  *)  loki_err="telemetry unreachable" ;;
esac
[ -n "$w7d_fresh" ] && [ -z "$loki_err" ] && printf '%s %s %s\n' "$week_reset" "$now" "$l_w7d" > "$w7d_file"

# Self-check: this session's Loki sum against line 3's cost, in thousandths of $
if [ -z "$loki_err" ] && [ -n "$l_session" ] && [ -n "$cost_usd" ]; then
  behind_file="${XDG_RUNTIME_DIR:-/tmp}/claude-statusline-loki-${session_id}"
  printf -v cc_m '%.0f' "${cost_usd}e3" 2>/dev/null || cc_m=0
  printf -v lk_m '%.0f' "${l_session}e3" 2>/dev/null || lk_m=0
  lk_m=$(( lk_m + sess_S / 1000 ))            # plus the part before the boundary, from disk
  gap=$(( cc_m - lk_m ))
  if [ "$gap" -gt 5 ]; then
    first=""; [ -f "$behind_file" ] && read -r first < "$behind_file"
    if [[ ! $first =~ ^[0-9]+$ ]]; then first=$now; printf '%s\n' "$now" > "$behind_file"; fi
    [ $(( now - first )) -ge 20 ] && printf -v behind '%d.%02d' $(( gap / 1000 )) $(( gap % 1000 / 10 ))
  elif [ -f "$behind_file" ]; then
    rm -f "$behind_file"
  fi
fi

money() { printf -v "$1" '%.2f' "$2" 2>/dev/null || printf -v "$1" '?'; }
# The names money() sets below, declared because ShellCheck cannot follow printf -v "$1"
declare m_prompt m_h1 m_today
# The non-zero parts of a sum, as "(headless 8.51 · aux 0.80)": <name> <value> pairs
split_parts() {
  parts_vis=""; parts_ren=""
  local name m
  while [ "$#" -ge 2 ]; do
    name=$1; money m "$2"; shift 2
    case $m in 0.00|\?) continue ;; esac
    parts_vis="${parts_vis:+${parts_vis} · }${name} ${m}"
    parts_ren="${parts_ren:+${parts_ren} ${DOT} }${DIM}${name}${RESET} ${FG_WHITE}${m}${RESET}"
  done
  if [ -n "$parts_vis" ]; then
    parts_vis="(${parts_vis})"; parts_ren="${DIM}(${RESET}${parts_ren}${DIM})${RESET}"
  fi
}
# Rate limits: the 5-hour and 7-day windows (+ a gateway's spend limit), each with
# what Loki counts as spent in it, e.g. "5h:22%(4h30m) $8.54 ≤17%/h out 1h44m". They
# are the account's, not the session's, so they sit on this line; they come from the
# payload, so they stay when Loki is down. The used share and the countdown to the
# reset anchor the window (tier 0); the spend (tier 1) and the allowance (tier 2)
# drop before the projection (tier 0).
# Allowance "≤27%/h": the unused share of the window per hour (5h) or day (7d)
# left, so the pace that reaches 100% exactly at the reset. Hidden from 100 up:
# more than a whole window per hour or day leaves nothing to pace.
# Pace: at the rate used so far in the window, when does it reach 100%? A red
# "out 40m" appears only when that comes before the reset. Early in a window the
# projection is noise, so it waits 15 min (5h) or 12 h (7d).
add_limit() {   # <label> <pct> <reset> [<window> <settle> <unit>] [<spend vis> <spend ren>]
  local label="$1" pct="$2" reset="$3" window="${4:-}" settle="${5:-}" unit="${6:-}"
  local spend_vis="${7:-}" spend_ren="${8:-}" until_str="" out="" allow="" p=""
  [ -n "$pct" ] && { printf -v p '%.0f' "$pct" 2>/dev/null || p=""; }
  if [ -z "$p" ]; then                      # no limit figure: the spend on its own
    [ -n "$spend_vis" ] && seg 4 1 "${label}.spend" "${label} ${spend_vis}" "${DIM}${label}${RESET} ${spend_ren}"
    return 0
  fi
  local c; c=$(color_by_pct "$pct")
  [ -n "$reset" ] && until_str=$(humanize_until "$reset")
  [ -n "$until_str" ] && until_str="(${until_str})"
  if [ -n "$window" ] && [ -n "$reset" ] && [ "$p" -lt 100 ] 2>/dev/null; then
    local left=$(( reset - now )) elapsed t
    if [ "$left" -gt 0 ]; then
      allow=$(awk -v p="$pct" -v l="$left" -v u="$unit" 'BEGIN {
        a = (100 - p) * u / l; if (a >= 100) exit
        if (a >= 10) printf "%.0f", a; else printf "%.1f", a }')
      elapsed=$(( window - left ))
      if [ "$p" -gt 0 ] && [ "$elapsed" -ge "$settle" ]; then
        t=$(( elapsed * (100 - p) / p ))
        [ "$t" -lt "$left" ] && out="out $(humanize_until $(( now + t + 60 )))"
      fi
    fi
  fi
  seg 4 0 "$label" "${label}:${p}%${until_str}" \
    "${DIM}${label}:${RESET}${c}${p}%${RESET}${DIM}${until_str}${RESET}"
  [ -n "$spend_vis" ] && seg 4 1 "${label}.spend" "$spend_vis" "$spend_ren" glue
  if [ -n "$allow" ]; then
    local per="/h"; [ "$unit" = 86400 ] && per="/d"
    seg 4 2 "${label}.allowance" "≤${allow}%${per}" "${DIM}≤${allow}%${per}${RESET}" glue
  fi
  [ -n "$out" ] && seg 4 0 "${label}.out" "$out" "${BOLD}${FG_RED}${out}${RESET}" glue
}
# A window's Loki sum as add_limit's <spend vis> <spend ren>, "≥" when Loki is behind
window_spend() {
  spend_vis=""; spend_ren=""
  [ -n "$1" ] || return 0
  local m; money m "$1"
  spend_vis="${ge}\$${m}"; spend_ren="${FG_WHITE}${ge}\$${m}${RESET}"
}
if [ -n "$loki_err" ]; then
  seg 4 0 telemetry "⚠ ${loki_err}" "${BOLD}${FG_RED}⚠ ${loki_err}${RESET}"
  add_limit "5h" "$five_pct" "$five_reset" 18000 900 3600
  add_limit "7d" "$week_pct" "$week_reset" 604800 43200 86400
  add_limit "spend" "$spend_pct" "$spend_reset"
else
  # A sum not asked for (no Loki, or nothing shown needs it) stays unset or 0 and draws
  # nothing, so without Loki the limits stand alone; today, drawn even at $0.00, asks.
  ge=""; [ -n "$behind" ] && ge="≥"          # Loki behind: every sum is a floor
  # This prompt: the main thread plus everything it set off
  if [ -n "$l_prompt" ]; then
    money m_prompt "$l_prompt"
    printf -v n_req '%.0f' "$l_prompt_n" 2>/dev/null || n_req=0
    seg 4 1 prompt "prompt ${ge}\$${m_prompt} · ${n_req} req" \
      "${DIM}prompt${RESET} ${FG_WHITE}${ge}\$${m_prompt}${RESET} ${DOT} ${DIM}${n_req} req${RESET}"
    split_parts agents "$l_prompt_agents" aux "$l_prompt_aux"
    [ -n "$parts_vis" ] && seg 4 2 prompt.parts "$parts_vis" "$parts_ren" glue
  fi
  money m_h1 "$l_h1"
  [ "$m_h1" != "0.00" ] && seg 4 2 hour "🔥 ${ge}\$${m_h1}/h" "${FG_YELLOW}🔥 ${ge}\$${m_h1}/h${RESET}"
  window_spend "$l_w5h"
  add_limit "5h" "$five_pct" "$five_reset" 18000 900 3600 "$spend_vis" "$spend_ren"
  if want today; then
    money m_today "$l_today"
    if [ -n "$behind" ]; then
      seg 4 0 today "today ≥\$${m_today} ⚠ loki −\$${behind}" \
        "${DIM}today${RESET} ${FG_WHITE}≥\$${m_today}${RESET} ${FG_YELLOW}⚠ loki −\$${behind}${RESET}"
    else
      seg 4 0 today "today \$${m_today}" "${DIM}today${RESET} ${FG_WHITE}\$${m_today}${RESET}"
    fi
    split_parts headless "$l_today_headless" agents "$l_today_agents" aux "$l_today_aux"
    [ -n "$parts_vis" ] && seg 4 1 today.parts "$parts_vis" "$parts_ren" glue
  fi
  window_spend "$l_w7d"
  add_limit "7d" "$week_pct" "$week_reset" 604800 43200 86400 "$spend_vis" "$spend_ren"
  add_limit "spend" "$spend_pct" "$spend_reset"
  # API errors in the last hour, any session: 429 is the rate limit, 529 an overload
  printf -v n_err '%.0f' "$l_err" 2>/dev/null || n_err=0
  if [ "$n_err" -gt 0 ] 2>/dev/null; then
    word="errors"; [ "$n_err" -eq 1 ] && word="error"
    err_vis="⚠ ${n_err} API ${word}/1h${err_codes:+ (${err_codes})}"
    seg 4 0 errors "$err_vis" "${BOLD}${FG_RED}${err_vis}${RESET}"
  fi
fi

# otel-lgtm update notice, written by an update checker run daily (none ships here).
# One line "<level>|<short>|<detail>", written only after a check that fully
# succeeded, so its mtime is the last good check: past 3 days the checker has
# stopped, and that must not read as "no updates". Security and pending (a CVE
# fix no otel-lgtm release bundles yet) are tier 0 so they survive trimming.
UPD_NOTICE="${XDG_CACHE_HOME:-$HOME/.cache}/otel-lgtm-updates/notice"
if [ -f "$UPD_NOTICE" ]; then
  upd_mtime=$(file_time mtime "$UPD_NOTICE")
  [[ $upd_mtime =~ ^[0-9]+$ ]] || upd_mtime=0
  upd_age=$(( now - upd_mtime ))
  IFS='|' read -r upd_level upd_text _ < "$UPD_NOTICE" || true
  upd_text=${upd_text//[[:cntrl:]]/}         # no control characters to the terminal
  if [ "$upd_age" -gt 259200 ]; then
    upd_stale="update check stale ($(( upd_age / 86400 ))d)"
    seg 4 1 notice "$upd_stale" "${FG_YELLOW}${upd_stale}${RESET}"
  elif [ -n "$upd_text" ]; then
    case "$upd_level" in
      security) seg 4 0 notice "⚠ ${upd_text}" "${BOLD}${FG_RED}⚠ ${upd_text}${RESET}" ;;
      pending)  seg 4 0 notice "$upd_text" "${FG_YELLOW}${upd_text}${RESET}" ;;
      *)        seg 4 2 notice "$upd_text" "${DIM}${upd_text}${RESET}" ;;
    esac
  fi
fi

# ── Emit ─────────────────────────────────────────────────────────────────────
# The layout's lists become rows of names: a segment with its details after it, and a line's
# name as those of its segments that no list names. A config problem comes first, whatever
# the config hides: on a row above the columns, or leading the first row. Columns that do not
# fit become rows, packed at the levels whose own layout is. Each row is fitted by itself,
# and breaks at its fill where not even its essentials fit; packing then joins consecutive
# ones while they fit. Drawing comes last, so what it lets back in never costs a line.
ROWS=()
for list in "${LISTS[@]}"; do
  row=""
  for name in $list; do
    if [ "$name" = fill ]; then row+=" fill"
    elif [ -n "${SEG_TIER[$name]+x}" ]; then row+=${PARTS[$name]:-}
    else
      for part in ${DRAWN[$name]:-}; do
        [ -n "${PLACED[$part]+x}" ] || row+=${PARTS[$part]}
      done
    fi
  done
  ROWS+=("$row")
done
prob="" prob_ren=""
if [ "${#PROBLEMS[@]}" -gt 0 ]; then
  printf -v prob '%s; ' "${PROBLEMS[@]}"; prob="⚠ ${prob%; }"
  prob_ren="${BOLD}${FG_YELLOW}${prob}${RESET}"
fi
if [ "$KIND" = columns ]; then
  if emit_columns; then
    [ -z "$prob" ] || COL_OUT=("$prob_ren" "${COL_OUT[@]}")
    [ "${#COL_OUT[@]}" -eq 0 ] || printf '%s\n' "${COL_OUT[@]}"
    exit 0
  fi
  KIND=rows; [ "${LEVEL_LAYOUT[$level]}" != compact ] || KIND=pack
fi
if [ -n "$prob" ]; then
  text_width "$prob"
  S_TEXT[problem]=$prob_ren S_WIDE[problem]=$TEXT_W S_DROP[problem]=0 S_GLUE[problem]=""
  ROWS[0]="problem ${ROWS[0]:-}"
fi
out_l=() out_w=()
while [ "${#ROWS[@]}" -gt 0 ]; do
  row=${ROWS[0]} ROWS=("${ROWS[@]:1}")
  fit "$row"
  if [ "$ROW_W" -gt "$LIMIT" ] && [[ $row == *" fill "* ]]; then
    ROWS=("${row%% fill *}" "${row#* fill }" "${ROWS[@]}"); continue
  fi
  [ "$ROW_W" -gt 0 ] || continue
  [ "$ROW_FILLS" -eq 0 ] || ROW_W=$LIMIT                    # its fills take what it leaves over
  if [ "$KIND" = pack ] && [ "${#out_l[@]}" -gt 0 ] &&
     [ $(( out_w[-1] + 3 + ROW_W )) -le "$LIMIT" ]; then
    out_l[-1]+=" + $row" out_w[-1]=$(( out_w[-1] + 3 + ROW_W ))
  else
    out_l+=("$row") out_w+=("$ROW_W")
  fi
done
for k in "${!out_l[@]}"; do draw "${out_l[k]}"; out_l[k]=$LINE; done
[ "${#out_l[@]}" -gt 0 ] && printf '%s\n' "${out_l[@]}"
# Claude Code shows nothing unless the script exits 0, so no last command's failure
# may become the status: the test before printf, for one, fails when nothing shows.
exit 0
