#!/usr/bin/env bash
# Claude Code status line script
# Receives JSON via stdin; outputs a 3-line status display:
#   1: identity  — project · repo · session · vim · git · PR/MR · model/effort/fast · version
#   2: telemetry — context bar · cost + burn · prompt cache · lines ± · duration · rate limits
#   3: ccusage   — cross-session: today / block (session cost lives on line 2)
#                  · otel-lgtm update notice
#
# Segments carry a tier (0 essential, 1 useful, 2 extra). If a line does not fit
# $COLUMNS, the highest tier is dropped and the line rebuilt, so overflow eats the
# least valuable segment rather than truncating whatever happens to be last.
#
# Previous versions: statusline.sh.bak-2026-06-11 (single-line),
#                    statusline.sh.bak-2026-09-05 (3-line, pre-prompt_cache),
#                    statusline.sh.bak-2026-09-23 (pre-update-notice)

# ${#s} must count CHARACTERS (UTF-8 ctype) for the width logic, while printf/awk
# must keep a "." decimal point. LC_ALL=C would give bytes, so set the two apart.
unset LC_ALL
export LC_NUMERIC=C
export LC_CTYPE="${LC_CTYPE:-C.UTF-8}"
case "$LC_CTYPE" in *[Uu][Tt][Ff]*) ;; *) export LC_CTYPE=C.UTF-8 ;; esac

input=$(cat)

# ── ANSI color helpers (literal escapes; interpreted by printf %b at emit) ────
RESET="\033[0m"
BOLD="\033[1m"
DIM="\033[2m"

FG_GREEN="\033[32m"
FG_YELLOW="\033[33m"
FG_RED="\033[31m"
FG_CYAN="\033[36m"
FG_MAGENTA="\033[35m"
FG_BLUE="\033[34m"
FG_WHITE="\033[37m"
FG_BRIGHT_WHITE="\033[97m"

BG_RED="\033[41m"
BG_YELLOW="\033[43m"
BG_GREEN="\033[42m"

SEP="${DIM}│${RESET}"
SEP_W=3                      # " │ " as seen on screen
DOT="${DIM}·${RESET}"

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

# ── Helper: progress bar (10 cells), optional dim cliff marker at <cliff>% ───
# The marker sits BETWEEN cells, so a bar carrying one is 11 columns wide.
progress_bar() {
  local pct="$1" cliff="$2"
  local width=10 int_pct filled empty i bar="" color
  int_pct=$(printf "%.0f" "$pct" 2>/dev/null) || int_pct=0
  filled=$(( int_pct * width / 100 ))
  [ "$filled" -gt "$width" ] && filled=$width
  [ "$filled" -lt 0 ] && filled=0
  empty=$(( width - filled ))
  color=$(color_by_pct "$pct")
  for (( i=0; i<filled; i++ )); do bar="${bar}█"; done
  for (( i=0; i<empty;  i++ )); do bar="${bar}░"; done
  if [ -n "$cliff" ]; then
    local cell=$(( cliff * width / 100 ))
    if [ "$cell" -gt 0 ] && [ "$cell" -lt "$width" ]; then
      printf "%b%s%b%b╎%b%b%s%b" \
        "$color" "${bar:0:cell}" "$RESET" "$DIM" "$RESET" "$color" "${bar:cell}" "$RESET"
      return
    fi
  fi
  printf "%b%s%b" "$color" "$bar" "$RESET"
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

# ── Helper: humanize a future unix timestamp → "2h50m" / "43m" / "3d" ───────
humanize_until() {
  local secs=$(( $1 - $(date +%s) ))
  [ "$secs" -le 0 ] && return 1
  if   [ "$secs" -ge 86400 ]; then printf "%dd" $(( secs / 86400 ))
  elif [ "$secs" -ge 3600 ];  then printf "%dh%02dm" $(( secs / 3600 )) $(( secs % 3600 / 60 ))
  else                             printf "%dm" $(( secs / 60 ))
  fi
}

# ── Segment collection: seg <line> <tier> <visible-text> <rendered-text> ─────
P1=(); W1=(); T1=()
P2=(); W2=(); T2=()
P3=(); W3=(); T3=()
seg() {
  local ln="$1" tier="$2" vis="$3" ren="$4"
  case "$ln" in
    1) P1+=("$ren"); W1+=("${#vis}"); T1+=("$tier") ;;
    2) P2+=("$ren"); W2+=("${#vis}"); T2+=("$tier") ;;
    3) P3+=("$ren"); W3+=("${#vis}"); T3+=("$tier") ;;
  esac
}

# ── Emit one line, dropping segments until it fits $COLUMNS ─────────────────
# Drops one segment at a time — highest tier first, rightmost within a tier — so
# a long line shortens from the right instead of losing a whole tier at once.
emit() {
  local -n _P="$1" _W="$2" _T="$3"
  [ "${#_P[@]}" -eq 0 ] && return 0
  local limit=$(( ${COLUMNS:-200} - 2 ))   # margin: emoji are 2 columns, ${#s} counts 1
  local -a keep=()
  local i k w n victim vt
  for i in "${!_P[@]}"; do keep+=("$i"); done
  while [ "${#keep[@]}" -gt 0 ]; do
    w=0; n=0
    for i in "${keep[@]}"; do w=$(( w + ${_W[i]} )); n=$(( n + 1 )); done
    [ "$n" -gt 1 ] && w=$(( w + SEP_W * (n - 1) ))
    [ "$w" -le "$limit" ] && break
    victim=-1; vt=0
    for k in "${!keep[@]}"; do
      i=${keep[k]}
      if [ "${_T[i]}" -gt 0 ] && [ "${_T[i]}" -ge "$vt" ]; then vt=${_T[i]}; victim=$k; fi
    done
    [ "$victim" -lt 0 ] && break            # only essentials left: let it overflow
    unset "keep[$victim]"
    keep=("${keep[@]}")
  done
  local out="" first=1
  for i in "${keep[@]}"; do
    if [ "$first" -eq 1 ]; then out="${_P[i]}"; first=0
    else out="${out} ${SEP} ${_P[i]}"; fi
  done
  [ -n "$out" ] && printf "%b\n" "$out"
}

# ── Parse all JSON fields in a single jq call ────────────────────────────────
# NOTE: (x // "") would turn `false` into "" — jq's // treats false as absent,
# so fast_mode / prompt_cache.warm would read as unset exactly when they matter.
# Only null may collapse to "".
eval "$(printf '%s' "$input" | jq -r '
  def v(x): (if x == null then "" else x end) | tostring | @sh;
  "model_name="    + v(.model.display_name),
  "cc_version="    + v(.version),
  "session_name="  + v(.session_name),
  "vim_mode="      + v(.vim.mode),
  "current_dir="   + v(.workspace.current_dir // .cwd),
  "project_dir="   + v(.workspace.project_dir),
  "wt_name="       + v(.worktree.name // .workspace.git_worktree),
  "repo_owner="    + v(.workspace.repo.owner),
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
  "ctx_size="      + v(.context_window.context_window_size),
  "over_200k="     + v(.exceeds_200k_tokens),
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
  "pc_expires="    + v(.prompt_cache.expires_at),
  "pc_cause="      + v(.prompt_cache.last_miss_cause.causes[0]?),
  "five_pct="      + v(.rate_limits.five_hour.used_percentage),
  "five_reset="    + v(.rate_limits.five_hour.resets_at),
  "week_pct="      + v(.rate_limits.seven_day.used_percentage),
  "week_reset="    + v(.rate_limits.seven_day.resets_at),
  "spend_pct="     + v(.rate_limits.spend_limit.used_percentage),
  "spend_reset="   + v(.rate_limits.spend_limit.resets_at)
' 2>/dev/null)"

# ══ LINE 1: identity ══════════════════════════════════════════════════════

# Project directory name
project_basename=""
[ -n "$project_dir" ] && project_basename=$(basename "$project_dir")
[ -z "$project_basename" ] && [ -n "$current_dir" ] && project_basename=$(basename "$current_dir")
[ -n "$project_basename" ] && \
  seg 1 0 "$project_basename" "${BOLD}${FG_BRIGHT_WHITE}${project_basename}${RESET}"

# Repository identity — only when it says something the directory name does not
if [ -n "$repo_name" ] && [ "$repo_name" != "$project_basename" ]; then
  repo_label="${repo_owner:+$repo_owner/}${repo_name}"
  seg 1 2 "$repo_label" "${DIM}${repo_label}${RESET}"
fi

# Session name (if set via --name or /rename)
[ -n "$session_name" ] && \
  seg 1 1 "$session_name" "${BOLD}${FG_CYAN}${session_name}${RESET}"

# Vim mode (if active). settings.json sets hideVimModeIndicator so this is the
# only place it is drawn.
if [ -n "$vim_mode" ]; then
  case "$vim_mode" in
    INSERT) vim_color="${BG_GREEN}\033[30m" ;;
    NORMAL) vim_color="${BG_YELLOW}\033[30m" ;;
    *)      vim_color="${BG_RED}\033[30m" ;;
  esac
  seg 1 0 " ${vim_mode} " "${vim_color} ${vim_mode} ${RESET}"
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
      seg 1 0 "⎇ ${branch}${dirty}${ab_vis}" \
        "${FG_MAGENTA}${BOLD}⎇ ${branch}${dirty}${RESET}${FG_YELLOW}${ab_vis}${RESET}"
    fi
  fi
fi

# Worktree marker (--worktree sessions or any linked git worktree)
[ -n "$wt_name" ] && seg 1 1 "wt:${wt_name}" "${DIM}wt:${wt_name}${RESET}"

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
    # OSC-8 hyperlink, BEL-terminated (no backslashes to survive printf %b)
    seg 1 1 "$pr_label" "\033]8;;${pr_url}\007${pr_color}${pr_label}${RESET}\033]8;;\007"
  else
    seg 1 1 "$pr_label" "${pr_color}${pr_label}${RESET}"
  fi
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
    model_vis="${model_vis} · fast"
    model_ren="${model_ren} ${DOT} ${FG_YELLOW}⚡fast${RESET}"
  fi
  if [ "$thinking" = "true" ]; then
    model_vis="${model_vis} · 🧠 "
    model_ren="${model_ren} ${DOT} 🧠"
  fi
  seg 1 0 "$model_vis" "$model_ren"
fi

# Agent name (when running with --agent)
[ -n "$agent_name" ] && seg 1 0 "agent:${agent_name}" "${FG_CYAN}agent:${agent_name}${RESET}"

# Remote control active
[ -n "$remote_sid" ] && seg 1 1 "remote" "${FG_MAGENTA}remote${RESET}"

# Output style (only when non-default)
[ -n "$out_style" ] && [ "$out_style" != "default" ] && \
  seg 1 2 "style:${out_style}" "${DIM}style:${out_style}${RESET}"

# Claude Code version
[ -n "$cc_version" ] && seg 1 2 "v${cc_version}" "${DIM}v${cc_version}${RESET}"

# ══ LINE 2: telemetry ═════════════════════════════════════════════════════

# Context window: bar, %, window size, and the 200k long-context pricing cliff
if [ -n "$used_pct" ]; then
  cliff=""; bar_w=10
  if [ -n "$ctx_size" ] && [ "$ctx_size" -gt 200000 ] 2>/dev/null; then
    cliff=$(( 200000 * 100 / ctx_size ))
    [ "$cliff" -gt 0 ] && [ "$cliff" -lt 100 ] && bar_w=11
  fi
  bar=$(progress_bar "$used_pct" "$cliff")
  color=$(color_by_pct "$used_pct")
  pct_str=$(printf "%.1f" "$used_pct" 2>/dev/null)
  ctx_vis="ctx "; ctx_ren="${DIM}ctx${RESET} "
  ctx_vis="${ctx_vis}$(printf '%*s' "$bar_w" '')"
  ctx_ren="${ctx_ren}${bar}"
  ctx_vis="${ctx_vis} ${pct_str}%"
  ctx_ren="${ctx_ren} ${color}${pct_str}%${RESET}"
  if [ -n "$ctx_size" ]; then
    size_h=$(awk -v s="$ctx_size" 'BEGIN { if (s >= 1000000) printf "%gM", s/1000000; else printf "%gk", s/1000 }')
    ctx_vis="${ctx_vis} / ${size_h}"
    ctx_ren="${ctx_ren}${DIM} / ${size_h}${RESET}"
  fi
  if [ "$over_200k" = "true" ]; then
    ctx_vis="${ctx_vis} 200k+"
    ctx_ren="${ctx_ren} ${FG_YELLOW}200k+${RESET}"
  fi
  seg 2 0 "$ctx_vis" "$ctx_ren"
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
  seg 2 1 "$cost_vis" "$cost_ren"
fi

# Prompt cache health: session hit ratio, TTL, and a loud warning when cold.
# A cold prefix re-bills the whole context at write price on the next request.
if [ "$pc_observed" = "true" ]; then
  if [ "$pc_warm" = "false" ]; then
    cause="${pc_cause:-unknown}"
    seg 2 0 "cache COLD (${cause})" "${BOLD}${FG_RED}cache COLD${RESET} ${DIM}(${cause})${RESET}"
  elif [ -n "$pc_hit" ]; then
    hit_pct=$(awk -v h="$pc_hit" 'BEGIN { printf "%.0f", h * 100 }')
    hcolor=$(color_by_pct_inv "$hit_pct")
    pc_vis="cache ${hit_pct}%"; pc_ren="${DIM}cache${RESET} ${hcolor}${hit_pct}%${RESET}"
    # Under 10 minutes of TTL left, the countdown matters more than the TTL label
    warn=""
    if [ -n "$pc_expires" ]; then
      left=$(( pc_expires - $(date +%s) ))
      if [ "$left" -gt 0 ] && [ "$left" -lt 600 ]; then
        warn=$(humanize_until "$pc_expires")
      fi
    fi
    if [ -n "$warn" ]; then
      pc_vis="${pc_vis} cold in ${warn}"; pc_ren="${pc_ren} ${FG_YELLOW}cold in ${warn}${RESET}"
    elif [ -n "$pc_ttl" ]; then
      pc_vis="${pc_vis} ${pc_ttl}"; pc_ren="${pc_ren} ${DIM}${pc_ttl}${RESET}"
    fi
    if [ "${pc_misses:-0}" -gt 0 ] 2>/dev/null; then
      pc_vis="${pc_vis} ${pc_misses}miss"; pc_ren="${pc_ren} ${FG_YELLOW}${pc_misses}miss${RESET}"
    fi
    seg 2 1 "$pc_vis" "$pc_ren"
  fi
fi

# Lines added/removed this session
if [ "${lines_add:-0}" != "0" ] || [ "${lines_del:-0}" != "0" ]; then
  seg 2 2 "+${lines_add:-0}/-${lines_del:-0}" \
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
  seg 2 2 "$dur_vis" "$dur_ren"
fi

# Rate limits: 5-hour / 7-day windows (+ gateway spend limit) with countdowns
rl_vis=""; rl_ren=""
add_limit() {
  local label="$1" pct="$2" reset="$3" until_str=""
  [ -z "$pct" ] && return 0
  local c; c=$(color_by_pct "$pct")
  local p; p=$(printf "%.0f" "$pct")
  [ -n "$reset" ] && until_str=$(humanize_until "$reset")
  [ -n "$until_str" ] && until_str="(${until_str})"
  [ -n "$rl_vis" ] && { rl_vis="${rl_vis} "; rl_ren="${rl_ren} "; }
  rl_vis="${rl_vis}${label}:${p}%${until_str}"
  rl_ren="${rl_ren}${DIM}${label}:${RESET}${c}${p}%${RESET}${DIM}${until_str}${RESET}"
}
add_limit "5h" "$five_pct"  "$five_reset"
add_limit "7d" "$week_pct"  "$week_reset"
add_limit "spend" "$spend_pct" "$spend_reset"
[ -n "$rl_vis" ] && seg 2 0 "$rl_vis" "$rl_ren"

# ══ LINE 3: ccusage cross-session costs (today / block) ════════════════════
# Pinned 20.0.20: 20.0.11 reports $0.00 for today/block. --no-cache is REQUIRED —
# ccusage's own statusline cache serves zeros for those same fields in every
# version tested. That costs ~136ms, so the fetch is cached here instead and
# refreshed in the background; the render never blocks on it.
CCU_VER="20.0.20"
CCU_TTL=30          # serve from cache for this long
CCU_STALE=300       # older than this: too stale to show, fetch synchronously
CCU_DIR="$HOME/.claude/cache"
CCU_CACHE="$CCU_DIR/statusline-ccusage.txt"
CCU_STAMP="$CCU_DIR/statusline-ccusage.stamp"

BUN="$HOME/.bun/bin/bun"
[ -x "$BUN" ] || BUN=$(command -v bun 2>/dev/null)

ccusage_raw=""
if [ -n "$BUN" ]; then
  mkdir -p "$CCU_DIR" 2>/dev/null
  ccu_fetch() {
    printf '%s' "$input" | "$BUN" x "ccusage@${CCU_VER}" statusline \
      --no-cache --cost-source cc > "$CCU_CACHE.$$" 2>/dev/null
    [ -s "$CCU_CACHE.$$" ] && mv -f "$CCU_CACHE.$$" "$CCU_CACHE"
    rm -f "$CCU_CACHE.$$" 2>/dev/null
  }
  now=$(date +%s)
  age=$CCU_STALE
  if [ -s "$CCU_CACHE" ]; then
    mtime=$(stat -c %Y "$CCU_CACHE" 2>/dev/null || echo 0)
    age=$(( now - mtime ))
  fi
  if [ "$age" -ge "$CCU_STALE" ]; then
    touch "$CCU_STAMP" 2>/dev/null
    ccu_fetch                                   # nothing usable to show: block once
  elif [ "$age" -ge "$CCU_TTL" ]; then
    stamp=0
    [ -f "$CCU_STAMP" ] && stamp=$(stat -c %Y "$CCU_STAMP" 2>/dev/null || echo 0)
    if [ $(( now - stamp )) -ge "$CCU_TTL" ]; then
      touch "$CCU_STAMP" 2>/dev/null           # claim the refresh so renders don't pile up
      ( ccu_fetch ) >/dev/null 2>&1 &          # stdout detached: never holds our pipe open
      disown 2>/dev/null
    fi
  fi
  ccusage_raw=$(cat "$CCU_CACHE" 2>/dev/null)
fi

# Keep only what lines 1-2 do not already say: today, block, block burn rate.
if [ -n "$ccusage_raw" ]; then
  ccu_today=""; ccu_block=""; ccu_left=""; ccu_rate=""
  [[ $ccusage_raw =~ \$([0-9][0-9,.]*)[[:space:]]+today ]]  && ccu_today="${BASH_REMATCH[1]}"
  [[ $ccusage_raw =~ \$([0-9][0-9,.]*)[[:space:]]+block ]]  && ccu_block="${BASH_REMATCH[1]}"
  [[ $ccusage_raw =~ block[^(]*\(([^)]*)\) ]]               && ccu_left="${BASH_REMATCH[1]}"
  [[ $ccusage_raw =~ \$([0-9][0-9,.]*)/hr ]]                && ccu_rate="${BASH_REMATCH[1]}"
  if [ -n "$ccu_today" ]; then
    seg 3 0 "today \$${ccu_today}" "${DIM}today${RESET} ${FG_WHITE}\$${ccu_today}${RESET}"
    if [ -n "$ccu_block" ]; then
      bl_vis="block \$${ccu_block}"; bl_ren="${DIM}block${RESET} ${FG_WHITE}\$${ccu_block}${RESET}"
      if [ -n "$ccu_left" ]; then
        bl_vis="${bl_vis} (${ccu_left})"; bl_ren="${bl_ren} ${DIM}(${ccu_left})${RESET}"
      fi
      seg 3 1 "$bl_vis" "$bl_ren"
    fi
    [ -n "$ccu_rate" ] && [ "$ccu_rate" != "0.00" ] && \
      seg 3 2 "🔥 \$${ccu_rate}/h " "${FG_YELLOW}🔥 \$${ccu_rate}/h${RESET}"
  else
    # Unrecognized format (ccusage changed its layout): show it rather than lose it
    seg 3 0 "$ccusage_raw" "${DIM}${ccusage_raw}${RESET}"
  fi
fi

# otel-lgtm update notice, from ~/.local/bin/otel-lgtm-update-check (daily timer).
# One line "<level>|<short>|<detail>", written only after a check that fully
# succeeded, so its mtime is the last good check: past 3 days the checker has
# stopped, and that must not read as "no updates". Security and pending (a CVE
# fix no otel-lgtm release bundles yet) are tier 0 so they survive trimming.
UPD_NOTICE="${XDG_CACHE_HOME:-$HOME/.cache}/otel-lgtm-updates/notice"
if [ -f "$UPD_NOTICE" ]; then
  upd_age=$(( $(date +%s) - $(stat -c %Y "$UPD_NOTICE" 2>/dev/null || echo 0) ))
  IFS='|' read -r upd_level upd_text _ < "$UPD_NOTICE" || true
  upd_text=${upd_text//\\/}                 # emitted through %b: no escapes
  if [ "$upd_age" -gt 259200 ]; then
    upd_stale="update check stale ($(( upd_age / 86400 ))d)"
    seg 3 1 "$upd_stale" "${FG_YELLOW}${upd_stale}${RESET}"
  elif [ -n "$upd_text" ]; then
    case "$upd_level" in
      security) seg 3 0 "⚠ ${upd_text}" "${BOLD}${FG_RED}⚠ ${upd_text}${RESET}" ;;
      pending)  seg 3 0 "$upd_text" "${FG_YELLOW}${upd_text}${RESET}" ;;
      *)        seg 3 2 "$upd_text" "${DIM}${upd_text}${RESET}" ;;
    esac
  fi
fi

# ── Emit all lines ───────────────────────────────────────────────────────────
emit P1 W1 T1
emit P2 W2 T2
emit P3 W3 T3
