# Sirchmunk vs Hybrid 基准（SB）规格遗留事项台账

> **📌 存档记录（2026-12-20）**：经用户裁决自 backlog/ 转入 frozen/ 冻结存档。#3（上游 `confidence.py` 兜底修复，PR [modelscope/sirchmunk#188](https://github.com/modelscope/sirchmunk/pull/188)）与 #4（DEEP PDF 证据链回馈，PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189)）截至冻结时点均仍为 OPEN、未合入；台账冻结后不再持续跟踪合入状态，以 GitHub 实际状态为准；sidecar 重建时仍须保全本机 `confidence.py` 一行补丁（SBF 规格 §3.8 R5 风险项仍然有效）。
>
> 起源：[SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（SB 系列，收口冻结 2026-12-06：SB0–SB5、SB8 交付，验收清单 7/7）。冻结时两个门控套件未触发，经用户裁决移入本台账；实测结论与选档建议见 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)。推进任何一项按 [README 约定](../backlog/README.md)另立提案。
>
> 移交记录（2026-12-06）：#1 Suite C 新鲜度与 TCO、#2 Suite B HotpotQA 外部锚点已合并立项为 [25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md](../frozen/25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md)（SBF 系列，拆分移交），细节与立项勘误见该规格；本台账只保留 #3。**#1/#2 已收口（2026-12-06，SBF5）**：实测结论见 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §12 / §13（陈旧窗口 Hybrid 召回全灭、collection 定界同样陈旧、$Q^*$≈49 次查询；HotpotQA 官方 EM 口径偏向短答案，125 题扩量未触发留待 D5）。

## 候选池

### 1. Suite C 新鲜度与 TCO（原 SB6）

已由 SBF 规格收口（SBF1/SBF2，2026-12-06）：实测结论见 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §12。

### 2. Suite B HotpotQA 外部锚点（原 SB7）

已由 SBF 规格收口（SBF3/SBF4，2026-12-06）：25 题小样结论见 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §13；125 题扩量留待 D5。

### 3. 上游 `confidence.py` 兜底崩溃修复回馈

- **现状**：`ConfidencePolicy.fuse()` 空决策兜底缺 `supporting_routes` 位置参数（DEEP 低置信路径 500）；**已提上游 PR [modelscope/sirchmunk#188](https://github.com/modelscope/sirchmunk/pull/188)**（2026-12-06：一行修复 + `tests/test_confidence_fusion.py` 两条回归测试，红绿双向验证——`2a9b98e` 原版复现 `TypeError`，修复后通过；分支 `fix/confidence-empty-rrf-decision` 推自 fork `chanity256/sirchmunk`）。
- **行动**：等上游 review / 合入（**用户裁决 2026-12-06：PR 保留、持续跟踪，不关闭**）；合入前本机检出保持修复，sidecar 重建时注意不要被上游版本覆盖丢失该修复。
- **优先级**：高（已出 PR，剩上游合入跟踪）。

### 4. 上游 PDF 证据链修复 PR 跟踪（SPE7）

- **现状**：**已提上游 PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189)**（2026-12-13：`fix/deep-pdf-evidence` 推自 fork `chanity256/sirchmunk`，基于 `b314e11`、3 commits，不含 #188 内容；DEEP PDF 分页分支逐页证据记录 + exact 分支补记 + 回退簇原文透出，`LENS_DEEP_PAGINATED_EVIDENCE` / `LENS_ANSWER_CLUSTER_RAW_SNIPPETS` 双开关默认开启可单项回滚；diff 4 文件 +853/−12，含新增 23 例离线单测与 1 处既有断言翻转）。验证与已知局限见 [../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md](../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md) §5 SPE3–SPE6 行与 PR 说明。
- **行动**：等上游 review / 合入；合入后上游若发布新版本，本机 `:8584` 主检出与 `.venv-sirchmunk` 可同步更新并撤销本地 #188 补丁（被 #189 之外的上游变更覆盖时注意保全）。
- **优先级**：高（已出 PR，剩上游合入跟踪）。
