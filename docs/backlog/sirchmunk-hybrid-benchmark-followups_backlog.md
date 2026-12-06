# Sirchmunk vs Hybrid 基准（SB）规格遗留事项台账

> 起源：[SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（SB 系列，收口冻结 2026-12-06：SB0–SB5、SB8 交付，验收清单 7/7）。冻结时两个门控套件未触发，经用户裁决移入本台账；实测结论与选档建议见 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)。推进任何一项按 [README 约定](README.md)另立提案。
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
