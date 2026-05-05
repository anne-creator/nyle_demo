# Cross-Domain Agent 架构设计文档

**状态**: v0.2 草稿
**负责人**: Anne
**最后更新**: 2026-05-01
**抽象层级**: strategic / architectural
**关联文档**: `plan_design_decisions.md`, `other_design_decisions.md`

### Changelog

| 版本 | 日期 | 变更 |
|---|---|---|
| v0.1 | 2026-05-01 | 初始草稿 |
| v0.2 | 2026-05-01 | 移除中英双语，改为中文行文 + 英语 terminology；新增 §8.7 shared blackboard 失效分析；新增 §8.8 tool vs sub-agent 术语规范；新增 §8.9 critical invariant |

---

## 0. 与现有文档的关系

本文档位于现有两份文档之上一层。它定义产品的核心 problem framing、data model philosophy 和 agent architecture philosophy。两份现有文档定义具体的 plan schema、state machine、agent roles 和 data store 选择。

### 与现有决策的冲突点

| 议题 | `other_design_decisions.md` 现状 | 本文档主张 | 状态 |
|---|---|---|---|
| Agent 架构 | 8 个 LangGraph sub-agents (Orchestrator, Data, Insight, Planner, Sim, Exec, Monitor, Eval) | Single orchestrator + tools | Pending |
| Data model | Postgres + Redis + vector + time-series | Knowledge graph 主导 + relational 为辅 | Pending |
| 跨域 reasoning | 通过 orchestrator routing 暗含 | 显式通过 weighted edges 和 propagation rules | Pending |

### 与现有决策的一致点

Plan 作为 versioned hypothesis、guardrail 机制、in-scope vs out-of-scope 变更分类，与 `plan_design_decisions.md` 完全一致。本文档对 plan 概念的描述只是更抽象的重述。

---

## 1. 核心 Problem Framing

### 1.1 问题不是「企业数据 chatbot」

真正的问题是 **cross-domain entanglement**（跨域纠缠）。在亚马逊卖家业务中，advertising、inventory、product-level goals、store-level goals 不是独立模块，它们持续相互影响:

| 场景 | 跨域影响 |
|---|---|
| 产品 inventory 不足 | 不能盲目继续提高 ad spend |
| Store-level goal 是保护 net margin | Product-level ad goals 可能需要变得更保守 |
| 一个 hero ASIN inventory 告急 | 系统需要将 ad budget 重新分配到其他产品 |
| 季节性 revenue goal 临近 | Inventory lead time 直接决定目标可行性 |
| 某产品有临时 ranking goal | 系统可能允许短期亏损，即使店铺通常优化 margin |

### 1.2 这不是干净的 routing problem

Deterministic routing 的 multi-agent system 假设各 domain 可以清晰分离: advertising 交给 advertising agent，inventory 交给 inventory agent，goals 交给 goal agent。但这里各 domain 是纠缠的。**一个 domain 的 output 不仅是另一个 domain 的 input，往往直接成为另一个 domain 的 constraint**。

这是 fixed routing 的 multi-agent 架构在本产品上失效的根本原因。

---

## 2. Market Gap Analysis

### 2.1 现有工具的覆盖范围

| 工具 | 强项 | 局限 |
|---|---|---|
| Amazon Seller Assistant | Inventory monitoring、compliance、demand prediction、pricing 建议 | 局限在亚马逊自有 ecosystem，cross-domain reasoning 较浅 |
| Amazon Ads Agent (Unified) | 跨区域统一 advertiser accounts、conversational ad creation | Advertising 与 inventory 仍是分离的 mental model |
| Perpetua | Ad optimization (bids, budgets, ACoS, ROAS) | Ad-centric，未完整建模 store / product / inventory / margin 的 shared dependency |
| Helium 10 | Keyword、listing、inventory、advertising、cash flow dashboard | 是 dashboard，不是 reasoning agent |

### 2.2 市场机会

市场缺的是一个能够同时做到以下五件事的系统:

1. 跨多个 domains retrieve data
2. 理解各 domains 之间如何相互影响
3. Surface insights
4. 解决 goals 之间的 conflicts
5. 跨 advertising、inventory、business objectives 生成 action plans

这就是本产品的定位。

---

## 3. Knowledge Graph 数据模型

### 3.1 为什么需要 graph，而不是 tables

Flat relational model 不够用。本业务的关系是 hierarchical、weighted、conditional、bidirectional 的:

| Propagation chain 示例 |
|---|
| Product-level ACoS → store-level margin |
| Store revenue goal → product ad budget |
| Inventory shortage → ad suppression |
| Ad suppression → store revenue trajectory |
| Seasonal goal → product goal reprioritization |
| Hero ASIN ranking → 短期 profit goal 可被 override |

这些不是简单的 row 操作，而是**带有 propagation rules 的 graph traversal**。

### 3.2 三层 data model

#### Layer 1: Entity Layer

存储核心业务对象作为 graph nodes:

`Store`, `Product`, `ASIN`, `Campaign`, `AdGroup`, `Keyword`, `InventoryPosition`, `Goal`, `Constraint`, `Budget`, `Promotion`, `SeasonalityWindow`, `ReplenishmentPlan`

关键点: 这些不是孤立的 tables，而是同一个 dependency model 中的 entities。

#### Layer 2: Relationship Layer

存储带 metadata 的 edges:

```
Edge attributes:
  sensitivity_score    边敏感度系数
  confidence           置信度
  direction            方向（单向/双向）
  weight               权重
  constraint_type      约束类型 (hard/soft)
  time_window          时间窗口
  business_impact      业务影响等级
  last_updated         最后更新 timestamp
  source_system        来源系统
```

Edge semantics 示例:

```
Product A —[contributes 40%]→ Store revenue
Product B —[contributes 60%]→ Store margin
Campaign X —[promotes]→ Product A
Campaign X —[draws_from]→ Budget Y
Product A —[depends_on]→ InventoryPosition Z
Product A —[constrained_by]→ MarginFloor
Store revenue goal —[cascades_to]→ Product A, Product B
Inventory lead time —[threatens]→ Seasonal campaign deadline
Hero ASIN ranking —[overrides_during_window]→ Margin preference
```

#### Layer 3: State Propagation Layer

定义 state 变化时应该发生什么。

示例: 当 Product A inventory 跌破 threshold，系统不仅说「pause ads」，而是:

1. 减少 Product A 的 ad spend
2.  更新 store-level revenue forecast
4. 检查 margin target 是否仍 feasible
5. 检查 replenishment 是否在 seasonal deadline 前到达
6. Flag product-level goals 中已不现实的部分
7. 推荐 revised plan
8. 向用户解释 tradeoff

这是真正的 intelligence layer: 不是 retrieval，而是 propagation。

---

## 4. Goal Modeling: Priority Tree

### 4.1 客户特定的 goal semantics

不同 sellers 优化不同的 objectives。系统不能有固定的「good」的定义。它必须为每个 seller 编码 goal ontology，然后按该 seller 的优先级 propagate 变化。

### 4.2 三层 priority tree

```
Store-Level Goals
  ├── Monthly revenue target
  ├── Store margin floor
  ├── Cash flow requirement
  ├── Inventory risk tolerance
  └── Growth target

Product-Level Goals
  ├── Product A ROAS target
  ├── Product B inventory turnover target
  ├── Product C ranking preservation
  └── Product D liquidation goal

Campaign-Level Goals
  ├── Target ACoS
  ├── Daily budget
  ├── Bid strategy
  ├── Conversion efficiency
  └── New customer acquisition
```

### 4.3 Constraints vs Objectives

这是最重要的区分。大多数现有系统把所有东西都当成 objectives 处理，导致 recommendations 感觉错误。

| 类型 | 定义 | 示例 | Propagation 方式 |
|---|---|---|---|
| Constraint | Non-negotiable | Margin floor 20%、no hero ASIN stockout、ad budget cap、no ads on inventory < 10 days、account health rules | 作为 blocker propagate |
| Objective | 可优化但灵活 | Improve ROAS、lift revenue、grow market share、improve rank、reduce aged inventory、lift conversion | 作为 weighted signal propagate |

---

## 5. Edge Sensitivity Coefficients

### 5.1 不是所有 edges 都同等重要

每条 edge 都应有 sensitivity coefficient，告诉 propagation engine 一个 node 变化对另一个 node 的影响有多大。

| Edge 示例 | Sensitivity |
|---|---|
| Hero ASIN inventory → store revenue | High |
| Long-tail ASIN ad spend → store margin | Low |
| Seasonal product inventory → monthly revenue (在 seasonal window 内) | High |
| Low-margin product ROAS → store profit | Medium / Low |
| High-margin product conversion drop → net profit | High |

### 5.2 防止 alert flood

当 state 变化时，系统不应 alert 所有事情。它应该按 sensitivity 优先处理。

输出应是 ranked list:

1. 最重要的 risk
2. 最重要的 opportunity
3. 最重要的 goal conflict
4. 最紧急的 decision
5. 优先级较低的 background issues

这是系统从噪音变为有用的关键。

---

## 6. Goal as Lens, Not Filter

### 6.1 关键概念差异

用户声明的 goal 不应过滤掉其他 domains，而应作为重新加权重要性的 **lens**。

| 类型 | 行为 |
|---|---|
| Goal-filtered system | 缩小视野，只看声明的 goal domain |
| Goal-aware system | 保留完整 graph，但改变重要性排序 |

### 6.2 示例

用户声明: 「I care most about net profit」

不应该: 忽略 inventory 或 advertising

应该: 用 net profit 作为 lens 重新加权

```
Low-margin、low-sales 产品的 inventory alert → 留在 background

High-margin hero ASIN 的同一个 inventory alert → 升至顶部
```

这就是让 agent 感觉真正智能的差异。

---

## 7. Dual Modes: Live Propagation + What-If

### 7.1 Mode 1: Live Propagation

响应真实业务变化，将变化沿 graph propagate，surface 重要的内容。

触发示例: inventory 下降、ACoS 上升、conversion rate 下滑、ad budget 耗尽、revenue target 变得不可达、replenishment 延迟、产品开始走红、seasonal window 临近。

输出示例:

> Product A 还剩 8 天 inventory。由于 Product A 贡献了 store margin 的 42%，且与你的 summer campaign 绑定，继续当前 ad spend 会带来高 stockout risk。建议将 Product A campaign spend 减少 30%，并将 budget 重新分配到 Product B（剩 45 天 inventory，margin 相近）。

### 7.2 Mode 2: What-If Propagation

让用户模拟 scenarios。这是现有工具普遍缺失的 insight layer。

What-if 模式只有在系统拥有完整 graph、用户声明的 priorities、edge sensitivity coefficients、propagation rules、和当前 business state 时才可能。

示例 questions:

- 如果我把 store revenue target 提高 20%，会发生什么？
- 如果我把 ad budget 降低 15%，会怎样？
- 如果 Product A replenishment 晚两周到，会怎样？
- 如果我这个月把 net profit 优先于 revenue，会怎样？
- 如果我推 hero ASIN ranking（即使短期亏损），会怎样？
- 如果我改变 store-level goal，哪些 product-level goals 会变得不现实？

---

## 8. Agent 架构: Single Orchestrator + Tools

### 8.1 核心架构决策

> **Specialized abilities 应该是 tools，不是独立的 agents。**

### 8.2 推荐架构

```
User
  ↓
Dashboard + Conversational Interface
  ↓
Single Orchestrator Agent
  ↓
Graph Query / Reasoning Layer
  ↓
Knowledge Graph Database
  ↓
Domain Tools
```

### 8.3 单一 Orchestrator 的职责

| Holds | Does |
|---|---|
| 用户声明的 priorities | 理解用户问题 |
| 当前 context | 查询 graph |
| Plan state | 决定调用哪个 tool |
| Conversation state | 解释返回的 data |
| Graph state summary | 运行 propagation |
| Decision history | 解决 conflicts |
| Constraints | 解释 tradeoffs |
| Active business question | 提出 actions |

业务 state 不应该完整保存在 prompt 中。它应该存在 graph database 里。Orchestrator 只 retrieve 相关切片。

### 8.4 Domain Tools（不是 sub-agents）

```
inventory_tool
advertising_tool
goal_propagation_tool
whatif_tool
forecast_tool
budget_reallocation_tool
margin_analysis_tool
plan_generation_tool
plan_amendment_tool
```

这些 tools 做 deterministic 或 semi-deterministic 的工作。Orchestrator 决定何时调用以及如何组合 outputs。

### 8.5 为什么不用 Routing-Based Multi-Agent

Routing multi-agent 在 domains 可清晰分离时最有效（legal、finance、support、code）。但本场景中 domain 边界不干净。

Routing MAS 的失效模式:

| Failure mode |
|---|
| Misrouting |
| Context 丢失 |
| Coordination overhead |
| 建议互相冲突 |
| 高 token 成本 |
| 调试困难（agents 之间互相不同意时）|

### 8.6 MAS vs SAS Trade-offs

| 维度 | MAS | SAS |
|---|---|---|
| 优势 | Domains 可分离时好；可 parallelize；可强制 role separation | Context 统一；cross-domain reasoning 更好；control flow 简单；plan 连贯 |
| 劣势 | Routing 复杂；context fragmentation；token 高；coordination 难 | Tool 选择可能混乱；tool 暴露过多时易出问题 |

### 8.7 为什么 Shared Blackboard Architecture 也不解决问题

一个看起来很合理的中间方案是: 保留多个 sub-agents，但让它们通过一个 shared memory / shared blackboard 共享 context，每个 sub-agent 仍有自己的 goal。这是经典的 **shared blackboard architecture**（最早可追溯到 1970 年代的 HEARSAY-II）。

但在 cross-domain entanglement 场景下，这个方案有三个失效模式。

#### Failure Mode 1: Token 成本不降反升

Shared memory 的本意是「信息只存一份」。但 LLM 不能直接从内存读 data，它只能从 prompt 读。

Inventory sub-agent 要做 cross-domain decision，它的 LLM 调用 prompt 必须**包含**它从 shared memory 取出来的相关 context。Advertising sub-agent 同样需要。Margin sub-agent 同样需要。

| 架构 | LLM 调用次数 | 每次调用的 context 大小 | 总 token 消耗 |
|---|---|---|---|
| Single orchestrator | 1 | 完整 cross-domain context | 1× |
| Shared memory + N sub-agents | N | 每次都接近完整 cross-domain context | 接近 N× |

只有当各 sub-agent 真的只需要看自己那一小块时 token 才省。但那种情况说明 domains 是可分离的，根本不需要 sub-agent 协同，直接退化为 routing MAS。

#### Failure Mode 2: Sub-agents 各有 goals = 永远在打架

在本产品里 goals 本来就互相冲突:

```
Inventory sub-agent goal: 避免 stockout
  → 想: 减少 hero ASIN ad spend，让 inventory 撑久

Advertising sub-agent goal: 最大化 ROAS
  → 想: 增加 hero ASIN ad spend

Margin sub-agent goal: 保护 margin floor
  → 想: 降低 low-margin 产品的 ad spend

Ranking sub-agent goal: 保护 hero ASIN ranking
  → 想: 增加 hero ASIN ad spend
```

四个 sub-agents 同时盯着 shared memory，看到 hero ASIN inventory 8 天 + ACoS 上升的事件，会同时产生**互相矛盾的 recommendations**。

谁来 arbitrate？

只有两个选择:

- **Orchestrator arbitrate**: orchestrator 必须做完整 cross-domain reasoning。但若 orchestrator 已在做完整 reasoning，sub-agent 那一层的 reasoning 就是冗余的，相当于付 N 倍 LLM 成本。
- **Sub-agents 之间协商**: debate loop（AutoGen 风格），token 爆炸，可能不收敛，调试困难。在高频实时业务 decision 场景几乎不可行。

#### Failure Mode 3: Action Coordination 冲突

如果 sub-agent 不仅有 goal，还能基于 goal 采取 action:

```
T=0: Inventory sub-agent 写入: 建议 Product A ad spend -30%
T=0: Advertising sub-agent 写入: 建议 Product A ad spend +20%
T=1: 谁的写入生效？
```

需要 action coordinator。这个 coordinator 要做的判断本质上又是 cross-domain reasoning。回到 orchestrator 必须自己 reason 的结论。

#### Shared Blackboard 在哪种场景下是对的

它适合 **goals 基本不冲突的 multi-agent 系统**:

- 科研工具: 一个 agent 做 literature search，一个做 code generation，一个做 plotting。各自的 goal 是「完成自己被指派的子任务」，不冲突。
- 客服系统: 一个 agent 处理 refund，一个处理 logistics，一个处理 account。问题归属清晰，不冲突。
- 代码生成: 一个 agent 写 test，一个写 implementation，一个写 docs。可以并行不冲突。

这些场景的特点: **子任务被分解后是独立的**。Shared memory 让它们能看到彼此的进度，但它们不在同一个 decision 上互相竞争。

本产品恰恰相反。「Hero ASIN inventory 8 天 + ACoS 上升 + ranking goal + margin floor」是**同一个 decision**，需要一次性综合判断。把它拆给 4 个有不同 goals 的 sub-agents，本质是把一个 cross-domain decision 强行拆成 4 个局部最优，再让某个 arbitrator 把它们重新拼起来。这比直接让一个 agent 做 cross-domain decision 更贵、更慢、也更容易出错。

#### 正确的「Universal Memory」落地方式

把直觉里对的部分（共享 state）和错的部分（共享 reasoning）分开:

| 层 | 实现方式 |
|---|---|
| **共享状态层** | Knowledge graph + Postgres + Redis cache。所有组件都从这里读写 business state、plan state、historical snapshots。这就是 universal memory。|
| **Reasoning 层** | Single orchestrator。从共享状态层取 data，做 cross-domain reasoning，调 tools 执行 deterministic 操作。|
| **Execution 层** | Tools，不是 sub-agents。无 LLM，无 goals，纯函数。|

**共享 memory 是对的，sub-agent 的「自己的 goals」是错的**。让 goals 只存在于一个地方（orchestrator + 用户声明的 priorities），但 state 被所有组件共享。

### 8.8 Tool vs Sub-agent: 术语规范

在本产品的设计文档和工程实现中，**术语 sub-agent 应被完全淘汰**。

原因: 只要某个组件被定义为 sub-agent，工程师就会自然地给它配 prompt、配 system message、配 own goals、让它能 autonomously chain calls。这些行为一旦发生，就回到了 multi-agent coordination 的老问题。

#### Tool 内部实现的三种类型

Tool 内部可以包含 LLM。关键是 LLM 的使用方式:

| Tool 内部实现类型 | 是否包含 LLM | 适用场景 |
|---|---|---|
| **Pure code tool** (function tool) | 否 | SQL 查询、graph traversal、数学计算、API 调用、rule engine。这是 deterministic 的真正含义。|
| **LLM-as-function tool** | 是，但 LLM 不做 decision | Text classification、structured extraction、文案润色。LLM 是「输入进去，输出出来」，没有 agency。|
| **Composite tool** (内嵌小循环) | 是，LLM 可多次调用 | 比如 whatif tool 内部用 LLM parse 用户意图、再跑 deterministic simulation、再用 LLM translate 结果。但 loop 不出 tool 边界。|

#### 推荐术语

| 想表达的意思 | 推荐的术语 |
|---|---|
| 我需要一个干活的模块 | **tool** |
| Tool 内部没有 LLM | **pure tool** / **function tool** |
| Tool 内部用了 LLM 但 LLM 不做 decision | **LLM-backed tool** |
| Tool 内部有多步逻辑 | **composite tool**（实现上可拆 subtool，但对 orchestrator 仍是一个 atomic tool）|

Sub-agent 一词不在本产品的设计词汇表中。

#### Healthy Tool 例子

```
whatif_tool(scenario="reduce hero ASIN ad spend 30%")
  ├─ [pure code] 从 knowledge graph 拉取相关 nodes 和 edges
  ├─ [pure code] 跑 deterministic simulation engine，算出 14 天后的 predicted metrics
  ├─ [LLM as function] 把数字结果 translate 成自然语言摘要
  └─ 返回 { metrics: {...}, narrative: "..." }
```

Orchestrator 拿到结果后自己决定下一步。

#### 反例: Sub-agent 行为

```
whatif_subagent
  ├─ "我看了 simulation 结果，觉得用户可能也想看 Product B 的对比"
  ├─ Autonomously 调用 budget_reallocation_tool
  ├─ Autonomously 调用 forecast_tool
  └─ 综合一通后返回一个 recommendation
```

Orchestrator 失去了对 reasoning path 的控制，cross-domain decision 再次被埋在某个组件内部，与本产品需要的「集中式 cross-domain reasoning」直接冲突。

### 8.9 Critical Invariant

判断顶层架构有没有跑偏，问一个问题:

> **除了 orchestrator 之外，还有没有其他组件在「决定下一步做什么」？**

- 如果只有 orchestrator 在决定: 架构是 SAS，没问题。
- 如果还有别的 LLM 在 autonomously 决定: 又掉进 MAS 了。

Tool 内部用了 LLM 没关系，只要那个 LLM 是被以 deterministic 方式调用的（输入 X，期待 output Y），它就还是 tool。一旦那个 LLM 开始「我觉得我应该再调一下别的东西」，它就变成 sub-agent 了。

### 8.10 与现有 8 智能体设计的冲突 + Refactor 映射

`other_design_decisions.md` 当前定义了 8 个 LangGraph sub-agents。本架构主张将这 8 个角色 refactor 为:

| 现有 agent | Refactor 为 | Tool 类型 |
|---|---|---|
| Orchestrator | 保留为唯一 reasoning agent | n/a |
| Data | `data_query_tool` | Pure tool |
| Insight | `insight_tool` 或 orchestrator 内嵌 capability | LLM-backed tool |
| Planner | `plan_generation_tool` | Composite tool |
| Simulator | `whatif_tool` | Composite tool |
| Executor | `executor_tool` | Pure tool |
| Monitor | 后台进程 (background process), 不是 LLM agent | n/a |
| Eval | 离线 evaluation pipeline, 不是 runtime agent | n/a |

**这是一个 pending decision，需要在继续实现前对齐。**

---

## 9. UI 设计: Dashboard + Conversation

### 9.1 不要给用户看 graph

Graph 是 backend infrastructure。用户应该看到的是从 graph 产生的 conclusions。

类比 Google Maps: backend 是巨大的 road network graph，但用户看到的是「Take this route. 20 minutes」。用户不会查看 raw road graph。

### 9.2 Dashboard 是 graph state 的被动 view

应聚焦三类 signals:

| 类别 | 回答 |
|---|---|
| Health Signals | 整体业务如何？|
| Exception Signals | 什么需要关注？|
| Opportunity Signals | 哪里可以改进？|

### 9.3 Conversation 是 active navigation 层

用户在 dashboard 上看到某个内容，然后问:

```
为什么？
我应该做什么？
如果我改这个 goal 会怎样？
我还能完成 monthly target 吗？
哪些产品在阻碍 plan？
如果我减少 ad spend 会怎样？
这个月应该优先 margin 还是 revenue？
```

### 9.4 推荐 UI 结构

```
Top Section:
  Store-level health signals
    Revenue progress
    Net margin
    Inventory health
    Advertising efficiency

Middle Section:
  Priority feed
    Critical risks
    Goal conflicts
    Opportunities
    Recommended actions

Side / Detail Panel:
  Explanation
    Why this matters
    What caused it
    Which goal it affects
    What tradeoff exists

Bottom / Floating Panel:
  Chat interface
    Ask why
    Ask what-if
    Ask for a plan
    Approve action
```

---

## 10. 与现有 Plan Design 的协调

`plan_design_decisions.md` 中关于 plan 作为 versioned hypothesis 的定义，与本文档完全兼容。本文档对 plan 的扩展观点在于:

| 扩展观点 | 含义 |
|---|---|
| Plan 是 evaluation unit | 没有 plan，无法将 profit 变化 attribute 给 AI、用户、market 任何一方 |
| 三种 change paths | Agent amendment；user in-scope quick adjust；user out-of-scope override |
| Eval pipeline 是 plan 存在的根本原因 | 与 `plan_design_decisions.md` §1 完全一致 |

---

## 11. 产品 Thesis

> 大多数 seller tools 呈现碎片化 reports，或只在一个垂直领域做 optimization。但 sellers 实际上是在纠缠的 dependencies 中做 decisions: store goals、product goals、ad spend、inventory、margin、seasonality、ranking。一个有用的 AI agent 必须维护 business state 的 shared graph，沿 graph propagate 变化，只 surface 最重要的 risks 和 opportunities，并帮助用户 create 和 amend plans。

Agent 的价值不在于「会聊天」，而在于能回答:

```
为什么会发生这个？
哪个 goal 处于风险中？
什么导致了这个问题？
我下一步应该做什么？
我在做什么 tradeoff？
如果我改这个 target 会怎样？
哪些 product-level goals 变得不现实？
哪些 actions 符合我声明的 priorities？
当前 plan 应该 continue、amend、还是 restart？
```

---

## 12. 汇总 Pending Decisions

| 编号 | Decision | 影响范围 |
|---|---|---|
| 1 | Agent 架构: 保留 8 sub-agents LangGraph，还是迁移到 single orchestrator + tools？ | 整个 `other_design_decisions.md` §2 |
| 2 | Data model: Postgres 主导，还是 knowledge graph (Neo4j) 主导？ | Data layer 选型和成本 |
| 3 | Edge sensitivity coefficients 如何获得: manual config、historical data 学习、还是 hybrid？ | Cold start 和 accuracy |
| 4 | 用户 goal ontology 如何采集: onboarding 时声明、对话中 inferred、还是 hybrid？ | Onboarding UX 和 accuracy |
| 5 | What-if 模式是 v1 还是 v2？ | Scope 和工程量 |
| 6 | 是否将 Monitor 和 Eval 显式定义为非 agent 的后台进程？ | 复杂度和成本 |
