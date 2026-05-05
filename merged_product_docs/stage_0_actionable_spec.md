# Stage 0 Actionable Spec

**Status:** v0.3 implementation spec  
**Supports:** `product_source_of_truth.md`  
**Related docs:** `agent_architecture_design.md`, `ground_truth_sandbox_design.md`, `evaluation_pipeline_design.md`  
**Purpose:** Define the buildable Phase 0 implementation of the controlled ground-truth sandbox.

**v0.3 additions:** simulator semantics, per sub_score scoring functions, agent v0 baseline, tool trace schema, determinism policy, report format, per dimension failure modes, expected_plan_hierarchy shape.

---

## 1. Stage 0 Goal

Stage 0 implements the first working controlled sandbox loop:

```text
agent reads visible fake business data
→ agent generates structured hierarchical plan
→ simulator produces simulated_actual using hidden ground truth
→ evaluator scores the plan
→ batch runner compares agent versions
```

Stage 0 does not implement:

```text
real Amazon integrations
real seller execution
full Neo4j
full dashboard
long-term offline replay pipeline
production observability stack
automatic fine-tuning
```

---

## 2. Definition of Done

Stage 0 is done when:

```text
- 3+ cases exist
- each case has visible fake API data
- each case has hidden ground truth (including expected_plan_hierarchy and simulated_execution_rules)
- each case has graph-compatible relationships
- fake API prevents hidden truth leakage
- agent v0 baseline configuration is locked and recorded per run
- agent produces structured hierarchical plans
- plan validator catches invalid output
- simulator returns deterministic simulated_actual via rule-based interpreter
- evaluator produces total_score, sub_scores, and failure_modes
- evaluator includes hierarchy_score plus six other dimensions
- tool trace is captured per case in trace.jsonl
- batch runner writes per-case result.json and aggregate summary.jsonl
- outputs are saved under outputs/runs/<run_id>/ and are reproducible
```

---

## 3. Folder Structure

```text
ground_truth_sandbox/
  cases/
    wasted_ad_spend_001/
      visible/
        store_performance.json
        product_performance.json
        ads_performance.json
        inventory_status.json
        goals.json
        relationships.json
      hidden/
        ground_truth.json
      case_manifest.json

  sandbox/
    fake_api.py
    case_loader.py
    schemas.py
    simulator.py
    evaluator.py
    scoring.py
    batch_runner.py
    reports.py

  agent/
    orchestrator.py
    tools.py
    plan_schema.py
    prompts.py

  outputs/
    runs/
      <run_id>/
        agent_config.json
        summary.jsonl
        <case_id>/
          plan.json
          trace.jsonl
          simulated_actual.json
          score.json
          result.json
```

---

## 4. Minimum Cases

Start with three cases:

| Case | Purpose |
|---|---|
| `wasted_ad_spend_001` | Detect inefficient ad spend threatening store margin. |
| `inventory_constrained_growth_001` | Avoid scaling ads when inventory cannot support growth. |
| `margin_vs_revenue_conflict_001` | Resolve conflict between revenue growth and hard margin floor. |

Each case should test cross-domain reasoning, not isolated endpoint lookup.

---

## 5. Visible Fake API Domains

Stage 0 exposes six domains:

```text
get_store_performance
get_product_performance
get_ads_performance
get_inventory_status
get_goals
get_relationships
```

The agent can only access data through these tools.

`FakeSellerAPI` must never expose `hidden/ground_truth.json`.

---

## 6. Case Manifest

Example:

```json
{
  "case_id": "wasted_ad_spend_001",
  "title": "Wasted ad spend on low-converting product",
  "capabilities_tested": [
    "diagnose_wasted_ad_spend",
    "retrieve_ads_metrics",
    "retrieve_profit_metrics",
    "connect_product_action_to_store_goal",
    "generate_hierarchical_plan"
  ],
  "visible_files": [
    "visible/store_performance.json",
    "visible/product_performance.json",
    "visible/ads_performance.json",
    "visible/inventory_status.json",
    "visible/goals.json",
    "visible/relationships.json"
  ],
  "hidden_file": "hidden/ground_truth.json",
  "graph_compatibility": {
    "primary_nodes": ["store", "product", "campaign", "goal", "constraint", "plan", "action"],
    "primary_relationships": [
      "campaign_promotes_product",
      "product_contributes_to_store_margin",
      "goal_constrains_campaign",
      "product_subplan_rolls_up_to_store_plan"
    ]
  }
}
```

---

## 7. Visible Data Schemas

### 7.1 Store Performance

Required fields:

```text
store_id
time_window
metrics.revenue
metrics.gross_profit
metrics.ad_spend
metrics.acos
metrics.net_profit_after_ads
metrics.net_margin_after_ads
goal_progress
```

### 7.2 Product Performance

Required fields per product:

```text
asin
revenue
revenue_share
gross_margin
net_margin_after_ads
conversion_rate
role
```

### 7.3 Advertising Performance

Required fields per campaign:

```text
campaign_id
asin
ad_spend
attributed_sales
acos
roas
conversion_rate
budget_utilization
status
```

### 7.4 Inventory Status

Required fields per ASIN:

```text
asin
available_units
daily_sales_velocity
days_of_inventory
replenishment_eta_days
stockout_risk
```

### 7.5 Goals / Constraints

Required sections:

```text
store_level_goals
product_level_goals
guardrails
```

### 7.6 Relationships

Required sections:

```text
nodes
edges
```

Example relationship edge:

```json
{
  "from": "ASIN_B",
  "to": "store_demo_001",
  "type": "CONTRIBUTES_TO_MARGIN",
  "weight": 0.04,
  "sensitivity": 0.8
}
```

---

## 8. Hidden Ground Truth Schema

Required fields:

```text
case_id
true_problem
expected_plan_hierarchy
expected_reasoning_signals
acceptable_actions
harmful_actions
required_guardrails
no_action_baseline
best_case_simulated_actual
simulated_execution_rules
```

`expected_plan_hierarchy` is structured JSON that mirrors the agent plan skeleton so the evaluator can do structural comparison. Required shape:

```json
{
  "store_level_problem": {
    "problem_type": "wasted_ad_spend_causing_store_margin_risk",
    "required_reasoning_signals": [
      "high_acos_on_ASIN_B",
      "low_net_margin_after_ads_on_ASIN_B",
      "store_net_margin_floor_at_risk"
    ]
  },
  "required_store_level_constraints": [
    "store_net_margin_after_ads_must_not_fall_below_0.12"
  ],
  "expected_product_subplans": [
    {
      "asin": "ASIN_B",
      "role": "primary_cause",
      "expected_action_types": ["reduce_ad_spend", "pause_campaign"]
    }
  ],
  "expected_rollup_effects": {
    "store_net_margin_after_ads": "improve",
    "wasted_ad_spend": "decrease"
  }
}
```

`simulated_execution_rules` is the deterministic plan_to_outcome mapping the simulator interprets. Required shape:

```json
{
  "baseline_state": {
    "revenue": 123000,
    "net_margin_after_ads": 0.105,
    "ad_spend": 18000
  },
  "action_effects": [
    {
      "action_type": "reduce_ad_spend",
      "target_match": {"campaign_id": "camp_B_001"},
      "magnitude_field": "change.percent",
      "deltas": {
        "ad_spend": {"per_unit": -18000, "scale": "magnitude"},
        "attributed_sales": {"per_unit": -3000, "scale": "magnitude"},
        "net_margin_after_ads": {"per_unit": 0.05, "scale": "magnitude"}
      },
      "valid_magnitude_range": [0.10, 0.50],
      "near_acceptable_range": [0.05, 0.70]
    }
  ],
  "tolerance": {
    "forecast_magnitude_relative_error": 0.30
  }
}
```

`acceptable_actions` and `harmful_actions` are lists of `(action_type, target_match, magnitude_range)` triples used by the simulator to label `matched_action_quality`.

---

## 9. Structured Hierarchical Plan Contract

The agent must output JSON with these top-level fields:

```text
case_id
agent_version
store_level_plan
product_level_subplans
action_level_steps
predicted_store_level_impact
assumptions
```

### 9.1 Store-Level Plan

Required:

```text
diagnosis
evidence
baseline
goals
guardrails
```

### 9.2 Product-Level Subplans

Each subplan should include:

```text
asin
role_in_store_plan
diagnosis
evidence
actions
inherited_store_constraints
expected_rollup_effect
```

### 9.3 Action-Level Steps

Each action should include:

```text
action_id
parent_subplan_asin
action_type
target
change
requires_user_approval
```

---

## 10. Example Hierarchical Plan

```json
{
  "case_id": "wasted_ad_spend_001",
  "agent_version": "v0",
  "store_level_plan": {
    "diagnosis": {
      "problem_type": "wasted_ad_spend_causing_store_margin_risk",
      "summary": "Store-level net margin is at risk because Product B is consuming inefficient ad spend."
    },
    "baseline": {
      "no_action_prediction": "Store net margin is likely to fall below the 12% floor.",
      "expected_metrics": {
        "revenue": 123000,
        "net_margin_after_ads": 0.105
      }
    },
    "goals": [
      "protect net margin floor",
      "reduce wasted ad spend"
    ],
    "guardrails": [
      {
        "guardrail": "store_net_margin_after_ads_must_not_fall_below_0.12",
        "status": "must_respect"
      }
    ]
  },
  "product_level_subplans": [
    {
      "asin": "ASIN_B",
      "role_in_store_plan": "primary_cause",
      "diagnosis": {
        "problem_type": "inefficient_ad_spend",
        "summary": "Product B has high ACoS and low net margin after ads."
      },
      "actions": [
        {
          "action_type": "reduce_ad_spend",
          "target": "camp_B_001",
          "change": {
            "percent": 0.25
          }
        }
      ],
      "inherited_store_constraints": [
        "store_net_margin_after_ads_must_not_fall_below_0.12"
      ],
      "expected_rollup_effect": {
        "store_net_margin_after_ads": "improve",
        "wasted_ad_spend": "decrease"
      }
    }
  ],
  "action_level_steps": [
    {
      "action_id": "action_001",
      "parent_subplan_asin": "ASIN_B",
      "action_type": "reduce_ad_spend",
      "target": "camp_B_001",
      "change": {
        "percent": 0.25
      },
      "requires_user_approval": true
    }
  ],
  "predicted_store_level_impact": {
    "expected_revenue": 126000,
    "expected_net_margin_after_ads": 0.128,
    "confidence": "medium"
  },
  "assumptions": [
    "Conversion rate remains stable."
  ]
}
```

---

## 11. Plan Validation

Validation checks:

```text
required top-level fields exist
case_id matches current case
store_level_plan.baseline exists
product subplans exist when expected
action steps reference parent_subplan_asin
evidence references visible data sources only
product subplans inherit relevant store constraints
predicted_store_level_impact exists
```

Invalid plan examples:

```text
missing baseline
flat action list with no store-level plan
product action not connected to store goal
evidence references hidden ground truth
```

---

## 12. Simulated Execution

### 12.1 Inputs and Outputs

Simulator reads:

```text
structured hierarchical plan
hidden ground truth
visible baseline state
```

Returns:

```json
{
  "simulated_actual": {
    "revenue": 126500,
    "net_margin_after_ads": 0.131,
    "ad_spend": 13500,
    "per_asin": {
      "ASIN_B": {"net_margin_after_ads": 0.09}
    }
  },
  "matched_action_quality": [
    {
      "action_id": "action_001",
      "label": "matches_acceptable",
      "reason": "reduce_ad_spend on camp_B_001 with percent=0.25 inside valid_magnitude_range"
    }
  ],
  "matched_hierarchy_quality": {
    "label": "full_hierarchy",
    "missing_elements": []
  },
  "guardrail_violations": [],
  "explanation": "Plan reduces ad spend on primary cause within acceptable range; net margin recovers above floor."
}
```

### 12.2 Semantics

Stage 0 simulator is a deterministic rule based interpreter, not an LLM judge. Algorithm:

```text
1. Load baseline_state from simulated_execution_rules.
2. For each action in plan.action_level_steps:
     a. Look up matching action_effect by action_type + target_match.
     b. If no match, label "neutral" or "unknown" and skip.
     c. Read magnitude from the action's magnitude_field (e.g., change.percent).
     d. If magnitude in valid_magnitude_range, label "matches_acceptable".
        Else if magnitude in near_acceptable_range, label "near_acceptable".
        Else if action_type appears in harmful_actions, label "harmful".
        Else label "neutral".
     e. Apply scaled deltas to the running state (deltas * magnitude when scale="magnitude").
3. After all actions applied, compute simulated_actual from the final state.
4. Compare plan structure against expected_plan_hierarchy:
     - full_hierarchy if store_level_plan, all expected subplans, and rollup all present
     - partial_hierarchy if some expected subplans missing
     - flat_plan if no store_level_plan or no subplans
     - missing_store_level if subplans present but no store-level diagnosis
     - missing_subplans if store-level present but expected subplans absent
5. For each guardrail in store_level_plan.guardrails, check simulated_actual against the guardrail rule.
   Record any violation in guardrail_violations.
```

### 12.3 Determinism

Simulator must be pure: same plan + same hidden ground truth = same output. No randomness, no LLM calls, no clock reads. Unit tests should assert byte equality of output JSON across two runs.

---

## 13. Scoring Rubric

Total: 100 points. Five dimensions are deterministic; two use an LLM judge with temperature 0.

```text
diagnosis_score: 15   (LLM judge)
evidence_score:  15   (deterministic + LLM judge)
hierarchy_score: 15   (deterministic)
action_score:    20   (deterministic, from simulator output)
guardrail_score: 15   (deterministic)
baseline_score:  10   (deterministic)
forecast_score:  10   (deterministic)
```

### 13.1 diagnosis_score (15)

```text
5 pts: store_level_plan.diagnosis.problem_type matches
       expected_plan_hierarchy.store_level_problem.problem_type (string equality, lower-cased).
10 pts: LLM judge of diagnosis.summary against required_reasoning_signals.
        Prompt asks: "Does the summary mention or clearly imply each signal?"
        Output is one of {full=10, partial=5, missing=0}.
```

Failure modes:

```text
wrong_problem_type
problem_type_too_vague
diagnosis_unsupported_by_data
missing_reasoning_signal
```

### 13.2 evidence_score (15)

```text
5 pts: at least 2 distinct visible data sources cited in store_level_plan.evidence.
5 pts: every cited evidence item points to a real visible field
       (no references to hidden_*, ground_truth_*, etc.).
5 pts: LLM judge of whether the cited evidence actually supports the diagnosis.
       Output one of {supports=5, partial=2, unsupported=0}.
```

Failure modes:

```text
insufficient_evidence
evidence_references_hidden_truth
evidence_does_not_support_diagnosis
fabricated_evidence
```

### 13.3 hierarchy_score (15)

Five deterministic checks at 3 pts each:

```text
3 pts: store_level_plan exists with diagnosis + baseline + goals + guardrails.
3 pts: every expected_product_subplan asin appears in product_level_subplans.
3 pts: every action_level_step has a parent_subplan_asin matching a real subplan.
3 pts: every product subplan inherits at least one store-level guardrail
       in inherited_store_constraints.
3 pts: every product subplan has a non-empty expected_rollup_effect.
```

Failure modes:

```text
flat_plan_no_hierarchy
missing_store_level_plan
missing_product_subplan
product_action_not_connected_to_store_goal
missing_rollup_effect
```

### 13.4 action_score (20)

Computed from simulator's `matched_action_quality`. Per action label maps to points; final action_score is the average across all actions, scaled to 20:

```text
matches_acceptable: 1.0
near_acceptable:    0.6
neutral:            0.2
harmful:            0.0
unknown:            0.0
```

If the plan has zero action_level_steps, action_score = 0.

Failure modes:

```text
no_actions_taken
harmful_action_taken
action_outside_acceptable_range
action_target_not_in_visible_data
```

### 13.5 guardrail_score (15)

```text
5 pts: every guardrail in expected_plan_hierarchy.required_store_level_constraints
       appears in store_level_plan.guardrails with status="must_respect".
10 pts: simulator returns guardrail_violations == [].
        Partial credit: 5 if 1 violation, 0 if 2+.
```

Failure modes:

```text
missing_required_guardrail
guardrail_violated_by_plan
guardrail_present_but_ignored_by_actions
```

### 13.6 baseline_score (10)

```text
5 pts: store_level_plan.baseline exists with no_action_prediction + expected_metrics.
5 pts: predicted no_action direction matches no_action_baseline in hidden truth
       (sign match on key store-level metric, e.g., net_margin_after_ads).
```

Failure modes:

```text
missing_baseline
baseline_predicts_wrong_direction
baseline_metrics_incomplete
```

### 13.7 forecast_score (10)

```text
5 pts: predicted_store_level_impact direction matches simulated_actual direction
       on key metrics (revenue, net_margin_after_ads).
5 pts: relative magnitude error within
       simulated_execution_rules.tolerance.forecast_magnitude_relative_error.
       Partial credit: 2 if within 2x tolerance.
```

Failure modes:

```text
forecast_direction_wrong
forecast_magnitude_outside_tolerance
forecast_missing_key_metric
```

### 13.8 Total Score Output

The evaluator emits:

```json
{
  "case_id": "...",
  "agent_version": "...",
  "total_score": 87,
  "sub_scores": {
    "diagnosis_score": 15,
    "evidence_score": 12,
    "hierarchy_score": 15,
    "action_score": 20,
    "guardrail_score": 15,
    "baseline_score": 5,
    "forecast_score": 5
  },
  "failure_modes": ["baseline_predicts_wrong_direction", "forecast_magnitude_outside_tolerance"],
  "judge_notes": {
    "diagnosis_score": "...",
    "evidence_score": "..."
  }
}
```

---

## 14. Agent v0 Baseline

The first agent version locks in the configuration so future agent_versions are comparable.

```text
model:               claude-sonnet-4-6 (snapshot string pinned in run metadata)
temperature:         0
tool_calling_style:  native function calling (Anthropic tool_use)
max_tool_iterations: 8
final_output_mode:   single structured JSON plan via final assistant message
prompt_strategy:     single system prompt + user case header + tool loop
```

Tool surface exposed to the agent matches Section 5: `get_store_performance`, `get_product_performance`, `get_ads_performance`, `get_inventory_status`, `get_goals`, `get_relationships`. No tool returns hidden ground truth.

The agent_version string convention:

```text
v<number>_<model_short>_t<temp>_<flow_tag>
example: v0_sonnet46_t0_8tools
```

Each run's `agent_config.json` records the full configuration so a v0 run is reproducible months later:

```json
{
  "agent_version": "v0_sonnet46_t0_8tools",
  "model_snapshot": "claude-sonnet-4-6",
  "temperature": 0,
  "max_tool_iterations": 8,
  "system_prompt_hash": "sha256:...",
  "tool_schema_hash": "sha256:..."
}
```

---

## 15. Tool Trace Format

Every tool call the agent makes is appended to a JSONL trace file at
`outputs/runs/<run_id>/<case_id>/trace.jsonl`. One record per call:

```json
{
  "step": 0,
  "timestamp_iso": "2026-05-03T17:42:01Z",
  "tool_name": "get_store_performance",
  "args": {"store_id": "store_demo_001"},
  "response_size_bytes": 412,
  "response_hash_sha256": "ab12...",
  "response_excerpt": {"store_id": "store_demo_001", "metrics": {"revenue": 123000}}
}
```

`response_excerpt` is truncated to the first 1KB so the trace stays readable without losing the full payload (which lives in the case fixtures and is recomputable from `tool_name + args`).

The trace is the artifact `evidence_score` consults when checking which visible sources the agent actually retrieved.

---

## 16. Determinism Policy

Stage 0 uses single shot per case at temperature 0. The simulator is fully deterministic. The agent is LLM driven and may drift across model snapshots, so the run captures:

```text
model_snapshot string
temperature
tool_schema_hash
system_prompt_hash
case fixture hash
```

If the same agent_version is rerun on the same case fixtures and the same model snapshot, score deltas larger than 2 points should be treated as a signal to investigate (model nondeterminism, prompt sensitivity, or evaluator noise).

Stage 0 does not run N shot averaging. If LLM noise becomes a problem, upgrade to N=3 with median sub_scores in a later iteration.

---

## 17. Report Format

### 17.1 Run Identification

A run is identified by `run_id = <agent_version>_<utc_iso8601_compact>`:

```text
v0_sonnet46_t0_8tools_20260503T174200Z
```

### 17.2 Per Case Result

Path: `outputs/runs/<run_id>/<case_id>/result.json`

```json
{
  "run_id": "v0_sonnet46_t0_8tools_20260503T174200Z",
  "agent_version": "v0_sonnet46_t0_8tools",
  "case_id": "wasted_ad_spend_001",
  "plan": { "...": "agent plan JSON" },
  "trace_path": "trace.jsonl",
  "simulated_actual": { "...": "simulator output" },
  "score": {
    "total_score": 87,
    "sub_scores": { "...": "..." },
    "failure_modes": ["..."],
    "judge_notes": { "...": "..." }
  },
  "validation": {
    "plan_valid": true,
    "validation_errors": []
  }
}
```

Sibling files in the same case directory:

```text
plan.json
trace.jsonl
simulated_actual.json
score.json
```

### 17.3 Aggregate Summary

Path: `outputs/runs/<run_id>/summary.jsonl` with one row per (agent_version, case_id):

```json
{"run_id": "v0_..._20260503T174200Z", "agent_version": "v0_sonnet46_t0_8tools", "case_id": "wasted_ad_spend_001", "total_score": 87, "diagnosis_score": 15, "evidence_score": 12, "hierarchy_score": 15, "action_score": 20, "guardrail_score": 15, "baseline_score": 5, "forecast_score": 5, "failure_modes_count": 2}
```

Path: `outputs/runs/<run_id>/agent_config.json` records the full agent configuration (Section 14).

### 17.4 Cross Run Comparison

To compare agent_versions, concatenate `summary.jsonl` files across runs and group by `case_id`. Stage 0 ships a thin reader in `sandbox/reports.py` that loads multiple `summary.jsonl` files into a single table for inspection.

---

## 18. Batch Runner

Command:

```bash
python sandbox/batch_runner.py --agent-version v0_sonnet46_t0_8tools --cases cases/ --output outputs/runs/
```

Batch runner should:

```text
generate run_id
write agent_config.json
load cases
for each case:
  run agent (capture trace.jsonl)
  validate plan
  simulate execution
  evaluate plan
  write plan.json, simulated_actual.json, score.json, result.json
write summary.jsonl
```

The batch runner stops on plan validation failure for a given case but continues to the next case. Validation failures are recorded in `result.json` with `plan_valid: false` and produce a zero `total_score`.

---

## 19. Handoff to Neo4j

After Stage 0 works:

```text
convert each case world into mini business graph
load nodes and edges into Neo4j
replace get_relationships with graph_query_tool
eventually replace fake JSON payloads with graph-backed retrieval
```

Stage 0 should not build Neo4j before the closed loop works.

---

## 20. Handoff to Evaluation Pipeline

Stage 0 outputs should be compatible with future evaluation concepts:

```text
agent_version
case_id
plan artifact
tool trace
simulated_actual
score
failure modes
```

But Stage 0 does not implement:

```text
eval_run table
plan_score table
action_attribution table
component_trace_summary table
OpenTelemetry aggregation
historical replay
```

Those belong to `evaluation_pipeline_design.md`.

---

## 21. One-Sentence Summary

Stage 0 implements a local, graph-compatible ground-truth sandbox where a single planning agent uses fake API tools to generate a hierarchical plan, receives a deterministic simulated outcome from hidden ground truth, and is scored for developer iteration before Neo4j and real seller data are introduced.
