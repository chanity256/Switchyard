# Sirchmunk vs Hybrid 基准（SB）规格遗留事项台账

> 起源：[SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（SB 系列，收口冻结 2026-12-06：SB0–SB5、SB8 交付，验收清单 7/7）。冻结时两个门控套件未触发，经用户裁决移入本台账；实测结论与选档建议见 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)。推进任何一项按 [README 约定](README.md)另立提案。

## 候选池

### 1. Suite C 新鲜度与 TCO（原 SB6）

- **解决什么**：Stale-Index 召回跌落与增量重摄取恢复耗时未实测；$Q \in \{1, 10, 50, 100, 500, 1000\}$ 的总耗时 / 总 token 曲线与盈亏平衡查询量 $Q^*$ 缺失——「索引型检索的建库成本在多少查询量后被摊薄」这一 TCO 问题无数据。
- **现状**：语料侧已备好（`sb1-public-20261205` 快照含 `d1_delta/` 增量目录：10 新增 + 5 修改副本，D0 摄取时排除；`sb1_suite_c_dq_draft.jsonl` 20 题 ΔQ 草案未冻结）；运行器与隔离设施全部复用 SB4/SB5 产物。
- **更小方案**：不做（保持现状：TCO 只报 SB2 实测的建库成本单点，即 74.2 MB 索引 / 1.34 MB 语料 ≈ 54×，无查询量摊销曲线）。
- **如何确认有效**：复用 SB4 统计口径（配对 McNemar + Holm）与 SB5 隔离协议；$Q^*$ 拟合函数 SB3 已有离线单测。
- **优先级**：中——对「生产是否值得持续重建索引」的运维决策有直接价值，但不阻塞任何已交付功能。

### 2. Suite B HotpotQA 外部锚点（原 SB7）

- **解决什么**：自建题集缺乏公开可复现的外部对照；HotpotQA fullwiki validation 分层子集（50–125 题）可提供多跳英文基准旁证。
- **前置门**：需用户显式批准外部数据准备（数据集下载 + enwiki 语料清单核对）与预算（§3.8 单独估算）；官方数字因 sidecar 钉在 `b314e11` 与上游 main 行为不同，只作口径旁证（勘误 #2）。
- **更小方案**：不跑完整子集，只跑 25 题分层小样验证协议可复现性，再决定是否扩量。
- **如何确认有效**：EM / F1、supporting fact 召回、有据率与 McNemar；复用 SB3 运行器（HotpotQA 题面为英文纯文本，无需 `.md` 孪生）。
- **优先级**：低——外部锚点对内部选档决策增量有限（SB4 已有 5 组对照 + D4 人工校验），更多是可复现性声誉价值。

### 3. 上游 `confidence.py` 兜底崩溃修复回馈

- **现状**：`ConfidencePolicy.fuse()` 空决策兜底缺 `supporting_routes` 位置参数（DEEP 低置信路径 500）；上游含 origin/main（PR #186 之后）均未修，本机检出已一行修复（2026-12-06，SB5 超时梯度首跑 5/45 错误实证）。
- **行动**：向上游（modelscope/sirchmunk）提 issue / PR；合入前本机检出保持修复，sidecar 重建时注意不要被上游版本覆盖丢失该修复。
- **优先级**：高（一行改动 + 对外贡献），工作量极小。
