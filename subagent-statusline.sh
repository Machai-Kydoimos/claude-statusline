#!/usr/bin/env bash
# Claude Code subagent status line: one row per agent in the agent panel.
# Receives JSON via stdin and prints one {"id": …, "content": …} line per task:
#   {session_id, …, columns, tasks: [{id, name, type, agentType, status, description,
#    label, startTime, model, effort, contextWindowSize, tokenCount, tokenSamples, cwd}]}
# Claude Code runs it every 5 s while the panel shows agents, with a 5 s timeout, and
# keeps the default row for a task it leaves out, or for all of them if it fails.
#
# The content REPLACES the row's text — only the status icon stays — so it carries
# the name, the label (what the agent is doing, else its task), the elapsed time and
# the tokens itself. An empty content would hide the row, so it is never empty. The
# panel draws it through its ANSI parser, dimmed unless the row is selected.
#
# tokenCount is the agent's latest input plus all its output so far (the default
# row's "↓ N tokens"), an upper bound on how full its context is, hence "≤".
# tokenSamples holds the last 16 tokenCounts, one per 5 s refresh, so their spread
# gives a rate.
#
# Row: name · model effort · ↓tokens (ctx ≤N% of window) · +rate/s · elapsed · status │ label
# Pairs with ~/.claude/statusline.sh; registered as subagentStatusLine in settings.json.

exec jq -c '
  def ansi(code; s): "\u001b[\(code)m\(s)\u001b[0m";
  def clean: tostring | gsub("[[:cntrl:]]"; "");
  def hum: if . >= 1000000 then "\((. / 100000 | floor) / 10)M"
           elif . >= 10000 then "\(. / 1000 | floor)k"
           elif . >= 1000 then "\((. / 100 | floor) / 10)k" else "\(floor)" end;
  def pad2: tostring | if length < 2 then "0" + . else . end;
  def dur: floor | if . >= 3600 then "\(. / 3600 | floor)h\(. % 3600 / 60 | floor | pad2)m"
                   elif . >= 60 then "\(. / 60 | floor)m\(. % 60 | pad2)s" else "\(.)s" end;
  # "claude-opus-5-5" → "Opus 5.5"; an alias or unknown id passes through
  def model_name: [capture("^claude-(?<f>[a-z]+)-(?<v>[0-9]+(-[0-9](?![0-9]))?)")][0]
    | if . == null then null else "\(.f[0:1] | ascii_upcase)\(.f[1:]) \(.v | sub("-"; "."))" end;
  def effort_color: {max: 31, xhigh: 33, high: 37, medium: 32, low: 32}[.] // 37;
  (now * 1000) as $now
  | (.columns // 0) as $cols
  | .tasks[]? | select(.id != null)
  | ([.name, .agentType] | map(select(. != null and . != "") | clean)
     | first // "agent") as $name
  | ((.model // "") | clean) as $m
  | (if $m == "" then null else ($m | model_name) // $m end) as $model
  | ((.effort // "") | clean) as $effort
  | (.tokenCount // 0) as $tok
  | (.contextWindowSize // 0) as $win
  | (.tokenSamples // []) as $s
  | (if ($s | length) >= 2 then ($s[-1] - $s[0]) / ((($s | length) - 1) * 5) else 0 end) as $rate
  | (if .startTime then ($now - .startTime) / 1000 else null end) as $el
  | ((.status // "") | clean) as $status
  | ((.label // .description // "") | clean) as $label
  | ([ {v: $name, r: ansi(1; $name)} ]
     + (if $model == null then [] else
          [{v: ($model + (if $effort == "" then "" else " " + $effort end)),
            r: (ansi(34; $model)
                + (if $effort == "" then "" else " " + ansi($effort | effort_color; $effort) end))}]
        end)
     + (if $tok <= 0 then [] else
          [("↓\($tok | hum) tok"
            + (if $win <= 0 then "" else
                 ($tok * 100 / $win) as $p
                 | " (ctx \(if $p < 1 then "<1" else "≤\($p | floor)" end)% of \($win | hum))"
               end)) | {v: ., r: .}]
        end)
     + (if $rate > 0 then ["+\($rate | hum)/s" | {v: ., r: ansi(33; .)}] else [] end)
     + (if $el != null and $el >= 0 then [$el | dur | {v: ., r: ansi(36; .)}] else [] end)
     + (if $status == "" or $status == "running" then [] else [{v: $status, r: ansi(2; $status)}] end)
    ) as $parts
  | ($parts | map(.v) | join(" · ")) as $pv
  | ($parts | map(.r) | join(" " + ansi(2; "·") + " ")) as $pr
  | (if $cols > 0 then $cols - ($pv | length) - 3 else 1000 end) as $room
  | (if $label == "" or $room < 8 then ""
     elif ($label | length) <= $room then $label
     else $label[0:($room - 1)] + "…" end) as $lab
  | {id: (.id | tostring),
     content: ($pr + (if $lab == "" then "" else " " + ansi(2; "│") + " " + $lab end))}
'
