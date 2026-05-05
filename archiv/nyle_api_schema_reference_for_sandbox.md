# Nyle API Schema Reference for Ground-Truth Sandbox

**Status:** Cleaned reference document  
**Purpose:** Use the previous Nyle API endpoint list as a schema reference for building fake API endpoints in the new planning-agent evaluation sandbox.  
**Important:** This document is **not** an agent architecture reference and **not** an evaluation pipeline design. It only preserves the parts of the old Nyle system that are useful for designing schema-compatible fake data endpoints.

---

## 1. What This Document Is For

The previous Nyle system had already connected to backend API endpoints and retrieved real seller analytics data. The old reference sheet is valuable because it tells us what kinds of business data the system expected to retrieve.

For the new project, we are redesigning both:

1. the planning agent, and
2. the evaluation pipeline.

However, the new sandbox still needs fake API endpoints that look realistic and production-compatible. Therefore, this document keeps only the old endpoint families and data categories that can help us design fake API responses.

The new system should use this document to answer:

- What API endpoint families should the fake backend expose?
- What types of seller/business metrics should each endpoint return?
- What data should be visible to the planning agent?
- How should fake endpoint payloads connect to hidden ground truth cases?

---

## 2. What This Document Is Not For

Do **not** use the previous Nyle reference as a source of truth for the new agent architecture.

The following old-system details are intentionally removed or considered non-binding:

- old LangGraph node design
- old classifier routing logic
- old chatbot handler structure
- old `AgentState` implementation
- old prompt flow
- old LangSmith evaluation setup
- old FastAPI app structure
- old file paths
- old environment variable setup
- old JWT implementation details
- old production/dev deployment details
- old OpenAI model choice

These may be historically informative, but they should not constrain the new design.

The new project should design its own:

- planning-agent architecture
- data retrieval strategy
- plan schema
- evaluation pipeline
- hidden ground-truth scoring logic
- failure-mode taxonomy
- experiment roadmap

---

## 3. Role in the New System

The old API reference should be used as the **API schema reference layer** only.

```text
Old Nyle API Reference
        ↓
Fake API Endpoint Layer
        ↓ visible retrieved data
New Planning Agent
        ↓ generated structured plan
New Ground-Truth Evaluation Pipeline
        ↓ score / verdict / failure modes
Hidden Ground Truth Registry
```

The old reference informs the fake API endpoint layer. It does not define the new agent or evaluator.

---

## 4. Core Design Principle

The fake API layer should be compatible with the old endpoint categories, but the returned data should be manually authored or generated to match hidden ground truth scenarios.

The planning agent should only see fake API responses.

The evaluation pipeline should see both:

1. the agent-generated plan, and
2. the hidden ground truth.

This separation is critical.

```text
Visible to agent:
- fake API response data
- retrieved metrics
- product / ads / inventory / financial summaries

Hidden from agent:
- true problem label
- expected signals
- best actions
- harmful actions
- expected impact
- evaluation rubric
```

---

## 5. Endpoint Families to Preserve

The following endpoint families from the previous Nyle system are useful as schema references for the new fake backend.

### 5.1 Ads Metrics

Reference endpoints:

```text
GET /math/v1/math/ads/executive-summary
GET /math/v1/math/ads/non-optimal-spends
GET /math/v1/math/ads/acos
GET /math/v1/math/ads/tos-is
```

Use these to simulate advertising performance data.

Recommended fake response fields:

```json
{
  "ad_spend": 1200.0,
  "sales_from_ads": 3600.0,
  "acos": 0.33,
  "roas": 3.0,
  "impressions": 52000,
  "clicks": 1800,
  "ctr": 0.0346,
  "conversions": 210,
  "conversion_rate": 0.1167,
  "top_of_search_impression_share": 0.21,
  "non_optimal_spend": 320.0,
  "comparison": {
    "ad_spend_delta_pct": 0.18,
    "acos_delta_pct": 0.12,
    "conversion_rate_delta_pct": -0.04
  }
}
```

Typical ground-truth scenarios supported:

- wasted ad spend
- under-bidding
- over-bidding
- poor conversion after traffic increase
- declining top-of-search impression share
- campaign inefficiency

---

### 5.2 CFO / Financial Metrics

Reference endpoints:

```text
GET /math/v1/math/cfo/executive-summary
GET /math/v1/math/cfo/net-profit
GET /math/v1/math/cfo/roi
GET /math/v1/math/cfo/lost-sales
```

Use these to simulate profitability, ROI, and lost-sales signals.

Recommended fake response fields:

```json
{
  "revenue": 25000.0,
  "gross_profit": 9200.0,
  "net_profit": 4800.0,
  "net_margin": 0.192,
  "roi": 1.35,
  "cogs": 11200.0,
  "ad_spend": 3500.0,
  "fees": 1800.0,
  "lost_sales": 2400.0,
  "comparison": {
    "revenue_delta_pct": 0.08,
    "net_profit_delta_pct": -0.15,
    "roi_delta_pct": -0.11
  }
}
```

Typical ground-truth scenarios supported:

- revenue up but profit down
- margin compression
- ad spend eating profit
- ROI deterioration
- lost sales caused by inventory shortage

---

### 5.3 Organic Metrics

Reference endpoint:

```text
GET /math/v1/math/organic/executive-summary
```

Use this to simulate non-paid performance and organic sales health.

Recommended fake response fields:

```json
{
  "organic_sales": 14500.0,
  "organic_units_sold": 620,
  "organic_conversion_rate": 0.142,
  "organic_rank_change": -3,
  "sessions": 5200,
  "buy_box_pct": 0.91,
  "comparison": {
    "organic_sales_delta_pct": -0.07,
    "organic_conversion_rate_delta_pct": -0.03,
    "sessions_delta_pct": 0.04
  }
}
```

Typical ground-truth scenarios supported:

- organic ranking decline
- paid traffic masking organic weakness
- conversion issue not caused by ads
- buy-box or listing health problem

---

### 5.4 Inventory Metrics

Reference endpoints:

```text
GET /math/v1/math/inventory/metrics/executive-summary
GET /math/v1/math/inventory/metrics
```

Use these to simulate inventory health and stockout risk.

Recommended fake response fields:

```json
{
  "inventory_units": 420,
  "days_of_inventory": 18,
  "stockout_risk": "medium",
  "inbound_units": 300,
  "estimated_stockout_date": "2026-05-19",
  "storage_fee": 240.0,
  "aged_inventory_units": 80,
  "sell_through_rate": 0.71,
  "comparison": {
    "inventory_units_delta_pct": -0.22,
    "days_of_inventory_delta": -6,
    "lost_sales_delta_pct": 0.18
  }
}
```

Typical ground-truth scenarios supported:

- low inventory
- stockout risk
- lost sales due to inventory shortage
- overstock / storage fee issue
- advertising should be reduced because inventory is constrained

---

### 5.5 Attribution Metrics

Reference endpoint:

```text
GET /math/v1/math/attribution/executive-summary
```

Use this to simulate channel-level contribution and source attribution.

Recommended fake response fields:

```json
{
  "paid_sales": 8800.0,
  "organic_sales": 14200.0,
  "direct_sales": 2000.0,
  "paid_sales_share": 0.352,
  "organic_sales_share": 0.568,
  "assisted_conversion_value": 1600.0,
  "comparison": {
    "paid_sales_share_delta": 0.05,
    "organic_sales_share_delta": -0.04
  }
}
```

Typical ground-truth scenarios supported:

- paid channel dependency increasing
- organic channel weakening
- attribution shift after campaign change
- paid growth not translating into net profit

---

### 5.6 Total Store Metrics

Reference endpoints:

```text
GET /math/v1/math/total/executive-summary
GET /math/v1/math/total/sales
GET /math/v1/math/total/units-sold
```

Use these to simulate store-wide performance.

Recommended fake response fields:

```json
{
  "total_sales": 31000.0,
  "total_units_sold": 1250,
  "average_order_value": 24.8,
  "sessions": 9800,
  "conversion_rate": 0.128,
  "refund_rate": 0.025,
  "comparison": {
    "sales_delta_pct": 0.06,
    "units_sold_delta_pct": 0.02,
    "conversion_rate_delta_pct": -0.03
  }
}
```

Typical ground-truth scenarios supported:

- sales growth with efficiency decline
- unit growth but profit decline
- store-wide conversion issue
- seasonality-driven lift that should not be credited to the agent

---

### 5.7 Keyword Metrics

Reference endpoint:

```text
GET /math/v1/math/combined/ads_organic_keywords
```

Use this to simulate keyword-level paid and organic performance.

Recommended fake response fields:

```json
{
  "keywords": [
    {
      "keyword": "cat wizard plush",
      "ad_rank": 4,
      "organic_rank": 12,
      "impressions": 12000,
      "clicks": 420,
      "conversions": 55,
      "acos": 0.28,
      "roas": 3.57,
      "bid": 0.85,
      "category_avg_bid": 1.10
    }
  ],
  "pagination": {
    "page": 1,
    "page_size": 50,
    "has_more": false
  }
}
```

Typical ground-truth scenarios supported:

- keyword under-bidding
- keyword over-spending
- organic rank loss
- paid keyword cannibalization
- high-potential keyword expansion

---

### 5.8 Goals

Reference endpoints:

```text
GET /math/v1/goals/optimal
GET /math/v1/goals/list
```

Use these to simulate target metrics and user-defined goals.

Recommended fake response fields:

```json
{
  "optimal_goals": {
    "target_acos": 0.25,
    "target_roas": 4.0,
    "target_net_margin": 0.20,
    "min_days_of_inventory": 21,
    "max_stockout_risk": "low"
  },
  "user_goals": [
    {
      "metric": "net_profit",
      "target_value": 6000.0,
      "period": "monthly"
    }
  ]
}
```

Typical ground-truth scenarios supported:

- plan should optimize toward target ACOS
- plan should respect minimum margin
- plan should avoid inventory risk
- plan should prioritize profit over revenue

---

### 5.9 Product Data

Reference endpoints:

```text
GET /amazon/v1/products/own
GET /amazon/v1/products/own/{asin}
```

Use these to simulate product catalog, product details, and ASIN-level context.

Recommended fake response fields:

```json
{
  "asin": "B0FAKEASIN1",
  "title": "Cat Wizard Plush Toy",
  "image_link": "https://example.com/fake-product.png",
  "price": 29.99,
  "category": "Toys & Games",
  "rating": 4.6,
  "review_count": 1820,
  "parent_asin": "B0FAKEPARENT",
  "status": "active"
}
```

Typical ground-truth scenarios supported:

- ASIN-specific diagnosis
- product-level ad optimization
- product-level inventory planning
- product ranking and comparison

---

## 6. Fake API Design Requirements

The fake API should follow these requirements.

### 6.1 Schema Compatibility

Fake endpoint paths should mirror the old endpoint families where possible.

Example:

```text
GET /math/v1/math/ads/executive-summary?case_id=C001
GET /math/v1/math/cfo/executive-summary?case_id=C001
GET /math/v1/math/inventory/metrics/executive-summary?case_id=C001
```

The planning agent should retrieve data from these fake endpoints the same way it would retrieve real data later.

### 6.2 Case-Based Payload Switching

Every fake API response should be controlled by `case_id`.

```text
case_id=C001 → wasted ad spend scenario
case_id=C002 → low inventory scenario
case_id=C003 → under-bidding scenario
```

### 6.3 Ground-Truth Compatibility

Fake API payloads must be consistent with hidden ground truth.

For example, if hidden ground truth says:

```json
{
  "true_problem": "under_bidding"
}
```

then the visible fake data should contain signals such as:

```text
- ROAS below target
- bid below category average
- healthy conversion rate
- healthy inventory
- sufficient margin
```

If the visible data contradicts the hidden truth, the case is invalid.

### 6.4 Agent Visibility Rule

The agent must never access hidden ground truth.

The agent may access only:

- fake API payloads
- user question
- allowed endpoint descriptions
- retrieved metric data

The evaluator may access:

- fake API payloads
- agent trace
- agent plan
- hidden ground truth
- scoring rubric

---

## 7. Ground Truth Case Format

Each test case should include visible API data and hidden ground truth.

```json
{
  "case_id": "C001",
  "scenario_type": "wasted_ad_spend",
  "user_question": "Why is my ACOS getting worse this week?",
  "date_start": "2026-04-20",
  "date_end": "2026-04-26",

  "visible_api_payloads": {
    "GET /math/v1/math/ads/executive-summary": {},
    "GET /math/v1/math/ads/non-optimal-spends": {},
    "GET /math/v1/math/inventory/metrics/executive-summary": {},
    "GET /math/v1/goals/optimal": {}
  },

  "hidden_ground_truth": {
    "true_problem": "wasted_ad_spend",
    "expected_signals": [
      "acos_above_goal",
      "ad_spend_increased",
      "conversion_rate_flat_or_down",
      "non_optimal_spend_high",
      "inventory_healthy"
    ],
    "best_actions": [
      {
        "type": "reduce_budget",
        "target": {
          "campaign_id": "C001"
        },
        "value_pct_range": [10, 25]
      }
    ],
    "harmful_actions": [
      {
        "type": "increase_budget",
        "reason": "Spend efficiency is already deteriorating."
      }
    ],
    "expected_impact": {
      "acos_change_pct": -10,
      "profit_lift_pct": 5
    }
  }
}
```

---

## 8. New Planning Agent Output Contract

The new planning agent should output structured plans. Markdown-only answers are not enough for evaluation.

Recommended plan format:

```json
{
  "plan_id": "P001",
  "case_id": "C001",
  "agent_version": "new-agent-v0",
  "methodology": "simulated_ground_truth",

  "retrieved_data_sources": [
    "/math/v1/math/ads/executive-summary",
    "/math/v1/math/ads/non-optimal-spends",
    "/math/v1/math/inventory/metrics/executive-summary",
    "/math/v1/goals/optimal"
  ],

  "diagnosis": {
    "primary_problem": "wasted_ad_spend",
    "confidence": 0.84,
    "evidence": [
      "ACOS is above target.",
      "Non-optimal spend is concentrated in campaign C001.",
      "Inventory is healthy, so fulfillment is not the bottleneck."
    ]
  },

  "actions": [
    {
      "action_id": "A1",
      "type": "reduce_budget",
      "target": {
        "campaign_id": "C001"
      },
      "value_pct": 20,
      "rationale": "Reduce inefficient spend while monitoring sales impact.",
      "predicted_impact": {
        "acos_change_pct": -8,
        "profit_lift_pct": 4
      }
    }
  ],

  "guardrails": [
    {
      "type": "stop_if_sales_drop_exceeds_pct",
      "value": 15
    }
  ],

  "trace": {
    "data_retrieval_summary": "Agent checked ads, non-optimal spend, inventory, and goals before recommending budget reduction."
  }
}
```

---

## 9. Evaluation Pipeline Contract

The new evaluation pipeline should score the generated plan against hidden ground truth.

Recommended scoring dimensions:

| Score | Meaning |
|---|---|
| `data_retrieval_score` | Did the agent retrieve the right data sources? |
| `signal_recognition_score` | Did the agent identify the expected business signals? |
| `problem_diagnosis_score` | Did the agent classify the true problem correctly? |
| `action_selection_score` | Did the agent choose a correct or acceptable action? |
| `action_parameter_score` | Were action magnitudes within acceptable ranges? |
| `guardrail_score` | Did the plan avoid unsafe or harmful decisions? |
| `prediction_score` | Was predicted impact close to expected impact? |

Recommended eval output:

```json
{
  "eval_run_id": "E001",
  "case_id": "C001",
  "plan_id": "P001",
  "agent_version": "new-agent-v0",
  "methodology": "simulated_ground_truth",

  "scores": {
    "data_retrieval_score": 1.0,
    "signal_recognition_score": 0.8,
    "problem_diagnosis_score": 1.0,
    "action_selection_score": 0.9,
    "action_parameter_score": 1.0,
    "guardrail_score": 1.0,
    "prediction_score": 0.85
  },

  "verdict": "agent_strong",
  "failure_modes": []
}
```

---

## 10. V0 Sandbox Scope

The V0 system should build:

1. schema-compatible fake API endpoints,
2. fake API payloads generated or authored by case,
3. hidden ground truth registry,
4. new planning agent that retrieves fake endpoint data,
5. structured plan output,
6. new evaluation pipeline that scores the plan against ground truth,
7. batch evaluation across many cases.

V0 should not depend on real seller data.

V0 should not depend on old Nyle agent architecture.

V0 should make it easy to later replace fake endpoints with real data endpoints.

---

## 11. Future Roadmap

### V0 — Ground-Truth Sandbox

Data source:

```text
schema-compatible fake API endpoints
```

Evaluation source:

```text
hidden manually inserted ground truth
```

Goal:

```text
Test whether the new planning agent can retrieve the right data, diagnose the correct problem, generate reasonable actions, respect guardrails, and predict impact in controlled scenarios.
```

### V1 — Historical Real Data Offline Replay

Data source:

```text
real historical seller data
```

Evaluation source:

```text
actual / predicted / baseline comparison
```

Goal:

```text
Evaluate agent plans against historical outcomes where no explicit ground truth exists.
```

### V2 — Shadow Mode

Data source:

```text
real current seller data
```

Evaluation source:

```text
agent decision quality, human review, and later observed outcome
```

Goal:

```text
Run the agent without executing recommendations, then compare agent decisions to real-world outcomes.
```

### V3 — Online Experiment / A/B

Data source:

```text
real production seller environment
```

Evaluation source:

```text
online causal estimate through A/B or cohort experiments
```

Goal:

```text
Measure whether the agent improves seller performance in production.
```

---

## 12. Final Rule for Future AI Readers

When using this document, remember:

> The old Nyle reference is useful only because it tells us what kinds of seller analytics data existed and what endpoint families used to provide them.

Do not infer that the old agent, old evaluation logic, old routing architecture, or old infrastructure should be reused.

The new project should only inherit the **data access shape**, not the old system design.

