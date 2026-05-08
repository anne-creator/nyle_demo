# Neo4j Knowledge Graph 设计建议 (Brief Version)

## 1. 对你当前方案的评估

你的整体思路是对的：每日 batch loader 拉 7 个 API endpoints，把数据落到 Neo4j 作为 single source of truth (SSOT)，节点/边硬编码 (schema as code)，权重每晚重算。这套架构非常适合 daily snapshot + causal reasoning 的场景，比起把 metrics 直接喂给 LLM，这种 graph backed retrieval 在 root cause analysis (RCA), what if simulation, attribution 上有明显优势。

但有几个关键决定需要你现在就明确，否则后面会重构。

## 2. 关键架构决策

### 2.1 Hosting：本地 vs Neo4j Aura

我的建议是 **Neo4j Community Edition self hosted on the same VM/container as your agent** (via Docker)，而不是 Aura。原因：

| 维度 | Self hosted (Same Box) | Neo4j Aura |
|------|------------------------|------------|
| Latency | sub millisecond (Bolt over loopback) | 50 to 200ms (HTTPS round trip) |
| Cost | $0 infra | $65+/month minimum |
| Backup/HA | 你自己负责 | 托管 |
| 数据量 (你这个场景) | 几 MB 到几十 MB | 完全 overkill |

你的数据量极小 (daily snapshot, per merchant 几千节点), embedded 部署完全够用。等你做 multi tenant SaaS 再迁 Aura。

### 2.2 Cache 层：要做，但放对位置

你说得对，metrics 一天才更新一次，绝大多数 read 应该命中 cache 而不是打 Neo4j。推荐 **two tier**：

**Tier 1 (in process)**: Python `functools.lru_cache` 或 `cachetools.TTLCache`，TTL 设到次日凌晨刷新前。Agent 进程内直接命中，零序列化开销。

**Tier 2 (Neo4j)**: 真正需要 graph traversal (例如 "ad spend 涨 10% 会传导到哪些下游节点") 时才查图。

**不要** 把 Redis 加进来，你这个规模用不上，徒增运维。

### 2.3 API 调用路径：Agent 永远不直连 7 个 API

User Query → Agent → Cache → Neo4j (only if cache miss or graph query)

7 个外部 API 只在每晚 loader 运行时调用，agent 推理时永远不打外部 API。这条规则保证：(a) 推理 latency 稳定, (b) 外部 API rate limit 不会影响用户体验, (c) 数据一致性 (同一个查询当天结果可复现)。

### 2.4 Goals 和 Guardrails 的存储

**强烈建议放到 Neo4j 里**，作为一类特殊的 `Constraint` 节点，挂在对应的 metric 节点上。原因：

(a) Guardrails 本质上是 graph 的一部分，例如 "ACoS goal 15%" 就是 ACoS 节点的一个属性约束，"ad spend cap $15k" 是 ad spend 节点的上界。

(b) Causal inference 需要它们。当 agent 推荐 "把 ad spend 加 20%" 时，必须能在同一个图遍历里检查是否撞到 funding cap 或 inventory ceiling。

(c) Inventory guardrail 是典型的 multi node constraint (current stock, lead time, reorder point), graph 表达天然合适。

Schema 草图：

```cypher
(:Metric {name: "ACoS"})-[:HAS_GOAL]->(:Goal {target: 0.15, type: "soft"})
(:Metric {name: "AdSpend"})-[:HAS_GUARDRAIL]->(:Guardrail {cap: 15000, period: "month", type: "hard"})
(:SKU)-[:HAS_INVENTORY_POLICY]->(:InventoryGuardrail {on_hand: 200, lead_time_min: 6, lead_time_max: 17, in_transit_eta_days: 4})
```

User editable 的部分通过一个 thin write API (POST /goals, POST /guardrails) 写回 Neo4j，不需要单独搞一个 Postgres。

### 2.5 Null 和 Causal 边

你提到要存 null 和 causal。建议区分清楚：

**Structural edges** (硬编码, deterministic): 例如 `(ProductRevenue)-[:CONTRIBUTES_TO {weight: 0.32}]->(TotalRevenue)`，权重 = product_rev / total_rev，每晚重算。

**Causal edges** (model derived): 例如 `(AdSpend)-[:CAUSES {elasticity: 1.4, r2: 0.78, model: "ridge_v3"}]->(StoreRevenue)`，权重来自 forecasting model，要带置信度元数据 (r2, sample size, last_trained)，让 agent 能判断是否可信。

**Null edges**: 我猜你指的是 "no observed effect" 或 "data missing" 的情况。建议不要存 null edge, 而是存 `(:Observation {status: "insufficient_data"})` 节点，避免 graph 被噪声边淹没。

## 3. 你应该按什么顺序推进

按这个顺序，可以最大限度避免返工：

**Step 1 (本周)**: Node/Edge schema 设计，先纸面画出来。具体产出物是一份 `schema.md`，列出所有节点类型, 所有边类型, 每条边的权重计算公式, 数据来源 (哪个 API endpoint)。**这一步必须先做**，否则 loader 写不出来。

**Step 2**: 把 7 个 API 的 response payload 各抓一份样本存到 `/fixtures`，对照 schema 检查每个字段都能 map 到节点或边的属性。这一步会暴露 schema 设计的漏洞。

**Step 3**: 起一个 Docker compose, neo4j + agent 跑在一起。Loader 先用 mock API 跑通 end to end，再切真实 API。

**Step 4**: 在 Neo4j 之上写一个 retrieval layer (薄薄一层, 不超过 500 行 Python)，暴露给 agent 的接口是 domain level 的，例如 `get_metric_with_drivers("ACoS", date)` 而不是 raw Cypher。这一层做缓存。

**Step 5**: Agent 集成。这时候才接 evaluation loop 和 dashboard。

**不要** 先搭 Neo4j 服务再设计 schema。schema 设计是 90% 的活，部署是 10%。

## 4. 关于 Agent 集成

你现在只有 evaluation feedback loop，还没有 production agent。这其实是好事，意味着你可以在设计 retrieval layer 时就想清楚 agent 怎么用图。

建议你的 agent 走 tool calling 模式：把 Neo4j retrieval layer 包成几个 tool (例如 `query_metric`, `simulate_change`, `check_guardrails`, `recommend_action`)，让 LLM 调用。Dashboard demo 时只要把这些 tool 的输出渲染出来就行，不需要让 dashboard 直接查 Neo4j。

## 5. 一句话总结

先做 schema (本周)，再 Docker compose 起本地 Neo4j，cache 用 in process TTL 就够，goals/guardrails 全进图，agent 通过 tool calling 访问。Aura 和 Redis 现在都不需要。

---

需要我展开任何一节 (schema 草稿, loader 伪代码, tool 接口定义, forecasting model 怎么写回边权重) 你说一声。
