# herdr-openspec-flow

Automated OpenSpec orchestration plugin and workflow for Herdr.

## Architecture & Layout

This plugin sets up a 3-pane workflow:
- **Top-Left (Orchestrator)**: Higher model (agy, claude, codex) managing OpenSpec explore, propose, verification, and archive.
- **Top-Right (Implementer)**: Worker model (opencode, codex) executing `openspec apply`.
- **Bottom (Flow Visualizer)**: Real-time ASCII art stream & communication log.

## Directory Structure

- `bin/`: Executables and scripts (launcher menu, flow monitor)
- `skills/openspec-orchestrator/`: Orchestrator skill definition (`SKILL.md`)
- `scripts/`: Helper utilities (event emitter, skill linker)
- `herdr-plugin.toml`: Herdr plugin manifest
