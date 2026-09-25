#!/usr/bin/env bash
# event-emitter.sh — append one flow event to the session log as JSON Lines.
#
# The emitter owns semantics only (who spoke, to whom, what happened); the
# ASCII presentation lives in bin/flow-monitor.py. Keeping the shape structured
# means the monitor can re-render a session in full from the log at any time.
#
# Usage:
#   event-emitter.sh <direction> <label> <message> [options]
#
#   direction   out    orchestrator -> implementer (or the OpenSpec CLI)
#               in     implementer  -> orchestrator
#               gate   human approval gate
#               system harness/session notices
#   label       short slot text, e.g. "openspec apply", "completed", "verify"
#   message     free text
#
# Options:
#   --log <path>    log file (default: $OPENSPEC_FLOW_LOG, else ./.herdr/openspec-flow.log)
#   --agent <name>  acting agent name
#   --data <json>   extra structured payload (must be a JSON object)
#   --status <s>    session status to stamp, e.g. running|verifying|archived
#   --handoff       mark this event as a cross-agent handoff, so a sectioned
#                   viewer can draw it as a directional arrow between the two
#                   agents instead of filing it under one of them
#
# Exit: 0 on write, 2 on usage error. Never fails the caller's flow.
set -uo pipefail

usage() {
  # Print the leading comment block only, stopping at the first code line.
  awk 'NR > 1 { if (/^#/) { sub(/^# ?/, ""); print; next } else exit }' "$0"
  exit "${1:-0}"
}

direction="" label="" message=""
log_path="" agent="" data="{}" status="" handoff=0
positional=0

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage 0 ;;
    --log)     log_path="${2:-}"; shift 2 ;;
    --agent)   agent="${2:-}";    shift 2 ;;
    --data)    data="${2:-}";     shift 2 ;;
    --status)  status="${2:-}";   shift 2 ;;
    --handoff) handoff=1;         shift ;;
    --)        shift; break ;;
    -*)        echo "event-emitter: unknown option $1" >&2; usage 2 ;;
    *)
      case $positional in
        0) direction="$1" ;;
        1) label="$1" ;;
        2) message="$1" ;;
        *) echo "event-emitter: unexpected extra argument $1" >&2; usage 2 ;;
      esac
      positional=$((positional + 1)); shift ;;
  esac
done

[ "$positional" -ge 3 ] || { echo "event-emitter: needs <direction> <label> <message>" >&2; usage 2; }

case "$direction" in
  out|in|gate|system) ;;
  *) echo "event-emitter: direction must be out|in|gate|system (got '$direction')" >&2; exit 2 ;;
esac

# jq is required to keep the payload well-formed; without it, emit a minimal
# record rather than corrupting the log that the monitor parses.
if ! command -v jq >/dev/null 2>&1; then
  printf '{"ts":"%s","direction":"%s","label":"%s","message":"","error":"jq not found"}\n' \
    "$(date +%H:%M:%S)" "$direction" "$label" >> "${log_path:-${OPENSPEC_FLOW_LOG:-.herdr/openspec-flow.log}}" 2>/dev/null || true
  exit 0
fi

[ -n "$data" ] || data="{}"
printf '%s' "$data" | jq -e 'type == "object"' >/dev/null 2>&1 || data="{}"

if [ -z "$log_path" ]; then
  log_path="${OPENSPEC_FLOW_LOG:-.herdr/openspec-flow.log}"
fi

mkdir -p "$(dirname "$log_path")" 2>/dev/null || true

now_iso=$(date -u +%Y-%m-%dT%H:%M:%SZ)
now_ts=$(date +%H:%M:%S)

if ! jq -cn \
      --arg ts "$now_ts" \
      --arg iso "$now_iso" \
      --arg direction "$direction" \
      --arg label "$label" \
      --arg message "$message" \
      --arg agent "$agent" \
      --arg status "$status" \
      --argjson data "$data" \
      --argjson handoff "$handoff" \
      '{
         ts: $ts, iso: $iso, direction: $direction, label: $label,
         message: $message, data: $data
       }
       + (if $agent   != "" then {agent:  $agent}  else {} end)
       + (if $status  != "" then {status: $status} else {} end)
       + (if $handoff == 1 then {handoff: true}   else {} end)' >> "$log_path" 2>/dev/null; then
  # Structured write failed (bad --data, unwritable log). Fall back to a
  # plain-text line so the human still sees the event on the monitor.
  printf '[%s] %s (%s): %s\n' "$now_ts" "$direction" "$label" "$message" >> "$log_path" 2>/dev/null || true
fi

exit 0