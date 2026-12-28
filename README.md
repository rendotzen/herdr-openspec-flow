# herdr-openspec-flow

[![CI](https://github.com/rendotzen/herdr-openspec-flow/actions/workflows/ci.yml/badge.svg)](https://github.com/rendotzen/herdr-openspec-flow/actions/workflows/ci.yml)
![Herdr](https://img.shields.io/badge/herdr-%E2%89%A50.7.1-blue)
![OpenSpec](https://img.shields.io/badge/OpenSpec-1.17%20%7C%202.x-blueviolet)
![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-linux%20%7C%20macos-lightgrey)

Automated [OpenSpec](https://openspec.dev) orchestration plugin for [Herdr](https://herdr.dev). One command turns your active Herdr workspace into a three-pane **planner / worker / live monitor** workflow that drives a change through `explore → propose → apply → verify → archive` with mechanical verification gates, cost-aware model sizing, and a circuit breaker.

```text
+---------------------------+---------------------------+
| ORCHESTRATOR (planner)    | IMPLEMENTER (worker)      |
| agy / claude / codex / pi | opencode / codex / agy / pi |
|                           |                           |
| - explore (read-only)     | - openspec instructions   |
| - propose proposal/specs/ |   apply <change>          |
|   design/tasks            | - implements the changes  |
| - verification & review   | - ticks off tasks.md      |
| - human-approved archive  |                           |
+---------------------------+---------------------------+
| FLOW MONITOR — full width, twin columns, live         |
| ORCHESTRATOR (agy)              │ IMPLEMENTER (opencode)       |
| [16:50:34] explore  surveyed…   │                              |
| [16:51:02] loop #1 ─────────────┼────> IMPLEMENTER  handoff    |
|                                 │ [16:58:11] progress 1.1-1.2  |
| [16:58:11] <────────────────────┼── completed: all tasks ticked|
| [16:58:40] verified  passed     │                              |
| ▶ ORCHESTRATOR   verified: passed all checks                   |
+----------------------------------------------------------------+
```

## Why This Plugin

Generic multi-agent panes hand off prose summaries that drift. **herdr-openspec-flow** makes the workflow spec-driven:

- **The tasks file is the contract.** The implementer executes `tasks.md` checkboxes directly — nothing gets lost in paraphrase.
- **Mechanical verification.** Every loop validates `openspec validate --json` (strictly rejecting malformed/empty JSON), task completion counts, and optional test/lint commands.
- **Cost-aware model tiering.** Auto model mode sizes the implementer after the proposal exists: small fixes get light/free tiers, large changes get heavier tiers.
- **Human-in-the-loop safety.** Nothing archives unattended; a circuit breaker (default 5 loops) halts non-converging runs.
- **Zero-dependency live monitor.** Pure Python stdlib ASCII visualizer with twin-column handoff arrows (`--grouped`) and append-only scrollback mode (`--stream`).
- **8 agent presets** spanning `agy`, `claude`, `codex`, `opencode` (including an all-free preset), and `pi`/`kimchi` GLM models.

## Requirements

- [Herdr](https://herdr.dev) ≥ 0.7.1, running inside an active Herdr session (`HERDR_ENV=1`)
- `openspec` ≥ 1.17 (2.x supported — verified against `2.4.1`)
- `jq`, `python3`, and `bash`

## How to Use on Herdr

### 1. Install the plugin

From GitHub (official Herdr plugin registry via the `herdr-plugin` topic):

```bash
herdr plugin install rendotzen/herdr-openspec-flow
```

Optional — install the `openspec-orchestrator` skill into your global agent skill directories (`~/.agents/skills/`, `~/.claude/skills/`, `~/.gemini/config/skills/`):

```bash
herdr plugin action invoke openspec-flow.install-skill
```

*(Note: the launcher also passes the skill path directly to the orchestrator at kickoff, so the workflow works even if you skip this step.)*

For local development from a checkout:

```bash
git clone https://github.com/rendotzen/herdr-openspec-flow.git
herdr plugin link ./herdr-openspec-flow
```

### 2. Optional keybinding

Add this to `~/.config/herdr/config.toml` to launch the flow with a shortcut:

```toml
[[keys.command]]
key = "prefix+o"
type = "plugin_action"
command = "openspec-flow.start"
description = "OpenSpec Flow"
```

### 3. Start a workflow

Focus any pane inside your project directory and run:

```bash
herdr plugin action invoke openspec-flow.start
```

An interactive popup opens and asks for:

1. **Autonomy mode**
   - `1` **Fully autonomous** — permission prompts bypassed (except `pi`, which has no bypass flag); runs `explore → propose → apply → verify → loop`, then opens the finish menu.
   - `2` **Stage-gated** — confirms after explore, after proposal, before apply, and after verification.
   - `3` **Hybrid approval** *(default)* — confirms once after the proposal, then runs `apply → verify` autonomously.
2. **Agent preset** (`orchestrator ← left | implementer → right`):
   - `1`: `agy` + `opencode` *(default)*
   - `2`: `claude` + `opencode`
   - `3`: `codex` + `opencode`
   - `4`: `claude` + `codex`
   - `5`: `agy` + `codex`
   - `6`: `codex` + `agy`
   - `7`: `pi` (`glm-5.3`) + `pi` (`glm-5.3-flash`) — shares `~/.config/kimchi/harness`
   - `8`: `opencode` (`deepseek-v4.1-flash-free#high`) + `opencode` (`mimo-v2.6-flash-free`) — all-free flow
3. **Implementer model**
   - `1` **Preset default** — starts immediately with the preset's model.
   - `2` **Auto rule-based** — defers launching the implementer until the proposal exists, then sizes it deterministically via `openspec-flow-ctl pick-impl`.
4. **Monitor view**
   - `1` **Twin columns** *(default)* — live `ORCHESTRATOR | IMPLEMENTER` view with directional handoff arrows.
   - `2` **Arrow stream** — append-only chronological log (preserves terminal scrollback).
5. **Change intent** — plain-language description, or blank to let the orchestrator ask in its pane.

If the pane you launched from is busy, the plugin builds the 3-pane topology in a **new tab** of the same workspace instead of touching your active process. If the project has no `openspec/` root yet, it offers to initialize one.

### 4. Monitor, inspect, and finish

```bash
# Check live session & OpenSpec change status
herdr plugin action invoke openspec-flow.status

# Diagnose environment, OpenSpec root, implementer state, and routing keys
herdr plugin action invoke openspec-flow.doctor

# Replay a session log anytime
python3 bin/flow-monitor.py --log .herdr/openspec-flow.log --state .herdr/openspec-flow.json --grouped --once
```

When verification passes, the orchestrator runs `openspec-flow-ctl finish <change>` and stops so **you** decide:

1. **archive** — `openspec-flow-ctl archive <change>`
2. **rework** — revise planning artifacts, add tasks, hand back to the implementer, and re-verify
3. **re-verify** — re-run checks

Configure project test/lint commands so `verify` executes them automatically:

```bash
export OPENSPEC_FLOW_TEST_CMD="npm test"
export OPENSPEC_FLOW_LINT_CMD="npm run lint"
```

### 5. Uninstall

```bash
herdr plugin uninstall openspec-flow   # if installed from GitHub
herdr plugin unlink openspec-flow      # if linked locally
```

## Implementer Model Tiering

In `--impl-model auto` mode, `openspec-flow-ctl pick-impl` measures the proposal and selects a fixed tier deterministically:

| Tier | Rule (first match wins) | Built-in Examples |
| --- | --- | --- |
| `light` | ≤ 4 tasks, no `design.md`, and 0 delta specs | `pi`: `glm-5.3-flash` · `claude`: `haiku` · `opencode`: `mimo-v2.6-flash-free` |
| `heavy` | > 12 tasks, `design.md` ≥ 150 lines, or ≥ 4 delta specs | `pi`: `glm-5.3` · `claude`: `opus` · `opencode`: `deepseek-v4.1-flash-free#high` |
| `standard` | everything else | `pi`: `glm-5.3-flash` · `claude`: `sonnet` · `opencode`: `mimo-v2.6-flash-free` |
| `preset` | missing/zero trackable tasks | preset's own default |

Override any tier per project in `<project>/.herdr/openspec-flow.models.json`:

```json
{
  "light":    { "pi": ["--model", "glm-4-flash"] },
  "standard": { "claude": ["--model", "sonnet"] },
  "heavy":    { "pi": ["--model", "glm-5.3"] }
}
```

### How Preset 8 pins OpenCode models

Because the OpenCode TUI takes no `--model` flag and ignores `OPENCODE_CONFIG` env vars, Preset 8 writes project-local config files (`agent.build`):

- Orchestrator: `<project>/.opencode/opencode.json`
- Implementer: `<project>/planning/.opencode/opencode.json` (the implementer pane starts in `planning/`, where the nearest config wins)

Existing config files are left untouched. In `auto` mode, `pick-impl` rewrites the implementer's config only on a real launch (never on `--dry-run`).

## Permissions (YOLO Mode)

Mode `1` launches agents with their CLI's permission-bypass flag (`--yolo` / `--no-yolo` override for any mode):

| Kind | Flag |
| --- | --- |
| `claude`, `agy` | `--dangerously-skip-permissions` |
| `codex` | `--dangerously-bypass-approvals-and-sandbox` |
| `opencode` | `--auto` |
| `pi` | *(none — uses `--approve` to trust project files; may still prompt mid-flow)* |

> **Security note:** Herdr panes are not sandboxed. Only enable YOLO mode when you trust the repository and scope.

## Launcher CLI Flags

```bash
bin/openspec-flow-launcher \
  --mode <1|2|3> \
  --preset <1-8> \
  --impl-model <default|auto> \
  --intent "<change description>" \
  --monitor-view <grouped|stream> \
  --max-loops <n> \
  --init | --no-init \
  --yolo | --no-yolo \
  --no-monitor \
  --yes \
  --dry-run
```

## Optional: Native Kimchi Support for OpenSpec

OpenSpec natively supports `pi` but not `kimchi` (`.kimchi/skills/`). To patch a globally installed npm `@fission-ai/openspec` package:

```bash
scripts/patch-openspec-kimchi.sh status   # check patch status
scripts/patch-openspec-kimchi.sh apply    # apply idempotently
scripts/patch-openspec-kimchi.sh revert   # restore backup
```

Re-run `apply` after upgrading `@fission-ai/openspec`. If OpenSpec is unpatched (or shadowed by the standalone binary), the launcher drops `kimchi`, warns, and continues cleanly.

## Future Scope: Decision-Model Auto-Routing (JEV / Drex)

> **Planned for v0.3 (not yet active).** Full design note: [`docs/decision-model-routing.md`](docs/decision-model-routing.md).

A planned lightweight routing layer will optionally use System One decision models — **JEV** (TypeSafe AI) or **Drex** (Nace.AI) — to automatically switch model tiers at each execution stage (`explore`, `propose`, `apply`, `verify`, `rework`) whenever an API key is provided:

- Set `JEV_API_KEY` or `DREX_API_KEY` (also accepting `DREXX_API_KEY` as an alias).
- Optional selector: `OPENSPEC_FLOW_DECISION_PROVIDER=auto|jev|drex|none`.
- Zero-dependency fallback: when no key is set (or on timeout/error), existing deterministic rule-based tiering runs unchanged.
- Keys are read strictly from the environment and are never written to `.herdr/` state or logs.

`openspec-flow-ctl doctor` already detects whether these keys are configured without exposing their values.

## Testing

Run the offline smoke & regression suite (zero network calls, uses temporary directories and stub binaries):

```bash
bash tests/test_flow.sh
```

## Architecture & Repository Layout

| Path | Role |
| --- | --- |
| `herdr-plugin.toml` | Herdr manifest: actions `start`, `status`, `doctor`, `install-skill`, popup `launcher` |
| `bin/openspec-flow-start` | Action entrypoint; resolves caller project dir and opens launcher popup |
| `bin/openspec-flow-launcher` | Interactive menu, OpenSpec auto-init, 3-pane topology builder |
| `bin/openspec-flow-ctl` | Reliable loop helper: `handoff`, `pick-impl`, `verify`, `archive`, `gate`, `finish`, `stall`, `status`, `doctor` |
| `bin/flow-monitor.py` | Live ASCII visualizer (Python stdlib only; `--grouped` and `--stream`) |
| `scripts/event-emitter.sh` | Structured JSON Lines event emitter |
| `scripts/link-skill.sh` | Installs `openspec-orchestrator` into agent skill directories |
| `scripts/patch-openspec-kimchi.sh` | Optional native `kimchi` tool patch for `@fission-ai/openspec` |
| `skills/openspec-orchestrator/SKILL.md` | Orchestrator agent instructions (OpenSpec 2.x contract) |
| `docs/decision-model-routing.md` | Future scope spec for JEV / Drex decision-model auto-routing |
| `tests/test_flow.sh` | Offline smoke & regression tests (also run in GitHub Actions CI) |

Session state and event logs are stored per project in `.herdr/` (gitignored):

- `.herdr/openspec-flow.json` — mode, agents, panes, active change, loop count
- `.herdr/openspec-flow.log` — JSON Lines event stream rendered by the monitor

## Troubleshooting

- **`HERDR_ENV != 1`:** Run actions inside an active Herdr pane (`herdr plugin action invoke openspec-flow.start`).
- **`openspec` not found / `No OpenSpec root`:** Install `@fission-ai/openspec` or pass `--init` when launching.
- **Implementer stuck at approval prompt:** Exit code `4` (`blocked`). Inspect the implementer pane directly and answer the prompt.
- **Loop stopped at circuit breaker:** Exit code `3` (`stalled`). Inspect `herdr plugin action invoke openspec-flow.status`, fix or refine `tasks.md`, and re-run.

## OpenSpec 2.x Compatibility

Verified against OpenSpec `2.4.1` (and compatible with `1.17+`): `new change`, `instructions <artifact|apply>`, `status`, `list`, `show`, `validate --json`, `archive -y --json`, and `init --tools`.

## License

[MIT](LICENSE)
