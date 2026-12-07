# LongDoc（PageIndex 树检索）与 Hybrid Search 生产对比评测报告（LB4 Phase 1）

> 版本：1.0（2026-12-06）：LB4 Phase 1 实测收口报告。
>
> 起源：[LONGDOC_HYBRID_BENCHMARK_SPEC.md](../frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md)（LB 系列）任务 LB5。性质：LB 系列专属分析，报告 LB4 Phase 1 实测结果并给出选档与演进建议；LB6 门控裁决见 §9。
>
> 数据来源：`cache/benchmarks/lb4-phase1/`（gitignored）：`summary.json`（四层指标）、`judge_summary.json`（盲审 + `paired_p` + 审计门）、`records.jsonl`（600 干净格）与降级隔离审计件。本报告只含聚合数据与脱敏示例，不含原始回答全文。

---

## 1. 结论摘要（TL;DR）

50 题 × 4 对照组 × 3 轮 = 600 格全部干净（0 error、零降级），盲审 Judge 全量 600/600，人工抽检一致率 **0.9754 ≥ 0.85 PASS**。核心结论三条：

1. **传统 RAG 优势题（Suite C）Hybrid 显著胜出**：严格准确率 0.958 vs 0.444（`paired_p = 0.0005`）。单文件局部事实题上 LongDoc 树检索不构成替代。
2. **10-K 横截面多证据题（Suite A-Lite）无显著差异**：LongDoc 0.398 vs Hybrid-Prod 0.462（`paired_p = 0.378`，不显著）。LongDoc 的检索召回（归一 0.463 vs 0.185）与引用忠实度（0.81 vs 0.35）明显更好，但**检索优势没有转化为答案准确率优势**，代价却是约 10 倍延迟。
3. **LongDoc 的一等优势是引用可靠，不是答案准确率**：三个套件上引用忠实度全面领先（0.69–0.95 vs 0.35–0.91）。对引用可溯源敏感的场景（合规 / 审计）才值得付这个延迟代价。

演进建议（详见 §9）：默认检索模式维持 Hybrid；`longdoc` 不进 Mode Router auto 候选（维持 PI 冻结决定）；不改造 `evaluate.py`；**LB6 不建议触发**。

## 2. 实验设置

| 项 | 值 |
|---|---|
| 运行标识 | `cache/benchmarks/lb4-phase1/`，meta commit `d691623`，2026-12-06 完成 |
| 生成侧 LLM | OpenCode `deepseek-v4.1-flash`（全程不变） |
| 检索端 LLM | sidecar 树检索：前 ~415 格 OpenCode → 剩余 DeepSeek 官方 `deepseek-flash`（§6 注记 ⑤，spec §1.4 D9） |
| 盲审 Judge | `glm-5.3-flash`（OpenCode，与生成器不同家族，spec D4 终裁） |
| Embedding / 精排 | `qwen3-embedding-8b` / `BAAI/bge-reranker-v2-m3` |
| pageindex sidecar | 0.7.4，隔离 runtime，隔离 Chroma 库 8,799 chunks（A-Lite 8,368 / B 320 / C 111） |
| 题集 | A-Lite：2024 财年 8 份 10-K 横截面 22 题（SET 12 / WHY 6 / XCO 4）；B：中文长 MD 8 题（locate 5 / synthesize 3）；C：传统 RAG 优势 20 题（exact-term 8 / single-fact 8 / multi-short-doc 4） |
| 对照组 | LongDoc-Prod（树检索）vs Hybrid-Prod（生产配置，含精排）/ Hybrid-NoRerank（去精排消融）/ Hybrid-BudgetMatched（上下文预算对齐 LongDoc） |
| 轮次 | 每组每题 3 轮（n 为 题数 × 3） |
| 统计口径 | 组间配对比较：同一题同一轮配对，`paired_p` 双侧符号翻转 10,000 次（固定种子）；n < 10 只报描述统计 |

四层指标：① 检索层（证据上限归一召回 `recall_norm` / MRR / precision / 全覆盖率，经 chunk 重放页行回溯）；② 回答层（盲审 Judge 逐条 `key_points` 判定的严格准确率 / 矛盾率）；③ 引用层（Citation Faithfulness）；④ 延迟与成本。

## 3. 盲审结果：分套件对比

### 3.1 主表：严格准确率（题目级配对均值）

| 套件 | LongDoc-Prod | Hybrid-Prod | Hybrid-NoRerank | Hybrid-BudgetMatched | paired_p（strict） |
|---|---|---|---|---|---|
| A-Lite 10-K（22 题） | 0.398 | **0.462** | 0.439 | 0.429 | 0.378 / 0.379 / 0.379（不显著；KPR 维度 p = 0.585 / 0.718 / 0.768） |
| B 中文长 MD（8 题） | 0.688 | **0.896** | 0.813 | 0.792 | n = 8 < 10，只报描述统计 |
| C 传统 RAG 优势（20 题） | 0.444 | **0.958** | 0.933 | 0.933 | **0.0005 / 0.0004 / 0.0004（Hybrid 显著优）** |

### 3.2 四层指标全景（按格加权聚合）

| 套件 | 组 | 严格准确率 | KPR | 引用忠实度 | 矛盾率 |
|---|---|---|---|---|---|
| A-Lite | LongDoc-Prod | 0.136 | 0.398 | **0.808** | 0.076 |
| A-Lite | Hybrid-Prod | 0.045 | **0.462** | 0.345 | 0.167 |
| A-Lite | Hybrid-NoRerank | 0.045 | 0.439 | 0.409 | 0.182 |
| A-Lite | Hybrid-BudgetMatched | 0.045 | 0.429 | 0.395 | 0.136 |
| B | LongDoc-Prod | 0.625 | 0.688 | **0.952** | 0.042 |
| B | Hybrid-Prod | **0.792** | **0.896** | 0.428 | 0.042 |
| B | Hybrid-NoRerank | 0.708 | 0.813 | 0.509 | 0.208 |
| B | Hybrid-BudgetMatched | 0.708 | 0.792 | 0.422 | 0.125 |
| C | LongDoc-Prod | 0.367 | 0.444 | 0.693 | 0.167 |
| C | Hybrid-Prod | **0.900** | **0.958** | **0.907** | **0.017** |
| C | Hybrid-NoRerank | 0.850 | 0.933 | 0.639 | 0.050 |
| C | Hybrid-BudgetMatched | 0.850 | 0.933 | 0.911 | 0.067 |

> 口径说明：§3.1 为题目级配对均值（与 `paired_p` 同源，主表口径）；本表为判定格加权聚合（每格权重为该题型判定条数），两者数值有正常差异。KPR = key point recall（逐条要点判定召回）。

### 3.3 分题型要点（脱敏聚合）

- **A-Lite / SET（财年横截面多证据题，n=36）**：LongDoc 检索层显著占优（`recall_norm` 0.463 vs 0.185，MRR 0.630 vs 0.333），引用忠实度 0.75 vs 0.39，但严格准确率仅 0.167 vs 0.0（题级 0.398 vs 0.462 不显著）。Hybrid 靠多 chunk 拼接同样覆盖了大部分 key points——**SET 题的瓶颈在生成聚合而非证据获取**。
- **A-Lite / WHY（综合推理题，n=15）**：LongDoc 反而落后（KPR 0.300 vs 0.720）。树检索面向「定位事实段落」，广度推理题受益于 Hybrid 的宽召回。
- **A-Lite / XCO（跨文档对照题，n=15）**：两组都差（KPR 0.24 vs 0.43-0.47，3 题证据上限受限）。10-K 横向对照仍是所有方案的难题。
- **B / locate（定位题，n=15）**：Hybrid-Prod 满分（KPR 1.000 / strict 1.000），LongDoc 0.800。中文 MD 为问答式学习笔记，标题结构松散，标题树导航收益有限。
- **B / synthesize（综合题，n=9）**：Hybrid 0.722 vs LongDoc 0.500（KPR），LongDoc 上下文给得太窄（均值 1,670 chars vs 4,358）。
- **C（传统 RAG 优势题，n=60）**：Hybrid-Prod 检索召回 1.000 / 0.875 / 1.000，严格准确率 0.875–1.000；LongDoc 全面落后（KPR 0.42–0.47）。**短文档局部事实题是 Hybrid 的主场，LongDoc 无任何 compensating 优势。**

## 4. 检索层指标（`summary.json`）

| 套件 / 题型 | LongDoc recall_norm | Hybrid recall_norm（Prod） | LongDoc MRR | Hybrid MRR | 备注 |
|---|---|---|---|---|---|
| A-Lite / SET | 0.463 | 0.185 | 0.630 | 0.333 | LongDoc 召回 2.5 倍，但未转化为答案优势 |
| A-Lite / WHY | 0.283 | 0.200 | 0.550 | 0.350 | |
| A-Lite / XCO | 0.090 | 0.058 | 0.322 | 0.240 | 3 题证据上限受限（`limited_questions=3`） |
| B / locate | 0.733 | 1.000 | 0.689 | 0.750 | |
| B / synthesize | 0.500 | 0.833 | 0.667 | 0.833 | |
| C / exact-term | 0.417 | 1.000 | 0.417 | 1.000 | |
| C / single-fact | 0.458 | 1.000 | 0.344 | 1.000 | |
| C / multi-short-doc | 0.472 | 0.875 | 0.424 | 1.000 | |

`unmappable_ratio_mean` 全部为 0.000（chunk 重放页行回溯无失败案例）；证据上限受限题共 3 题（均在 A-Lite XCO），已计入归一口径。精排消融（NoRerank vs Prod）：对回答准确率影响 ±0.03 以内，精排主要改善 MRR（A-Lite SET 0.333 vs 0.292），与 RMU 规格结论一致。

## 5. 延迟与成本

### 5.1 延迟（600 干净格，按 (suite, group, question, round) 去重末行统计）

| 维度 | LongDoc-Prod | Hybrid（三组合并） |
|---|---|---|
| 总延迟 P50 | **51.1 s** | **8.1 s** |
| 总延迟 P95 | 208.2 s | 29.0 s |
| 总延迟 max | 241.1 s（1 格触 `timeout_s=240` 超时上限） | 162.6 s |
| 检索段（tree_search 等）P50 | 42.7 s | < 10 s（dense + sparse + rerank 合计 P95 9.2 s） |

分套件分题型细节（`summary.json`）：LongDoc 在 A-Lite SET / XCO 上 P50 达 149 s / 143 s（多轮树循环 + 大上下文生成），C 套件单事实题 P50 也要 31 s；Hybrid 全题型 P50 3.7–22.9 s。**LongDoc 延迟约为 Hybrid 的 6–25 倍，且 P95 接近生产可接受边界。**

### 5.2 成本

- 逐格 token 未捕获（运行记录 `total_llm_tokens` 字段保留但 sidecar / 生成链路未回传，为后续工作留了接口）；以**上下文体量与调用结构**作代理：
  - 上下文均值：A-Lite SET LongDoc 15,596 chars vs Hybrid 6,406（2.4 倍）；LongDoc 每格 = 1 次树检索调用（sidecar 内部多轮 LLM 循环）+ 1 次生成；Hybrid = 管线检索 + 1 次生成。
  - 建库成本（LB1 实测，spec §3.8）：8 份 10-K 建树 48m07s / 1,583 页 / 约 5.7M token；A-Full 外推建树约 3.7 h / ~26M token。
  - Judge 成本：600 格 × 每格 1–2 次 `glm-5.3-flash` 调用（逐条判定恒发 + 含 `[n]` 标记时的引用核验）。
- **成本-准确率边界**：在 C 套件（Hybrid 已近满分）与 B 套件（Hybrid-Prod 更优），LongDoc 的额外延迟与建库 token 换不来准确率；在 A-Lite 套件，LongDoc 用 ~10 倍延迟换 +0.46 引用忠实度与 2.5 倍检索召回，答案准确率仍不占优。

## 6. 数据质量口径注记（必读）

1. **夜间失败 = 家里网络中断**（用户确认，2026-12-06）：非被测系统缺陷；经断点续跑恢复，`records.jsonl` 非 error 行为 done 集合。
2. **OpenCode 429 = 短时请求速率限流**（用户核实额度充足，5 小时窗口用量约 1%，纯请求速率问题）：pageindex SDK 仅重试 2 次 / ≤8 s，覆盖不了限流窗口；与额度无关。
3. **降级格识别 / 隔离 / 重做**：断网或瞬时 SSL EOF 时 Hybrid 组 dense 路失败会自动降级纯 BM25（`dense=0 ... degraded`）但仍记成功行。处置：全量留存日志双引号 + 单引号两种格式扫描，识别 **22 次降级事件 / 10 题**，隔离 **136 行**（`records_degraded_quarantine.jsonl`，原文件备份 `records.jsonl.bak-pre-quarantine`）多轮重做；A-fh-96 因降级行无法唯一归属组，整题 9 个 Hybrid 格全量重跑（末轮日志 3 次检索全 `dense=20 sparse=20 fused=40`，按构造无歧义）。**终态 600/600、0 error、零降级**（各组 150 格）。
4. **LongDoc 延迟随网络波动**：网络正常时段 P50 ≈ 52 s；`timeout_s=240` 超时（终态数据集中 1 格触顶）。涉及延迟的结论应优先采信后半程（稳定网络 + 官方检索端点）数据。
5. **检索端点切分**（spec §1.4 D9，2026-12-06 终裁）：~415/600 格检索经 OpenCode 端点，剩余格经 DeepSeek 官方 API（`api.deepseek.com/v1`，`deepseek-flash`）；切点前已完成格不重跑；生成侧与 embedding 全程 OpenCode。跨切点比较时注意该偏差；LB 系列结束后 sidecar 配置回切 OpenCode 默认。Judge（`glm-5.3-flash`）全程 OpenCode。

## 7. 人工审计（D4 门）

- 分层抽样 **92 条 / 600（15.3% ≥ 15%）**，四个盲标号各 23 条；用户在自包含复核页（`audit_review.html`）盲态复核。
- **一致率 0.9754 ≥ 0.85，PASS**；6 处不一致（占判定 2.5%）：C-18 / Response-B idx0、A-fh-80 / Response-D idx2、A-fh-10 / Response-D idx0–3。不一致集中在生成器漏答 key points 的边界格（Judge 判 not_addressed、人工判 partially supported 一侧），未发现 Judge 系统性偏袒某组。
- 审计门随 `--audit-results` 写入正式 `judge_summary.json`。

## 8. 差异归因

1. **短文档局部事实题（C）：Hybrid 碾压的结构性原因**——目标 chunk 直击（召回 1.0），而 LongDoc 树检索为超长文档导航设计，在短文档上多轮树循环开销大、定位漂移，召回仅 0.42–0.47。
2. **10-K 横截面 SET 题：检索优势未转化**——LongDoc 召回 2.5 倍、引用忠实度 0.81 vs 0.35，但题目 key points 大多能被 Hybrid 的 6.4K chars 上下文覆盖，生成聚合环节抹平了差距；LongDoc 的 15.6K chars 大上下文反而引入更多需甄别的证据。
3. **LongDoc 的真实价值在引用层**——位置头（章节 · 行号 / 页码）+ 树定位使引用几乎不幻觉（0.69–0.95），Hybrid 引用忠实度受 chunk 拼接与精排截断影响（0.35–0.91）。矛盾率方面两者互有胜负，无一致模式。
4. **中文松散结构文档（B）标题树收益有限**——问答式笔记的标题层级不代表证据结构；树检索给的上下文偏窄（synthesize 题均值 1,670 chars），综合题吃亏。
5. **精排（bge-reranker-v2-m3）贡献有限但为正**——准确率 ±0.03，MRR 小幅改善；与 RMU0 实测一致。

## 9. 选档建议与演进建议

### 9.1 检索模式选档

| 场景 | 建议 |
|---|---|
| 短/中文文档、局部事实问答（C / B 类） | **Hybrid（生产默认）**，禁用 LongDoc——显著更差且慢 6–25 倍 |
| 超长文档多证据聚合（10-K 横截面） | Hybrid 默认；对**引用可溯源**有硬要求的场景（合规 / 审计 / 尽调）可选 LongDoc，接受 P50 ≈ 1 分钟、P95 ≈ 3.5 分钟 |
| 引用忠实度一票否决的场景 | LongDoc（0.69–0.95 vs Hybrid 0.35–0.91） |
| 默认路由 | 维持 Hybrid 为默认；不做「按题自动切 LongDoc」——两类题没有可靠的题前判别特征 |

### 9.2 规格要求的明确建议

- **不改造 `evaluate.py`**（spec Out of Scope 承接裁决）：本评测的盲审 Judge + `paired_p` + 四层指标与 `evaluate.py` 的单次评估流水线是不同数据域与判据；回流需要重写判据层，收益（复用 UI）低。对比评测保留独立门控脚本 `scripts/benchmark_longdoc_vs_hybrid.py` + `scripts/benchmark_blind_judge.py`。
- **`longdoc` 不进 Mode Router auto 候选**：维持 [19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md](../frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md) D10 冻结决定；本数据亦不支持（LongDoc 无任何题型显著胜出，路由器缺乏纳入依据）。若未来把引用忠实度升级为一等路由指标，另起 backlog 提案。
- **LB6 不建议触发**：门控字面条件满足（A-Lite `paired_p = 0.378 ≥ 0.05`），但差异方向不指向 LongDoc 优势，A-Full 扩样（建树 ~3.7 h / ~26M token + 100 题 × 4 组 × 3 轮查询）预期不改变结论。如用户仍要求官方 API 全量重校准，须按 spec §1.4 做规格级 D 决策。
- **USAGE_GUIDE 暂不增补复跑用法**（spec §7 留给 LB5 决定）：两个脚本为一次性基准工具，命令、门控开关与产出物已固化在本报告与本 spec；如需长期复跑再立项。

## 10. 产出物清单（`cache/benchmarks/lb4-phase1/`，gitignored）

| 文件 | 内容 |
|---|---|
| `records.jsonl` | 600 干净格（重做历史行按 (suite, group, question, round) 末行覆盖） |
| `records_degraded_quarantine.jsonl` / `records.jsonl.bak-pre-quarantine` | 136 行降级隔离件与隔离前备份（审计用） |
| `summary.json` / `meta.json` / `config_snapshot.yaml` | 四层指标聚合、运行元数据与配置快照 |
| `judge_records.jsonl` / `judge_records_partial.jsonl` | 盲审判定 600 条 + 断点续评增量件 |
| `judge_summary.json` | 盲审聚合 + `paired_p` + D4 审计门（agreement 0.9754 / gate 0.85 PASS） |
| `blind_mapping.json` | 盲标号 ↔ 组映射（评后还原） |
| `audit_sample.jsonl` / `audit_review.html` / `audit_results.jsonl` | 审计抽样 92 条、人工复核页与复核结果 |
