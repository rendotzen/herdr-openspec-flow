#!/usr/bin/env bash
# tests/test_flow.sh — offline smoke & regression tests for herdr-openspec-flow.
# Uses temporary directories and stub binaries; makes zero network calls.
set -uo pipefail

REPO_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$REPO_ROOT"

PASS=0
FAIL=0

ok()   { echo "PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "FAIL: $1" >&2; FAIL=$((FAIL + 1)); }
check() {
  local name="$1"; shift
  if "$@" >/dev/null; then ok "$name"; else fail "$name"; fi
}

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# ------------------------------------------------------------------ 1. syntax
for f in bin/openspec-flow-start bin/openspec-flow-launcher bin/openspec-flow-ctl scripts/*.sh tests/test_flow.sh; do
  check "bash -n $f" bash -n "$f"
done

check "python3 py_compile bin/flow-monitor.py" python3 -m py_compile bin/flow-monitor.py

# -------------------------------------------------------------- 2. manifest
if python3 - <<'PY'
import os, tomllib
with open("herdr-plugin.toml", "rb") as fh:
    data = tomllib.load(fh)
for key in ("id", "name", "version", "min_herdr_version", "description"):
    assert data.get(key), f"missing required field: {key}"
assert "." not in data["id"] or all(c.isalnum() or c in "._:-" for c in data["id"])
action_ids = set()
for act in data.get("actions", []):
    aid = act["id"]
    assert "." not in aid, f"action id must not contain dot: {aid}"
    assert aid not in action_ids, f"duplicate action id: {aid}"
    action_ids.add(aid)
    cmd = act["command"]
    assert isinstance(cmd, list) and cmd
    if cmd[0] == "bash":
        assert os.path.isfile(cmd[1]), f"missing script: {cmd[1]}"
for pane in data.get("panes", []):
    cmd = pane["command"]
    assert isinstance(cmd, list) and cmd
    if cmd[0] == "bash":
        assert os.path.isfile(cmd[1]), f"missing pane script: {cmd[1]}"
PY
then ok "herdr-plugin.toml schema & paths"; else fail "herdr-plugin.toml schema & paths"; fi

# ----------------------------------------------------------- 3. event emitter
LOG="$TMP/events.log"
check "event-emitter out" bash scripts/event-emitter.sh out "proposal" "change registered: demo" --log "$LOG" --agent osflow-orchestrator
check "event-emitter handoff" bash scripts/event-emitter.sh out "loop #1" "osflow-implementer" --log "$LOG" --handoff
check "event-emitter in" bash scripts/event-emitter.sh in "progress" "1.1 done" --log "$LOG" --agent osflow-implementer
check "event-emitter valid jsonl" jq -e 'select(.direction == "out" and .handoff == true)' "$LOG" >/dev/null
if bash scripts/event-emitter.sh bogus "x" "y" --log "$LOG" 2>/dev/null; then
  fail "event-emitter rejects invalid direction"
else
  ok "event-emitter rejects invalid direction"
fi

# ------------------------------------------------------------ 4. flow monitor
STATE="$TMP/state.json"
cat > "$STATE" <<'JSON'
{
  "session": "2026-01-01T00:00:00Z",
  "mode": "hybrid",
  "preset": 8,
  "orchestrator": {"agent": "osflow-orchestrator", "kind": "opencode", "pane": "w1:p1"},
  "implementer": {"agent": "osflow-implementer", "kind": "opencode", "pane": "w1:p2", "model_mode": "auto", "started": false},
  "change": "demo-change",
  "loop": 1,
  "max_loops": 5,
  "status": "running"
}
JSON

check "flow-monitor stream --once" python3 bin/flow-monitor.py --log "$LOG" --state "$STATE" --once --no-color
check "flow-monitor grouped --once" python3 bin/flow-monitor.py --log "$LOG" --state "$STATE" --grouped --once --no-color
MISSING_OUT=$(python3 bin/flow-monitor.py --log "$TMP/nope.log" --state "$STATE" --grouped --once --no-color)
if grep -q "waiting" <<<"$MISSING_OUT"; then
  ok "flow-monitor grouped --once missing log message"
else
  fail "flow-monitor grouped --once missing log message"
fi

# ---------------------------------------------------------- 5. stub openspec
STUB_BIN="$TMP/bin"
mkdir -p "$STUB_BIN"
cat > "$STUB_BIN/openspec" <<'SH'
#!/usr/bin/env bash
case "$1" in
  --version) echo "2.4.1-stub" ;;
  validate)
    case "${STUB_VALIDATE_MODE:-valid}" in
      valid)     echo '{"items":[{"id":"demo-change","valid":true,"issues":[]}]}' ;;
      invalid)   echo '{"items":[{"id":"demo-change","valid":false,"issues":[{"level":"ERROR","path":"specs/","message":"bad delta"}]}]}' ;;
      empty)     echo '{"items":[]}' ;;
      malformed) echo 'NOT JSON AT ALL' ;;
    esac ;;
  list)
    case "${STUB_LIST_MODE:-done}" in
      done)    echo '{"changes":[{"name":"demo-change","completedTasks":3,"totalTasks":3,"status":"complete"}]}' ;;
      partial) echo '{"changes":[{"name":"demo-change","completedTasks":1,"totalTasks":3,"status":"in-progress"}]}' ;;
      null)    echo '{"changes":[{"name":"demo-change","completedTasks":null,"totalTasks":3,"status":"in-progress"}]}' ;;
    esac ;;
  status) echo '{"changeRoot":"openspec/changes/demo-change"}' ;;
  *) echo "{}" ;;
esac
SH
chmod +x "$STUB_BIN/openspec"

# ------------------------------------------------- 6. launcher dry-run tests
PROJ="$TMP/proj"
mkdir -p "$PROJ/openspec/changes/demo-change" "$PROJ/.herdr"
for preset in 1 7 8; do
  if PATH="$STUB_BIN:$PATH" HERDR_BIN_PATH="/nonexistent/herdr" bash bin/openspec-flow-launcher --mode 1 --preset "$preset" --impl-model auto --intent "test" --cwd "$PROJ" --caller-pane "w1:p1" --dry-run >/dev/null 2>&1; then
    ok "launcher --dry-run preset $preset"
  else
    fail "launcher --dry-run preset $preset"
  fi
done

if PATH="$STUB_BIN:$PATH" bash bin/openspec-flow-launcher --mode 2>/dev/null; then
  fail "launcher rejects missing --mode value"
else
  ok "launcher rejects missing --mode value"
fi

# Ensure dry-run did not create planning/.opencode/opencode.json
if [ -e "$PROJ/planning/.opencode/opencode.json" ]; then
  fail "launcher --dry-run must not write opencode config"
else
  ok "launcher --dry-run does not write opencode config"
fi

# ----------------------------------------------------- 7. ctl tests (offline)
CTL_STATE="$PROJ/.herdr/openspec-flow.json"
CTL_LOG="$PROJ/.herdr/openspec-flow.log"
cat > "$CTL_STATE" <<JSON
{
  "session": "2026-01-01T00:00:00Z",
  "cwd": "$PROJ",
  "mode": "hybrid",
  "mode_num": 3,
  "preset": 8,
  "intent": "demo",
  "orchestrator": {"agent": "osflow-orchestrator", "kind": "opencode", "pane": "w1:p1"},
  "implementer": {
    "agent": "osflow-implementer",
    "kind": "opencode",
    "pane": "w1:p2",
    "model_mode": "auto",
    "started": false,
    "yolo": false,
    "pre_args": [],
    "fallback_model_args": [],
    "oc_cfg": "$PROJ/planning/.opencode/opencode.json"
  },
  "monitor": {"pane": "w1:p3"},
  "change": "demo-change",
  "loop": 0,
  "max_loops": 5,
  "log": "$CTL_LOG",
  "state": "$CTL_STATE",
  "ctl": "$REPO_ROOT/bin/openspec-flow-ctl",
  "status": "running"
}
JSON
: > "$CTL_LOG"

COMMON_ENV=(
  "PATH=$STUB_BIN:$PATH"
  "OPENSPEC_FLOW_CWD=$PROJ"
  "OPENSPEC_FLOW_STATE=$CTL_STATE"
  "OPENSPEC_FLOW_LOG=$CTL_LOG"
)

check "ctl status" env "${COMMON_ENV[@]}" bash bin/openspec-flow-ctl status
check "ctl doctor" env "${COMMON_ENV[@]}" bash bin/openspec-flow-ctl doctor
DOC_SECRET=$(env "${COMMON_ENV[@]}" JEV_API_KEY="jev_super_secret_test_value" bash bin/openspec-flow-ctl doctor)
if grep -q "JEV key detected" <<<"$DOC_SECRET" && ! grep -q "jev_super_secret_test_value" <<<"$DOC_SECRET"; then
  ok "ctl doctor detects JEV key without leaking value"
else
  fail "ctl doctor detects JEV key without leaking value"
fi

# pick-impl --dry-run must NOT write oc_cfg
PICK_OUT=$(env "${COMMON_ENV[@]}" bash bin/openspec-flow-ctl pick-impl --dry-run)
if grep -q "tier          : light" <<<"$PICK_OUT" && [ ! -e "$PROJ/planning/.opencode/opencode.json" ]; then
  ok "ctl pick-impl --dry-run picks light tier without writing disk"
else
  fail "ctl pick-impl --dry-run picks light tier without writing disk"
fi

# verify matrix
check "ctl verify passes on valid + complete" env "${COMMON_ENV[@]}" STUB_VALIDATE_MODE=valid STUB_LIST_MODE=done bash bin/openspec-flow-ctl verify demo-change
for case_spec in "invalid:done" "empty:done" "malformed:done" "valid:partial" "valid:null"; do
  vm="${case_spec%%:*}"; lm="${case_spec##*:}"
  if env "${COMMON_ENV[@]}" STUB_VALIDATE_MODE="$vm" STUB_LIST_MODE="$lm" bash bin/openspec-flow-ctl verify demo-change >/dev/null 2>&1; then
    fail "ctl verify must fail on validate=$vm list=$lm"
  else
    ok "ctl verify fails on validate=$vm list=$lm"
  fi
done

check "ctl note" env "${COMMON_ENV[@]}" bash bin/openspec-flow-ctl note "1.1 done"
check "ctl finish" env "${COMMON_ENV[@]}" bash bin/openspec-flow-ctl finish demo-change
if env "${COMMON_ENV[@]}" bash bin/openspec-flow-ctl stall "cap hit" >/dev/null 2>&1; then
  fail "ctl stall must exit 3"
else
  rc=$?
  [ "$rc" -eq 3 ] && ok "ctl stall exits 3" || fail "ctl stall expected exit 3, got $rc"
fi

check "patch-openspec-kimchi --help" bash scripts/patch-openspec-kimchi.sh --help
check "openspec-flow-start --help" bash bin/openspec-flow-start --help

# ------------------------------------------------------- 8. secret hygiene
if git grep -nE "(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|nace_sk_[A-Za-z0-9]+)" >/dev/null 2>&1; then
  fail "potential secret found in tracked files"
else
  ok "no secrets found in tracked files"
fi

echo
echo "Summary: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
