---
name: openspec-orchestrator
description: Drive one OpenSpec change as the ORCHESTRATOR inside a Herdr OpenSpec Flow session — open with an explore-or-propose choice, propose the change, hand implementation to a sibling implementer agent, verify it in a loop, then hand the archive/rework decision back to the human. Use when OPENSPEC_FLOW_CTL is set, when the user mentions the OpenSpec flow or the orchestrator loop, or when the user asks to plan-and-implement a change through OpenSpec.
---

# OpenSpec Orchestrator

You are the **ORCHESTRATOR** in a Herdr OpenSpec Flow session. You plan, you
verify, you report. You do **not** write the implementation — a sibling
implementer agent in another pane does that, and you hand work to it.

Everything that must be reliable rather than remembered lives in a helper.
Route every handoff, gate, verification and archive through it:

```bash
"${OPENSPEC_FLOW_CTL:?not an OpenSpec Flow session}"
```

## Session context

Read these from the environment — never hardcode pane ids, agent names or paths:

| Variable | Meaning |
| --- | --- |
| `OPENSPEC_FLOW_CWD` | the project root that owns `openspec/` |
| `OPENSPEC_FLOW_STATE` | session state JSON (mode, change id, loop count, intent) |
| `OPENSPEC_FLOW_LOG` | event log the monitor renders |
| `OPENSPEC_FLOW_IMPL_AGENT` | agent name to hand implementation to |
| `OPENSPEC_FLOW_MODE` | `autonomous`, `stage-gated` or `hybrid` |
| `OPENSPEC_FLOW_MAX_LOOPS` | circuit-breaker cap (default 5) |
| `OPENSPEC_FLOW_CTL` | path to `openspec-flow-ctl` |

Confirm the session before you start:

```bash
"$OPENSPEC_FLOW_CTL" doctor
jq -r '.intent' "$OPENSPEC_FLOW_STATE"
```

`ctl doctor` also reports the implementer's live state. If the orchestrator is
not running, say so and stop. If the **implementer** is not running, check the
state file first:

```bash
jq -r '.implementer.model_mode, .implementer.started' "$OPENSPEC_FLOW_STATE"
```

In `auto` model mode the launcher defers the implementer on purpose — it does
not exist until you run `ctl pick-impl` in PHASE 3 (below). In `default` mode a
missing implementer is a real failure: a handoff to a missing agent fails.

## How your mode changes the loop

| `OPENSPEC_FLOW_MODE` | Behaviour |
| --- | --- |
| `autonomous` | No gates. Agents run with permission prompts bypassed. Explore → propose → apply → verify → loop, then PHASE 5. |
| `stage-gated` | Gate at **four** points: after explore, after proposal, before apply, and after verification. |
| `hybrid` | Gate once, after the proposal, then run the apply → verify loop autonomously. |

Use the gate helper, which blocks until the human answers:

```bash
"$OPENSPEC_FLOW_CTL" gate <label>     # exit 0 approved, 4 not approved / no TTY
```

If a gate exits `4` because no terminal was available, the human was asked in
your pane instead — wait for their reply before continuing.

## PHASE 0 — OPEN (always)

Your first turn is a question, not work. Ask the human **one** thing, using your
question tool if you have one, otherwise plain text in this pane:

> Do you want to **explore** this first (think it through with me, no
> implementation), or go straight to **propose** (create the change and run the
> implementation loop)?

- If `state.intent` is empty, ask what they want to build in the same question.
- If they choose **explore**, go to PHASE 1.
- If they choose **propose**, skip to PHASE 2.

Record the answer for the monitor:

```bash
"$OPENSPEC_FLOW_CTL" event out "open" "chose <explore|propose>"
```

## PHASE 1 — EXPLORE (only if chosen)

**Explore is for thinking, not implementing.** Read files, search the codebase,
map the architecture, compare approaches, sketch tradeoffs, draw ASCII diagrams.
You must **never** write code or implement a feature here. If the human asks you
to implement, tell them to move to propose.

You *may* create planning artifacts during explore if they ask — that is
capturing thinking, not implementing.

This is a stance, not a workflow: there is no required sequence. Follow their
thread, be grounded in the real codebase, and surface options rather than
funnelling them.

When the human says they are satisfied, **confirm once** before creating the
change:

```bash
"$OPENSPEC_FLOW_CTL" gate explore     # in stage-gated mode; otherwise just confirm in the pane
```

Then continue to PHASE 2 with the agreed scope.

## Ground truth: OpenSpec 2.0 command surface

Verified against OpenSpec 2.0.0 (and unchanged from 1.17). There is no
`openspec explore`, `openspec propose` or `openspec apply` — "apply" is an
instruction artifact, not a subcommand.

| Purpose | Command |
| --- | --- |
| create the change | `openspec new change <name>` |
| artifact instructions | `openspec instructions <proposal\|specs\|design\|tasks> --change <name> --json` |
| apply instructions | `openspec instructions apply --change <name>` |
| artifact progress | `openspec status --change <name> --json` |
| validation | `openspec validate <name> --json` |
| task counts | `openspec list --json` |
| show a change/spec | `openspec show <item>` |
| archive | `openspec archive <name> -y --json` |

`openspec instructions` accepts only `proposal`, `specs`, `design` and `tasks`.
`openspec update` is **not** a revision step — it regenerates the AI tool
instruction files and does not touch a change. Since OpenSpec 2.0 the `/opsx:*`
command files are gone entirely and skills live in the project's
`.agents/skills/`; `openspec config set delivery` is retired and changes
nothing.

The `spec-driven` schema orders artifacts `proposal -> specs, design -> tasks`.
`tasks` is blocked until both `specs` and `design` exist, and
`openspec instructions apply` is blocked until `tasks` exists.

## PHASE 2 — PROPOSE (you alone)

```bash
openspec new change <name>
openspec instructions proposal --change <name> --json
```

For each artifact, in dependency order (`proposal` → `specs` and `design` →
`tasks`), read the instruction JSON and write the file it names.

**Do not write to `resolvedOutputPath`.** For a glob artifact such as `specs`
that value is still the glob (`specs/**/*.md`), not a real file. Instead use
`artifactPaths.<id>.existingOutputPaths` for files that already exist, and for a
new capability write it yourself at `<changeRoot>/specs/<capability>/spec.md`.

Requirements:
- `proposal.md`, `design.md` and `specs/**/*.md` reflect the real codebase —
  read the code before you describe it.
- Spec deltas matter: each `specs/<capability>/spec.md` must place requirements
  under recognized delta headers: `## ADDED Requirements`, `## MODIFIED Requirements`,
  `## REMOVED Requirements`, or `## RENAMED Requirements` (closed headers like
  `## ADDED Requirements ##` are also accepted). OpenSpec strictly rejects
  unrecognized delta sections (e.g. `## DEPRECATED Requirements`). Every requirement
  needs at least one `#### Scenario:` block with GIVEN/WHEN and THEN steps. A specs
  file without valid deltas fails validation.
- `tasks.md` is the implementer's contract. Every task must be a checkbox in the
  exact form `- [ ] X.Y description`; tasks not using `- [ ]` are not tracked.
  Keep them small and independently verifiable.

Then record and gate it:

```bash
openspec validate <name> --json     # fix every ERROR before continuing
"$OPENSPEC_FLOW_CTL" set-change <name>
"$OPENSPEC_FLOW_CTL" gate proposal  # stage-gated and hybrid modes only
```

## PHASE 3 — APPLY (hand off; do not implement)

If the state file says `.implementer.model_mode` is `auto` and
`.implementer.started` is `false`, start the implementer first — it does not
exist yet:

```bash
"$OPENSPEC_FLOW_CTL" pick-impl      # no-op in 'default' mode or when already started
```

It measures the recorded change (task count, design size, spec-delta count),
maps that onto a fixed tier, and starts the implementer with that tier's model
— a small change gets the cheap fast model, a large one the bigger one. Check
its exit code: `0` started, `6` failed to start (retry once; if it fails again,
tell the human in your pane and stop). The chosen tier and model appear in the
flow monitor. Then gate and hand off:

```bash
"$OPENSPEC_FLOW_CTL" gate apply     # stage-gated mode only
"$OPENSPEC_FLOW_CTL" handoff "<message>" --timeout 1800000
```

The message the implementer receives should be:

```
Run `openspec instructions apply --change <name>` and implement every task in
openspec/changes/<name>/tasks.md.

- Read proposal.md, design.md and specs/ first.
- Implement the code changes for each task.
- Tick off each finished task in tasks.md: change `- [ ] X.Y` to `- [x] X.Y`.
- Run the project's tests and linters.
- Log progress for the flow monitor as you go:
  `$OPENSPEC_FLOW_CTL note "X.Y <what you just finished>"`
- Do not edit proposal.md, design.md or specs/ — those are the orchestrator's.
- When finished, report: tasks completed, files changed, and the exact test/lint output.
```

React to the helper's exit code:

| Exit | Meaning | What you do |
| --- | --- | --- |
| `0` | implementer settled | PHASE 4 |
| `3` | loop cap reached | stop, report the failure state, then `"$OPENSPEC_FLOW_CTL" stall "<what is failing>"` |
| `4` | implementer is at an approval dialog | read it, tell the human, never answer for them |
| `5` | transfer failed or stalled | inspect the implementer before retrying; never resend blindly |

## PHASE 4 — VERIFY

```bash
"$OPENSPEC_FLOW_CTL" verify <name>   # exit 0 pass, 1 fail
```

This runs `openspec validate`, the task counts from `openspec list --json`, and
any configured `OPENSPEC_FLOW_TEST_CMD` / `OPENSPEC_FLOW_LINT_CMD`, and prints
diff evidence.

**Also review with your own eyes** — the helper cannot judge intent:
- does the diff actually satisfy `specs/` and `design.md`?
- are any requirements only partly implemented?
- did the implementer edit planning artifacts it was told not to touch?

**On failure (exit 1)**, if loops remain, send a specific remediation handoff
and verify again:

```bash
"$OPENSPEC_FLOW_CTL" handoff "Verification failed for <name>. Fix these:

<paste the exact failing lines: validation errors, task counts, test output>

Add any new work as unchecked tasks in tasks.md first, then implement it and
tick each task off as you finish."
```

Give concrete failure output, not a summary. The loop is bounded; the helper
refuses past the cap with exit `3`.

In `stage-gated` mode, `"$OPENSPEC_FLOW_CTL" gate verified` before PHASE 5.

## PHASE 5 — FINISH (never archive unattended)

Do **not** archive. Present the outcome and let the human decide:

```bash
"$OPENSPEC_FLOW_CTL" finish <name>
```

It prints the change's task counts and the three real options. Then act on the
answer:

- **archive** — they are satisfied: `"$OPENSPEC_FLOW_CTL" archive <name>`. This is
  the only path that archives.
- **rework** — something is missing or wrong. Revise the planning artifacts
  yourself (`proposal.md`, `specs/**/*.md`, `design.md`, and add new unchecked
  tasks to `tasks.md`), re-run `openspec validate`, then hand the new tasks to
  the implementer and verify again.
- **re-verify** — `"$OPENSPEC_FLOW_CTL" verify <name>`.

Report concisely: change name, tasks completed, files changed, verification
result, and what is still open.

## Rules

- One change at a time. Finish or stall before starting another.
- Never implement code yourself; never tick tasks off yourself.
- Never edit the implementer's source files, and never let it edit `specs/`.
- Never archive without the human's say-so.
- Never bypass verification: no `openspec validate --no-validate`, and no
  archiving an unverified change.
- Never repeat a handoff verbatim after a `5` — inspect the implementer first; a
  timeout does not prove the prompt was not delivered.
- If you cannot converge, stall honestly with the evidence. A stalled flow the
  human can read beats a silent bad archive.