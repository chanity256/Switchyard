<!-- 起源：38 号 TOKEN_USAGE_STATS_SPEC 冻结（2026-12-21）遗留事项台账。冻结规格不再追加任务；本台账某项要推进时按单文件晋升另起提案，或从台账拆分。 -->

# Token 用量统计遗留台账（token-usage-stats-followups_backlog）

> 起源：[38_TOKEN_USAGE_STATS_SPEC_frozen.md](../frozen/38_TOKEN_USAGE_STATS_SPEC_frozen.md)（§1.4 G2 / §1.5 D4、§9 风险表 R3 / R4 / R5、TUS7 报告遗留与运维残留）

## 功能候选（承接冻结规格明确「另起提案」的事项）

### FU1 Hybrid 第三路 agentic 的 sidecar token 进汇总

- **来源**：冻结规格 §1.4 G2、§9 R5（2026-12-21 用户裁决一期不纳入）。
- **现状**：S2.3 触发 Hybrid 第三路时 `hybrid` 阶段只记 `routes.agentic` 条数；sidecar token 在 `adapter.last_response` 里但未进 trace，汇总少计。
- **验收设想**：`hybrid` 阶段 details 增 `token_usage`（sidecar 回传口径），`stage_tokens` 映射进 `sidecar_llm`；历史 trace 不回填。

### FU2 Sirchmunk `llm_usages` 逐调用明细进 trace

- **来源**：冻结规格 §1.5 D4（透传成本低但每次调用一条增大 JSONL，留作可选增强）。
- **验收设想**：默认关闭的配置开关；开启时 `agentic_search` details 追加明细数组；需 sidecar 契约 fixture 更新。

### FU3 `normalize_usage` 扩展口径（cached / reasoning tokens）

- **来源**：冻结规格 §9 R4。TUS7 实测 DeepSeek usage 含 `cached_tokens` / `reasoning_tokens` 扩展键，归一后丢弃；单次调用阶段原始 `usage` 已原样保留。
- **验收设想**：需要细分口径时扩充映射（如 `cached_prompt_tokens`），同步前端汇总列。

### FU4 评估失败条目携带 token_usage

- **来源**：TUS4 交付报告设计取舍：评估失败的条目不携带 `token_usage`（错误条目保持 EV3 容错语义；token 已花的场景由 trace details 侧 judge 累加覆盖不到）。
- **验收设想**：失败条目也记录已消耗的 generation / judge 用量；如需推进另起提案。

## 运维与对账遗留（不涉代码行为）

### FU5 TUS7 冒烟残留：主仓库 pageindex storage 的 `tus7-long` collection 树

- 2026-12-21 TUS7 门控冒烟经 `pageindex_sync --collection tus7-long` 建树，样本以 `chinese_technical_doc_1.pdf`（上游同名不去重）存入主仓库 pageindex storage，源文件路径指向 `/tmp/spec-fleet/tus1/tus7-workspace`；不影响既有语料检索（collection 定界），collection 模式零删除。**已清理**（2026-12-21 用户裁决：全量模式 `pageindex_sync.py --purge-orphans` 走 33 号规格 D3/D4 正规入口——对账删除 `tus7-workspace` 树映射 `deleted=1` + 孤儿 doc `pi-b2c6edff11f24cc18bb47d085c0bb053` trash 备份后回收 `removed_doc_ids=1 failed=0`，备份 `data/db/pageindex/trash/20261221-204557`；`added=0 rebuilt=0` 零 token，fixture 同 hash 正版树与共享派生 PDF 未动，清理后 docs=records=28）。

### FU6 TUS7「同量级」结论待 provider 后台复核

- 无 DeepSeek / OpenCode 后台用量面板凭据，TUS7 的同量级判定按请求体量与既有规格记录推算（usage 的 `prompt_cache_hit_tokens` 有值佐证真实计量口径）；建议用户在 provider 后台复核一次。

### FU7 实例状态取值路径的并发串线观察点

- 精排 `last_token_usage` / 路由 `last_usage` / 评估器 `last_judge_usage` 沿用既有 `last_fallback` / `last_input_tokens` 先例（冻结规格 §9 R3）：共享实例并发请求下可能串读，诊断用途、不影响请求结果。如实际出现串线，另起提案改返回值传递。

### FU8 编排过程记录（本轮实施过程留档，非代码候选）

- 三个 worker 在 fix_mode 期间为修改**自己新建**的测试文件（均为新用例自身笔误，非既有断言）临时移除过 `fix_mode` 标记后恢复（TUS4 1 次、TUS-INT 4 轮、TUS7 2 次）；严格按 SD3.7 应停下报告。TUS6 在 test_guard 拦截时正确停下询问（主会话裁决为基线问题而非 fixture 笔误）。
- TUS6 期间 `frontend/node_modules` 软链触发 Turbopack panic（`Symlink node_modules could not be resolved`），主会话换 APFS 克隆解决——后续 worktree 前端任务建议直接克隆或 `npm ci`。
- worktree 与子分支清理、Rex 面板关闭待 PR 合入后进行。
