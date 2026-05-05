# Agent Architecture Design

**Status:** v0.3 supporting design doc  
**Supports:** `product_source_of_truth.md`  
**Owner:** Anne  
**Last updated:** 2026-05-03  
**Purpose:** Detailed architecture for the cross-domain Amazon seller planning agent.

---

## 1. Relationship to Product Source of Truth

This document supports `product_source_of_truth.md`.

The product source of truth owns the high-level direction. This document expands the agent architecture details:

```text
cross-domain entanglement
business knowledge graph
goal modeling
plan hierarchy
single orchestrator + tools
tool vs sub-agent terminology
dashboard + conversation UI
```

---

## 2. Core Problem Framing

The problem is not “enterprise data chatbot.”

The real problem is **cross-domain entanglement**.

Advertising, inventory, product-level goals, and store-level goals are not independent modules. They continuously constrain and reshape each other.

Examples:

| Scenario | Cross-domain impact |
|---|---|
| Product inventory is low | Ads should not scale blindly |
| Store-level goal is net margin protection | Product-level ad goals may need to become conservative |
| Hero ASIN inventory is at risk | Budget may need to shift to other products |
| Seasonal revenue goal is close | Replenishment lead time affects goal feasibility |
| Temporary ranking goal exists | Short-term loss may be acceptable if approved |

This is not a clean routing problem.

A deterministic routing multi-agent system assumes domains can be separated. In this product, one domain's output often becomes another domain's constraint.

---

## 3. Market Gap

Existing seller tools cover pieces of the problem:

| Tool type | Strength | Limitation |
|---|---|---|
| Amazon seller assistant tools | inventory monitoring, compliance, demand signals | shallow cross-domain reasoning |
| Advertising agents | campaign creation and optimization | ad-centric, weak inventory / margin grounding |
| PPC optimizers | bids, budgets, ACoS / ROAS | do not model store-level vs product-level goal conflicts |
| Seller dashboards | broad metrics | dashboards, not planning agents |

The opportunity is a system that can:

```text
retrieve data across domains
understand dependencies
surface prioritized insights
resolve goal conflicts
generate action plans
evaluate outcomes
```

---

## 4. Business Knowledge Graph

### 4.1 Why Graph

Flat tables are not enough because the business relationships are:

```text
hierarchical
weighted
conditional
bidirectional
time-sensitive
goal-dependent
```

Examples:

```text
Product-level ACoS → store-level margin
Store revenue goal → product ad budget
Inventory shortage → ad suppression
Ad suppression → store revenue trajectory
Seasonal goal → product goal reprioritization
Hero ASIN ranking → temporary profit override
```

These are graph traversals with propagation rules.

---

### 4.2 Entity Layer

Core nodes:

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
Promotion
SeasonalityWindow
ReplenishmentPlan
Plan
Action
Outcome
```

---

### 4.3 Relationship Layer

Edges should include metadata:

```text
sensitivity_score
confidence
direction
weight
constraint_type
time_window
business_impact
last_updated
source_system
```

Example relationships:

```text
Product A --[CONTRIBUTES_TO_REVENUE {weight: 0.40}]--> Store
Product B --[CONTRIBUTES_TO_MARGIN {weight: 0.60}]--> Store
Campaign X --[PROMOTES]--> Product A
Campaign X --[DRAWS_FROM]--> Budget Y
Product A --[DEPENDS_ON]--> InventoryPosition Z
Goal --[CONSTRAINS]--> Campaign
Inventory lead time --[THREATENS]--> Seasonal deadline
```

---

### 4.4 State Propagation Layer

The graph is not just retrieval.

It supports reasoning about what changes when state changes.

Example:

```text
Product A inventory drops below threshold
→ reduce Product A ad spend
→ update store revenue forecast
→ check margin feasibility
→ check seasonal deadline risk
→ flag unrealistic product-level goals
→ recommend revised plan
→ explain tradeoff
```

---

## 5. Goal Modeling

Goals should be modeled as a priority tree.

```text
Store-Level Goals
  ├── Monthly revenue target
  ├── Store margin floor
  ├── Cash flow requirement
  ├── Inventory risk tolerance
  └── Growth target

Product-Level Goals
  ├── Product A ROAS target
  ├── Product B inventory turnover
  ├── Product C ranking preservation
  └── Product D liquidation

Campaign-Level Goals
  ├── Target ACoS
  ├── Daily budget
  ├── Bid strategy
  ├── Conversion efficiency
  └── New customer acquisition
```

Critical distinction:

| Type | Meaning | Propagation |
|---|---|---|
| Constraint | non-negotiable | blocker |
| Objective | optimizable but flexible | weighted signal |

A margin floor is a constraint.

A revenue growth target is usually an objective unless explicitly declared hard.

---

## 6. Plan Hierarchy

A plan is a hierarchical business decision structure.

```text
Overall Store-Level Plan
  ├── Product / ASIN-Level Sub-Plans
  │     └── Action-Level Execution Steps
  └── Store-Level Outcome Rollup
```

---

### 6.1 Store-Level Parent Plan

The store-level plan defines the global operating strategy.

It contains:

```text
store baseline
time horizon
seller priorities
store-level goals
hard constraints
budget posture
success metrics
risk tolerance
no-action baseline
predicted store-level impact
```

Example:

```text
30-day store-level plan:
- increase revenue by 12%
- keep net margin after ads above 15%
- avoid stockout on hero ASINs
- reduce wasted ad spend
```

---

### 6.2 Product / ASIN-Level Sub-Plans

Product / ASIN-level sub-plans are child plans.

They are not independent.

They answer:

```text
What should happen for this ASIN to support the store-level plan?
```

They inherit store-level constraints and roll their impact back up.

Example:

```text
ASIN_B sub-plan:
- diagnosis: inefficient ad spend
- inherited constraint: store margin floor
- action: reduce campaign spend by 25%
- rollup: improve store net margin after ads
```

---

### 6.3 Action-Level Steps

Actions are execution units.

Examples:

```text
reduce campaign_B budget by 25%
pause keyword group with ACoS > 60%
shift 15% budget from ASIN_B to ASIN_A
do not scale ASIN_A ads until inventory > 21 days
create replenishment risk alert
```

Actions should be derived from the plan hierarchy, not from isolated metric inspection.

---

### 6.4 Downward Constraints and Upward Rollup

Downward:

```text
Store-level margin floor flows down and constrains ASIN-level ad spend.
```

Upward:

```text
ASIN-level budget reduction rolls up to store-level margin improvement.
```

This is the core of the plan model.

---

### 6.5 Sandbox Plan vs Production Plan

| Dimension | Sandbox Plan | Production Plan |
|---|---|---|
| Data | fake API data | real seller data |
| Outcome | simulated_actual | actual business performance |
| Execution | simulated | approved real actions |
| Purpose | evaluate agent reasoning | improve seller business |
| Risk | no real business risk | real business risk |
| Controls | simulator + evaluator | approval, audit, monitoring, rollback |

Same structure, different environment.

---

## 7. Edge Sensitivity

Not all relationships are equally important.

Sensitivity tells the propagation engine how much a node change affects another node.

Examples:

| Edge | Sensitivity |
|---|---|
| Hero ASIN inventory → store revenue | high |
| Long-tail ASIN ad spend → store margin | low |
| Seasonal product inventory → monthly revenue | high during seasonal window |
| High-margin product conversion drop → profit | high |

The agent should surface ranked risks and opportunities, not alert floods.

---

## 8. Goal as Lens, Not Filter

A declared user goal should reweight the graph, not hide other domains.

Example:

```text
User says: I care most about net profit.

Wrong:
Ignore inventory and advertising.

Correct:
Keep inventory and advertising in view, but rank their importance by profit impact.
```

---

## 9. Live Propagation and What-If Propagation

### Live Propagation

Responds to real business changes:

```text
inventory drops
ACoS rises
conversion falls
budget runs out
replenishment delays
seasonal window approaches
```

### What-If Propagation

Answers scenario questions:

```text
What if I raise store revenue target by 20%?
What if Product A replenishment is two weeks late?
What if I prioritize margin over revenue this month?
Which product goals become unrealistic?
```

---

## 10. Runtime Architecture

Use:

```text
User
  ↓
Dashboard + Conversational Interface
  ↓
Single Orchestrator Agent
  ↓
Graph Query / Reasoning Layer
  ↓
Business Knowledge Graph
  ↓
Domain Tools
```

---

### 10.1 Single Orchestrator

The orchestrator holds:

```text
user priorities
conversation context
plan state
graph state summary
decision history
constraints
active business question
```

It does:

```text
understand question
query graph
call tools
resolve conflicts
generate plans
explain tradeoffs
amend plans
```

---

### 10.2 Tools, Not Sub-Agents

Domain capabilities should be tools:

```text
data_query_tool
graph_query_tool
inventory_tool
advertising_tool
goal_propagation_tool
whatif_tool
forecast_tool
budget_reallocation_tool
plan_generation_tool
executor_tool
```

Tool types:

| Type | LLM? | Agency? |
|---|---|---|
| Pure function tool | no | no |
| LLM-backed tool | yes | no |
| Composite tool | maybe | bounded, no autonomous next-step decisions |

Design rule:

```text
Avoid the term sub-agent in this product architecture.
```

---

### 10.3 Why Not Routing-Based Multi-Agent

Routing MAS fails because domains are not separable.

Failure modes:

```text
misrouting
context loss
coordination overhead
conflicting recommendations
high token cost
hard debugging
```

If multiple agents optimize separate goals, they will fight over the same business decision.

The orchestrator must arbitrate anyway, so sub-agent reasoning becomes redundant.

---

### 10.4 Shared State, Not Shared Reasoning

Shared memory is good.

Shared autonomous reasoning is not.

Correct split:

| Layer | Implementation |
|---|---|
| Shared state | Knowledge graph + Postgres + Redis |
| Reasoning | Single orchestrator |
| Execution | Tools / background processes |

---

### 10.5 Critical Runtime Invariant

Ask:

```text
Besides the orchestrator, is any other component deciding what to do next?
```

If yes, the design has drifted back into multi-agent coordination.

---

## 11. UI Model

Do not show users the raw graph.

The graph is backend infrastructure.

User sees graph-derived conclusions.

UI structure:

```text
Top:
  store health signals

Middle:
  risks, opportunities, goal conflicts, recommended actions

Side:
  explanation and tradeoff panel

Bottom / floating:
  conversation interface
```

Dashboard is the passive graph-state view.

Conversation is active graph navigation.

---

## 12. Refactor Mapping from 8-Agent Design

If older design defines 8 agents, refactor them as:

| Existing role | New form |
|---|---|
| Orchestrator | only reasoning agent |
| Data | data_query_tool |
| Insight | insight_tool or orchestrator capability |
| Planner | plan_generation_tool |
| Simulator | whatif_tool / simulator |
| Executor | executor_tool |
| Monitor | background process |
| Eval | offline evaluation pipeline |

---

## 13. Open Decisions

| Decision | Notes |
|---|---|
| Final Neo4j schema | after Phase 0 |
| Edge sensitivity initialization | manual / learned / hybrid |
| User goal ontology collection | onboarding / conversation / hybrid |
| What-if production scope | roadmap decision |
| Plan amendment evaluation | coordinate with evaluation pipeline |

---

## 14. One-Sentence Summary

The agent should be a graph-backed, single-orchestrator planning system that reasons across tangled seller domains, creates hierarchical store-level and ASIN-level plans, uses tools for execution, and exposes graph-derived insights through dashboard plus conversation.
