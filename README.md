# herdr-openspec-flow

Automated OpenSpec orchestration for [Herdr](https://herdr.dev). One command
turns your active workspace into a three-pane planner/worker flow with a live
ASCII monitor, then drives a change through explore → propose → apply → verify →
archive.

```
+---------------------------+---------------------------+
| ORCHESTRATOR (planner)    | IMPLEMENTER (worker)      |
| agy / claude / codex      | opencode / codex / agy    |
|                           |                           |
| - explore (§1)            | - openspec instructions   |
| - propose proposal/specs/ |   apply <change>          |
|   design/tasks            | - implements the changes  |
| - verification            | - ticks off tasks.md      |
| - archive                 |                           |
+---------------------------+---------------------------+
| FLOW MONITOR — full width, real-time ASCII stream      |
| [16:50:34] ── ORCHESTRATOR ─── 🔍 explore ──> kickoff  |
| [16:51:02] ── ORCHESTRATOR ─── apply ──> IMPLEMENTER   |
| [16:58:11] <── IMPLEMENTER ─── completed ── ORCHESTR…  |
| [16:58:40] ── ORCHESTRATOR ─── ✓ verified ──> …        |
+--------------------------------------------------------+
```

## Requirements

- Herdr ≥ 0.7.1, with the session running (`HERDR_ENV=1`)
- `openspec` ≥ 1.6 in the project
- `jq`, `python3`, and `bash`

## Install

```bash
herdr plugin link ~/CodingMain/herdr-openspec-flow

# install the orchestrator skill where agents look for skills
scripts/link-skill.sh install     # or: status | uninstall
```

Then, from the project pane you want the flow in:

```bash
herdr plugin action invoke openspec-flow.start
```

Or bind a key in `~/.config/herdr/config.toml`:

```toml
[[keys.command]]
key = "prefix+o"
type = "plugin_action"
command = "openspec-flow.start"
description = "openspec flow"
```

## What the launcher asks

1. **Autonomy mode** — `1` fully autonomous, `2` step-by-step manual, `3` hybrid
   approval gate (propose, wait for your approval, then run autonomously).
2. **Agent combo** — six presets over `agy`, `claude`, `codex`, `opencode`.
3. **Intent** — the change request in plain language.

The launcher then resolves your project, verifies it has an OpenSpec root, and
builds the layout. If the pane you launched from is already running something
(an editor, another agent), the flow is built in a **new tab of the same
workspace** instead of overwriting your work.

## The loop

| Phase | Owner | Driven by |
| --- | --- | --- |
| explore | orchestrator | `openspec list`, `openspec show` |
| propose | orchestrator | `openspec new change`, `openspec instructions <artifact>` |
| apply | **implementer** | `openspec instructions apply`, then implements |
| verify | orchestrator | `openspec validate`, task counts, your test/lint commands |
| archive | orchestrator | `openspec archive <change> -y` |

Handoff is Herdr-native: `herdr agent prompt implementer … --wait` blocks until
the worker settles to `idle`, `done` or `blocked`.

**Circuit breaker.** The loop is capped (default 5 cycles). Past the cap the
helper refuses to start another cycle, marks the session `stalled`, and prints
an alert in the monitor instead of spinning forever.

**Verification** (`bin/openspec-flow-ctl verify`) checks that the change
validates, that `tasks.md` is fully ticked off, and — when you configure them —
that your tests and linters pass:

```bash
export OPENSPEC_FLOW_TEST_CMD="npm test"
export OPENSPEC_FLOW_LINT_CMD="npm run lint"
```

Unset commands are reported as *skipped*, never silently passed.

## Files

| Path | Role |
| --- | --- |
| `herdr-plugin.toml` | manifest: actions `openspec-flow.{start,status,doctor}`, the `launcher` popup pane |
| `bin/openspec-flow-start` | action entrypoint; resolves the project and opens the launcher popup |
| `bin/openspec-flow-launcher` | interactive menu (`--mode/--preset/--intent/--dry-run`) and topology builder |
| `bin/openspec-flow-ctl` | session helper: `handoff`, `verify`, `archive`, `gate`, `stall`, `status`, `doctor` |
| `bin/flow-monitor.py` | ASCII flow visualizer (stdlib only) |
| `scripts/event-emitter.sh` | appends structured flow events (JSON Lines) |
| `scripts/link-skill.sh` | installs the skill into agent configs |
| `skills/openspec-orchestrator/SKILL.md` | the orchestrator's instructions |

Session state and events live in `<project>/.herdr/` (gitignored):

- `.herdr/openspec-flow.json` — mode, agents, panes, change id, loop count
- `.herdr/openspec-flow.log` — the event stream the monitor renders

Useful commands:

```bash
herdr plugin action invoke openspec-flow.status   # session + change status
herdr plugin action invoke openspec-flow.doctor   # diagnose the environment
"$OPENSPEC_FLOW_CTL" verify <change>              # run the verification criteria
```

## Note on the OpenSpec command surface

`Architecture.md` §2–3 is written against `openspec explore` / `propose` /
`apply`, which **do not exist** in OpenSpec 1.6.0. This implementation maps that
intent onto the real CLI: exploration is agent reasoning plus `openspec list` /
`show`; proposing is `openspec new change` followed by
`openspec instructions {proposal,specs,design,tasks}`; and "apply" is
`openspec instructions apply`, which the *implementer* consumes. Only
`openspec archive` matches the original doc as written. See the Decision Log in
the implementation notes.

Full per-session reference for the planning agent:
`skills/openspec-orchestrator/SKILL.md`.