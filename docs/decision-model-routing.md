# Future Scope: Decision-Model Auto-Routing (JEV / Drex)

> **Status:** Planned future scope (v0.3 roadmap). Live API routing is **not active** in v0.2.1 — all sessions currently use deterministic rule-based implementer tiering (`openspec-flow-ctl pick-impl`).

## Goal

When a user supplies an API key for a System One decision model — **JEV** (TypeSafe AI) or **Drex** (Nace.AI) — `herdr-openspec-flow` will optionally replace fixed size thresholds with low-latency (50–500 ms) typed classification at execution stage boundaries. This lets the workflow automatically switch between fast/cheap and deep-reasoning models across stages without paying frontier-model tokens to make routing decisions.

## Environment Variables (Planned)

| Variable | Purpose |
| --- | --- |
| `JEV_API_KEY` | Enable **JEV** (TypeSafe AI) as the decision-model router |
| `DREX_API_KEY` | Enable **Drex** (Nace.AI) as the decision-model router |
| `DREXX_API_KEY` | Optional alias for `DREX_API_KEY` |
| `OPENSPEC_FLOW_DECISION_PROVIDER` | `auto` (default), `jev`, `drex`, or `none` (force deterministic rules) |

When neither key is set (or `OPENSPEC_FLOW_DECISION_PROVIDER=none`), **zero network calls** are made and the existing deterministic rules run unchanged.

`openspec-flow-ctl doctor` already detects whether these environment variables are present (reporting only provider names — never key values).

## Stage-Based Model Switching

| Stage | Input Signal | Routing Decision |
| --- | --- | --- |
| `explore` | Prompt intent, repo breadth | `fast` vs `deep` planner tier |
| `propose` | Ambiguity, spec/architecture scope | Keep planner tier or escalate for design-heavy changes |
| `apply` | Task count, `design.md` length, delta spec count, risk keywords | `light` / `standard` / `heavy` implementer tier |
| `verify` | Diff size, failing test/lint output | `fast` check vs `deep` review tier |
| `rework` | Failure count, loop index, error class | Escalate tier automatically on repeated failures |

## Planned Routing Contract

Before starting or escalating a stage, the router sends a compact JSON state summary (no secrets, no full source dumps) to the configured decision endpoint and expects a typed choice + probability:

```json
{
  "stage": "apply",
  "choice": "standard",
  "confidence": 0.84,
  "provider": "drex"
}
```

### Fallback & Safety Guarantees

1. **Deterministic fallback:** Any missing key, low-confidence result (below a configurable threshold), timeout, or HTTP error falls back silently to the fixed `pick-impl` rules (`light` / `standard` / `heavy` / `preset`).
2. **Per-project overrides win:** Explicit entries in `.herdr/openspec-flow.models.json` still map each chosen tier to concrete CLI flags or OpenCode model refs.
3. **No secret leakage:** API keys are read from the process environment only and are **never** written to `.herdr/openspec-flow.json`, `.herdr/openspec-flow.log`, or agent prompts.
4. **Full observability:** The flow monitor and `ctl status` will record only `{provider, stage, tier, confidence, fallback}`.
