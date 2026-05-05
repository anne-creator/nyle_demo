# Ground-Truth Sandbox Design

**Status:** v0.3 supporting design doc  
**Supports:** `product_source_of_truth.md`  
**Purpose:** Define the controlled Phase 0 sandbox used to evaluate the planning agent before real seller outcomes are available.

---

## 1. Relationship to Product Source of Truth

This document supports `product_source_of_truth.md`.

It does not define the full agent architecture. It defines how to evaluate the planning agent in a controlled environment.

For full agent architecture, see `agent_architecture_design.md`.

For implementation details, see `stage_0_actionable_spec.md`.

For long-term evaluation once real seller data is available, see `evaluation_pipeline_design.md`.

---

## 2. What Are We Building?

We are building a closed-loop evaluation sandbox.

The sandbox lets the agent go through the same high-level decision loop it would follow in production:

```text
read business data
→ understand business state
→ generate a hierarchical plan
→ receive execution result
→ get evaluated
→ improve through developer iteration
```

But Phase 0 does not use real seller data or real execution outcomes.

It uses:

```text
fake API data
+ hidden ground truth
+ simulated execution result
+ evaluation feedback
```

---

## 3. Why Build It?

The agent is supposed to generate business plans, not just answers.

A plan only becomes meaningful if we can later ask:

```text
Did the agent identify the right problem?
Did it retrieve the right data?
Did it connect store-level goals to ASIN-level actions?
Did it choose the right action?
Did it obey guardrails?
Was its forecast directionally correct?
Did this agent version improve?
```

Real production answers require real outcomes.

Phase 0 replaces real outcomes with a controlled evaluation environment.

Purpose:

```text
prove that the reasoning loop, plan generation loop, simulated execution loop, and evaluation loop can run end-to-end.
```

Phase 0 does not prove real-world business impact.

---

## 4. Core Closed Loop

```text
1. Case Authoring
   Human writes business scenario + hidden truth.

2. Fake API Layer
   Sandbox exposes visible fake business data.

3. Agent Reads Data
   Agent retrieves only visible data.

4. Agent Generates Plan
   Agent outputs a structured hierarchical plan.

5. Simulated Execution
   Simulator uses hidden ground truth to produce simulated_actual.

6. Evaluation Pipeline
   Evaluator compares plan and simulated result against hidden truth.

7. Agent Iteration
   Developers inspect scores and failure modes, improve agent, rerun batch.
```

Core idea:

```text
Agent sees fake business world.
Evaluator sees hidden answer key.
```

---

## 5. Visibility Boundary

### Agent Can See

```text
visible fake API data
store performance
product performance
ads performance
inventory status
goals / constraints
graph-compatible relationships
```

The agent must not see hidden ground truth.

### Evaluator Can See

```text
visible fake API data
agent retrieved data trace
agent generated plan
hidden ground truth
simulated execution result
```

The evaluator is offline and separate from runtime agent behavior.

---

## 6. Fake API

The fake API is the agent-facing data layer.

It should resemble future production data access but can return local JSON.

It must preserve:

```text
store-level performance
product-level performance
advertising performance
inventory status
financial metrics
goals
relationships
historical comparison windows
```

The fake API is not random mock data.

It is a controlled business world consistent with hidden ground truth.

It should test cross-domain planning, not isolated endpoint calling.

---

## 7. Hidden Ground Truth

Hidden ground truth is the answer key for each case.

It defines:

```text
true business problem
expected reasoning signals
expected plan hierarchy
acceptable action ranges
harmful actions
business constraints
no-action baseline
expected impact
simulated future outcome rules
```

Hidden ground truth does not mean there is only one exact correct plan.

It defines acceptable reasoning and action ranges.

---

## 8. No-Action Baseline

The no-action baseline describes what likely happens if the seller does nothing.

It is required because every plan should be compared against doing nothing.

Without it, the sandbox cannot tell whether the agent improved the situation or merely described a problem.

---

## 9. Simulated Execution

Simulated execution replaces real-world plan execution in Phase 0.

It reads:

```text
agent plan
+ hidden ground truth
+ baseline business state
```

And returns:

```text
simulated_actual
```

This is not real business performance.

It is a controlled substitute for outcome data.

---

## 10. Plan Evaluation Unit

The sandbox evaluates a structured hierarchical plan.

Minimum conceptual plan fields:

```text
store-level diagnosis
evidence
no-action baseline
product / ASIN-level sub-plans
action-level steps
guardrails
predicted store-level impact
assumptions
```

The plan should be evaluated as a business decision structure, not as a chat response.

---

## 11. Business Graph Compatibility

Phase 0 does not need full Neo4j.

But it must remain graph-compatible.

This means:

```text
fake API payloads preserve relationships
hidden ground truth defines dependencies
simulated execution respects dependencies
evaluation rewards cross-domain reasoning
cases can later become mini business graphs
```

The fake API is a simplified projection of the future business graph.

---

## 12. Role of Old Nyle API Docs

Old Nyle API docs can be used as endpoint and schema references.

They should not be used to copy old architecture.

Do not automatically reuse:

```text
old LangGraph node flow
old chatbot architecture
old AgentState
old routing logic
old evaluation setup
old deployment assumptions
```

If the old API schema conflicts with the new planning-agent evaluation design, the new design wins.

---

## 13. What Phase 0 Evaluates

Phase 0 evaluates whether the agent can:

```text
retrieve relevant visible data
diagnose store-level problem
identify product-level causes
generate hierarchical plan
respect constraints
produce no-action baseline
forecast impact
explain tradeoffs
```

It does not automatically train the model.

Feedback is used by developers to improve:

```text
prompts
tools
graph logic
plan schema
retrieval strategy
evaluation rubrics
agent behavior
```

---

## 14. Evaluation Artifacts

A sandbox run should produce:

```text
agent plan
retrieved data trace
simulated execution result
evaluation score
failure mode summary
comparison against previous agent versions
```

---

## 15. Relationship to Long-Term Evaluation Pipeline

The sandbox is Phase 0 controlled evaluation.

The long-term evaluation pipeline begins when historical, shadow, or online seller data is available.

Sandbox:

```text
fake API + hidden ground truth + simulated_actual
```

Long-term pipeline:

```text
actual vs predicted vs baseline
```

See `evaluation_pipeline_design.md`.

---

## 16. One-Sentence Summary

The ground-truth sandbox is a controlled Phase 0 evaluation environment where the planning agent reads visible fake business data, generates a hierarchical plan, receives a simulated outcome derived from hidden ground truth, and is scored for developer iteration before Neo4j and real seller data are introduced.
