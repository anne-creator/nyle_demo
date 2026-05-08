# Nyle 产品 Backlog

## 架构定位（Architecture Position）
**Neo4j 在 Nyle 里是 analysis layer，不是 data warehouse。**
- Neo4j 存：实体关系（PROMOTES/SOLD_BY）、当前状态快照（含 30 天 array + total + avg）、商家规则（Goal/Guardrail）、推演结果（WhatIf）
- API 负责：特定某天的 raw data 实时查询
- Snapshot node 上每个指标同时存三种形式：`daily array`（趋势）、`total`（汇总）、`avg`（平均）
- Agent 根据问题类型决定读哪种：趋势问题读 array，总量问题读 total，效率问题读 avg

---

### 1. 重新设计 Pipeline：从 API 拉 30 天 Daily 数据，在 RAM 中聚合后写入 Neo4j
**问题**：当前 fixture 只有 30 天汇总值（`granularity: "total"`），无法做 trend analysis。同时 wipe-and-rebuild 存在 broken state 风险。

**新 Pipeline 设计**：
```
Amazon API (granularity: daily)
    → 拉取 30 天逐日数据，存入 RAM（Python list in memory）
    → 在内存中计算：daily array、total、avg
    → 写入 Neo4j：每个 snapshot node 同时带三种形式
    → 旧 graph 确认新 graph 无误后再替换（blue-green 或 transaction）
```

**Neo4j node 上的 property 结构**（以 AdsSnapshot 为例）：
```
AdsSnapshot {
  ad_sales_daily: [1800, 2100, 1950, ...],   // 30 个元素的 array
  ad_sales_total: 59000,                      // 30 天总和
  ad_sales_avg:   1966,                       // 30 天平均
  acos_daily:     [0.31, 0.28, 0.30, ...],
  acos_total:     0.305,                      // 整体 ACOS（spend/sales）
  acos_avg:       0.298,                      // 日均 ACOS
  dates:          ["2026-04-04", "2026-04-05", ...]  // 对应日期 array
}
```

**Neo4j 支持 array of primitives**（数字、字符串），所以这个结构是完全合法的。

**待办**：
- 修改 API 调用层：`granularity` 从 `"total"` 改为 `"daily"`
- 修改 fixture 结构：`data` 从单个 object 改为 30 个 daily object 的 array
- 修改 `_emit_snapshot()` helper：在内存中聚合后，emit 包含三种形式的单个 snapshot node
- 解决 wipe-and-rebuild 的 broken state 风险（transaction 或 blue-green）

---

### 2. 将 Domain Knowledge 结构化存入系统
**问题**：关于指标好坏的判断（如"ACOS > 50% 是危险"）目前散落在 Claude 训练知识和非结构化文档里，不稳定、不可审计。
**建议方案**：
- 在 **Neo4j 中新增 `Benchmark` node**，存储行业标准阈值：
  ```
  Benchmark {
    metric: "acos",
    good_below: 0.30,
    danger_above: 0.50,
    source: "industry_standard"
  }
  ```
- **System prompt 作为 fallback**（graph 里没有时使用）
- **允许商家通过 Guardrail 覆盖默认 benchmark（优先级：商家设置 > 行业标准）**

**涉及指标清单**（需定义 good/danger range）：
- 广告类：ACOS、ROAS、CPC、CTR、CVR
- 财务类：Gross Margin、Net Margin、ROI
- 总体类：TACOS、MER
- 库存类：DOI、FBA In-Stock Rate

---

### 3. 重新设计 What-If 模型：从 Store 级别改为单品（Product 级别）预测
**问题**：当前 `what_if.json` 是 store 级别的整体预测，太粗糙。实际上每个 product 的表现差异很大，需要单独预测。
**新模型逻辑**：每个 product 独立跑一次预测，输入以下变量：
- `current_sales` — 当前销售额
- `days_listed` — 商品上架天数（⚠️ 当前 schema 中不存在，需新增到 Product node）
- `ad_spend` / `investment` — 当前广告投入
- `current_revenue` — 当前收入表现
- `campaign_strategy` — 广告策略（如激进投放 vs 保守投放）

**输出**：沿用现有五个 scenario tier（`base / no_sales / poor / mid / good`），但 scope 从 store 改为 **per product**。

**需要改动的地方**：
- `what_if.json` fixture：scope 从 `store` 改为 `product`，新增上述 input 字段
- `mappers.py` 里的 `map_what_if()`：改为按 product 循环生成 WhatIfSnapshot
- `Product` node：新增 `days_listed` property

---

### 4. 明确 Campaign 的 Snapshot 覆盖范围：Active Today vs Last 30 Days All
**问题**：`ads.json` 用 `time_window: last_30d` 拉取数据，但不清楚 Amazon API 返回的是哪些 campaign：
- **Option A**：只返回当前 active 的 campaign
- **Option B**：过去 30 天内所有有过花费的 campaign（含已暂停）

**我的判断**：大概率是 Option B，需用真实 API 验证。

**待办**：
- 用真实 Amazon Ads API 验证返回范围
- 在 `Campaign` node 上新增 `status` property（`active / paused / ended`）

---

## Next Step:

### (haven't read) 实现 Causal Edge（因果边）
**问题**：schema 设计中已定义 `CAUSES_REVENUE` 和 `CAUSES_TOTAL_REVENUE` 这两种 causal edge，但 Stage 1 尚未实现。
**背景**：这些 edge 需要 causal model 输出，携带 `elasticity`、`r2`、`sample_size`、`model_version` 等属性，是 agent 做量化推演（如"砍掉 20% ad spend 会损失多少 revenue"）的核心依据。

---

*最后更新：2026-05-08*
