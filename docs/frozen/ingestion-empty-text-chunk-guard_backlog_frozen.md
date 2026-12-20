# 摄取空文本 chunk 前置防护提案（ingestion-empty-text-chunk-guard）

> **📌 存档记录（2026-12-20）**：经用户裁决自 backlog/ 转入 frozen/ 冻结存档（问题已由 LB1 `916245c` 完整修复，防护由 `tests/unit/test_ingestion_empty_chunk_guard.py` 锁死，无残留，不立项为规格）。
>
> 起源：[PAGEINDEX_FOLLOWUPS_SPEC](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) 第 3 节「已知缺陷候选池」#1（摄取链路空文本防护，出处 PI 规格 10.3 ①）+ `logs/app/` 最近一周运行日志异常（脱敏摘要见下，来源：SD4.2 每周 followups 扫描 2026-11-30）。
>
> **状态：已解决（2026-12-18 用户裁决标记，不再立项；2026-12-20 转入 frozen/ 存档）**。原为草案（机器起草 2026-11-30）。问题已由 LB1 `916245c`（2026-12-05）按本草案 §2 方案 (a) 解决：摄取管线在 transform 之后、encode 之前统一丢弃空白 chunk，见 §4 流转记录。
>
> 关联：[04_INGESTION_ROBUSTNESS_SPEC_frozen](../frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md)（摄取链路与 IR 冻结契约，含 IR7 Markdown 摄取）、[19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen](../frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md) 10.3 ①（缺陷出处）、[ingestion-empty-content-guard_backlog_frozen](ingestion-empty-content-guard_backlog_frozen.md)（同族已存档草案：Chroma 空 list metadata，store 阶段）。

---

## 1. 已观察到的现象（脱敏）

本周（2026-11-24 ~ 2026-11-30）`logs/app/` 摄取链路异常，按「异常类名 + 来源 + 次数」汇总：

| 异常（message 前缀） | 阶段 | 代码来源 | 次数 | 日志 |
|----------------------|------|----------|------|------|
| `[openai] texts[17] must be non-empty string`（`EmbeddingRequestError`） | embed | [openai_embedding.py](../../src/libs/embedding/openai_embedding.py) 空文本校验（入口摄取管线 embed 阶段） | 2（同一 Markdown 文档两轮重试均失败，间隔约 11 分钟） | ingest-2026-11-27 |
| `Expected metadata list value for key 'images' to be non-empty in upsert` | store | chromadb upsert 校验（另一文档；已有草案 [ingestion-empty-content-guard_backlog_frozen](ingestion-empty-content-guard_backlog_frozen.md) 登记） | 2 | ingest-2026-11-27 |

台账侧印证：[PAGEINDEX_FOLLOWUPS_SPEC](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) §3 #1 登记的空文本防护候选此前（PI0.6 期间）出自 PDF 空页场景，2026-11-23 扫描时**日志无复现**而未起草；本周日志首次复现——且实例来自 **Markdown 文档**（MarkdownLoader 切分产出的第 17 个 chunk 为空字符串，流到 embed 阶段才被 openai_embedding 的空文本校验拒绝），说明「异常内容流到管线后段才崩」的缺陷族已从 PDF 扩展到 MD 摄取路径。**互证成立**。

失败形态与连锁影响（与同族 store 阶段草案一致）：

- embed 阶段失败导致**整篇文档摄取失败并回滚**，摄取历史不记 success，重跑不收敛（本周同一文档 11:15 / 11:26 两轮复现）。
- 空文本在切分阶段即可判定，却在 embed 阶段（外部请求已发出、token 已消耗）才失败，浪费 embedding 调用。

## 2. 决策三问（初答，机器起草，待人工核实）

1. **解决了哪个已经观察到的问题？**——是：Markdown 摄取产出的空文本 chunk 一路流到 embed 阶段才被拒绝（本周 2 次，同一文档重试不收敛）；与 PI 台账候选池 #1（PDF 空/扫描页文本 chunk，出处规格 10.3 ①）及同族 store 阶段空 list 失败（已有草案）同属「异常内容流到管线后段才崩」缺陷族。
2. **是否有更简单、改动更小的方案？**——初答两个候选面（待人工核实 IR 冻结契约后裁决）：(a) 摄取管线 embed 前置校验/过滤：对 splitter 产出的空文本 chunk 跳过（记 warning 与计数），或按 load 失败处理记 `failed_stage`；(b) 若空 chunk 源头可定位到 MarkdownLoader 切分逻辑，可在切分侧丢弃空片段。方案 (a) 改动面最小且同时覆盖未来其他 loader 来源。注意 IR 契约口径：IR 对 pypdf 空文本「行为保持不变」、markitdown 空文本按 load 失败记 `failed_stage`——MD 路径无既有口径，需按 IR7 交付语义逐条核实，可能需独立规格。
3. **如何通过测试、指标或用户流程确认它确实有效？**——单测：含空文本 chunk 的 splitter 产物走摄取管线不再在 embed 阶段失败（跳过并记 warning / 或按口径记 `failed_stage`）；重放夹具按本周失败形态构造（含空 chunk 的 MD 文档摄取收敛、摄取历史按所选口径记 success 或 failed_stage）；回归：此前失败的文档重跑收敛，且正常文档 chunk 数不变。指标：摄取失败率中 embed 阶段「空文本」类归零。

## 3. 边界与不做

- 不动 openai_embedding / ollama_embedding 的空文本校验本身（防御性校验保留，本侧前置处理）。
- 同族 store 阶段空 list metadata 修复已由 [ingestion-empty-content-guard_backlog_frozen](ingestion-empty-content-guard_backlog_frozen.md) 登记（其 §2.2 明示空文本防护「可能需独立提案」，本草案即该独立提案），修复方案协调由人工 triage 裁决。
- 上游 issue 不在本提案范围。

## 4. 流转记录

- 2026-11-30：机器起草（SD4.2 每周 followups 扫描；证据 = PI 台账候选池 #1 + logs/app 2026-11-27 embed 阶段空文本异常摘要）。
- 2026-12-05（2026-12-18 补记）：**问题已修复**——LONGDOC_HYBRID_BENCHMARK LB1 实证官方 10-K 裸页码 chunk 被 Refiner 页噪声规则清空后流到 embed 失败，用户批准最小修复 `916245c`：`src/ingestion/pipeline.py` transform 之后、encode 之前统一丢弃空白 chunk（告警 + trace `empty_dropped` 计数），单测 `tests/unit/test_ingestion_empty_chunk_guard.py`。即本草案 §2 方案 (a)（embed 前置过滤，覆盖任意 loader 来源，含本草案 §1 的 MD 空 chunk 形态）；未改 openai / ollama embedding 的空文本校验（符合 §3 边界）。
- 2026-12-18：对照代码核对后，经用户裁决标记**已解决**，文档留在 backlog/ 备查、不再立项。
