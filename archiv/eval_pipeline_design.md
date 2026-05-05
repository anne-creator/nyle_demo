# Evaluation Data Pipeline 设计文档

**状态**: v0.1 草稿
**负责人**: Anne
**最后更新**: 2026-05-01
**抽象层级**: architectural / data engineering
**关联文档**: `plan_design_decisions.md`、`agent_architecture_design.md`、`other_design_decisions.md`

### Changelog

| 版本 | 日期 | 变更 |
|---|---|---|
| v0.1 | 2026-05-01 | 初始草稿。锁定 v1 仅 offline replay；consumer 锁定为 agent 开发团队；预留 shadow / A/B hook |
| v0.2 | 2026-05-01 | 新增 §1.5 数据来源策略（synthetic first 三阶段演进）；新增 §11 Observability 技术选型（OpenTelemetry + Jaeger 替代 LangSmith）；§5.3 trace 接入更新为 OTel SDK |

---

## 0. 与现有文档的关系

本文档对 `other_design_decisions.md` §5 Eval Pipeline 做出**实质性扩展与替换**：原文档仅在 §5.2 列出三种 methodology 作为 open question，本文档锁定 v1 仅 offline replay 单走，并完整定义其 stage 流转、storage schema、attribution 方法和输出格式。

| 现有文档 | 与本文档关系 |
|---|---|
| `plan_design_decisions.md` | 强依赖。Pipeline 的 evaluation unit 就是 plan。`baseline_snapshot`、`targets`、`actions`、`guardrails`、`state` 字段是本 pipeline 的 input。Plan 进入 `completed` state 是本 pipeline 的 trigger。 |
| `agent_architecture_design.md` §8.10 | Pipeline 中的 component trace 层对应 §8.10 中将 Insight、Planner、Simulator、Executor refactor 为 tool 后的 trace 收集口。Monitor 与 Eval 在该文档中已被明确为非 agent 的 background process 与 offline pipeline，本文档采用此立场。 |
| `other_design_decisions.md` §5 | 本文档替换 §5.2 的 open question；继承 §5.1 的四层划分（per plan / per action / per component / failure mode），并对每一层给出具体输出形态。 |

---

## 1. Goal & Scope

### 1.1 单句 Goal

为 agent 开发团队提供一个**可在一夜之间跑出 100 次 agent iteration 评分**的 offline pipeline，使每次 prompt、tool 或 planner 逻辑修改都能在 24 小时内拿到「这次改动是变好了还是变差了」的可信信号。

### 1.2 In Scope (v1)

| 范围 | 说明 |
|---|---|
| Offline replay 单一 methodology | 用历史店铺数据驱动 agent，对照实际 outcome 评分 |
| Layer 1 per plan scoring | Plan 整体 hit / miss / prediction accuracy |
| Layer 2 per action attribution | 每个 action 的 baseline + counterfactual 三组对比 |
| Layer 3 per agent component trace | Insight、Planner、Simulator 出口埋点 |
| Layer 4 failure log | 仅打日志，不做统计 |
| Plan completion 自动 trigger | 与 plan state machine 的 `completed` state 联动 |
| Shadow / A/B hook 预留 | Storage schema 与 trigger 接口为未来留口子，v1 不实现 |

### 1.3 Out of Scope (v1)

| 范围 | 推迟至 |
|---|---|
| Shadow mode 真实运行 | v2 |
| Online A/B cohort 实验 | v3，需等 sellers 数量起量 |
| 严格统计因果方法（DiD、synthetic control、CUPED） | v2，v1 仅 baseline + counterfactual 三组对比 |
| Failure mode 自动分类与统计 | v2，v1 仅打结构化日志 |
| 面向 sellers 的 narrative 输出 | 独立产品决策，不在本 pipeline 范围 |
| 面向投资人 / 商业决策者的聚合报表 | v2 |

### 1.4 非目标

本 pipeline 不是 monitoring。Monitoring 在 `other_design_decisions.md` §2 中定义为对 active plan 的实时 guardrail 监控，运行在 plan execution path 上，与本 pipeline 完全解耦。本 pipeline 只在 plan 进入 `completed` state 后异步触发。

### 1.5 数据来源策略 (Synthetic First, 三阶段演进)

真实卖家运营数据是商业机密，公开 dataset 几乎不存在。早期阶段在没有真实数据的情况下用合成数据先跑通 pipeline 与 agent 是工业界标准做法。本 pipeline 的 data source 设计为**可插拔**，三阶段演进时只换 source，pipeline 内部逻辑完全不动。

#### Stage 0: Synthetic Data (v0, 当前阶段)

构建一个独立的 `market_simulator` 模块，模拟 5 到 10 个 ASIN 的完整业务流：

| 模拟维度 | 实现方式 |
|---|---|
| Demand curve | 每个 ASIN 一条基础曲线，按 elasticity 响应 price |
| Ad funnel | bid → impression → click → conversion，每层有可调 conversion rate |
| 季节性 | 注入年度 + 周度周期信号，模拟圣诞、Prime Day 等 |
| 竞争扰动 | 随机 inject 竞品断货、新进入者、价格战事件 |
| 噪音 | 每层加 Gaussian noise，避免 agent 过拟合到 deterministic 规则 |
| Ground truth 注入 | 显式定义"bid +10% → ROAS +0.05"等 ground truth 规则，供 eval 对照 |

**Synthetic data 的核心价值在于注入 ground truth**：真实数据没有标准答案，但 simulator 里你知道每个 action 应该带来多少效果。这让 eval pipeline 自身的正确性可被验证（"我们的 attribution 算法能不能识别出注入的 ground truth"），是真实数据永远做不到的优势。

#### Stage 1: Seed Sellers Real Data (next step)

找 1 到 3 家种子卖家做 design partner，签 NDA 后通过 Amazon SP API + Ads API 拉取历史数据。这一阶段的目标是**暴露 sim2real gap**：合成数据上很准的 agent 在真实数据上一定会退化，退化的 pattern 是宝贵信号，反过来用于改进 simulator 的真实度。

#### Stage 2: 多卖家 Shadow Mode (next step)

卖家数量到 10 家以上后，开 shadow mode 拿更多真实数据，且能 measure decision divergence。

#### Stage 3: A/B (next step)

50 家以上做 cohort 分组实验，拿到统计上严格的 causal estimate。

#### Sim2Real Risk 缓解

| 风险 | 缓解 |
|---|---|
| Agent overfit 到 simulator assumption | Simulator 注入多种分布与噪音，避免 deterministic 规则；Stage 1 立即对比真实 distribution |
| Simulator 自身有 bug | Eval pipeline 在 simulator 上跑出"已知 ground truth 的复现率"作为 sanity check |
| Synthetic 数据不覆盖 long tail | 显式标注 simulator 不模拟的场景（如 listing suspension、Amazon policy change），不让 agent 在这些场景上被评分 |

---

## 2. Pipeline Stage 流转

### 2.1 Stage 总览

```
Plan completed (trigger)
  ↓
Stage 1  Data Collection         拉取 plan window 内的真实 metrics
  ↓
Stage 2  Baseline Construction   构建 counterfactual baseline trajectory
  ↓
Stage 3  Metric Diff             计算 actual vs predicted vs baseline 三组差值
  ↓
Stage 4  Action Attribution      把 plan 整体 lift 拆分到每个 action
  ↓
Stage 5  Component Trace Aggregation  聚合 insight / planner / simulator 出口
  ↓
Stage 6  Output                  写入 eval_run、plan_score、action_attribution、component_trace 表
```

每个 stage 是一个 pure function，可单独 replay。Stage 间通过 storage 衔接，无 in memory state。这是为了让 v2 引入 shadow mode 时，前 5 个 stage 完全可复用，只需替换 Stage 1 的 data source。

### 2.2 Trigger 机制

**主路径**：plan 进入 `completed` state 时，plan state machine 发出事件 `plan.completed { plan_id, version }`，eval pipeline orchestrator 监听该事件，enqueue 一个 eval job。

**Backfill 路径**：某些 ground truth（如 organic rank 影响、复购率）需要 plan 结束后再等 14 到 30 天才显现。Pipeline 在初次 eval 时给该 plan 打 `eval_status = partial`，并 schedule 一个 14 天和 30 天后的 backfill job，更新 plan_score 表中相关字段，标记为 `eval_status = final`。

**手动 trigger**：开发团队可针对任意已完成 plan 手动重跑 eval，用于 v2 evaluator 改进后回溯历史。

**预留 hook（v1 不实现）**：

```
事件源接口（v1 仅订阅 plan.completed）
  ├─ plan.completed              v1 实现
  ├─ shadow.decision_logged      v2 启用
  └─ ab.cohort_window_closed     v3 启用
```

---

## 3. Storage Schema

### 3.1 表设计总览

| 表 | Producer | Consumer | 主键 |
|---|---|---|---|
| `eval_run` | Pipeline orchestrator | Dashboard、debug | `eval_run_id` |
| `plan_score` | Stage 6 | Layer 1 dashboard | `(plan_id, plan_version, eval_run_id)` |
| `action_attribution` | Stage 4 | Layer 2 dashboard | `(plan_id, plan_version, action_id, eval_run_id)` |
| `component_trace_summary` | Stage 5 | Layer 3 dashboard | `(plan_id, plan_version, component_name, eval_run_id)` |
| `failure_log` | 任意 stage | 长期人工 review | `failure_id` |

所有表通过 `(plan_id, plan_version)` 与 `plan_design_decisions.md` §3 定义的 plan schema 关联。`baseline_snapshot` 是 join 锚点。

### 3.2 `eval_run`

| 字段 | 类型 | 说明 |
|---|---|---|
| `eval_run_id` | UUID | 一次 eval pipeline 执行的标识 |
| `plan_id` | UUID | 被评估的 plan |
| `plan_version` | int | Plan 的 amendment 版本 |
| `triggered_at` | timestamp | 何时被触发 |
| `trigger_source` | enum | `plan_completed` / `manual` / `backfill_14d` / `backfill_30d` |
| `eval_status` | enum | `running` / `partial` / `final` / `failed` |
| `agent_version` | string | 当时使用的 agent 代码版本（git sha） |
| `methodology` | enum | v1 固定 `offline_replay`，预留 `shadow` / `ab` |
| `error_message` | nullable string | 若 failed，记录原因 |

### 3.3 `plan_score` (Layer 1)

| 字段 | 类型 | 说明 |
|---|---|---|
| `plan_id` | UUID | |
| `plan_version` | int | |
| `eval_run_id` | UUID | 关联到具体一次 eval |
| `targets_hit_pct` | float | 命中 target 数 / target 总数 |
| `guardrail_breaches` | int | 整个 plan window 内 breach 次数 |
| `prediction_accuracy_roas` | float | 1 − abs(predicted − actual) / actual |
| `prediction_accuracy_revenue` | float | 同上，对 revenue |
| `prediction_accuracy_margin` | float | 同上，对 margin |
| `actual_vs_baseline_lift_pct` | float | 见 §4 公式，agent 真实净贡献 |
| `predicted_vs_actual_gap` | float | 预测能力差距 |
| `verdict` | enum | `agent_effective` / `agent_predicted_poorly` / `agent_harmful` / `market_drift_dominant` |
| `eval_status` | enum | `partial` / `final` |

### 3.4 `action_attribution` (Layer 2)

| 字段 | 类型 | 说明 |
|---|---|---|
| `plan_id` / `plan_version` / `action_id` | | 主键 |
| `eval_run_id` | UUID | |
| `action_type` | enum | `bid_change` / `reorder` / `price_change` / `budget_realloc` / `keyword_add` |
| `predicted_impact_metric` | string | 该 action 主打的 metric (e.g. `roas`) |
| `predicted_impact_value` | float | Plan 启动时 simulator 给的预测 |
| `actual_impact_value` | float | Stage 4 拆分出的实际 |
| `baseline_impact_value` | float | 不做该 action 的 counterfactual |
| `attribution_confidence` | enum | `high` / `medium` / `low`，基于 isolation 难度 |
| `verdict` | enum | `effective` / `neutral` / `harmful` |

### 3.5 `component_trace_summary` (Layer 3)

| 字段 | 类型 | 说明 |
|---|---|---|
| `plan_id` / `plan_version` / `component_name` | | 主键 |
| `eval_run_id` | UUID | |
| `component_name` | enum | `insight` / `planner` / `simulator` / `executor` |
| `output_quality_score` | float | 0 到 1，按组件特定 metric 计算 |
| `metric_definition` | string | 如 `lifecycle_classification_accuracy` |
| `error_count` | int | 该组件在该 plan 中明确报错次数 |
| `notes` | jsonb | 结构化备注，用于 v2 的 failure mode 分类输入 |

### 3.6 `failure_log` (Layer 4)

v1 仅打日志，不分类。Schema 故意保持宽松：

| 字段 | 类型 | 说明 |
|---|---|---|
| `failure_id` | UUID | |
| `plan_id` / `plan_version` | | 来源 |
| `component_name` | enum | 哪个 stage 或 component 抛的 |
| `raw_signal` | jsonb | 原始 error 或 anomaly payload |
| `tentative_label` | nullable string | 若开发者手动标注，写在这里 |
| `created_at` | timestamp | |

---

## 4. Baseline + Counterfactual 因果归因方法

### 4.1 为什么需要

直接看 actual ROAS 和 target ROAS 的差距会把 market natural fluctuation 当成 agent 的功劳。最典型的例子：圣诞季销量天然增长，如果不扣除季节性，agent 任何 plan 都会显得很有效。本节定义 v1 用最简单可行的方法把 market drift 从 agent 真实贡献中分离出来。

### 4.2 三组数字

对每个 plan 在 evaluation window 结束时构造三个 metric trajectory：

| 名称 | 来源 | 含义 |
|---|---|---|
| `actual` | 真实 platform 数据 | 实际发生了什么 |
| `predicted` | Plan 启动时 simulator 的输出 | Agent 当时认为会发生什么 |
| `baseline` | Stage 2 构建 | 如果 agent 啥也不做，会发生什么 |

### 4.3 Baseline 构建方法 (v1)

Baseline trajectory 用以下两层信号合成：

**第一层 historical trend**：取 plan 启动前 8 周的同 ASIN 同 metric 数据，做简单线性外推得到 trend baseline。

**第二层 seasonality overlay**：取同 ASIN 上一年同月份的 metric 数据，计算 year over year 季节性系数，叠加到 trend baseline 上。若该 ASIN 不足一年历史，使用同类目 aggregated 季节性曲线作为 fallback。

**最终 baseline = trend × seasonality_coefficient**。

这两层都是 deterministic 的简单算法。v1 不引入 ML 模型，因为：

1. 没有足够数据训练 baseline forecaster
2. 引入 ML baseline 后，eval pipeline 自身的不确定性会污染 attribution
3. Baseline 的目标不是预测最准，而是提供一个**可解释的、不偏向 agent 的对照点**

### 4.4 四象限 verdict 规则

由两组差值组合判定 plan 的 verdict：

```
A = actual − baseline       (agent 净贡献)
B = predicted − actual      (agent 预测偏差)
```

| A | abs(B) | Verdict | 说明 |
|---|---|---|---|
| > 0 | 小 | `agent_effective` | Agent 真有效，且预测准。理想态。 |
| > 0 | 大 | `agent_predicted_poorly` | Agent 有效但预测能力差。需优化 simulator。 |
| < 0 | 任意 | `agent_harmful` | Agent 实际有害。需在 planner 中抑制此类决策。 |
| ≈ 0 | 任意 | `market_drift_dominant` | Agent 没起作用，看到的几乎都是 market 波动。 |

### 4.5 Per Action Attribution (Layer 2)

将 plan 整体的 `A = actual − baseline` 拆分到每个 action。v1 使用**时间窗口 isolation 法**：

对每个 action 找一个尽量隔离的时间窗口（该 action 生效的前 N 天与后 N 天，且无其他 action 同时生效），计算窗口内的 metric delta 与 baseline delta 的差。N 默认 7 天。

若 plan 内多个 action 时间高度重叠，标记 `attribution_confidence = low`，并写入 failure log 作为 v2 的输入。这是 v1 的已知 limitation。

### 4.6 为什么 v1 不上 DiD / synthetic control

| 方法 | v1 不上的原因 |
|---|---|
| DiD (Difference in Differences) | 需要找配对的 control group ASIN，需要保证 parallel trends 假设。对单店铺 offline replay 不适用。 |
| Synthetic control | 需要多个 donor pool ASIN 做加权拟合，需要长时间序列。v1 数据量不够。 |
| CUPED | 是方差缩减技术，依赖 pre experiment covariate。Offline replay 中 covariate 已经"已知"，价值有限。 |

这些方法都规划在 v2 的 shadow mode 上线后引入。

---

## 5. 各 Layer 输出形态 (面向 agent 开发团队)

### 5.1 Layer 1 输出 (Per Plan Score)

Dashboard 主视图：每行一个 plan，列为评分维度。开发者可按 verdict 过滤，定位"哪些 agent version 在哪些场景下变差了"。

| Plan | Agent Ver | Target ROAS | Actual | Predicted | Baseline | A=Act−Base | B=Pred−Act | Verdict |
|---|---|---|---|---|---|---|---|---|
| P0042 | v1.3 | 3.2 | 2.9 | 3.1 | 2.7 | +0.2 | +0.2 | `agent_effective` |
| P0043 | v1.3 | 2.8 | 2.5 | 3.0 | 2.6 | −0.1 | +0.5 | `agent_harmful` |
| P0044 | v1.4 | 4.0 | 4.1 | 4.0 | 3.9 | +0.2 | −0.1 | `agent_effective` |

### 5.2 Layer 2 输出 (Per Action Attribution)

下钻视图：点开某个 plan，看每个 action 的归因。开发者用此识别"哪类 action 持续有害"，反馈到 planner prompt 或 tool 设计。

| Plan | Action | Type | Predicted | Actual | Baseline | Confidence | Verdict |
|---|---|---|---|---|---|---|---|
| P0042 | A1 | bid_change | +0.4 | +0.5 | +0.05 | high | effective |
| P0042 | A2 | keyword_add | +0.2 | +0.05 | +0.04 | medium | neutral |
| P0042 | A3 | budget_realloc | +0.1 | −0.15 | +0.0 | low | harmful |

### 5.3 Layer 3 输出 (Component Trace Summary)

按 agent 组件聚合的质量评分。用于回答"是 insight 阶段就错了，还是 planner 阶段策略错了"。

| Plan | Component | Output Quality Metric | Score | Errors |
|---|---|---|---|---|
| P0042 | insight | top issue precision | 0.67 | 0 |
| P0042 | insight | lifecycle classification accuracy | 1.0 | 0 |
| P0042 | planner | action selection consistency | 0.85 | 0 |
| P0042 | simulator | ROAS forecast MAPE | 0.06 | 0 |

### 5.4 Layer 4 输出 (Failure Log)

不做 dashboard，仅是 jsonl 日志文件。每条结构化 log 包含 `plan_id`、`component_name`、`raw_signal`。开发者周期性人工 review，为 v2 的自动分类积累训练数据。

### 5.5 跨 plan 聚合视图

第二个 dashboard：按 agent version 横向对比。

| Agent Ver | Plans Evaluated | `agent_effective` rate | `agent_harmful` rate | Mean Prediction Accuracy |
|---|---|---|---|---|
| v1.2 | 87 | 41% | 18% | 0.71 |
| v1.3 | 92 | 53% | 12% | 0.78 |
| v1.4 | 45 | 58% | 9% | 0.81 |

这是开发团队判断"上一次 prompt 改动到底变好了没"的核心视图。

---

## 6. 与 Plan Design 的接口

Pipeline 完全依赖 plan schema 中的以下字段，任何 plan schema 变更都需同步更新本 pipeline：

| Plan 字段 | Pipeline 用途 |
|---|---|
| `plan_id` / `version` | eval 主键 |
| `baseline_snapshot` | Stage 2 baseline 构建的起点（已 lock 的初始 metric） |
| `targets` | Layer 1 命中率计算 |
| `actions` | Layer 2 attribution 拆分单元 |
| `guardrails` | Layer 1 breach 计数 |
| `horizon` | Evaluation window 长度 |
| `lifecycle_stage` | Component trace 中 insight 分类正确性的 ground truth 标签 |
| `state` | `completed` 触发 pipeline，`aborted` 跳过或单独标记 |

**关键 invariant**：`baseline_snapshot` 必须在 plan 启动瞬间 lock，且不可在 plan window 内被覆盖。这是本 pipeline 因果归因的根基。任何 mid plan amendment 必须保留原 baseline 的不可变副本。

---

## 7. 与 Agent Architecture 的接口

按 `agent_architecture_design.md` §8.10 的 refactor 映射，本 pipeline 对各组件 trace 的接入点如下：

| 组件（refactor 后）| Pipeline 接入方式 |
|---|---|
| `data_query_tool` | 不入 component trace，仅在 failure_log 记录 query error |
| `insight_tool` | 出口埋 trace：top issue ranking、lifecycle classification 结果 |
| `plan_generation_tool` | 出口埋 trace：被选中的 action 列表与候选 action 列表 |
| `whatif_tool` / `forecast_tool` | 出口埋 trace：predicted metrics（即 plan 中的 `predicted_*`）|
| `executor_tool` | 出口埋 trace：每个 action 实际执行时间戳与返回 status |
| Monitor (background process) | 出口埋 trace：guardrail breach 事件的 raw payload |

若 `agent_architecture_design.md` §8.10 的 refactor 决策仍处 pending，本 pipeline 的 trace 接入点将临时映射到当前 8 sub agent 的对应 agent 出口。Refactor 完成后切换映射，pipeline 内部逻辑无需变化。

---

## 8. v1 实现优先级

| 优先级 | 项目 | 估计工作量 |
|---|---|---|
| P0 | Stage 1 数据收集 + Stage 2 baseline 构建 + Stage 3 diff + Layer 1 输出 | 完整闭环最小可用 |
| P0 | `eval_run` + `plan_score` 表 + 基础 dashboard | 与上同步 |
| P1 | Stage 4 attribution + Layer 2 输出 | 在 P0 跑通后立即上 |
| P1 | `action_attribution` 表 | 与上同步 |
| P2 | Stage 5 component trace + Layer 3 输出 | 依赖 agent 各组件埋点完成 |
| P2 | 跨 plan 聚合视图（按 agent version） | Layer 1 数据稳定后 |
| P3 | Backfill 14d / 30d 路径 | Plan 数据量足够后 |
| P3 | Failure log 结构化输出 | 配合人工 review |
| Future | Shadow mode | v2 |
| Future | A/B cohort | v3 |

---

## 9. Open Questions

| 编号 | Question | Impact | Owner |
|---|---|---|---|
| 1 | Baseline 的季节性曲线数据从哪来？同店铺前一年 vs 同类目 aggregated，哪个 fallback 优先？ | Stage 2 准确度 | Anne |
| 2 | Organic rank 影响窗口如何确定？固定 14 天 backfill 是否足够？是否需要按 keyword competitiveness 自适应？ | Backfill 设计 | Anne |
| 3 | Prediction accuracy 的"可接受阈值"是多少？低于多少应当 alert agent dev team？ | Layer 1 verdict 分界 | Anne |
| 4 | Plan amendment 是否各算一次独立 eval，还是合并为一个？合并时 baseline 用哪个版本？ | eval_run 数量级与 attribution 复杂度 | Anne |
| 5 | Aborted plan 如何 eval？跳过、部分评分、还是单独 verdict 类别？ | plan_score schema | Anne |
| 6 | Time window isolation 法在 action 重叠严重时几乎全部 low confidence，是否需要 v1.5 引入轻量 regression 解耦？ | Layer 2 实用性 | Anne |
| 7 | Component trace 中 insight 的"top issue precision"如何拿 ground truth？需要人工标注 sample plans？ | Layer 3 可信度 | Anne |
| 8 | Pipeline 跑批的频率与并发上限？开发者一天能跑多少 agent iteration eval？ | Infra 成本 | Anne |

---

## 10. Pending Decisions (与现有文档的对齐)

| 编号 | Decision | 影响范围 |
|---|---|---|
| 1 | 本文档替换 `other_design_decisions.md` §5.2 的三选一 open question，明确 v1 仅 offline replay。需要在 §5.2 写一行 redirect 到本文档。 | 文档间一致性 |
| 2 | 本文档假设 `agent_architecture_design.md` §8.10 的 refactor（8 agent 转 tool）会发生，trace 接入点按 refactor 后命名。若该 refactor 被否决，本文档 §7 需切回 8 agent 命名。 | §7 命名 |
| 3 | `plan_design_decisions.md` §3 定义的 `lifecycle_stage` 字段被本文档当作 ground truth 用于 evaluate insight component。若 lifecycle 本身就是 insight 的输出，则评估 insight 时存在自我循环，需在 plan schema 中区分"用户/历史给定的 lifecycle"与"insight 推断的 lifecycle"。 | Plan schema 微调 |

---

## 11. Observability 技术选型

### 11.1 决策结论

**采用 OpenTelemetry + 自建 backend 替代 LangSmith** 作为 component trace 与 LLM call trace 的 instrumentation 标准。

### 11.2 选型对比

| 维度 | OpenTelemetry + Jaeger / Tempo | LangSmith |
|---|---|---|
| 成本 | 免费（self host） | 按 seat / month 付费 |
| 锁定 | CNCF 标准协议，backend 与 framework 均可换 | 强绑定 LangChain 生态 |
| LLM 专门支持 | GenAI semantic conventions（2024 标准），可记录 prompt、completion、token、cost | 开箱即用，UX 更直观 |
| 全栈 trace 覆盖 | 端到端：LLM call、tool 执行、DB 查询、HTTP 调用统一 | 主要 LLM workflow 视角，非 LLM 部分弱 |
| 生产成熟度 | 极高，云原生标准 | 高 |
| 团队学习曲线 | 中（需理解 trace span） | 低 |

### 11.3 选 OTel 的三条理由

| 理由 | 说明 |
|---|---|
| 架构演进自由度 | Agent 框架未来可能从 LangGraph 迁到 single orchestrator + tools（见 `agent_architecture_design.md` §8.10）。OTel 是协议无关的，agent 框架怎么换 trace 接入点不变。 |
| 全栈视角 | Eval pipeline 不只看 LLM，还要看 tool 执行、DB 查询、API 调用、整个 plan 决策链路。OTel 天然覆盖；LangSmith 主要看 LLM。 |
| 成本控制 | 早期团队不应在 observability 上付 SaaS 费用。OTel + Jaeger 自建一晚上完成。 |

### 11.4 推荐技术栈

```
Instrumentation:  OpenTelemetry Python SDK
                  + opentelemetry-instrumentation-* (httpx, sqlalchemy, ...)
                  + 手动埋点 LLM 调用（GenAI semantic conventions）

Collector:        OpenTelemetry Collector
                  (单点接收 trace，转发给任意 backend，方便切 backend)

Backend (v1):     Jaeger (self host, free, Docker compose 起)
                  备选: Tempo (Grafana 体系)

Visualization:    Grafana (统一看 trace、metric、log)

可选补充:         Langfuse (open source self host)
                  若未来 OTel + Jaeger 对 LLM debug UX 不够，再补 Langfuse 做 LLM 专项视图
```

### 11.5 Trace 接入约定

每个 agent component（按 §7 mapping）在出口处生成一个 OTel span，按以下 attributes 命名：

| Attribute | 说明 |
|---|---|
| `gen_ai.system` | 底层 LLM provider，如 `anthropic` |
| `gen_ai.request.model` | 模型名 |
| `gen_ai.usage.input_tokens` | 输入 token |
| `gen_ai.usage.output_tokens` | 输出 token |
| `agent.component` | 自定义：`insight` / `planner` / `simulator` 等 |
| `agent.plan_id` | 关联到具体 plan |
| `agent.plan_version` | 关联到 plan amendment 版本 |
| `agent.eval_run_id` | 若该 trace 是 eval pipeline 触发的，关联回 eval_run |

Stage 5 的 component_trace_summary 通过查询 OTel backend（Jaeger）按 `agent.plan_id` 聚合 spans 生成。
