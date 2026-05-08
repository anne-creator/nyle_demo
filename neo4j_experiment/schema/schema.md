# Nyle Neo4j Schema Design (v0.1)

> **Status**: Draft for review. Source of truth for node labels, relationship types, property contracts, weight formulas, data provenance, and Goal/Guardrail placement. All later code (loader, retrieval layer, agent tool calls) MUST reference this doc.

> **Inputs referenced**:
> 1. `/data_api_file.md` (the 7 production API response schemas)
> 2. `/ground_truth_sandbox/cases/*/visible/*.json` (per case sample payloads, used as fixture shape)
> 3. `/ground_truth_sandbox/cases/*/visible/relationships.json` (existing simple node/edge prototype)

---

## 0. Design Principles (拍板原则)

在画 schema 之前先确认五条约束。后面每一个节点和边都从这里推出来。

**P1 Schema as Code, Not as Data.** 节点类型, 边类型, 权重公式, 全部硬编码在 loader 里。Neo4j 只装实例数据。这样 schema 演进通过 PR review 走，不会被无意中污染。

**P2 API Shape Drives Snapshot Nodes.** 7 个 API 各自有一类 snapshot 节点 (AdsSnapshot, CFOSnapshot 等)，字段一对一映射。原因：(a) 低 impedance mismatch, loader 几乎是 dict copy; (b) 任一 API 挂掉只影响自己那类节点; (c) provenance 显式 (每个 snapshot 知道自己是哪个 endpoint 拉来的)。

**P3 Time as First Class Anchor.** 所有 metric snapshot 必须挂到一个 `:DailySnapshot {date}` 节点上。绝对不把时间戳塞进边属性。原因：跨日查询和回填都靠时间锚做扇出。

**P4 Two Edge Categories, Never Mix.** Structural edges (deterministic, 每晚 batch 重算, 例如 revenue share) 和 Causal edges (forecasting model 输出, 带 r2/sample_size 元数据) 在 schema 里用不同 relationship type 区分，绝不复用同一条边。原因：retrieval 层和 agent prompt 里要根据边的可信度做不同处理。

**P5 Constraints Live in the Graph.** Goals 和 Guardrails 是一等公民节点，不放外部 YAML/Postgres。原因：causal simulation 需要在同一次 traversal 里检查约束 (推一个 ad spend 加 20% 的方案时，要立刻看到撞没撞 funding cap, inventory ceiling, margin floor)。

---

## 1. Node Inventory (节点清单)

下表列出所有节点 label。Neo4j 支持 multi label，所以 snapshot 类节点都同时挂 `:MetricSnapshot` 通用 label，方便跨类型查询。

| # | Label | Kind | Cardinality | Source | 说明 |
|---|-------|------|-------------|--------|------|
| 1 | `:Store` | Entity | 1 per merchant | static config + total endpoint | 商家租户。Stage 1 单租户，但 schema 已经准备 multi tenant。 |
| 2 | `:Product` | Entity | 几十到几千 per store | product_performance | ASIN 实体。`role` 属性来自经验分类 (hero / ad_dependent_underperformer / stable_supporter)。 |
| 3 | `:Campaign` | Entity | 几十到几百 per store | ads_performance | 广告 campaign。 |
| 4 | `:DailySnapshot` | Time anchor | 1 per day | loader 自建 | 全图唯一时间锚。`{date: date('2026-05-07')}`。 |
| 5 | `:MetricSnapshot:AdsSnapshot` | Metric bucket | 1 per scope per day | ads endpoint | 见 §3.1 字段表。 |
| 6 | `:MetricSnapshot:AttributionSnapshot` | Metric bucket | 1 per scope per day | attribution endpoint | |
| 7 | `:MetricSnapshot:OrganicSnapshot` | Metric bucket | 1 per scope per day | organic endpoint | |
| 8 | `:MetricSnapshot:CFOSnapshot` | Metric bucket | 1 per store per day | cfo endpoint | 只在 store scope 有意义。 |
| 9 | `:MetricSnapshot:InventorySnapshot` | Metric bucket | 1 per scope per day | inventory endpoint | scope 通常是 product，也可能 store level 聚合。 |
| 10 | `:MetricSnapshot:TotalSnapshot` | Metric bucket | 1 per store per day | total endpoint | TACoS, MER 等聚合指标住这里。 |
| 11 | `:MetricSnapshot:WhatIfSnapshot` | Simulation | on demand | POST total (what_if) | 不每天产生，按用户 simulation 请求生成；带 `scenario_tier` 属性 (no_sales/poor/mid/good)。 |
| 12 | `:PurchaseOrder` | Plan | n per store | inventory.purchase_orders[] | 在途采购单。 |
| 13 | `:ShipmentOrder` | Plan | n per store | inventory.shipment_orders[] | 在途发货单。 |
| 14 | `:Goal` | Constraint (soft) | 用户设定 | goals.json + write API | 软目标，例如 ACoS 15%。 |
| 15 | `:Guardrail` | Constraint (hard) | 用户设定 | goals.json + write API | 硬约束，例如 ad spend cap $15k。 |
| 16 | `:InventoryPolicy` | Constraint | 1 per product | 用户设定或默认 | 库存专用约束 (lead time, safety stock, reorder point), 因为多变量。 |
| 17 | `:CausalModel` | Provenance | n | model registry | forecasting model 元数据，causal edge 的 `model_version` 字段指向这里。 |

> **为什么不直接把 metrics 当属性塞进 Store 节点**：单 store 一天就有 50 多个 metrics，跨 7 个 API。如果都塞 Store 节点，一年累积 18000 多个属性，且无法表达 per product 的 metric。Snapshot 节点本质是给 metric 一个独立 identity，方便加 provenance, 加 time, 加 lineage。

---

## 2. Relationship Inventory (边清单)

边分两栏：**Structural** 和 **Causal**。每条边明确写出 (a) 起点终点, (b) 关键属性, (c) 权重公式, (d) 数据来源。

### 2.1 Structural Edges (deterministic, 每晚 batch 重算)

| # | Relationship | From → To | Key Properties | Weight Formula | Source |
|---|--------------|-----------|----------------|----------------|--------|
| S1 | `[:SOLD_BY]` | Product → Store | (none) | n/a | static config |
| S2 | `[:PROMOTES]` | Campaign → Product | `status` | n/a | ads_performance.campaigns[].asin |
| S3 | `[:OF_SCOPE]` | MetricSnapshot → Store/Product/Campaign | (none) | n/a | loader 写入 |
| S4 | `[:ON_DATE]` | MetricSnapshot → DailySnapshot | (none) | n/a | loader 写入 |
| S5 | `[:CONTRIBUTES_REVENUE_TO]` | Product → Store | `share`, `revenue_30d` | `share = product.revenue / store.total_revenue` (over time_window) | derived from product_performance |
| S6 | `[:CONTRIBUTES_MARGIN_TO]` | Product → Store | `margin_share`, `sensitivity` | `margin_share = (product.revenue * product.net_margin_after_ads) / store.total_net_profit_after_ads`; `sensitivity` 来自历史回归 (低 margin 高 ad spend 的 ASIN sensitivity 高) | derived |
| S7 | `[:REPLENISHES]` | PurchaseOrder → Product | `quantity`, `production_end_date` | n/a | inventory.purchase_orders[] |
| S8 | `[:CONTAINS]` | ShipmentOrder → Product | `quantity`, `ship_date`, `arrival_date` | n/a | inventory.shipment_orders[] |
| S9 | `[:TARGETS]` | Goal → Store/Product/Campaign | `priority` | n/a | goals.json |
| S10 | `[:CONSTRAINS]` | Guardrail → Store/Product/Campaign | `kind` (must_respect/soft) | n/a | goals.json.guardrails[] |
| S11 | `[:GOVERNS]` | InventoryPolicy → Product | (none) | n/a | inventory policy config |

### 2.2 Causal Edges (model derived, 必须带置信度)

| # | Relationship | From → To | Key Properties | Source / Model | 说明 |
|---|--------------|-----------|----------------|---------------|------|
| C1 | `[:CAUSES_REVENUE]` | Campaign → Product | `elasticity`, `r2`, `sample_size`, `model_version`, `last_trained_at`, `confidence` | ridge regression on lookback 90d | "ad spend 加 1% → product revenue 变 elasticity%"。Stage 1 用线性近似，后续换 Bayesian。 |
| C2 | `[:CAUSES_TOTAL_REVENUE]` | Store → Store (self loop with metric pair) | `from_metric: "ad_spend"`, `to_metric: "total_revenue"`, `elasticity`, `r2`, ... | same model registry | 用于回答 "总 ad spend 涨 10% 会带动 total revenue 多少"。 |
| C3 | `[:CAUSES_STOCKOUT]` | Product → Product (self loop) | `from_metric: "daily_velocity"`, `to_metric: "stockout_eta"`, days projection | inventory forecasting | 用于 inventory guardrail 触发预警。 |
| C4 | `[:DERIVED_BY]` | CausalEdge (reified) → CausalModel | (none) | n/a | 当因果边需要严格 provenance 时把边升级为节点。Stage 1 不用，留扩展位。 |

> **为什么 causal edge 不和 structural edge 复用同一条 relationship**：retrieval 层会按边类型决定置信度。Structural 边可以直接当事实用；causal 边必须把 r2 和 sample_size 喂给 agent，让 agent 在 prompt 里说 "based on a model with r2=0.78 over 90 days"。混用会让 agent 把推断当事实。

> **关于 null edge**：不存。"无观测" 用边的缺失表示。仅当 missing 本身有意义 (例如 API 拉到了空 array) 时建一个 `(:Observation {status: "insufficient_data", reason})` 节点挂在对应 entity 上。

---

## 3. Property Contracts (字段对照表)

每个 snapshot 节点字段严格对齐 API response。loader 里写一个 dataclass / pydantic model，反序列化后直接 `**dict` 进 Cypher `SET`。

### 3.1 AdsSnapshot ← `AdsExecutiveSummaryResponseSchema`

| Property | API Field | Type | Notes |
|----------|-----------|------|-------|
| `ad_sales` | ad_sales | float | |
| `ad_spend` | ad_spend | float | |
| `ad_impressions` | ad_impressions | int | |
| `ad_ctr` | ad_ctr | float | 0..1 |
| `ad_clicks` | ad_clicks | int | |
| `ad_cvr` | ad_cvr | float | |
| `ad_orders` | ad_orders | int | |
| `ad_units_sold` | ad_units_sold | int | |
| `acos` | acos | float | |
| `roas` | roas | float | |
| `cpc` | cpc | float | |
| `cpm` | cpm | float | |
| `time_in_budget` | time_in_budget | float | |
| `ad_tos_is` | ad_tos_is | float | top of search impression share |
| `ads_non_optimal_spend` | ads_non_optimal_spend | float | 关键 metric for "wasted_ad_spend" case |
| `time_window` | (param) | string | "last_7d" / "last_14d" / "last_30d" |
| `granularity` | (param) | string | "total" or "daily" |
| `fetched_at` | (loader) | datetime | provenance |
| `source_endpoint` | (loader) | string | "ads_executive_summary" |

### 3.2 AttributionSnapshot ← `AttributionExecutiveSummaryResponseSchema`

字段同上规则，prefix 改为 `attribution_`。覆盖 attribution_sales, attribution_spend, attribution_impressions, attribution_ctr, attribution_clicks, attribution_cvr, attribution_orders, attribution_units_sold, attribution_acos, attribution_roas, attribution_cpc, attribution_cpm。

### 3.3 OrganicSnapshot ← `OrganicExecutiveSummaryResponseSchema`

organic_sales, organic_impressions, organic_ctr, organic_clicks, organic_cvr, organic_orders, organic_units_sold。

### 3.4 CFOSnapshot ← `CFOExecutiveSummaryResponseSchema`

available_capital, frozen_capital, borrowed_capital, gross_profit, gross_margin, contribution_profit, contribution_margin, net_profit, net_margin, opex, roi, cost_of_goods_sold, amazon_fees, lost_sales。

### 3.5 InventorySnapshot ← `InventoryExecutiveSummaryResponseSchema`

fba_in_stock_rate, fbt_in_stock_rate, three_pl_in_stock_rate, storage_costs, shipping_costs, forecasting_accuracy, inventory_turnover, safety_stock, doi_available, total_doi, estimated_stock_out_date, available_stock, in_transit, receiving, total_available, units_to_order, recommended_order_date, lost_sales。

注意 `purchase_orders[]` 和 `shipment_orders[]` 不作为属性放在 snapshot 上, 而是各自抽出来变成独立节点 `:PurchaseOrder` 和 `:ShipmentOrder`，因为它们有自己的生命周期和外键关系。

### 3.6 TotalSnapshot ← `TotalExecutiveSummaryResponseSchema`

total_sales, total_spend, total_impressions, ctr, cvr, total_clicks, total_orders, total_units_sold, total_ntb_orders, tacos, mer, lost_sales。

### 3.7 WhatIfSnapshot ← `POST total` (what_if)

字段策略不同：API 返回的是嵌套结构 (no_sales/poor/mid/good 四个 tier)。我们把每个 tier 各自落成一个 WhatIfSnapshot 节点，用属性 `scenario_tier ∈ {no_sales, poor, mid, good, base}` 区分。`base` tier 对应顶层未嵌套的字段。

每个 WhatIfSnapshot 节点字段：ad_spend_what_if, ad_sales_what_if, ad_impressions_what_if, ad_clicks_what_if, ad_orders_what_if, ad_units_sold_what_if, organic_sales_what_if, organic_impressions_what_if, organic_clicks_what_if, organic_orders_what_if, organic_units_sold_what_if, attribution_sales_what_if, attribution_clicks_what_if, attribution_orders_what_if, attribution_units_sold_what_if, target_doi, lead_time_days, safety_stock_days, production_lead_time, scenario_tier。

---

## 4. Goal & Guardrail Schema (重点)

### 4.1 三种约束节点的分工

实际 ecommerce ops 里 "guardrail" 是个糊涂概念，有 soft 目标也有 hard 红线，还有库存这种多变量约束。我们用三类节点把它拆清楚。

```
(:Goal)            软目标，agent 应该 "尽量达到"
(:Guardrail)       硬红线，agent 必须 "不违反"
(:InventoryPolicy) 多变量库存策略，单独一类是因为它的 reorder math 比单字段 threshold 复杂得多
```

### 4.2 Goal 节点契约

```
(:Goal {
  goal_id: "goal_revenue_q",
  metric: "revenue",                  -- 哪个 metric
  operator: ">=" | "<=" | "==",
  target: 132000,
  horizon: "rolling_30d" | "quarter" | "month" | "week",
  priority: "low" | "medium" | "high" | "must_respect",
  source: "user" | "system_default",
  active: true,
  valid_from: datetime(),
  valid_to: null,                     -- null = 当前生效
  created_at: datetime(),
  updated_at: datetime()
})
-[:TARGETS {priority}]->(:Store|:Product|:Campaign)
```

### 4.3 Guardrail 节点契约

```
(:Guardrail {
  guardrail_id: "gr_ad_spend_cap",
  rule_text: "monthly_ad_spend_must_not_exceed_15000",
  scope_metric: "ad_spend",           -- 监控哪个 metric
  threshold_op: "<=",
  threshold_value: 15000,
  period: "month" | "week" | "day" | "rolling_30d",
  kind: "must_respect" | "soft_warn",
  active: true,
  valid_from, valid_to, created_at, updated_at
})
-[:CONSTRAINS]->(:Store|:Product|:Campaign)
```

### 4.4 InventoryPolicy 节点契约 (多变量)

```
(:InventoryPolicy {
  policy_id: "policy_ASIN_A",
  on_hand_units: 200,
  in_transit_units: 0,
  in_transit_eta_days: 4,
  lead_time_min_days: 6,
  lead_time_max_days: 17,
  safety_stock_days: 7,
  target_doi_days: 60,
  reorder_point_units: derived,       -- safety_stock_days * daily_velocity
  max_single_order_units: 5000,
  active, valid_from, valid_to
})
-[:GOVERNS]->(:Product)
```

`reorder_point_units` 由 loader 用当前 daily_velocity 重算。所以这个节点也是每晚被刷新的，但 user 设定的部分 (lead_time, safety_stock_days, target_doi_days) 由用户的 write API 控制，loader 不覆盖用户字段。

### 4.5 用户编辑流程 (write path)

用户在 dashboard 改一个 goal 的时候，retrieval 层暴露的 `update_goal(goal_id, patch)` 走这个 Cypher 模式：

```cypher
MATCH (g:Goal {goal_id: $goal_id, active: true})
SET g.active = false, g.valid_to = datetime()
WITH g
CREATE (g2:Goal {
  goal_id: $goal_id,
  metric: g.metric,
  operator: coalesce($patch.operator, g.operator),
  target: coalesce($patch.target, g.target),
  ...
  active: true,
  valid_from: datetime(),
  source: "user",
  created_at: datetime()
})
```

也就是 **不 in place mutate, 走版本化 supersede**。这样 audit trail 完整，agent 可以看到 "目标 1 周前从 130k 改到 132k 了"。

### 4.6 Agent 怎么用

agent 推方案前调一个 `check_constraints(action_plan)` tool, 内部跑：

```cypher
MATCH (g:Guardrail {active: true})-[:CONSTRAINS]->(e)
WHERE e.id IN $affected_entities
RETURN g, e
```

任何 must_respect guardrail 触发就拒绝该方案，soft_warn 就在 prompt 里加 caveat。

---

## 5. Cypher Constraints & Indexes

参见 `constraints.cypher`。原则：每个 entity 节点有 unique constraint, snapshot 节点有 (entity_id, date, scope) 复合 unique。

---

## 6. Open Questions (留给后面讨论)

1. **Multi tenant**: Stage 1 单 tenant，但 Store 节点上 `tenant_id` 字段已经预留。是否需要 `:Tenant` 节点把多个 Store 聚合，等开始接第二个商家时再决定。
2. **Time series 粒度**: 现在 `:DailySnapshot`. 如果要支持 hourly intraday view (例如 ad budget 急刹车场景)，需要扩成 `:HourlySnapshot`。先不做。
3. **Causal model retraining cadence**: r2 漂移到多少触发重训，写在 `:CausalModel` 节点的 `retrain_threshold` 上还是放 ops 配置文件，待定。
4. **What If snapshot 的 TTL**: WhatIfSnapshot 是用户 simulation 产物，不是每天 batch 出来的。要不要 7 天后清掉？倾向于清。
5. **Causal edge 是否 reify 成节点**: Neo4j 5 支持边属性，但严格 provenance 场景 (法律 audit, agent reasoning trace) 可能需要把边升级成节点。Stage 1 暂不做，schema 留扩展位 `:DERIVED_BY`。

---

## 7. Coverage Check (字段覆盖自检)

| API endpoint | 字段总数 | 落到哪类节点/边 | 覆盖率 |
|--------------|---------|-----------------|--------|
| ads | 15 | AdsSnapshot 全部属性 | 100% |
| attribution | 12 | AttributionSnapshot 全部属性 | 100% |
| organic | 7 | OrganicSnapshot 全部属性 | 100% |
| cfo | 14 | CFOSnapshot 全部属性 | 100% |
| inventory | 18 + 2 arrays | InventorySnapshot + PurchaseOrder + ShipmentOrder | 100% |
| total | 12 | TotalSnapshot 全部属性 | 100% |
| what_if (POST) | 19 × 5 tiers | WhatIfSnapshot 多实例 (scenario_tier 区分) | 100% |
| (case fixture) goals.json | 4 + guardrails | Goal + Guardrail + InventoryPolicy | 100% |
| (case fixture) relationships.json | 9 nodes + 8 edges | 已并入上述 schema | 100% |

---

## 8. 下一步

(a) 你 review 这份 schema, 标出疑问。
(b) 确认后, 我把 `seed_wasted_ad_spend.cypher` 跑进 docker 起的 Neo4j, 用 Browser 直观看一遍。
(c) 同时开始写 loader 的真正实现 (替换 endpoint_to_graph.py 里的 stub)。
(d) retrieval 层和 agent tool definition 等 schema 锁定后再写, 避免改两遍。
