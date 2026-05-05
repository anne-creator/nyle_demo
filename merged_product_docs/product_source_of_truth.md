# Product Source of Truth

**Status:** v0.1 canonical source of truth  
**Owner:** Anne  
**Last updated:** 2026-05-03  
**Purpose:** This is the single entry-point source of truth for the Amazon seller planning agent product. It defines the product direction, core architecture decisions, evaluation roadmap, document boundaries, and non-negotiable invariants.

---

## 0. Document Map

Only this file should be called `source_of_truth`.

Supporting documents contain the detailed versions of each area.

| Document | Role |
|---|---|
| `product_source_of_truth.md` | Canonical source of truth. Defines product-level direction, boundaries, invariants, roadmap, and references. |
| `agent_architecture_design.md` | Detailed agent architecture: cross-domain entanglement, business graph, single orchestrator + tools, plan hierarchy, UI model. |
| `ground_truth_sandbox_design.md` | Detailed controlled sandbox design: fake API, hidden ground truth, simulated execution, evaluator visibility split. |
| `stage_0_actionable_spec.md` | Implementation spec for Phase 0: folder structure, fake data schemas, hierarchical plan contract, evaluator scoring, batch runner. |
| `evaluation_pipeline_design.md` | Long-term evaluation pipeline: historical replay, actual vs predicted vs baseline, action attribution, trace aggregation, storage schema. |

Read this file first. Open supporting docs only when detailed implementation or design context is needed.

---

## 1. Product Thesis

Most Amazon seller tools show fragmented reports or optimize one vertical area, such as advertising, inventory, or keyword research.

The real product opportunity is a **cross-domain planning agent** that understands how seller business domains affect each other:

```text
store goals
product / ASIN goals
advertising spend
inventory constraints
margin and profit
ranking goals
seasonality
cash flow
```

The agent should not merely answer questions. It should generate, evaluate, and amend business plans.

The product thesis:

```text
Build a graph-backed, single-orchestrator planning agent that reasons across tangled seller domains, generates hierarchical store-level and ASIN-level plans, uses tools for grounded execution, and evaluates plan quality over time.
```

See `agent_architecture_design.md` for the full architecture.

---

## 2. Core Problem: Cross-Domain Entanglement

This is not an ordinary enterprise data chatbot.

The core problem is **cross-domain entanglement**.

Examples:

```text
Low inventory should constrain ad scaling.
Store-level margin floor should constrain product-level campaign actions.
Hero ASIN ranking goals may temporarily override short-term profit goals.
Seasonal revenue goals depend on replenishment lead time.
Ad spend decisions affect revenue, margin, inventory velocity, and ranking.
```

A product-level decision can affect store-level goals. A store-level constraint can block product-level actions.

Therefore, the domain cannot be cleanly split into isolated advertising, inventory, and goal agents.

---

## 3. Core Architecture Decision

The product should use:

```text
Single Orchestrator Agent
+ Business Knowledge Graph
+ Domain Tools
```

Not:

```text
Routing-based multi-agent system
```

Core principle:

```text
State is shared.
Reasoning is centralized.
Execution is modular.
```

The business graph is the shared state / reasoning substrate.

The orchestrator is the only component that decides what to do next.

Tools may query data, run simulations, calculate forecasts, or execute bounded logic, but they should not act as autonomous sub-agents.

See `agent_architecture_design.md` for the full MAS vs SAS rationale, shared blackboard failure analysis, and tool terminology rules.

---

## 4. Business Graph / Neo4j Position

Neo4j or an equivalent business knowledge graph is core to the long-term planning agent.

The graph should represent:

```text
Store
Product / ASIN
Campaign
AdGroup
Keyword
InventoryPosition
Goal
Constraint
Budget
Plan
Action
Outcome
```

And relationships such as:

```text
Campaign promotes Product
Product contributes to Store revenue
Product contributes to Store margin
Goal constrains Campaign
Inventory threatens Goal
Action affects Product
Product sub-plan rolls up to Store plan
```

Important clarification:

```text
Neo4j is core to the planning agent, but it is not the first line of code.
```

Phase 0 first proves that the controlled evaluation loop works with JSON / fake API data.

Then cases become graph-compatible.

Then mini case graphs are loaded into Neo4j.

Then the agent queries Neo4j through `graph_query_tool`.

See `agent_architecture_design.md` for the graph model and `stage_0_actionable_spec.md` for the graph-compatible case format.

---

## 5. Plan Model

A plan is not a flat list of actions.

A plan is a hierarchical business decision structure:

```text
Overall Store-Level Plan
  ├── Product / ASIN-Level Sub-Plans
  │     └── Action-Level Execution Steps
  └── Store-Level Outcome Rollup
```

Core rule:

```text
Product / ASIN-level sub-plans are not independent plans.
They are child plans under the overall store-level plan.
They inherit store-level constraints and roll their expected effects back up to store-level outcomes.
```

Example:

```text
Store-level issue:
Net margin after ads is at risk.

Product-level cause:
ASIN_B has high ACoS and low net margin after ads.

Action:
Reduce ASIN_B campaign spend by 25%.

Rollup:
Wasted ad spend decreases and store-level net margin is expected to recover above the floor.
```

See `agent_architecture_design.md` for the full plan hierarchy explanation and `stage_0_actionable_spec.md` for the structured plan schema.

---

## 6. Evaluation Strategy

The product has two evaluation layers that must not be confused.

### 6.1 Controlled Ground-Truth Sandbox

Used before real seller outcomes are available.

It uses:

```text
fake API data
+ hidden ground truth
+ simulated execution
+ offline evaluator
```

Purpose:

```text
test whether the agent can retrieve relevant data, diagnose the issue, generate a hierarchical plan, respect guardrails, forecast impact, and produce comparable evaluation artifacts.
```

See `ground_truth_sandbox_design.md` and `stage_0_actionable_spec.md`.

### 6.2 Long-Term Evaluation Pipeline

Used once historical, shadow, or online seller data becomes available.

It uses:

```text
actual
vs predicted
vs baseline
```

Purpose:

```text
separate agent contribution from market drift, measure plan effectiveness, attribute impact to actions, aggregate component traces, and compare agent versions.
```

See `evaluation_pipeline_design.md`.

---

## 7. Unified Product Roadmap

Use this roadmap consistently across documents.

### Phase 0: Controlled Ground-Truth Sandbox

```text
fake API data
+ hidden ground truth
+ simulated execution
+ evaluator scoring
+ batch comparison
```

Goal: prove the planning and evaluation loop before real seller data.

### Phase 1: Graph-Compatible Case World

Represent sandbox cases as mini business graphs, even if stored in JSON.

Goal: make business dependencies explicit.

### Phase 2: Neo4j-Backed Sandbox

Load graph-compatible cases into Neo4j and let the agent query through `graph_query_tool`.

Goal: test graph-backed planning behavior.

### Phase 3: Historical Replay / Seed Seller Data

Use historical data from seed sellers or design partners.

Goal: compare actual vs predicted vs baseline and expose sim-to-real gaps.

### Phase 4: Shadow Mode

Run the agent on live seller data without executing actions.

Goal: compare agent recommendations against human or observed behavior.

### Phase 5: Online Evaluation

Execute controlled plans with approval and measure real outcomes through A/B testing, cohort comparison, or staged rollout.

Goal: measure real seller impact.

---

## 8. Core Invariants

These rules should not change unless the product direction changes.

### Invariant 1: The product is a planning agent, not a chatbot.

The agent is evaluated by the plans it creates, not by conversational helpfulness alone.

### Invariant 2: Cross-domain reasoning is the core value.

The agent must reason across advertising, inventory, goals, margin, ranking, and store-level outcomes.

### Invariant 3: The architecture is single orchestrator + tools.

Specialized capabilities are tools, not autonomous sub-agents.

### Invariant 4: The business graph is the reasoning substrate.

Neo4j is not optional long-term architecture decoration. It is how business dependencies become explicit.

### Invariant 5: Phase 0 does not require full Neo4j.

Phase 0 should prove the evaluation loop first, while keeping cases graph-compatible.

### Invariant 6: Plans are hierarchical.

Store-level parent plan → product / ASIN child sub-plans → action-level steps → store-level rollup.

### Invariant 7: Agent and evaluator have different visibility in sandbox.

Agent sees visible fake API data. Evaluator sees hidden ground truth.

### Invariant 8: Simulated execution is not real performance.

Sandbox scores do not prove production business impact.

### Invariant 9: Long-term evaluation requires baseline comparison.

Actual outcomes must be compared against predicted outcomes and no-action baseline.

### Invariant 10: Supporting docs should not redefine product direction.

Supporting docs may contain details, schemas, and implementation logic, but this file owns the product-level direction.

---

## 9. Open Decisions

| Decision | Owner | Notes |
|---|---|---|
| Final graph schema | Anne | Supporting docs define graph-compatible case structure first; Neo4j schema comes after Phase 0. |
| Edge sensitivity initialization | Anne | Manual config, historical learning, or hybrid. |
| User goal ontology collection | Anne | Onboarding, conversation inference, or hybrid. |
| What-if production scope | Anne | Architecture supports it; timing depends on roadmap. |
| Plan amendment evaluation | Anne | Need to define whether amended plans are evaluated separately or as a version chain. |
| Long-term baseline method | Anne | Evaluation pipeline proposes deterministic trend + seasonality baseline for early replay. |

---

## 10. One-Sentence Summary

This product is a graph-backed Amazon seller planning agent that uses a single orchestrator and modular tools to generate hierarchical store-level and ASIN-level plans, first evaluated through a controlled ground-truth sandbox and later through historical replay, shadow mode, and online experiments.
