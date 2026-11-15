# herdr-openspec-flow

![Herdr](https://img.shields.io/badge/herdr-%E2%89%A50.7.1-blue) ![OpenSpec](https://img.shields.io/badge/OpenSpec-1.17%20%7C%202.0-blueviolet) ![License](https://img.shields.io/badge/license-MIT-green) ![Platform](https://img.shields.io/badge/platform-linux%20%7C%20macos-lightgrey)

Automated [OpenSpec](https://openspec.dev) orchestration for
[Herdr](https://herdr.dev). One command turns your active workspace into a
three-pane planner/worker flow with a live ASCII monitor, then drives a change
through explore → propose → apply → verify → archive.

```
+---------------------------+---------------------------+
| ORCHESTRATOR (planner)    | IMPLEMENTER (worker)      |
| agy / claude / codex / pi | opencode / codex / agy / pi |
|                           |                           |
| - explore (§1)            | - openspec instructions   |
| - propose proposal/specs/ |   apply <change>          |
|   design/tasks            | - implements the changes  |
| - verification            | - ticks off tasks.md      |
| - archive                 |                           |
+---------------------------+---------------------------+
| FLOW MONITOR — full width, twin columns, live                  |
| ORCHESTRATOR (agy)              │ IMPLEMENTER (opencode)       |
| [16:50:34] explore  surveyed…   │                              |
| [16:51:02] loop #1 ─────────────┼────> IMPLEMENTER  handoff    |
|                                 │ [16:58:11] progress 1.1-1.2   |
| [16:58:11] <────────────────────┼── completed: all tasks ticked |
| [16:58:40] verified  passed     │                              |
| ▶ ORCHESTRATOR   verified: passed all checks                   |
+--------------------------------------------------------+
```

## Requirements

- Herdr ≥ 0.7.1, with the session running (`HERDR_ENV=1`)
- `openspec` ≥ 1.17 in the project (2.x is supported — see
  [OpenSpec 2.0 compatibility](#openspec-20-compatibility))
- `jq`, `python3`, and `bash`

## Why this plugin

Herdr already lets you split panes and run agents side by side — and other
plugins (e.g. Walkietalkie) do generic orchestrator/worker delegation. This
plugin is **spec-driven**: the plan is a real OpenSpec change, so the whole loop
has contracts a chat handoff doesn't.

- **The tasks file is the contract.** The implementer receives `tasks.md`
  checkboxes, not a chat summary — nothing gets lost in paraphrase.
- **Verification is mechanical.** `openspec validate`, task counts, your test
  and lint commands — checked every loop, not trusted.
- **Cost-aware apply.** Auto model mode sizes the implementer to the change:
  a 3-task fix gets the flash/haiku tier, a 60-task epic gets the big model.
- **Nothing archives unattended.** The loop can run itself; the archive decision
  never does.
- **You can see all of it.** The twin-column monitor shows handoffs as arrows,
  implementer progress per task, and every gate.

## Install

**From the Herdr plugin index** (once published — this repo carries the
`herdr-plugin` topic and a parseable `herdr-plugin.toml`):

```bash
herdr plugin install <owner>/herdr-openspec-flow
```

**From a local checkout** (development):

```bash
herdr plugin link /path/to/herdr-openspec-flow

# install the orchestrator skill where agents look for skills
scripts/link-skill.sh install     # or: status | uninstall

# add first-class Kimchi support to the OpenSpec CLI (see below)
scripts/patch-openspec-kimchi.sh apply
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

1. **Autonomy mode**
   - `1` **Fully autonomous** — agents run with permission prompts bypassed;
     explore → propose → apply → verify → loop, then the finish menu.
   - `2` **Stage-gated** — the same, but it confirms after explore, after the
     proposal, before apply, and after verification.
   - `3` **Hybrid approval** — confirm after the proposal, then run the
     apply → verify loop autonomously.
2. **Agent combo** — eight presets over `agy`, `claude`, `codex`, `opencode`,
   and the pi/kimchi family. Preset 7 runs `pi` with **GLM 5.3** as
   orchestrator and **GLM 5.3 Flash** as implementer. Preset 8 runs two
   `opencode` agents on the **free models**: `deepseek-v4.1-flash-free` (high
   reasoning) proposes, `mimo-v2.6-flash-free` applies — the whole flow costs
   nothing. Because opencode's TUI takes no `--model` flag, the launcher pins
   each agent's model through a per-agent `OPENCODE_CONFIG` file injected as
   pane env.
3. **Implementer model** — preset default (starts right away), or
   [auto](#implementer-model-selection) (deferred until the proposal exists,
   then sized to the change).
4. **Monitor view** — the twin-column sectioned view, or the append-only stream.
5. **Intent** — the change request in plain language, or blank to have the
   orchestrator ask.

The launcher then resolves your project, checks it has an OpenSpec root, and
builds the layout. If the pane you launched from is already running something
(an editor, another agent), the flow is built in a **new tab of the same
workspace** instead of overwriting your work.

### Permissions (YOLO)

In mode `1` the agents are launched with their CLI's own permission bypass, so
an autonomous run never stalls on an approval dialog. The flag per kind, taken
from each CLI's `--help`:

| Kind | Flag |
| --- | --- |
| `claude` | `--dangerously-skip-permissions` |
| `agy` | `--dangerously-skip-permissions` |
| `codex` | `--dangerously-bypass-approvals-and-sandbox` |
| `opencode` | `--auto` |

Modes `2` and `3` keep normal prompts, since the human is in the loop there.
`--yolo` forces it on for any mode and `--no-yolo` forces it off. The launcher
prints the exact flags it is about to use before it starts anything, and records
a `permissions` event in the flow log.

**The pi/kimchi family (preset 7) has no bypass flag.** `pi` — the Node build
of the kimchi family, same version and same config as your `kimchi` binary —
accepts neither `--yolo` nor `--auto`; those exist only in the compiled kimchi
binary, which Herdr cannot start or track (it is not a supported kind, and its
state extension does not load in the compiled build). Preset 7 therefore runs
`pi` with `--approve` (trust project-local files) plus the model selection, and
if the agent prompts for a permission mid-flow the handoff reports `blocked`
and you answer in the pane. The panes are also given
`PI_CODING_AGENT_DIR=~/.config/kimchi/harness`, without which `pi` cannot see
kimchi's models or auth.

`codex`'s flag is documented by its authors as "intended solely for running in
environments that are externally sandboxed". Herdr panes are not sandboxed,
and the implementer edits your real repository — treat that pair accordingly.

### Implementer model selection

The implementer does the mechanical part — implementing tasks from `tasks.md` —
so it rarely needs the orchestrator's model. With **auto** model selection the
launcher still splits the implementer pane but does not start the agent in it.
Once the proposal exists, the orchestrator runs:

```bash
"$OPENSPEC_FLOW_CTL" pick-impl
```

which measures the recorded change and starts the implementer with a model tier
chosen from **fixed rules** — deterministic, no AI decides:

| Tier | Rule (first match wins) | Model examples |
| --- | --- | --- |
| `light` | ≤ 4 tasks **and** no design.md **and** no delta specs | pi → `glm-5.3-flash`; claude → `haiku` |
| `heavy` | > 12 tasks, or design.md ≥ 150 lines, or ≥ 4 delta spec files | pi → `glm-5.3`; claude → `opus` |
| `standard` | everything else | pi → `glm-5.3-flash`; claude → `sonnet` |
| `preset` | change not found / zero trackable tasks — guess nothing | the preset's own model |

Kinds without a built-in model table (`codex`, `opencode`, `agy`) start with
their CLI's own default. Override any tier per project with
`<project>/.herdr/openspec-flow.models.json`:

```json
{
  "light":    { "pi": ["--model", "glm-4-flash"] },
  "standard": { "claude": ["--model", "sonnet"] },
  "heavy":    { "pi": ["--model", "glm-5.3"] }
}
```

An entry only needs to exist for the tier/kind you want to change; everything
else falls back to the built-ins. The chosen tier and model are recorded in the
session state and shown by `ctl status` and the flow monitor. In `default`
model mode `pick-impl` is a no-op — the launcher started the implementer with
the preset's model already.

### The finish step

Verification passing does **not** archive the change. The orchestrator runs:

```bash
"$OPENSPEC_FLOW_CTL" finish <change>
```

and then acts on your answer:

1. **archive** — satisfied; `openspec archive <change>` (the only archiving path)
2. **rework** — it revises the planning artifacts, adds tasks, hands them back
   to the implementer and verifies again
3. **re-verify** — just re-run the checks

Note that `openspec update` is **not** a revision step: it regenerates the AI
tool instruction files and does not touch a change.

| Flag | Effect |
| --- | --- |
| `--mode <1\|2\|3>` `--preset <1-8>` `--intent <text>` | skip the menu |
| `--impl-model default\|auto` | implementer starts now with the preset's model (**default**), or is deferred until the proposal exists and sized to the change |
| `--init` / `--no-init` | create an OpenSpec root without asking / never create one |
| `--cwd <path>` `--caller-pane <id>` | override what gets resolved |
| `--max-loops <n>` | circuit-breaker cap (default 5) |
| `--no-monitor` | skip the monitor pane |
| `--yolo` / `--no-yolo` | force permission bypass on/off (default: on for mode 1) |
| `--monitor-view grouped\|stream` | sectioned twin-column view (**default**) or one append-only arrow stream |
| `--yes` | skip the confirmation prompt |
| `--dry-run` | print the plan, touch nothing |

## The two monitor views

`flow-monitor.py` renders the session event log in one of two ways. Both read
the same append-only log, so you can replay either one at any time:

**`--grouped` (default)** — `ORCHESTRATOR` on the left, `IMPLEMENTER` on the
right, with cross-agent handoffs drawn as arrows at the divider:

```
| [17:33:12] proposal  change registered  |                                  |
| [17:34:05] loop #1 ─────────────────────┼────> IMPLEMENTER  handoff        |
|                                         | [17:36:48] progress 1.1-1.2 done |
| [17:38:44] <────────────────────────────┼── completed: all tasks ticked    |
```

Rows stay in a single merged chronology — only the column differs — so a retry
stays visibly adjacent to the failure that caused it. The newest event is also
echoed at full width in a footer, since each column is only half the pane.
Trade-off: it redraws in place, so the pane keeps no scrollback.

**`--stream`** — one chronological arrow log (`── ORCHESTRATOR ──> …`),
append-only, so the pane keeps full scrollback. Pick it with
`--monitor-view stream`, or `OPENSPEC_FLOW_MONITOR_VIEW=stream`.

The implementer column is filled by `openspec-flow-ctl note "<progress>"`, which
the handoff prompt asks the implementer to call as it finishes tasks. Without
those events a column can only show that the agent settled.

## OpenSpec project setup

If the launcher finds no `openspec/` root it offers to create one:

```
No OpenSpec root in /path/to/project.
Initialise it now with tools: antigravity,opencode,kimchi ? [Y/n]
```

The tool list comes from your preset (`agy` → `antigravity`; `claude`, `codex`
and `opencode` use their own id) plus `kimchi`. Nothing is written without
confirmation unless you pass `--init`. Override the whole list with
`OPENSPEC_FLOW_INIT_TOOLS`.

### Kimchi & Pi support

OpenSpec 1.17 ships a native adapter for `pi` (the Node build of the kimchi
family), which writes to `.pi/skills/`. However, it ships **no Kimchi adapter**:
`openspec init --tools kimchi` fails with `Invalid tool(s)`, and the nearest
alias (`kimi`) writes to `.kimi/`, which Kimchi does not read. Kimchi reads
project skills from `.kimchi/skills/`.

`scripts/patch-openspec-kimchi.sh` adds a first-class `Kimchi` tool to the
installed CLI. OpenSpec's entire registry is one exported array — `AI_TOOLS` in
`dist/core/config.js` — from which `--tools` validation
(`getToolsWithSkillsDir()`), the interactive picker, and the skills output path
(`path.join(project, tool.skillsDir, 'skills')`) all derive. So one entry is a
complete adapter:

```js
{ name: 'Kimchi', value: 'kimchi', available: true, successLabel: 'Kimchi', skillsDir: '.kimchi' },
```

```bash
scripts/patch-openspec-kimchi.sh status   # is it patched?
scripts/patch-openspec-kimchi.sh apply    # patch (idempotent)
scripts/patch-openspec-kimchi.sh revert   # restore the backup
```

`openspec init . --tools kimchi` then works and `kimchi` appears in the
interactive picker, producing:

```
openspec/{config.yaml, changes/, changes/archive/, specs/}
.kimchi/skills/openspec-{explore,propose,apply-change,archive-change,update-change,sync-specs}/SKILL.md
```

**Caveat — the standalone binary.** OpenSpec's standalone installer ships a
compiled binary that cannot be patched, and if it comes first on PATH it
**shadows** the npm install (the patch reports PATCHED while the default
`openspec` command ignores it). `patch-openspec-kimchi.sh status` detects this
and warns. Make sure `command -v openspec` resolves to the npm install before
patching. The launcher tolerates an unpatched CLI either way: it drops `kimchi`
from the tool list, warns, and continues.

Kimchi registers no slash-command adapter, so the CLI reports
`Commands skipped for: kimchi (no adapter)` — expected, since Kimchi consumes
skills rather than OpenSpec's command files.

The script edits a **globally installed npm package**, so a later
`npm i -g @fission-ai/openspec` overwrites it — re-run `apply` after an upgrade.
The launcher tolerates an unpatched CLI: it drops `kimchi` from the tool list,
warns, and continues, so the flow never depends on the patch being present.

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
| `bin/openspec-flow-ctl` | session helper: `handoff`, `pick-impl`, `verify`, `archive`, `gate`, `stall`, `status`, `doctor` |
| `bin/flow-monitor.py` | ASCII flow visualizer (stdlib only) |
| `scripts/event-emitter.sh` | appends structured flow events (JSON Lines) |
| `scripts/link-skill.sh` | installs the skill into agent configs |
| `scripts/patch-openspec-kimchi.sh` | adds native `kimchi` support to the OpenSpec CLI |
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

## OpenSpec 2.0 compatibility

OpenSpec 2.0.0 (released 2026-11-11) is supported. Everything this plugin
drives is unchanged in 2.0: `new change`, `instructions <artifact|apply>`,
`status`, `list`, `show`, `validate`, `archive -y --json`, `init --tools`, and
the whole artifact model (`proposal.md`, `design.md`, `specs/`, `tasks.md`,
`.openspec.yaml`, `changes/archive/YYYY-MM-DD-<name>`, the
`## ADDED|MODIFIED|REMOVED|RENAMED Requirements` delta headers, and `- [ ]` /
`- [x]` task checkboxes).

What 2.0 changes, and what it means here:

- **`/opsx:*` command files are removed** — skills-only delivery, installed in
  the project's `.agents/skills/`. The orchestrator skill this plugin installs
  (`scripts/link-skill.sh`) was already skills-based; nothing to migrate.
- **`openspec config set delivery` is retired** — it warns and changes nothing.
  Older instructions that suggested switching delivery early are gone from the
  skill; do not rely on the setting.
- **Amazon Q tool dropped** (`--tools amazon-q` maps to `kiro`). Not used by any
  preset here.
- **The Kimchi patch survives 2.0** — `AI_TOOLS` keeps its entry shape and the
  `value: 'kilocode'` anchor (`scripts/patch-openspec-kimchi.sh` re-verified).
  Re-run `apply` after upgrading the CLI, as always. Note 2.0 moved `kimi`'s
  output dir to `.kimi-code/`; the Kimchi entry is unaffected (it defines its
  own `.kimchi`).
- npm installs of 2.0 need Node ≥ 22.12, or use the standalone installer.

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