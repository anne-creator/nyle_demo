# Stage 0 → Stage 0.5: Recommended Next Steps

**Status:** recommendation, not yet a spec
**Audience:** Nyle agent build owner
**Inputs reviewed:** `stage_0_actionable_spec.md`, `agent/orchestrator.py`, `sandbox/fake_api.py`, two passing mock runs under `outputs/runs/`

---

## TL;DR

Do **not** jump to Stage 1 (Neo4j, real seller integrations, eval pipeline tables). The closed loop is structurally complete but two pillars are weak: the orchestrator has no real architecture, and the fake API is a stub. Fix those in a scoped Stage 0.5 hardening pass, in this order:

1. Real LLM smoke run on all 3 cases (no code changes, just swap the provider).
2. Orchestrator redesign (explicit phases, plan validator feedback, retry, per phase trace).
3. Fake API realism (parameterised reads, required arg validation, error and latency injection).
4. Test and reproducibility hardening (unit, simulator determinism, end to end golden).

The single decision that unlocks the rest: **choose the orchestrator architecture before touching the fake API**, because the API contract is downstream of how the agent is structured.

---

## 1. Confirming the diagnosis

### 1.1 Orchestrator gaps

`run_agent_v0` selects a `Provider` and calls `provider.run_tool_loop(...)`. Each provider runs a single flat loop bounded by `max_tool_iterations=8` until the model emits a final text message, which `_parse_plan_json` extracts with regex. Missing:

* explicit retrieval → diagnosis → planning → self check phases
* plan validator wired into the loop (today validation only happens after the loop, in the batch runner, and a failure produces `plan_valid: false` with `total_score=0` instead of a revision)
* parse failure retry; an empty `{}` falls through silently
* subagent or per ASIN decomposition for product subplans
* per phase iteration / token budget
* prompt ablation switch (single system prompt today)
* observability beyond the tool trace

### 1.2 Fake API gaps

Every tool method ignores its kwargs. Every call returns the entire visible domain JSON. The agent never has to learn API hygiene. Missing:

* filtering by `asin`, `store_id`, `time_window`, `campaign_id`
* required arg validation
* error path coverage (unknown id, malformed args, rate limit, transient failure)
* response schema validation against `sandbox/schemas.py`
* latency simulation, partial response simulation

Both observations are consistent with your read.

---

## 2. Recommended next steps, in priority order

### Step 1 — Real LLM smoke run (highest ROI, lowest cost)

Before any code change, set `LLM_PROVIDER=anthropic` and run the batch runner on all 3 cases at temperature 0. The mock provider passes by construction (it returns reference plans), so the existing scores tell you nothing about real model behaviour. Two outcomes:

* **Real Claude scores near 100 on all 3 cases.** Your cases are too easy or your rubric is too lenient. Add at least one adversarial case where the obvious move is wrong (for example, the high ACoS product is also the only inventory you have, so cutting ad spend is harmful, not helpful).
* **Real Claude scores below 100 on at least one case.** You now have a real baseline number per sub_score and you know which dimensions discriminate. Every subsequent improvement gets measured against this baseline.

This is the comparison point Stage 0.5 needs.

### Step 2 — Orchestrator redesign

Replace the flat tool loop with an explicit phase structure:

| Phase | Output | Iteration cap |
|---|---|---|
| A. Retrieval | tool calls only, no plan emitted | 6 |
| B. Diagnosis | draft `store_level_plan.diagnosis` + `evidence` JSON | 1 |
| C. Subplan generation | `product_level_subplans` and `action_level_steps`, constrained by Phase B output | 2 |
| D. Self check | plan validator runs; on failure, errors are returned to the model as a tool result and the model revises | 1 retry |
| E. Final emit | full structured plan written to `plan.json` | 1 |

Each phase gets its own system prompt section, its own iteration cap, and its own segment in `trace.jsonl` so failures are attributable. This also lets you wire in deterministic safety nets:

* schema validation on every plan emit (today this lives only in the batch runner)
* refusal of plans that reference `hidden_*`, `ground_truth_*` fields (already called out in the spec under `evidence_references_hidden_truth`)
* hard cap on tool calls per phase to prevent runaway loops

The current `MockProvider`, `AnthropicProvider`, `OpenAIProvider`, `GeminiProvider` split is the right shape; keep the provider abstraction, but have `run_agent_v0` orchestrate phases above the provider, not inside it. Providers become "send a turn" primitives, not "run the whole agent" primitives.

### Step 3 — Fake API realism

Promote the fake API from "returns the JSON blob" to "behaves like the seller API you will eventually integrate with". Concrete changes:

```python
def get_product_performance(
    self,
    asin: Optional[str] = None,
    time_window: Optional[str] = None,
) -> Dict[str, Any]:
    # filter by asin if provided
    # honour time_window
    # raise FakeApiError("unknown_asin") on unknown asin
    # validate response against schemas.product_performance
```

Add:

* required vs optional arg validation that mirrors the contract of the eventual real API
* a typed `FakeApiError` hierarchy (`UnknownIdError`, `MalformedArgsError`, `TransientError`)
* configurable error injection so the orchestrator's retry path is exercised under test
* configurable latency simulation so you can profile p95 once Stage 1 starts
* response shape validation against `sandbox/schemas.py` before returning

This is the cheapest place to teach the agent good API hygiene and the cheapest place to break the orchestrator before a real integration breaks it.

### Step 4 — Test and reproducibility hardening

Add a `ground_truth_sandbox/tests/` directory with three layers:

* **unit tests** for `fake_api`, `simulator`, `scoring`, `plan_schema`
* **simulator determinism test** that runs the same plan twice on the same hidden truth and asserts byte equality of the output JSON (Section 12.3 of the spec)
* **end to end golden test** using the mock provider on all 3 cases with locked expected `total_score` and `failure_modes`. This becomes the regression signal once you start refactoring the orchestrator.

---

## 3. Deliberately deferred

To keep Stage 0.5 scoped, do not start these yet:

* Neo4j replacement of `get_relationships`
* N=3 multi shot averaging with median sub_scores
* OpenTelemetry or production observability
* `eval_run` / `plan_score` / `action_attribution` persistence tables
* dashboard or UI
* fine tuning data export

These belong to `evaluation_pipeline_design.md` and Stage 1+.

---

## 4. Stage 0.5 Definition of Done

```text
- one real LLM run (provider=anthropic) on all 3 cases with reproducible run_id
- baseline sub_score table recorded as the comparison point for future runs
- orchestrator has explicit phases A through E with per phase trace segments
- plan validator runs inside the agent loop with at least one revision retry
- fake_api filters by required args and raises typed errors
- fake_api error injection toggle is wired into batch_runner
- tests/ exists with one unit test per sandbox module and one end to end golden test
- short runbook at merged_product_docs/stage_0_5_runbook.md showing how to run, score, and interpret a baseline
```

---

## 5. The one decision that unlocks everything else

Pick the orchestrator architecture **before** redesigning the fake API.

If you choose subagent decomposition (one reasoner per ASIN, one store level reasoner that aggregates), the API needs per ASIN filtering and you should add it now. If you choose monolithic plan then critique, the API can stay coarse a while longer and the priority shifts to error injection and validation.

The agent shape decides the API shape. Decide the agent first.
