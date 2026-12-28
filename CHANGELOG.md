# Changelog

## 0.2.1 — 2026-12-28

- **Verification hardening (`bin/openspec-flow-ctl`):** `verify` now strictly
  rejects malformed or empty `openspec validate --json` output and non-numeric
  task counts instead of risking a false pass.
- **`pick-impl --dry-run` safety:** `pick-impl --dry-run` no longer mutates
  `planning/.opencode/opencode.json` for `opencode` presets; real runs now
  generate valid JSON via `jq` and record the pinned OpenCode model in state.
- **Launcher & monitor polish:** added missing-value flag guards and `jq`-built
  OpenCode configs in `openspec-flow-launcher`, fixed stale comments, removed
  unused import/no-op lines, and initialized monitor `state` mtime cleanly.
- **Plugin UX & docs:** added the `openspec-flow.install-skill` action to
  `herdr-plugin.toml`, updated Preset 8 docs to reflect project-local configs,
  added a complete Herdr usage guide to `README.md`, and documented future
  scope for JEV / Drex decision-model auto-routing in
  `docs/decision-model-routing.md` (with secret-safe key detection in
  `doctor`).
- **Tests & CI:** added offline smoke/regression suite (`tests/test_flow.sh`)
  and GitHub Actions workflow (`.github/workflows/ci.yml`).

## 0.2.0 — 2026-11-15

- **Auto implementer model** (`--impl-model auto` or the launcher menu): the
  implementer pane is created empty and the agent starts only after a proposal
  exists. `openspec-flow-ctl pick-impl` sizes the change — task count,
  design.md lines, spec-delta files — and starts the implementer on a fixed
  tier: light (≤4 tasks, no design), standard, heavy (>12 tasks / ≥150 design
  lines / ≥4 deltas). Built-in tables for pi (`glm-5.3-flash` / `glm-5.3`) and
  claude (`haiku` / `sonnet` / `opus`); per-project overrides in
  `.herdr/openspec-flow.models.json`. Tier and model are shown by `status` and
  the flow monitor.
- **OpenSpec 2.0 compatibility.** The CLI surface the plugin drives is
  unchanged in 2.0; skill ground truth retitled to 2.0 and the retired
  `config set delivery` recipe removed. The Kimchi patch's anchor verified
  against 2.0.0 source.
- **Launcher env fixes.** The session environment now reaches the orchestrator
  pane on every path: `tab create --env` for the new-tab fallback, and an
  in-shell export push for the reuse-caller path. Previously a flow launched
  into a fresh tab could leave the orchestrator without `OPENSPEC_FLOW_CTL`.
- Patch script warns when the standalone OpenSpec binary shadows the patched
  npm install.
- Fixed the unbalanced paren in `ctl status`'s monitor line, and jq `//`
  boolean handling in `pick-impl` / `status` (`false` was read as the default).

## 0.1.0 — 2026-09-26

- Initial plugin: `openspec-flow.start` action → launcher popup →
  orchestrator/implementer/monitor topology; handoff/verify/archive loop via
  `openspec-flow-ctl`; twin-column and stream monitor views; three autonomy
  modes with human gates; circuit breaker; seven agent presets including the
  pi/kimchi GLM family; YOLO permission bypass in autonomous mode; native
  Kimchi tool patch for the OpenSpec CLI; auto-init of the OpenSpec root.
