#!/usr/bin/env bash
# Claude Code status line script
# Receives JSON via stdin; outputs a formatted status line with ANSI colors.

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

# ── Helper: build a compact visual progress bar (10 chars wide) ─────────────
progress_bar() {
  local pct="$1"
  local width=10
  local int_pct
  int_pct=$(printf "%.0f" "$pct" 2>/dev/null) || int_pct=0
  local filled=$(( int_pct * width / 100 ))
  [ "$filled" -gt "$width" ] && filled=$width
  local empty=$(( width - filled ))
  local color
  color=$(color_by_pct "$pct")
  local bar=""
  local i
  for (( i=0; i<filled; i++ )); do bar="${bar}█"; done
  for (( i=0; i<empty;  i++ )); do bar="${bar}░"; done
  printf "%b%s%b" "$color" "$bar" "$RESET"
}

# ── Parse JSON fields ────────────────────────────────────────────────────────
jq_get() { echo "$input" | jq -r "$1 // empty" 2>/dev/null; }

model_name=$(jq_get '.model.display_name')
version=$(jq_get '.version')
session_name=$(jq_get '.session_name')
vim_mode=$(jq_get '.vim.mode')
worktree_branch=$(jq_get '.worktree.branch')
used_pct=$(jq_get '.context_window.used_percentage')
remaining_pct=$(jq_get '.context_window.remaining_percentage')
ctx_window_size=$(jq_get '.context_window.context_window_size')
total_in=$(jq_get '.context_window.total_input_tokens')
total_out=$(jq_get '.context_window.total_output_tokens')
cache_write=$(jq_get '.context_window.current_usage.cache_creation_input_tokens')
cache_read=$(jq_get '.context_window.current_usage.cache_read_input_tokens')
five_pct=$(jq_get '.rate_limits.five_hour.used_percentage')
five_reset=$(jq_get '.rate_limits.five_hour.resets_at')
week_pct=$(jq_get '.rate_limits.seven_day.used_percentage')
week_reset=$(jq_get '.rate_limits.seven_day.resets_at')

# ── Cost estimation ──────────────────────────────────────────────────────────
# Pricing (per-million tokens) for claude-sonnet-4-x as a reasonable default:
#   Input: $3.00 / 1M   Cache write: $3.75 / 1M
#   Cache read: $0.30 / 1M   Output: $15.00 / 1M
cost=""
if [ -n "$total_in" ] && [ -n "$total_out" ]; then
  # Use awk for floating-point arithmetic
  cost=$(awk -v tin="$total_in" \
              -v tout="$total_out" \
              -v cw="${cache_write:-0}" \
              -v cr="${cache_read:-0}" \
  'BEGIN {
    cost = (tin / 1000000) * 3.00 \
         + (tout / 1000000) * 15.00 \
         + (cw  / 1000000) * 3.75 \
         + (cr  / 1000000) * 0.30;
    printf "$%.4f", cost
  }')
fi

# ── Project directory name ───────────────────────────────────────────────────
project_dir=$(jq_get '.workspace.project_dir')
[ -z "$project_dir" ] && project_dir=$(jq_get '.cwd')
project_basename=""
[ -n "$project_dir" ] && project_basename=$(basename "$project_dir")

# ── Assemble output ──────────────────────────────────────────────────────────
parts=()

# 0. Project directory name (first item)
if [ -n "$project_basename" ]; then
  parts+=("$(printf "%b%s%b" "${BOLD}${FG_BRIGHT_WHITE}" "$project_basename" "$RESET")")
fi

# 1. Session name (if set)
if [ -n "$session_name" ]; then
  parts+=("$(printf "%b%s%b" "${BOLD}${FG_CYAN}" "$session_name" "$RESET")")
fi

# 2. Vim mode (if active)
if [ -n "$vim_mode" ]; then
  case "$vim_mode" in
    INSERT) vim_color="${BG_GREEN}\033[30m" ;;
    NORMAL) vim_color="${BG_YELLOW}\033[30m" ;;
    *)      vim_color="${BG_RED}\033[30m" ;;
  esac
  parts+=("$(printf "%b %s %b" "$vim_color" "$vim_mode" "$RESET")")
fi

# 3. Worktree branch (if in a worktree)
if [ -n "$worktree_branch" ]; then
  parts+=("$(printf "%b⎇ %s%b" "${FG_MAGENTA}${BOLD}" "$worktree_branch" "$RESET")")
fi

# 4. Model name + version
if [ -n "$model_name" ]; then
  if [ -n "$version" ]; then
    parts+=("$(printf "%b%s%b %bv%s%b" "${FG_BLUE}" "$model_name" "$RESET" "${DIM}" "$version" "$RESET")")
  else
    parts+=("$(printf "%b%s%b" "${FG_BLUE}" "$model_name" "$RESET")")
  fi
fi

# 5. Context window usage with progress bar and window size
if [ -n "$used_pct" ]; then
  bar=$(progress_bar "$used_pct")
  color=$(color_by_pct "$used_pct")
  pct_str=$(printf "%.1f" "$used_pct" 2>/dev/null)
  if [ -n "$ctx_window_size" ]; then
    size_k=$(awk -v s="$ctx_window_size" 'BEGIN { printf "%gk", s/1000 }')
    ctx_part="$(printf "%bctx%b %s %b%s%%%b%b / %s%b" \
      "${DIM}" "$RESET" "$bar" "$color" "$pct_str" "$RESET" \
      "${DIM}" "$size_k" "$RESET")"
  else
    ctx_part="$(printf "%bctx%b %s %b%s%%%b" \
      "${DIM}" "$RESET" "$bar" "$color" "$pct_str" "$RESET")"
  fi
  parts+=("$ctx_part")
fi

# 6. Cost
if [ -n "$cost" ]; then
  parts+=("$(printf "%b%s%b" "${FG_WHITE}" "$cost" "$RESET")")
fi

# 7. Rate limits
rate_parts=()
if [ -n "$five_pct" ]; then
  five_int=$(printf "%.0f" "$five_pct" 2>/dev/null) || five_int=0
  color=$(color_by_pct "$five_pct")
  label="$(printf "%b5h:%b%b%.0f%%%b" "${DIM}" "$RESET" "$color" "$five_pct" "$RESET")"
  if [ -n "$five_reset" ]; then
    now=$(date +%s)
    mins=$(( (five_reset - now) / 60 ))
    if [ "$mins" -gt 0 ]; then
      label="${label}$(printf "%b(%dm)%b" "${DIM}" "$mins" "$RESET")"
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
  parts+=("$rate_str")
fi

# ── Print everything joined by the separator ─────────────────────────────────
output=""
for part in "${parts[@]}"; do
  if [ -z "$output" ]; then
    output="$part"
  else
    output="${output} $(printf "%b" "$SEP") ${part}"
  fi
done

printf "%b\n" "$output"
