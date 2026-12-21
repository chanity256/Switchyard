<!-- 起源：41 号 TUF 规格 D2 裁决的重开条件，经 TUF5 门控冒烟证实前提后由用户裁决登记（2026-12-21）。 -->

# Agentic `llm_usages` 逐调用明细进 trace 提案（agentic-llm-usages-detail）

> 状态：草案（未立项）。登记依据：[41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md](../frozen/41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md) §1.5 D2 的重开条件——「TUF5 门控顺带抓取一次真实响应，若逐调用含 prompt / completion 拆分且用户需要，再按章节追加任务」。TUF5 已完成抓取，拆分前提证实（2026-12-21）。

## 起源

[41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md](../frozen/41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md)（原 FU2 / D2 裁决不做）；TUF5 门控冒烟的形态抓取结论（报告 `/tmp/spec-fleet/tuf1/reports/TUF5.md`，原始响应未入库）。

## 三问

1. **它解决了哪个已经观察到的问题？** Sirchmunk sidecar 的 `agentic_search` 阶段与 `hybrid.agentic_usage` 子字典只落**汇总**（`llm_call_count` / `total_llm_tokens`），单次查询内每次 LLM 调用的 prompt / completion 拆分不可见——想分析「sidecar 一次检索里哪步贵、缓存命中结构如何」时只有总量。TUF5 实测（sirchmunk FAST，`llm_usages` list 2 条，每条含 `prompt_tokens` / `completion_tokens` / `total_tokens` / `prompt_tokens_details` / `completion_tokens_details` / `prompt_cache_hit_tokens` / `prompt_cache_miss_tokens`）证实真实逐调用形态含完整拆分，比契约 fixture 的裁剪形态（每条仅 `total_tokens`）信息量大。
2. **是否有更简单、改动更小的方案？** 不透传明细、保持现状是最小方案（TUF 裁决时的现状）；用户在 provider 后台 / sidecar 日志侧核对属人工路径但不可检索、不进汇总。若透传，建议默认关闭的 `agentic_search.trace_llm_usages` 开关 + 只在触发第三路的落盘 trace 生效（与 TUF1 同一触点），避免 JSONL 无谓膨胀。
3. **如何确认有效？** 开关开启时 fake sidecar 注入多调用响应，断言 `agentic_search` / `hybrid.agentic_usage` 关联的逐调用明细落位、键序稳定、关闭时与基线逐字节一致；门控冒烟核对真实 sidecar 明细与汇总两键守恒（Σ 逐调用 == 汇总）。

## 范围注记

- 仅 sidecar（sirchmunk）链路；PageIndex `tree_search` 如有同形态字段可顺带评估。
- 主进程 LLM 阶段的逐调用明细不在此列（38 号 TUS 的 `token_usage` 契约与 D2 / LLM 层「不新增阶段」裁决不变）。
