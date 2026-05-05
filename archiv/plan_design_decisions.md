# Plan Design Decisions

**状态**: v0.3 草稿
**负责人**: Anne
**最后更新**: 2026-05-01

### Changelog

| 版本 | 日期 | 变更 |
|---|---|---|
| v0.1 | 2026-05-01 | 初始草稿 |
| v0.2 | 2026-05-01 | Resolved: autonomy threshold（默认 HITL，可开启自动模式）；out-of-scope 的定义与 default behavior（auto-replan prompt）；cap source（双层 model: 用户 hard cap + agent inferred default）|
| v0.3 | 2026-05-01 | 移除中英双语，改为中文行文 + 英语 terminology |

---

## 1. 为什么需要 Plan 概念

Plan 存在的核心原因是 **eval pipeline 的需要**，而非用户体验本身。没有一个 versioned、baseline-locked 的执行单元，就无法将 profit 变化 attribute 给 AI decision、user action 或 market fluctuation 三者中的任何一个，从而导致 agent iteration 无法实现。

### Plan 的四个核心 Pillars

| Pillar | 说明 |
|---|---|
| Attribution | 将每一项变化明确标记为 AI-initiated 或 user-initiated |
| Evaluation | 提供固定的 scoring unit，用于衡量 prediction 与 actual outcome 的差距 |
| Safety | 在 plan 范围内统一执行 budget caps、bid limits 和 margin floor |
| Notification | 为 alerts 提供 baseline reference，避免无意义噪音 |

---

## 2. Plan 定义

> **Plan** 是一个 time-boxed、versioned 的 hypothesis 单元，包含: locked baseline snapshot、target metrics、ordered action list 和 safety guardrails。

---

## 3. Plan Schema

| Field | 说明 |
|---|---|
| `plan_id` | UUID, immutable |
| `version` | 每次 amendment 递增 |
| `scope` | `account` \| `asin_group` \| `asin` |
| `horizon` | `7d` \| `14d` \| `30d`（默认）\| `90d` |
| `baseline_snapshot` | Plan 启动时 locked metrics: revenue、ROAS、ACoS、inventory days、profit margin、organic rank |
| `targets` | Predicted deltas: profit lift、ROAS target、sell-through rate |
| `actions` | Ordered actions: bid changes、reorders、price changes、budget reallocation、keyword targeting |
| `guardrails` | Trip conditions: inventory days < N、ROAS drop > X%、budget burn > Y%、margin < Z% |
| `lifecycle_stage` | 每个 ASIN 的 stage: `launch` \| `growth` \| `mature` \| `decline` |
| `caps` | Total ad budget、max reorder spend、max bid increase % |
| `state` | 见 state machine |
| `parent_plan_id` | Nullable, for nested ASIN sub-plans |

---

## 4. Plan State Machine

```
draft → active → [amended → active] → completed
               ↘                      ↗
                → paused → active ──
                 ↘→ aborted
```

| State | 说明 |
|---|---|
| `draft` | Agent-proposed, awaiting user confirmation。无 execution。|
| `active` | Confirmed, executing, monitor running。|
| `amended` | Mid-plan change proposed, awaiting approval。Plan 在 review 期间保持 active。|
| `paused` | 用户 halted。Action 不执行，monitor 继续 track metrics。|
| `completed` | Horizon reached。Eval pipeline 运行。|
| `aborted` | 用户 killed mid-flight, 或 guardrail breach + 用户选择 abort。|

---

## 5. Concurrency Rules

每个 account 同一时间只能有**一个 active 的 account-level plan**。

多个 ASIN-level sub-plans 可以 nest 在 active account plan 之下，共享其 caps。

Account plan completion 时 cascade 处理: 未完成的 ASIN sub-plans 要么随之 complete，要么 carry over 到下一个 account plan 中。

---

## 6. Mid-Plan Change Paths

| Path | Trigger | Behavior |
|---|---|---|
| Agent amendment | Monitor 检测到 forecast drift 或 guardrail near-breach | Agent 提议 versioned mutation。用户 approve 后生效。|
| User in-scope quick adjust | 用户在 plan parameters 范围内微调 | 记录为 user amendment，plan 继续，attribution flagged |
| User out-of-scope override | 用户做出 plan 未覆盖的改动（见下方定义）| **Resolved default**: auto-replan prompt。系统立即 snapshot 新 baseline，生成 revised plan draft，推送 3-way choice 给用户。|

### In-scope vs Out-of-scope 定义

**In-scope**: 操作对象已存在于 plan 的 action list 中，且变更幅度在 guardrails 和 caps 之内。例如: 在 plan 已管理的两个 campaigns 之间 shift budget；调整 plan 已定义的 keyword bid（在 plan 的 bid ceiling 之内）。

**Out-of-scope**: 满足以下任意一条:

1. 触及 plan 未涵盖的 ASIN 或 campaign
2. 引入 plan 未定义的 strategy type（例如 plan 仅涉及 advertising，但用户手动改了 pricing）
3. 超出 plan 的 caps（budget cap、max bid increase 等）
4. 修改 plan 的 target metrics 或 baseline reference

### Out-of-scope 变更的 Default Handling

```
用户发起 out-of-scope 变更
  → Monitor 立即检测
  → 系统 snapshot 新 baseline
  → Agent 生成 revised plan draft（整合用户改动）
  → SSE + notification 推送给用户，3-way choice:
      [A] Accept new plan (reset baseline, continue monitoring)
      [B] Revert change (restore original plan)
      [C] Dismiss (plan flagged as drifted, attribution unreliable, monitoring 继续)
```

不采用 silent drift（无 notification，attribution quality 静默劣化）或 hard block（禁止操作，损害 sellers 对 sudden market changes 的响应能力）。

---

## 7. 为什么 Plan Length 重要

亚马逊 ad algorithm 在 bid changes 后大约需要 **14 天** stabilize，因此 **30 天**是 ad-driven plan 的默认 sweet spot。

| Plan Type | Horizon | 原因 |
|---|---|---|
| Ad optimization | 30d | Ad algo stabilization window |
| Inventory only | 7d | 较短的 reorder decision window |
| Launch | 90d | 允许 organic rank build |

Horizon 还限定 evaluation window: 较短的 horizon 意味着更快的 agent iteration，较长的 horizon 意味着更可靠的 causal attribution。

---

## 8. Open Questions

1. **Autonomy threshold**: 是否允许 executor 在 inventory 触及 hard floor 时 auto-reorder，无需 user click？还是所有 actions 都需要 HITL？

2. **User override semantics**: 用户在 out-of-scope 修改时，default behavior 是 replan、accept drift 还是 revert？

3. **Cap source**: 用户在 onboarding 时手动设置 caps，还是由 agent 从 historical spend 中 infer？
