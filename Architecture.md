# Architecture & Workflow Design Specification: `herdr-openspec-flow`



---

### 1. System Architecture & Topology

When invoked, the plugin creates a **3-pane layout** inside your active Herdr workspace, inheriting its current working directory (where `openspec/` lives):

```
+------------------------------------+------------------------------------+
|  TOP-LEFT: ORCHESTRATOR (Planner)  |   TOP-RIGHT: IMPLEMENTER (Worker)  |
|  (Higher model: agy, claude, codex)|   (Cheaper model: opencode, codex) |
|                                    |                                    |
|  - openspec explore                |  - openspec apply <change-id>      |
|  - openspec propose                |  - implements code changes         |
|  - verification & tests            |  - updates checklist in tasks.md   |
|  - openspec archive                |                                    |
+------------------------------------+------------------------------------+
|  BOTTOM PANE (Full Width): REAL-TIME ASCII FLOW VISUALIZER & LOG         |
|  [15:30] ── ORCHESTRATOR ──────────────────────> openspec explore       |
|  [15:31] ── ORCHESTRATOR ──────────────────────> proposal: screener    |
|  [15:32] ── ORCHESTRATOR ─── openspec apply ──> IMPLEMENTER            |
|  [15:35] <── IMPLEMENTER ─── completed ──────── ORCHESTRATOR (verify)   |
|  [15:36] ── ORCHESTRATOR ─── feedback (diff) ─> IMPLEMENTER (loop #2)  |
|  [15:39] ── ORCHESTRATOR ──────────────────────> ✓ ARCHIVED            |
+-------------------------------------------------------------------------+
```

---

### 2. Interactive Launcher Menu (`openspec-flow.start`)

**Trigger**: `herdr plugin action invoke openspec-flow.start` (or mapped to a keybinding in `~/.config/herdr/config.toml`).

The interactive terminal menu gathers all configuration up front before configuring panes:

1. **Autonomy Mode Selection**:
   - `[1] Fully Autonomous`: Runs explore → propose → apply → verify loop → archive hands-free.
   - `[2] Step-by-Step Manual`: Asks for user confirmation at each milestone.
   - `[3] Hybrid Approval Gate`: Explores and proposes, waits for your approval on `proposal.md` & `specs/`, then runs the apply → verify loop autonomously.
2. **Preset Agent Combo Selection**:
   - `1`: `agy` (left) + `opencode` (right) *(Default)*
   - `2`: `claude` (left) + `opencode` (right)
   - `3`: `codex` (left) + `opencode` (right)
   - `4`: `claude` (left) + `codex` (right)
   - `5`: `agy` (left) + `codex` (right)
   - `6`: `codex` (left) + `agy` (right)
3. **Change / Feature Intent Prompt**:
   - You type your feature request (e.g., `"Add Coinglass liquidation heatmap widget"`).

---

### 3. OpenSpec Protocol & Inter-Agent Coordination Loop

```mermaid
flowchart TD
    Start([User triggers action & enters intent]) --> Spawn[Split 3 panes & launch agents + ASCII monitor]
    Spawn --> Phase1[Orchestrator: openspec explore]
    Phase1 --> Phase2[Orchestrator: openspec propose]
    Phase2 --> Gate{Mode 2 or 3?}
    Gate -- Yes --> UserApproval[/User approves proposal/]
    Gate -- No --> Phase3
    UserApproval --> Phase3[Orchestrator emits apply event & prompts right pane]
    Phase3 --> Apply[Implementer runs: openspec apply <change-id>]
    Apply --> Wait[Herdr native wait: agent settles to idle]
    Wait --> Verify[Orchestrator runs full verification]

    subgraph Full_Verification [Verification Criteria]
        V1[1. Run project test suite & linters]
        V2[2. Review git diff against specs/ and design.md]
        V3[3. Check all items completed in tasks.md]
    end

    Verify --> Full_Verification
    Full_Verification --> Passed{All Checks Passed?}

    Passed -- Yes --> Archive[Orchestrator: openspec archive <change-id>]
    Archive --> Done([Flow Complete])

    Passed -- No --> LoopCheck{Loop Count < 5?}
    LoopCheck -- Yes --> Feedback[Update tasks.md with remediation items & prompt implementer]
    Feedback --> Apply
    LoopCheck -- No --> Stalled[Pause loop & prompt human in orchestrator pane]
```

#### Protocol Details:
- **Handoff Mechanism**: Herdr native API (`herdr agent prompt <implementer> "openspec apply <change-id>" --wait`) which blocks until the implementer agent settles to `idle` or `done`.
- **Feedback Mechanism**: If tests or requirements fail verification, the orchestrator updates `tasks.md` with unchecked/remediation tasks and re-prompts the implementer with specific failure logs.
- **Circuit Breaker**: Max **5 loops**. If not converging after 5 cycles, the orchestrator prints an alert to the bottom pane and pauses for user input.

---

### 4. Bottom Pane ASCII Art & Live Streamer

- **Driver**: A lightweight Python script (`flow-monitor.py`) running in the bottom pane.
- **Log Feed**: Streams `.herdr/openspec-flow.log` (created per session in the project root).
- **Format**: Dynamic ASCII arrows and state banners:
  ```text
  ┌── HERDR OPENSPEC FLOW ────────────────────────────────────────────────────────┐
  │ Mode: Hybrid | Preset: agy (Orchestrator) ──> opencode (Implementer)          │
  │ Change: coinglass-asset-screener                                              │
  └───────────────────────────────────────────────────────────────────────────────┘
  [15:30:02] ── ORCHESTRATOR ──────────────────────> 🔍 openspec explore: "coinglass screener"
  [15:31:18] ── ORCHESTRATOR ──────────────────────> 📝 proposal created: proposal.md, 4 specs
  [15:31:25] ── USER GATE ─────────────────────────> ✓ Proposal approved by human
  [15:32:00] ── ORCHESTRATOR ─── openspec apply ──> IMPLEMENTER
  [15:35:12] <── IMPLEMENTER ─── completed ──────── ORCHESTRATOR (verifying...)
  [15:36:04] ── ORCHESTRATOR ─── feedback (fail) ─> IMPLEMENTER (loop #2: 1 test failed)
  [15:38:40] <── IMPLEMENTER ─── completed ──────── ORCHESTRATOR (verifying...)
  [15:39:15] ── ORCHESTRATOR ──────────────────────> ✓ VERIFIED (tests pass, specs satisfied)
  [15:39:20] ── ORCHESTRATOR ──────────────────────> 📦 openspec archive coinglass-screener
  ```

---

### 5. Repository & Packaging Structure

The plugin and skills will be developed in:
`~/CodingMain/herdr-openspec-flow`

```text
~/CodingMain/herdr-openspec-flow/
├── herdr-plugin.toml           # Herdr plugin manifest declaring action openspec-flow.start
├── bin/
│   ├── openspec-flow-launcher  # Interactive menu & Herdr pane topology builder
│   └── flow-monitor.py         # ASCII flow streamer for the bottom pane
├── skills/
│   └── openspec-orchestrator/  # Skill instructions for the orchestrator model
│       └── SKILL.md            # Loop logic, tasks.md updates, verification & archive rules
└── scripts/
    ├── event-emitter.sh        # Helper for emitting flow events to the monitor
    └── link-skill.sh           # Installs skill into ~/.agents/skills/
```

- **Herdr Integration**: Linked via `herdr plugin link ~/CodingMain/herdr-openspec-flow`.
- **Agent Skill Integration**: Installed into `~/.agents/skills/openspec-orchestrator` and symlinked across all platform configurations (`~/.gemini/config/skills/`, `~/.claude/skills/`, etc.).

---
