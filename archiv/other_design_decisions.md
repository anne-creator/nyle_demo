# Other Design Decisions

**状态**: v0.2 草稿
**负责人**: Anne
**最后更新**: 2026-05-01

### Changelog

| 版本 | 日期 | 变更 |
|---|---|---|
| v0.1 | 2026-05-01 | 初始草稿 |
| v0.2 | 2026-05-01 | 移除中英双语，改为中文行文 + 英语 terminology |

> **重要**: 本文档定义的 8 个 LangGraph sub-agents 架构与 `agent_architecture_design.md` §8 主张的 single orchestrator + tools 架构存在根本冲突，详见 `agent_architecture_design.md` §0 与 §8.10。本文档当前内容为现有方向，是 pending decision 的 baseline。

---

## 1. System Architecture

### 1.1 Topology

```
[Dashboard UI] <-> [SSE stream] <-> [Backend API]
       ↑                                  |
       |                                  ↓
[Chat UI] <-> [Conversation API] <-> [Agent Orchestrator (LangGraph)]
                                          |
                ──────────────────────────────────────────────────────
                |        |          |        |        |          |        |
            [Data]  [Insight]  [Planner] [Sim]  [Exec]  [Monitor] [Eval]
                                          |
                       [现有 platform API: ~80 endpoints, 6 domains]
                                          |
                            [Postgres + Redis cache + vector store]
```

### 1.2 Data Layer

| Storage | Purpose |
|---|---|
| Postgres | Plans、amendments、baseline snapshots、action logs、user state |
| Redis | Semantic cache for repeated queries、短期 plan snapshots |
| Vector store | Insight embeddings, 用于 retrieve 相似 historical plans 和相似 ASINs |
| Time-series store (TBD) | Baseline metric snapshots 和 monitoring data（候选: Postgres + TimescaleDB 或 InfluxDB）|

---

## 2. Agent Roles

> **冲突说明**: 本节定义的 8 个 sub-agents 与 `agent_architecture_design.md` 主张冲突。后者建议将 Data / Insight / Planner / Simulator / Executor refactor 为 tools，将 Monitor / Eval refactor 为 background processes。Refactor 映射见 `agent_architecture_design.md` §8.10。

| Agent | Responsibility |
|---|---|
| Orchestrator | Routes user intents, coordinates sub-agents, manages plan state transitions |
| Data | 调用 platform API。优先使用 exec-overview endpoint，避免不必要的深层查询。|
| Insight | 分析 performance data，对 ASIN lifecycle stage 分类，识别 profit impact 最大的 top-K issues。|
| Planner | 组合 plan: actions、caps、guardrails。遵守 budget 和 lifecycle constraints。|
| Simulator | 预测 execution 前后的 profit、ROAS 和 inventory trajectory，渲染 dashboard delta view。|
| Executor | 通过 platform API 执行已 confirmed actions，处理 partial failure 的 retry + rollback。|
| Monitor | 后台 loop on active plans。Watches guardrails。Triggers amendments 或 alerts。|
| Eval | 在 plan completion 时运行，对照 baseline 和 targets scoring，结果 feed 入 agent iteration loop。|

---

## 3. ASIN Lifecycle Classification

每个 ASIN 被赋予一个 lifecycle tag，这个 tag 直接改变 evaluation criteria。一个处于 launch 期的产品出现 negative ROAS 是 on track；但一个 mature 产品出现同样的数字则代表 underperforming。

### 3.1 四个 Stages

| Stage | Signals | Eval Criteria |
|---|---|---|
| Launch | < 90 天 since first sale，cumulative units 低，organic rank 持续提升 | 高 ad spend 可接受，ROAS 非 primary，关注 impressions 和 conversion rate |
| Growth | Velocity trending up，ROAS stabilizing，organic rank improving | Profit 和 ROAS 同等重要，若 ROAS 保持则 scale ad spend |
| Mature | Steady velocity，stable organic rank，efficient ad-to-profit ratio | Optimize for margin，harvest organic，defend rank |
| Decline | Velocity declining，ROAS dropping，no marketing levers responding | Minimize loss，clear inventory，decide on EOL |

### 3.2 Classifier 方案

- **v1 (heuristic)**: 基于 time-since-launch、cumulative units、30-day velocity trend、ad-spend-to-profit ratio、organic rank trajectory 的 rule-based system。
- **v2 (learned)**: 需要 labeled ASINs 作为 training data。**Open question: 是否存在 ground truth labels？**

---

## 4. Notification System

### 4.1 Channels

| Channel | Use Case |
|---|---|
| SSE (server-sent events) | In-app real-time updates: plan state、monitor pings、chat streaming |
| Email | Guardrail breaches、amendment proposals、plan completion summaries |
| In-app inbox | 所有 notifications 的 persistent log |

### 4.2 Alert Types and Routing

| Type | Severity | Channels |
|---|---|---|
| Guardrail breach | Urgent | SSE + Email |
| Amendment proposal | Important | SSE + Email |
| Plan status change | Info | SSE + In-app |
| Daily digest | Info | Email (opt-in) |

### 4.3 Open Question

是否设置 inventory hard floor，当 inventory 跌破 threshold 时由 executor **automatically** reorder（无需 user click），以应对 fulfillment lead time 的约束？还是所有 actions 都需要 HITL？

---

## 5. Eval Pipeline

Eval pipeline 是 plan abstraction 存在的根本原因。没有它，agent iteration 无从实现。

### 5.1 Four Layers

| Layer | What It Measures |
|---|---|
| Per-action attribution | 这次特定的 bid change 是否如 prediction 那样 move ROAS？相对 baseline 的 causal inference。|
| Per-plan scoring | Plan 是否 hit targets？Guardrail breaches？Prediction accuracy？|
| Per-agent component | LangSmith-style traces。Insight quality（issue detection precision and recall）、planner decision quality、simulator forecast accuracy。|
| Failure mode taxonomy | Hallucinated SKUs、bad data joins、wrong lifecycle classification、execution errors。Track frequency over time。|

### 5.2 Three Methodologies

| Method | Description | Trade-offs |
|---|---|---|
| Offline replay | Historical store data + synthetic agent decisions scored against actual outcomes | 启动最快，但 historical user actions 已混入 data，存在 confounding risk |
| Online A/B | Cohort split on real users: treatment 用 AI plans，control 用 manual 或 rule-based | Gold standard，但需要 user volume |
| Shadow mode | Agent 并行运行但不 execute。对比其 decisions 与 user 实际 choices。| 折中方案，无 execution risk，但无法 measure 实际结果 |

**Open Question**: v1 优先选择哪种 methodology？

---

## 6. Caps and Constraints

Caps 由 planner 在 composition 阶段执行，并在 executor 每次 action 前 re-checked。

| Cap Type | Scope | Example |
|---|---|---|
| Total ad budget | Account, monthly | 所有 campaigns 共 $5,000 |
| Max reorder spend | Account, plan-horizon | $20,000 in inventory commits |
| Max bid increase | ASIN, single action | +30% per amendment |
| Min margin floor | ASIN | Margin 不得低于 15% even if it lifts revenue |
| Max plan duration | Account | 90 天 maximum |

---

## 7. Bidirectional Sync

Chat panel 和 dashboard 通过 shared 的 plan / store store 实现 bidirectional sync。任意 surface 的 edits 都通过 SSE 实时 propagate（dashboard 用 SSE stream，chat 用 message stream）。用户可以从任意一个 surface confirm a plan。

---

## 8. Out of Scope for v1 (Deferred to v2+)

- Multi-store 和 agency mode
- Cross-marketplace (CA, EU, JP)
- Non-Amazon channel parity
- Learned lifecycle classifier (v1 仅 heuristic)
- Fully autonomous execution
- Slack 和 SMS notifications

---

## 9. Open Questions Summary

| # | Question | Impact Area |
|---|---|---|
| 1 | 6 个 endpoint domains 的具体名称是什么？ | Data agent routing |
| 2 | Autonomy threshold: inventory floor auto-reorder？ | Executor design 和 trust model |
| 3 | v1 eval methodology 优先级 | Eval pipeline 架构 |
| 4 | Lifecycle ground truth labels 是否可得？ | Classifier design |
| 5 | US-only for v1 是否 confirmed？ | Product scope |
| 6 | Cap source: onboarding 还是 inferred？ | Planner agent |
| 7 | User override default behavior | Plan state machine |
| 8 | Time-series store selection | Data layer |
