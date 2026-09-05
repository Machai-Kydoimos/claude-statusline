#!/usr/bin/env bash
# Claude Code status line script
# Receives JSON via stdin; outputs a 3-line status display:
#   1: identity  — project · session · vim · git/PR · model · effort · version
#   2: telemetry — context bar · cost + burn rate · cache hit · lines ± · duration · 5h/7d limits
#   3: ccusage   — cross-session: session / today / 5h block / burn rate (pinned version)
#
# Previous single-line version backed up at statusline.sh.bak-2026-06-11

export LC_ALL=C   # keep printf/awk decimal points locale-independent

input=$(cat)

# ── ANSI color helpers ──────────────────────────────────────────────────────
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

# ── Helper: build a compact visual progress bar (10 chars wide) ─────────────
progress_bar() {
  local pct="$1"
  local width=10
  local int_pct
  int_pct=$(printf "%.0f" "$pct" 2>/dev/null) || int_pct=0
  local filled=$(( int_pct * width / 100 ))
  [ "$filled" -gt "$width" ] && filled=$width
  [ "$filled" -lt 0 ] && filled=0
  local empty=$(( width - filled ))
  local color
  color=$(color_by_pct "$pct")
  local bar=""
  local i
  for (( i=0; i<filled; i++ )); do bar="${bar}█"; done
  for (( i=0; i<empty;  i++ )); do bar="${bar}░"; done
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

# ── Parse all JSON fields in a single jq call ────────────────────────────────
eval "$(echo "$input" | jq -r '
  def v(x): (x // "") | tostring | @sh;
  "model_name="   + v(.model.display_name),
  "cc_version="   + v(.version),
  "session_name=" + v(.session_name),
  "vim_mode="     + v(.vim.mode),
  "current_dir="  + v(.workspace.current_dir // .cwd),
  "project_dir="  + v(.workspace.project_dir),
  "wt_name="      + v(.worktree.name // .workspace.git_worktree),
  "effort="       + v(.effort.level),
  "thinking="     + v(.thinking.enabled),
  "agent_name="   + v(.agent.name),
  "out_style="    + v(.output_style.name),
  "pr_num="       + v(.pr.number),
  "pr_state="     + v(.pr.review_state),
  "used_pct="     + v(.context_window.used_percentage),
  "ctx_size="     + v(.context_window.context_window_size),
  "cu_in="        + v(.context_window.current_usage.input_tokens),
  "cu_cw="        + v(.context_window.current_usage.cache_creation_input_tokens),
  "cu_cr="        + v(.context_window.current_usage.cache_read_input_tokens),
  "cost_usd="     + v(.cost.total_cost_usd),
  "dur_ms="       + v(.cost.total_duration_ms),
  "api_ms="       + v(.cost.total_api_duration_ms),
  "lines_add="    + v(.cost.total_lines_added),
  "lines_del="    + v(.cost.total_lines_removed),
  "five_pct="     + v(.rate_limits.five_hour.used_percentage),
  "five_reset="   + v(.rate_limits.five_hour.resets_at),
  "week_pct="     + v(.rate_limits.seven_day.used_percentage),
  "week_reset="   + v(.rate_limits.seven_day.resets_at)
' 2>/dev/null)"

# ══ LINE 1: identity ══════════════════════════════════════════════════════
parts1=()

# Project directory name
project_basename=""
[ -n "$project_dir" ] && project_basename=$(basename "$project_dir")
[ -z "$project_basename" ] && [ -n "$current_dir" ] && project_basename=$(basename "$current_dir")
if [ -n "$project_basename" ]; then
  parts1+=("$(printf "%b%s%b" "${BOLD}${FG_BRIGHT_WHITE}" "$project_basename" "$RESET")")
fi

# Session name (if set via --name or /rename)
if [ -n "$session_name" ]; then
  parts1+=("$(printf "%b%s%b" "${BOLD}${FG_CYAN}" "$session_name" "$RESET")")
fi

# Vim mode (if active)
if [ -n "$vim_mode" ]; then
  case "$vim_mode" in
    INSERT) vim_color="${BG_GREEN}\033[30m" ;;
    NORMAL) vim_color="${BG_YELLOW}\033[30m" ;;
    *)      vim_color="${BG_RED}\033[30m" ;;
  esac
  parts1+=("$(printf "%b %s %b" "$vim_color" "$vim_mode" "$RESET")")
fi

# Git branch + dirty marker + ahead/behind (queried live from the repo)
if [ -n "$current_dir" ] && command -v git >/dev/null 2>&1 \
   && git -C "$current_dir" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  branch=$(git -C "$current_dir" branch --show-current 2>/dev/null)
  [ -z "$branch" ] && branch=$(git -C "$current_dir" rev-parse --short HEAD 2>/dev/null)
  if [ -n "$branch" ]; then
    dirty=""
    if ! git -C "$current_dir" diff --quiet 2>/dev/null \
       || ! git -C "$current_dir" diff --cached --quiet 2>/dev/null; then
      dirty="*"
    fi
    ahead_behind=""
    ab=$(git -C "$current_dir" rev-list --left-right --count '@{upstream}...HEAD' 2>/dev/null)
    if [ -n "$ab" ]; then
      behind=${ab%%	*}
      ahead=${ab##*	}
      [ "${ahead:-0}" -gt 0 ] 2>/dev/null && ahead_behind="${ahead_behind} ↑${ahead}"
      [ "${behind:-0}" -gt 0 ] 2>/dev/null && ahead_behind="${ahead_behind} ↓${behind}"
    fi
    parts1+=("$(printf "%b⎇ %s%s%b%b%s%b" "${FG_MAGENTA}${BOLD}" "$branch" "$dirty" "$RESET" "${FG_YELLOW}" "$ahead_behind" "$RESET")")
  fi
fi

# Worktree marker (--worktree sessions or any linked git worktree)
if [ -n "$wt_name" ]; then
  parts1+=("$(printf "%bwt:%s%b" "${DIM}" "$wt_name" "$RESET")")
fi

# Open PR for current branch, colored by review state
if [ -n "$pr_num" ]; then
  case "$pr_state" in
    approved)          pr_color="$FG_GREEN";  pr_label="PR #${pr_num} approved" ;;
    changes_requested) pr_color="$FG_RED";    pr_label="PR #${pr_num} changes" ;;
    pending)           pr_color="$FG_YELLOW"; pr_label="PR #${pr_num} pending" ;;
    draft)             pr_color="$DIM";       pr_label="PR #${pr_num} draft" ;;
    *)                 pr_color="$FG_CYAN";   pr_label="PR #${pr_num}" ;;
  esac
  parts1+=("$(printf "%b%s%b" "$pr_color" "$pr_label" "$RESET")")
fi

# Model · effort · thinking
if [ -n "$model_name" ]; then
  model_seg="$(printf "%b%s%b" "${FG_BLUE}" "$model_name" "$RESET")"
  if [ -n "$effort" ]; then
    case "$effort" in
      max)        effort_color="$FG_RED" ;;
      xhigh)      effort_color="$FG_YELLOW" ;;
      high)       effort_color="$FG_WHITE" ;;
      medium|low) effort_color="$FG_GREEN" ;;
      *)          effort_color="$FG_WHITE" ;;
    esac
    model_seg="${model_seg} ${DOT} $(printf "%beffort:%s%b" "$effort_color" "$effort" "$RESET")"
  fi
  if [ "$thinking" = "true" ]; then
    model_seg="${model_seg} ${DOT} 🧠"
  fi
  parts1+=("$model_seg")
fi

# Agent name (when running with --agent)
if [ -n "$agent_name" ]; then
  parts1+=("$(printf "%bagent:%s%b" "${FG_CYAN}" "$agent_name" "$RESET")")
fi

# Output style (only when non-default)
if [ -n "$out_style" ] && [ "$out_style" != "default" ]; then
  parts1+=("$(printf "%bstyle:%s%b" "${DIM}" "$out_style" "$RESET")")
fi

# Claude Code version
if [ -n "$cc_version" ]; then
  parts1+=("$(printf "%bv%s%b" "${DIM}" "$cc_version" "$RESET")")
fi

# ══ LINE 2: telemetry ═════════════════════════════════════════════════════
parts2=()

# Context window usage with progress bar and window size
if [ -n "$used_pct" ]; then
  bar=$(progress_bar "$used_pct")
  color=$(color_by_pct "$used_pct")
  pct_str=$(printf "%.1f" "$used_pct" 2>/dev/null)
  if [ -n "$ctx_size" ]; then
    size_h=$(awk -v s="$ctx_size" 'BEGIN { if (s >= 1000000) printf "%gM", s/1000000; else printf "%gk", s/1000 }')
    parts2+=("$(printf "%bctx%b %s %b%s%%%b%b / %s%b" \
      "${DIM}" "$RESET" "$bar" "$color" "$pct_str" "$RESET" "${DIM}" "$size_h" "$RESET")")
  else
    parts2+=("$(printf "%bctx%b %s %b%s%%%b" "${DIM}" "$RESET" "$bar" "$color" "$pct_str" "$RESET")")
  fi
fi

# Session cost (Claude Code's own per-model-priced figure) + burn rate
if [ -n "$cost_usd" ]; then
  cost_str=$(awk -v c="$cost_usd" 'BEGIN { if (c < 1) printf "$%.3f", c; else printf "$%.2f", c }')
  cost_seg="$(printf "%b%s%b" "${BOLD}${FG_WHITE}" "$cost_str" "$RESET")"
  # Burn rate only once the session is >2 min old (avoids silly extrapolation)
  if [ -n "$dur_ms" ] && awk -v d="$dur_ms" 'BEGIN { exit !(d >= 120000) }'; then
    burn=$(awk -v c="$cost_usd" -v d="$dur_ms" 'BEGIN { printf "$%.2f/h", c / (d / 3600000) }')
    cost_seg="${cost_seg} ${DOT} $(printf "%b%s%b" "${FG_YELLOW}" "$burn" "$RESET")"
  fi
  parts2+=("$cost_seg")
fi

# Cache hit rate of the last API call (cache reads bill at 0.1x input price)
if [ -n "$cu_cr" ] || [ -n "$cu_cw" ] || [ -n "$cu_in" ]; then
  cache_pct=$(awk -v i="${cu_in:-0}" -v w="${cu_cw:-0}" -v r="${cu_cr:-0}" \
    'BEGIN { t = i + w + r; if (t > 0) printf "%.0f", r * 100 / t; else printf "" }')
  if [ -n "$cache_pct" ]; then
    ccolor=$(color_by_pct_inv "$cache_pct")
    parts2+=("$(printf "%bcache %b%s%%%b" "${DIM}" "$ccolor" "$cache_pct" "$RESET")")
  fi
fi

# Lines added/removed this session
if [ -n "$lines_add" ] || [ -n "$lines_del" ]; then
  if [ "${lines_add:-0}" != "0" ] || [ "${lines_del:-0}" != "0" ]; then
    parts2+=("$(printf "%b+%s%b%b/%b%b-%s%b" \
      "${FG_GREEN}" "${lines_add:-0}" "$RESET" "${DIM}" "$RESET" "${FG_RED}" "${lines_del:-0}" "$RESET")")
  fi
fi

# Session duration + share of time spent waiting on the API
if [ -n "$dur_ms" ] && [ "$dur_ms" != "0" ]; then
  dur_str=$(humanize_ms "$dur_ms")
  dur_seg="$(printf "%b⏱ %s%b" "${FG_CYAN}" "$dur_str" "$RESET")"
  if [ -n "$api_ms" ] && [ "$api_ms" != "0" ]; then
    api_pct=$(awk -v a="$api_ms" -v d="$dur_ms" 'BEGIN { printf "%.0f", a * 100 / d }')
    dur_seg="${dur_seg} $(printf "%b(api %s%%)%b" "${DIM}" "$api_pct" "$RESET")"
  fi
  parts2+=("$dur_seg")
fi

# Rate limits (Pro/Max): 5-hour and 7-day windows with reset countdowns
rate_parts=()
if [ -n "$five_pct" ]; then
  color=$(color_by_pct "$five_pct")
  label="$(printf "%b5h:%b%b%.0f%%%b" "${DIM}" "$RESET" "$color" "$five_pct" "$RESET")"
  if [ -n "$five_reset" ]; then
    now=$(date +%s)
    mins=$(( (five_reset - now) / 60 ))
    if [ "$mins" -gt 0 ]; then
      if [ "$mins" -ge 60 ]; then
        label="${label}$(printf "%b(%dh%02dm)%b" "${DIM}" $((mins / 60)) $((mins % 60)) "$RESET")"
      else
        label="${label}$(printf "%b(%dm)%b" "${DIM}" "$mins" "$RESET")"
      fi
    fi
  fi
  rate_parts+=("$label")
fi
if [ -n "$week_pct" ]; then
  color=$(color_by_pct "$week_pct")
  label="$(printf "%b7d:%b%b%.0f%%%b" "${DIM}" "$RESET" "$color" "$week_pct" "$RESET")"
  if [ -n "$week_reset" ]; then
    now=$(date +%s 2>/dev/null)
    days=$(( (week_reset - now) / 86400 ))
    if [ "$days" -gt 0 ]; then
      label="${label}$(printf "%b(%dd)%b" "${DIM}" "$days" "$RESET")"
    fi
  fi
  rate_parts+=("$label")
fi
if [ "${#rate_parts[@]}" -gt 0 ]; then
  rate_str=$(IFS=" "; echo "${rate_parts[*]}")
  parts2+=("$rate_str")
fi

# ══ LINE 3: ccusage cross-session costs (session / today / block / burn) ════
# Pinned version: exact pins resolve from bun's cache, no network. Verified
# 2026-06-11: prices claude-fable-5 exactly right incl. the 1h-cache premium.
ccusage_line=""
BUN="$HOME/.bun/bin/bun"
[ -x "$BUN" ] || BUN=$(command -v bun 2>/dev/null)
if [ -n "$BUN" ]; then
  ccusage_line=$(printf '%s' "$input" | "$BUN" x ccusage@20.0.11 statusline 2>/dev/null)
fi

# ── Emit all lines ───────────────────────────────────────────────────────────
join_parts() {
  local out="" part
  for part in "$@"; do
    if [ -z "$out" ]; then
      out="$part"
    else
      out="${out} $(printf "%b" "$SEP") ${part}"
    fi
  done
  printf "%b\n" "$out"
}

join_parts "${parts1[@]}"
[ "${#parts2[@]}" -gt 0 ] && join_parts "${parts2[@]}"
[ -n "$ccusage_line" ] && printf "%s\n" "$ccusage_line"
