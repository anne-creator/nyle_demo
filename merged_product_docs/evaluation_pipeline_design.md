# Evaluation Pipeline Design

**Status:** v0.2 supporting design doc  
**Supports:** `product_source_of_truth.md`  
**Purpose:** Define the long-term evaluation data pipeline used after the controlled sandbox, when historical, shadow, or online seller data becomes available.

---

## 1. Relationship to Product Source of Truth

This document supports `product_source_of_truth.md`.

It starts where the controlled ground-truth sandbox ends.

The sandbox evaluates agent reasoning using fake API data, hidden ground truth, and simulated execution.

This pipeline evaluates completed or replayed plans using:

```text
actual
vs predicted
vs baseline
```

For Phase 0 controlled sandbox, see `ground_truth_sandbox_design.md` and `stage_0_actionable_spec.md`.

---

## 2. Goal

The goal is to give the agent development team a reliable way to answer:

```text
Did the latest prompt, tool, graph logic, or planner change make the agent better or worse?
```

Target capability:

```text
Run many agent iterations and compare their performance within 24 hours.
```

Primary consumer:

```text
agent development team
```

Not sellers, not investors, not production monitoring.

---

## 3. Scope

### In Scope for Early Real-Data Evaluation

```text
offline replay
per-plan scoring
per-action attribution
component trace summary
failure logs
agent version comparison
manual and automated reruns
```

### Out of Scope Initially

```text
seller-facing narrative reports
strict causal inference methods
online A/B testing
automatic failure classification
automatic model training
real-time monitoring
```

Monitoring active plans is a separate runtime concern.

This pipeline runs after a plan is completed, replayed, or otherwise ready for evaluation.

---

## 4. Evaluation Data Source Evolution

Use a staged data source strategy.

### Phase 0: Controlled Ground-Truth Sandbox

```text
fake API data
hidden ground truth
simulated_actual
```

Purpose:

```text
validate planning loop and evaluator behavior before real data.
```

### Phase 0B: Market Simulator

Optional synthetic market simulator with injected causal rules.

Example dimensions:

```text
demand curve
ad funnel
seasonality
competition shocks
noise
ground truth action effects
```

Purpose:

```text
stress-test attribution and simulator logic with known causal effects.
```

### Phase 3: Seed Seller Historical Replay

Use 1-3 design partners with historical data.

Purpose:

```text
expose sim-to-real gap
compare actual vs predicted vs baseline
```

### Phase 4: Shadow Mode

Use live seller data without executing agent actions.

Purpose:

```text
measure decision divergence between agent and human / observed behavior.
```

### Phase 5: Online Evaluation

Use controlled execution with approval.

Purpose:

```text
measure real seller impact through A/B, cohort comparison, or staged rollout.
```

---

## 5. Pipeline Stage Flow

```text
Plan completed or replay requested
  ↓
Stage 1: Data Collection
  ↓
Stage 2: Baseline Construction
  ↓
Stage 3: Metric Diff
  ↓
Stage 4: Action Attribution
  ↓
Stage 5: Component Trace Aggregation
  ↓
Stage 6: Output
```

Each stage should be replayable.

Stage outputs should be stored, not passed only in memory.

This allows future shadow and online methods to reuse the same pipeline stages with different data sources.

---

## 6. Trigger Mechanisms

### Plan Completed

When a production plan enters `completed`, enqueue evaluation.

### Manual Rerun

Developers can manually rerun evaluation after evaluator changes.

### Backfill

Some outcomes may appear later.

Example:

```text
14-day backfill
30-day backfill
```

### Future Hooks

```text
shadow.decision_logged
ab.cohort_window_closed
```

---

## 7. Storage Schema

Core tables:

| Table | Purpose |
|---|---|
| `eval_run` | one evaluation pipeline execution |
| `plan_score` | per-plan score |
| `action_attribution` | per-action contribution |
| `component_trace_summary` | tool / component quality summary |
| `failure_log` | structured failure signals |

All tables connect through:

```text
plan_id
plan_version
eval_run_id
agent_version
```

---

## 8. eval_run

Fields:

```text
eval_run_id
plan_id
plan_version
triggered_at
trigger_source
eval_status
agent_version
methodology
error_message
```

Example `methodology` values:

```text
offline_replay
shadow
ab
manual_backfill
```

---

## 9. plan_score

Purpose: Layer 1 per-plan scoring.

Fields:

```text
plan_id
plan_version
eval_run_id
targets_hit_pct
guardrail_breaches
prediction_accuracy_roas
prediction_accuracy_revenue
prediction_accuracy_margin
actual_vs_baseline_lift_pct
predicted_vs_actual_gap
verdict
eval_status
```

Verdicts:

```text
agent_effective
agent_predicted_poorly
agent_harmful
market_drift_dominant
```

---

## 10. action_attribution

Purpose: Layer 2 per-action attribution.

Fields:

```text
plan_id
plan_version
action_id
eval_run_id
action_type
predicted_impact_metric
predicted_impact_value
actual_impact_value
baseline_impact_value
attribution_confidence
verdict
```

---

## 11. component_trace_summary

Purpose: Layer 3 component/tool trace aggregation.

Fields:

```text
plan_id
plan_version
component_name
eval_run_id
output_quality_score
metric_definition
error_count
notes
```

Component examples after single-orchestrator refactor:

```text
insight_tool
plan_generation_tool
whatif_tool
forecast_tool
executor_tool
monitor_background_process
```

---

## 12. failure_log

Purpose: Layer 4 raw failure capture.

Fields:

```text
failure_id
plan_id
plan_version
component_name
raw_signal
tentative_label
created_at
```

Early version should log failures without requiring automated classification.

---

## 13. Baseline + Counterfactual Method

Directly comparing actual ROAS to target ROAS can confuse market drift with agent impact.

Therefore, evaluation uses three trajectories:

| Name | Meaning |
|---|---|
| actual | what really happened |
| predicted | what the agent expected |
| baseline | what likely would have happened if no action was taken |

Core formulas:

```text
A = actual − baseline
B = predicted − actual
```

Interpretation:

| A | abs(B) | Verdict |
|---|---|---|
| > 0 | small | agent_effective |
| > 0 | large | agent_predicted_poorly |
| < 0 | any | agent_harmful |
| approx 0 | any | market_drift_dominant |

---

## 14. Baseline Construction

Early offline replay baseline should be deterministic and interpretable.

Recommended v1 method:

```text
baseline = historical trend × seasonality coefficient
```

Historical trend:

```text
use prior 8 weeks of same ASIN metric data
```

Seasonality overlay:

```text
use previous year same month if available
fallback to category-level seasonality
```

Avoid ML baseline initially because it introduces uncertainty into the evaluator itself.

---

## 15. Per-Action Attribution

Use time-window isolation first.

For each action:

```text
look at before/after window
compare metric delta to baseline delta
assign attribution confidence
```

If actions overlap heavily:

```text
attribution_confidence = low
write failure_log entry
```

Advanced causal methods such as DiD, synthetic control, or CUPED are future scope.

---

## 16. Component Trace Interface

The pipeline should collect trace from bounded tools and components, not autonomous sub-agents.

Trace points:

| Component | Trace |
|---|---|
| data_query_tool | query errors only |
| insight_tool | top issue ranking / classification |
| plan_generation_tool | selected actions and candidates |
| whatif_tool / forecast_tool | predicted metrics |
| executor_tool | execution timestamp and status |
| monitor process | guardrail breach events |

If an older 8-agent design still exists, map its outputs temporarily to these component names until refactor is complete.

---

## 17. Observability

Recommended stack:

```text
OpenTelemetry Python SDK
OpenTelemetry Collector
Jaeger or Tempo
Grafana
optional Langfuse if LLM debug UX is needed
```

Why OpenTelemetry:

```text
framework-independent
covers LLM calls, tools, DB queries, HTTP calls
cost-controlled
compatible with future architecture changes
```

Trace attributes:

```text
gen_ai.system
gen_ai.request.model
gen_ai.usage.input_tokens
gen_ai.usage.output_tokens
agent.component
agent.plan_id
agent.plan_version
agent.eval_run_id
```

---

## 18. Outputs

### Per-Plan View

```text
Plan
Agent Version
Actual
Predicted
Baseline
A = actual - baseline
B = predicted - actual
Verdict
```

### Per-Action View

```text
Plan
Action
Type
Predicted
Actual
Baseline
Confidence
Verdict
```

### Agent Version Comparison

```text
agent_effective rate
agent_harmful rate
mean prediction accuracy
common failure modes
```

---

## 19. Interface with Plan Model

The pipeline depends on plan fields:

```text
plan_id
version
baseline_snapshot
targets
actions
guardrails
horizon
state
agent_version
predicted_impact
```

Critical invariant:

```text
baseline_snapshot must be locked at plan start and never overwritten.
```

Mid-plan amendments must preserve immutable baseline history.

---

## 20. Open Questions

| Question | Impact |
|---|---|
| How should amendments be evaluated: separately or as version chain? | attribution complexity |
| What is the acceptable prediction accuracy threshold? | alerting |
| How should aborted plans be evaluated? | schema and verdicts |
| When to introduce DiD / synthetic control? | causal rigor |
| How to define insight quality ground truth? | component trace scoring |
| What concurrency and cost limits are acceptable? | infra |

---

## 21. One-Sentence Summary

The evaluation pipeline is the long-term real-data evaluation system that scores completed or replayed plans by comparing actual outcomes against predicted outcomes and no-action baselines, attributing impact to actions, aggregating component traces, and enabling developers to compare agent versions over time.
