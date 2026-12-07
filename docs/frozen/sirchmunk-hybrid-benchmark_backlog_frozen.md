# Sirchmunk（Agentic FAST / DEEP）与 Hybrid Search 生产对比评测提案（sirchmunk-hybrid-benchmark）

> **状态**：**已立项并收口冻结**（2026-12-04 立项，2026-12-06 冻结）——以提案存档方式立项为 [SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（SB 系列，SB0–SB5、SB8 已交付；SB6/SB7 门控未触发移入 [followups 台账](../backlog/sirchmunk-hybrid-benchmark-followups_backlog.md)，结论见 [归档报告](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)）。规格对本文多处事实与设计作了更正（勘误清单见规格 §1.3），本文正文保留作决策依据（提案存档，只读），细节以规格为准。
>
> 起源：会话调研（2026-12-04，三路并行研究官方 [modelscope/sirchmunk/benchmarks](https://github.com/modelscope/sirchmunk/tree/main/benchmarks)、本项目 Sirchmunk 集成规格与既有测试、以及 Hybrid Search 生产链路与现有评估框架；非文件来源）。契约依据 [03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md)（S3 真实 A/B 延后记录 §7、HTTP sidecar 进程隔离红线 §4）、[05_SIRCHMUNK_EXTENSION_SPEC_frozen.md](../frozen/05_SIRCHMUNK_EXTENSION_SPEC_frozen.md)（SX0.4 基线与 SX5.3 流式线程泄漏）、[13_SIRCHMUNK_KNOWLEDGE_EVOLUTION_SPEC_frozen.md](../frozen/13_SIRCHMUNK_KNOWLEDGE_EVOLUTION_SPEC_frozen.md)（KE2 负结果与关闭默认）、[18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md](../frozen/18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md)（AC collection 定界）、[24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md](../frozen/24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md)（RMU 默认精排切换为 `BAAI/bge-reranker-v2-m3` 后的 Hybrid 新基线）、[01_DEV_SPEC_frozen.md](../frozen/01_DEV_SPEC_frozen.md)（§9.5 禁止在评估集调参纪律）。
>
> **状态：草案（会话调研整理，2026-12-04，待人工裁决）**。三问为初答；立项与否、测试套分期（Phase 1 核心集 vs HotpotQA 外部锚点）、Judge 模型选型与系列前缀（建议 SB，已占用前缀见 [MOC 文档谱系](../MOC.md#文档谱系)）由用户裁决；推进按 [README 约定](../backlog/README.md)（默认单文件晋升为规格）。
>
> 关联：[mode-router-followups_backlog.md](../backlog/mode-router-followups_backlog.md)（#1 延后的 `auto` vs 手动三档质量/延迟/成本对比记表）、[agentic-third-route-chat-webui_backlog.md](../backlog/agentic-third-route-chat-webui_backlog.md)（AT 系列负责第三路接入 Chat/MCP 与 `fallback` 阈值校准，本提案不重复接线，按需复用其标定阈值做第三路对照）、[LONGDOC_HYBRID_BENCHMARK_SPEC.md](26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md)（同日姊妹提案 LB，2026-12-04 已立项为规格：评测 LongDoc vs Hybrid，双方可在立项阶段统一双层指标口径与统计检验模块）、[sirchmunk-extension-followups_backlog.md](../backlog/sirchmunk-extension-followups_backlog.md)（SX5.3 线程泄漏与上游已知局限）、[SIRCHMUNK_CAPABILITY_GAP_ANALYSIS.md](../analysis/SIRCHMUNK_CAPABILITY_GAP_ANALYSIS.md)、[FUTURE_OPTIMIZATION_ROADMAP.md](../reference/FUTURE_OPTIMIZATION_ROADMAP.md)（第 10 章决策原则）。

---

## 1. 已核实的现状（调研证据）

### 1.1 官方 `modelscope/sirchmunk/benchmarks` 实证

仓库 `main` 分支包含 124 个条目，是面向 LENS 论文（arXiv `2608.16185`）的 ResearchOps 实验框架（入口 `run_benchmark.py`，通过 Gates 0–5 区分探索与冻结实验），但 `benchmarks/framework/registry.py` 实际注册的 6 个 benchmark 实质为「**1 个完整 QA 套件 + 5 个 P0 单样本探针**」：

| 类别 | 名称 | 实证内容与定位 |
|------|------|----------------|
| **完整端到端 QA** | `hotpotqa` | 唯一真实评测集，基于 HotpotQA `fullwiki` validation（7,405 题）+ 英文维基百科原始摘要分片（15,517 shards），衍生 5 类实验：静态全库（`main`，分层冻结 `n=500`）、动态增长语料（`dynamic`，嵌套 `G_125 ⊂ G_250 ⊂ G_500` 与 `D_125 ⊂ D_250 ⊂ D_500`）、过期索引对照（`--stale-index-arm`）、生命周期与扩展性（`assets`/`scaling`/`update-readiness`）、LENS 消融（`lens_full` / `lens_no_prior` / `lens_no_seq` / `lens_no_reuse`）。 |
| **P0 机制探针** | `setup_cost`、`freshness`、`storage_overhead`、`source_fidelity`、`warm_reuse` | 均为 6 行 `MechanismProbeAdapter` 子类，每次仅跑 1 条合成样本（0 LLM 调用、0 token）：子串扫描测新鲜度/溯源、统计磁盘占比测存储开销，`warm_reuse` 直接返回占位 `0.0`，无统计意义。 |

- **高价值可移植方法论**：
  1. **Dynamic Growing Corpus + Stale-Index Arm（`G_n/D_n`）**：直接量化「文档新增/修改但未重摄取时，传统索引召回跌落 vs 无索引检索零延迟命中」的结构性差异。
  2. **Closed-Book 记忆底线 + 证据有据性（`answer_source_grounded`）**：剥离 LLM 参数记忆干扰（官方实测 HotpotQA `G_500` 上 `ClosedBook` 闭卷 EM 高达 `0.355`，`ReAct` 在零命中支撑文档的 160 题中仍靠背题答对 106 题）。
  3. **分层抽样 + 统计显著性**：按题型分层抽样控制比例漂移 ≤0.7pp；内置 1000 次 Bootstrap 95% CI、配对 Bootstrap 差值 CI、配对 McNemar 检验（Bonferroni/Holm 校正）与 Cohen's h。
  4. **确定性指标优先 + 校准 LLM-Judge**：官方冻结协议以 `official_em` / `normalized_em` / `official_f1` 与 `supporting_fact_title_recall` / `evidence_recall_sentence_level` 为主；可选 LLM Judge 采用版本化 prompt（`criteria-v2`）、置信度阈值 ≥0.65、异常标 `indeterminate` 而非误算 0 分，并配套按系统拆分的 Cohen's kappa 校准。
  5. **生命周期总成本曲线**：将 `setup_seconds` / `index_build_seconds` / `storage_bytes` 与不同查询量 `Q ∈ {1, 10, 100, 1000}` 下的查询开销纳入同一总成本口径。
- **不可直接照搬的原因**：
  1. **违反进程隔离红线**：官方 harness 在进程内直接 `import sirchmunk` 构造 `AgenticSearch` 并 monkey-patch 做消融；Switchyard 严禁主 venv `import sirchmunk`（`scripts/check_redlines.py` 红线），一切调用必须经 HTTP sidecar。
  2. **内置 `hybrid_rag` 基线失真**：其 `HybridRAGBaseline` 默认 `dense_backend="hash"`（256 维确定性哈希向量，非神经向量模型）且默认上限 `max_files=5000`、`max_chunks=80000`，远弱于 Switchyard 当前生产级 `Hybrid + Rerank`（`qwen3-embedding-8b` + BM25 + `BAAI/bge-reranker-v2-m3`）。
  3. **单一英文纯文本语料**：无中文、跨语、PDF/表格/DOCX/代码库评测；正式协议只跑 `DEEP` 且关闭拒答（`NoAbstentionAnswerPolicy`），不覆盖 `FAST` 与负样本拒答。
  4. **全量运行成本极高**：官方实测 `G_125_D_125` 上 `react` 单题均值 75.2s / 32.2K tokens，串行跑完全部动态槽位需 36.6 小时；且论文最终结果表位于仓库之外。

### 1.2 本项目 Sirchmunk（`FAST` / `DEEP`）既有测试与实验现状

- **自动化离线测试与冒烟均不测精召质量**：
  - 34 个离线单测文件（502 用例）+ 3 个集成测试文件（64 用例）全部通过 mock/stub 验证协议契约、PathGuard、Collection 定界、3 路 RRF 与去重扩展、Mode Router 与 sidecar 启停。
  - 3 个门控 E2E（`test_agentic_mcp.py`、`test_chat_agentic_real_integration.py`、`test_mode_router_real_integration.py`）仅做连通性与结构冒烟，无精确度、召回率或延迟阈值断言；`QA_TEST_PLAN.md` 中 Agentic 测试用例数为 0。
- **已有实证实验全部局限在仓库自身 10 道题**：
  - G0（vs 裸 `rg`）、SX0.4（10 题 × 3 轮冷基线）、SX3.2（编译退化）、SX4.2（复用与过期）、SX5.3（SSE 每次泄漏 +10 OS 线程）、KE2（演化成对实验负结果）全部跑在 Switchyard 自身 `.py`/`.md` 语料的 10 道题（`golden_questions.json` 6 题 + `golden_questions_docs.json` 4 题）上。
  - SX0.4 暴露关键风险：`FAST` 仅 13/30（43.3%，多跳 0/6，中位 3.5–11.5s，16–41K tok/题），`DEEP` 为 23/30（76.7%，多跳 3/6，中位 5.7–19.2s，12–95K+ tok/题），且**单轮波动高达 ±5/30（~17pp）**，小样本单轮不具统计说服力。
- **头对头对比与多格式数据长期空白**：
  - `03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md` §7 明确记录 S3 真实「Hybrid vs Agentic vs Hybrid+Agentic」A/B 从未执行。
  - `mode-router-followups_backlog.md` #1 记录的 `auto` vs 手动三档对比记表同样未执行。
  - 零中文/跨语文档、零 PDF/表格/DOCX 知识库、零负样本拒答率、零并发与规模扩展压测数据。

### 1.3 现有评估框架（`EvalRunner` / `scripts/evaluate.py`）的 4 个口径缺口

1. **绕过生产 `Reranker`**：`EvalRunner`（`src/observability/evaluation/eval_runner.py:135`）与 `scripts/evaluate.py:377` 均直接构造裸 `HybridSearch`，未串联生产默认精排 `BAAI/bge-reranker-v2-m3`（RMU0 实测中文 MRR 0.962 vs RRF 0.763），会系统性低估 Hybrid。
2. **模式参数与指标列不对等**：`scripts/evaluate.py` 的 `hybrid` 分支不输出 `source_hit_rate` / `source_mrr` / 延迟 / token；`AgenticRouteAdapter.retrieve()`（`src/libs/agentic_search/adapter.py:114`）硬编码 `mode="FAST"`，无法在评估脚本中直接对比 `FAST` 与 `DEEP`。
3. **指标覆盖不全且 `RagasEvaluator` 空转**：`CustomEvaluator` 仅算 `hit_rate`、`mrr`、`hit_at_k`（实为 Recall@K），且仅按 `expected_chunk_ids` 精确匹配（对 `agentic:{sha1}` 恒为 0）；缺 `Precision@K`、`NDCG@K`、多跳全部支撑文档召回、证据片段覆盖率；`EvalRunner` 不传 `answer`/`contexts`，导致 `RagasEvaluator` 恒抛 `ValueError` 被静默隔离。
4. **已知遥测陷阱需在评测脚本中显式核查**：`DEEP` 的上游 `_try_direct_doc_analysis` 快捷路径会错报 `llm_call_count=0` / `total_llm_tokens=0` / `zero_llm_path=true` 且仅返回根路径证据（SX0.4 Q6 实录），统计成本与引用准确度时必须单独标出。

### 1.4 公平对比的 4 项结构性不对等

| 维度 | Hybrid Search（当前生产配置） | Sirchmunk `FAST` / `DEEP`（HTTP Sidecar） | 公平对比的处理要求 |
|------|-------------------------------|-------------------------------------------|---------------------|
| **输出形态** | 仅返回排序 `list[RetrievalResult]`（0 检索 LLM token），Chat 需再经 `AnswerGenerator` 合成答案 | 原生返回预合成 `answer` + `evidences` + `source_files` + `telemetry`（Chat 直通，不经 `AnswerGenerator`） | 拆为两层：**L1 检索证据层**对比排序与召回；**L2 端到端问答层**为 Hybrid 接入同一生成模型的 `AnswerGenerator` 后同口径评答案与总耗时/总 token。 |
| **ID 与定位粒度** | 固定 ~1,000 字 chunk（`{doc_id}_{idx}_{hash}`），`top_k_final=10`，单文件可出多个 chunk | `FAST` 挑单文件 ≤40k 字符、`DEEP` 最多 `top_k_files=5` 文件的可变长字符片段（`agentic:{sha1}`，无页/行号） | 统一映射到**相对 `source_path`**（避免 `basename` 碰撞，Hybrid 按首次出现顺序去重）+ **目标证据锚点/关键句覆盖**；显式记录 Agentic 来源口径（`evidences` vs `evidences ∪ source_files`）。 |
| **语料可见范围** | 仅覆盖 Chroma + BM25 已摄取文档（按 `collection` 过滤） | 扫描磁盘 `allowed_roots` 或 `CollectionPathResolver` 定界文件集 | 严格在**同一冻结文件快照**上执行（双边文件集 100% 重合），并过滤可能触发 Sirchmunk 问候短路的极短查询。 |
| **延迟与成本构成** | 前期入库（Parse/OCR/Embed/写入）+ 在线查询（Embedding API + 本地 Chroma/BM25 + 本地 Cross-Encoder 冷/热）+ 生成 LLM | 0 建库索引 + 在线多轮 HTTP/文件扫描（`rg`/`rga`）+ 多轮 LLM 调用（`FAST` ~2 次 / `DEEP` 4–10 次） | 同时报告**冷/热在线分阶段延迟（P50/P95/P99）**、**LLM calls & tokens**（标注 DocQA 0-token 异常），以及**含建库成本的生命周期总成本曲线 $T(Q)$**。 |

---

## 2. 决策三问（初答）

1. **解决了哪个已经观察到的问题？**——是：Switchyard 已经交付了 `Hybrid + bge-reranker-v2-m3` 与 `Sirchmunk FAST / DEEP` 两条检索体系，但 S3 规划的真实头对头 A/B 与 MR5 的三档对比记表均未执行，仓库里至今没有任何真实知识库上的量化对照数据能回答「Sirchmunk `FAST`/`DEEP` 相比传统 Hybrid Search，在精确度、召回率、多跳问答准确率、数据新鲜度与延迟/token 成本上各自差多少、适用边界在哪」。
2. **是否有更简单、改动更小的方案？**——有，且已采纳为本提案的分期策略：**不先大改 `src/` 核心检索代码、Web UI Evaluation 页面或 `EvalRunner`**，而是沿用项目 `RMU0` / `KE2` / `PI0` 先例，先编写独立门控对比运行器（`scripts/benchmark_sirchmunk_vs_hybrid.py`）直接装配生产 `QueryService`（含 Reranker）+ `AnswerGenerator` 与 `SirchmunkHttpBackend`（严格经 HTTP Sidecar，守住零 `import sirchmunk` 红线），优先跑完中英多格式静态对照（Suite A）与性能/新鲜度实测（Suite C/D）；拿到具备统计显著性的结论后，再决定是否触发 HotpotQA 外部锚点（Suite B）以及是否将多模式评测指标回流进 `scripts/evaluate.py`。
3. **如何通过测试、指标或用户流程确认它确实有效？**——
   - **测试**：评测运行器的全部核心逻辑（相对路径与证据锚点对齐、Doc Precision@K / Recall@K / MRR / NDCG@K / All-Supporting Recall / Evidence Coverage、Bootstrap 95% CI、配对 McNemar 检验、盲审去标识化、生命周期成本拟合）均配备零网络、fake 注入的离线确定性单测并纳入 `pytest tests`；`scripts/check_redlines.py` 保持 0 违规。
   - **指标**：产出一份覆盖四类维度（检索精确度/召回率/排序、端到端问答准确度与忠实度含 Closed-Book 净增益、动态新鲜度与生命周期盈亏平衡查询量 $Q^*$、冷热延迟 P50/P95/P99 与 token/规模/并发边界）并带显著性检验的实测报告。
   - **用户流程**：所有被测链路均经生产真实接口（`QueryService`、`SirchmunkHttpBackend` HTTP Sidecar、`AnswerGenerator`），结论直接用于回填 `USAGE_GUIDE` 选档建议、验证 `Auto Mode Router` 定档合理性，并为 [agentic-third-route-chat-webui_backlog.md](../backlog/agentic-third-route-chat-webui_backlog.md) 的第三路收益评估提供基线。

---

## 3. 范围

### In Scope（建议任务，编号用新前缀 SB）

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| SB0 | 冻结语料快照与 Suite A 分层题库构建：基于多格式文档（`.md`/`.pdf`/`.docx`/`.xlsx`/`.py`，30–60 篇，覆盖中英文与表格/代码/长文档）生成不可变快照，构建 60–90 道 6 桶分层题库（`exact_identifier` / `semantic_paraphrase` / `cross_lingual` / `multihop_cross_doc` / `long_doc_table_locate` / `unanswerable_negative`），每题标注 `expected_sources`、`evidence_anchors`、`reference_answer`；另构造 Suite C 动态变更集 `D0 → D1`（新增 10 篇 + 修改 5 篇 + 20 道 `ΔQ`） | 题库 schema 校验通过且与 `tests/fixtures/golden_test_set.json` 严格隔离（遵守 DEV_SPEC §9.5）；双边语料一致性校验脚本断言 Chroma/BM25 集合与 Sirchmunk `paths` 物理文件集 100% 重合；私人语料/临时快照落 gitignored `cache/benchmarks/` | 待裁决 |
| SB1 | 独立门控对比运行器 `scripts/benchmark_sirchmunk_vs_hybrid.py` + 离线单测：直接调用生产 `QueryService`（`Hybrid-NoRerank` 与 `Hybrid-Rerank`）+ `AnswerGenerator`、`SirchmunkHttpBackend`（支持显式 `FAST` / `DEEP`）、以及 `Closed-Book` 基线；实现 L1 检索指标（Doc Precision@K / Recall@K / MRR / NDCG@5 / All-Supporting Recall / Evidence Anchor Coverage）、L2 答案指标（Normalized EM/F1、负样本拒答率、盲审 Judge 导出/打分含 `indeterminate` 隔离）、统计检验（Bootstrap 95% CI + 配对 McNemar）与遥测采集（分阶段耗时、tokens、DocQA 0-token 异常标记）；环境变量 `RAG_BENCHMARK_LIVE=1` + `RAG_AGENTIC_INTEGRATION=1` 门控 | 离线单测（fake 注入）全绿纳入 `pytest tests`；`scripts/check_redlines.py` 0 违规（主 venv 零 `import sirchmunk`）；输出结构化 JSONL 与汇总 Markdown 至 `cache/benchmarks/<run_id>/` | 待裁决 |
| SB2 | Phase 1 核心实测执行（Suite A + Suite D）：在生产模型配置下跑完 Suite A（Hybrid 1 轮精度 + 3 轮冷热性能；Sirchmunk `FAST`/`DEEP` 各 3 轮冷态关闭复用）与 Suite D（10 / 50 / 200 文件纯文本 vs PDF 规模梯度、并发 1/2/4 排队延迟、`DEEP` `timeout_s=30/60/90` 超时与孤儿 token 观察、可选小样本 Pareto 参数扫描） | 60–90 题全对照组实测完成，L1/L2 指标 + Bootstrap 95% CI + McNemar p 值全部有数；人工抽检 ≥15% 盲审样本核算 Judge 一致性（Cohen's kappa）；Suite D 分位数延迟、规模斜率与并发吞吐数据完整落盘 | 待裁决 |
| SB3 | Phase 2 动态新鲜度与生命周期总成本实测（Suite C）：执行 `D0 → D1` Stale-Index Arm（`Hybrid-Stale` vs `Hybrid-Reindexed` vs `Sirchmunk FAST/DEEP` 在 `ΔQ` 上对比），并采集建库耗时/Embedding token/磁盘占用，拟合不同查询量 $Q \in \{1, 10, 50, 100, 500, 1000\}$ 的总耗时与总费用曲线，求出盈亏平衡查询量 $Q^*$ | 产出 Stale-Index 召回跌落幅、增量重摄取恢复耗时、索引存储倍率（`index_bytes / raw_bytes`）与 $Q^*$ 实测曲线 | 待裁决 |
| SB4 | （门控）Phase 3 外部公开多跳锚点（Suite B：HotpotQA 精简分层集 `n=50–125`，复用官方 `dev_g125aligned_sample_ids.json` 与 `D_125` 语料，替换为 Switchyard 生产 `Hybrid+Rerank` 与 HTTP Sidecar `FAST`/`DEEP`）+ 可选联动臂（复用 AT 校准阈值跑 `Hybrid+Agentic` 与 `Auto Mode Router`） | 仅在用户明确批准外部数据集准备与额外 API token 预算后触发；输出与官方同口径的 `official_em` / `official_f1` / `supporting_fact_title_recall` / `answer_source_grounded` 与 McNemar 检验 | 门控未触发 |
| SB5 | 结论归档与后续演进裁决：在 `docs/analysis/sirchmunk-vs-hybrid-benchmark.md` 沉淀最终对比分析报告（按 6 类题型的精召/问答差异矩阵、延迟与 TCO 曲线、已知局限归因、各场景选档建议），同步更新 `docs/MOC.md`；明确是否将多模式双层评估回流进 `scripts/evaluate.py` 以及是否关闭 [mode-router-followups_backlog.md](../backlog/mode-router-followups_backlog.md) #1 | 分析文档落盘（仅含聚合指标与脱敏案例）、`tests/unit/test_docs_links.py` 全绿；若需改造 `scripts/evaluate.py` 或调整默认配置，另按 backlog 流程拆出独立提案 | 待裁决 |

### Out of Scope

- **不直接引入或运行 `modelscope/sirchmunk/benchmarks/` 主框架代码**（其进程内 `import sirchmunk` 违反 Switchyard sidecar 隔离红线，且内置 `hash` 向量 baseline 与 5 个 P0 单样本 stub 不具生产对比价值）。
- **不将 HotpotQA / enwiki 原始数据或私有文档提交进 git**（所有外部/本地评测语料与逐题日志均落 gitignored `cache/benchmarks/`）。
- **不在本提案修改 `src/` 检索算法、`config/settings.yaml` 默认值或把第三路接入 Chat/MCP**（避免「边测边调参」污染基线；第三路 Chat/MCP 接线与 `fallback` 阈值校准归属 [agentic-third-route-chat-webui_backlog.md](../backlog/agentic-third-route-chat-webui_backlog.md)）。
- **不将真实模型/真实 sidecar 评测加入默认离线 `pytest tests` CI**（CI 保持 100% 离线确定性，实测严格受环境变量门控）。
- **不重跑已收口负结果的 Sirchmunk 知识编译（SX3.2）与知识演化（KE2）实验**（复用与演化在对比实验中保持默认关闭，聚焦冷态检索真实能力）。

---

## 4. 评测方案设计细则

### 4.1 四套互补测试集（Suite A–D）

| 测试套 | 来源与借鉴关系 | 规模与构成 | 核心验证问题 |
|--------|----------------|------------|--------------|
| **Suite A：静态核心精召与问答质量对照** | 自建（借鉴官方分层抽样 + Closed-Book + Groundedness + McNemar） | 30–60 篇中英多格式文档（MD/PDF/DOCX/XLSX/PY）+ 60–90 题（6 桶均分：`exact_identifier`、`semantic_paraphrase`、`cross_lingual`、`multihop_cross_doc`、`long_doc_table_locate`、`unanswerable_negative`） | 证明 `Hybrid+Rerank`、`FAST`、`DEEP` 在精确度、召回率、排序质量、多跳完整性、端到端准确度与负样本拒答上的逐桶差异。 |
| **Suite B（门控）：公开多跳外部锚点** | 移植自官方 `hotpotqa`（复用 `dev_g125aligned_sample_ids.json` 与 `D_125` 语料） | 50–125 道英文多跳桥接/对比题；替换官方 `hash` baseline 为 Switchyard 生产 `Hybrid+Rerank` 与 HTTP Sidecar `FAST`/`DEEP` | 提供可复现的外部公开基准，检验跨文档多跳推理下 `DEEP` 相对生产级 `Hybrid+Rerank` 的净优势。 |
| **Suite C：动态语料新鲜度与生命周期 TCO** | 移植自官方 `dynamic` + `stale-index-arm` + `setup_cost` + `storage_overhead` | 阶段增量 `D0 → D1`（新增 10 篇 + 修改 5 篇）+ 20 道增量题 `ΔQ`；另测建库耗时/token/磁盘并拟合 $Q \in [1, 1000]$ 曲线 | 量化 Hybrid 过期索引召回跌落 vs Sirchmunk 零延迟感知变更，并算出总成本盈亏平衡查询量 $Q^*$。 |
| **Suite D：性能、成本与可扩展性压测** | Switchyard 工程专属（官方未覆盖 HTTP sidecar / PDF `rga` / 并发边界） | 10 / 50 / 200 文件（纯文本组 vs PDF/DOCX 组）、冷/热态、并发 1/2/4 路、`DEEP` 超时梯度 `30/60/90s`、可选参数 Pareto 扫描 | 证明两者在延迟分位（P50/P95/P99）、Token 成本、文件规模斜率、并发排队与超时断连风险上的性能边界。 |

> 与第三路校准的衔接：若 [agentic-third-route-chat-webui_backlog.md](../backlog/agentic-third-route-chat-webui_backlog.md)（AT）同步推进，可在 SB4/AT4 直接挂载 AT 标定的 `fallback` 阈值作为附加对照臂，量化「Hybrid 失败题的坏例挽救率（Rescue Rate）与误触发开销」，避免两份提案重复建设测试集。

### 4.2 控制变量实验组

端到端问答层统一使用同一生成模型与 prompt 预算（与生产 `config/settings.yaml` 一致）：

1. **`Closed-Book`（记忆底线）**：无检索直接问答，用于计算各检索模式的净增益 `ΔAcc`。
2. **`Hybrid-NoRerank`（双路消融）**：`Dense(qwen3-embedding-8b, top20) + BM25(top20) → RRF(k=60, top10)` + `AnswerGenerator`。
3. **`Hybrid-Prod`（生产主基线）**：`Hybrid-NoRerank → CrossEncoder(BAAI/bge-reranker-v2-m3, top_m=10, max_length=1024)` + `AnswerGenerator`。
4. **`Sirchmunk-FAST`（HTTP Sidecar）**：`SirchmunkHttpBackend(mode="FAST")`，复用关闭，单文件 ≤40k 字符上限。
5. **`Sirchmunk-DEEP`（HTTP Sidecar）**：`SirchmunkHttpBackend(mode="DEEP", allow_deep=True)`，复用关闭，开启完整 telemetry 采集。
6. **`Hybrid+Agentic` / `Auto`（可选扩展臂）**：按需对照 `Hybrid + Agentic` 第三路与 `Auto Mode Router`（回填 MR5 遗留对比表）。

### 4.3 统一指标体系

| 维度 | 核心指标 | 统一计算口径 |
|------|----------|--------------|
| **L1 检索精确度与排序** | `Doc Precision@K`（K=1, 3, 5）、`MRR`、`NDCG@5` | 按相对 `source_path` 去重排序序列计算；明确区分 Agentic `evidences` 与 `evidences ∪ source_files` 两种口径。 |
| **L1 检索召回与证据完整度** | `Doc Recall@K`（K=3, 5, 10）、`All-Supporting Recall`、`Evidence Anchor Coverage` | `All-Supporting Recall` 要求多跳题全部目标文档同时命中；`Evidence Anchor Coverage` 检查返回 snippet 是否真实包含目标事实锚点（捕获 `DEEP` 答对但引用根路径/错路径缺陷）。 |
| **L2 端到端问答质量** | `Normalized EM/F1`、`Calibrated Judge Accuracy`、`ΔAcc vs Closed-Book`、`Grounded Accuracy`、`Ragas Faithfulness`、`Abstention Rate` | 确定性规范化匹配优先；盲审 LLM Judge 仅作语义等价与忠实度裁判（置信度 ≥0.65，异常标 `indeterminate`）；负样本桶单独计拒答准确率与误引用率。 |
| **统计显著性** | `Bootstrap 95% CI`、配对 `McNemar p`（Holm 校正） | 非确定性 Sirchmunk 模式在 Suite A 至少 3 轮冷态，消除 ±17pp 随机波动误判。 |
| **性能、资源与生命周期** | 分阶段延迟 `P50 / P95 / P99`（冷/热）、`avg_tokens`、`avg_llm_calls`、DocQA 0-token 异常率、超时率、并发排队延迟、Stale-Index `ΔRecall`、建库耗时/存储倍率、盈亏平衡点 $Q^*$ | Hybrid 从 `TraceContext` 拆解各阶段耗时（含 MPS/CPU Rerank）；Sirchmunk 记录 HTTP 往返总耗时与 sidecar telemetry；以 `time.perf_counter()` 计时并规避系统休眠漂移。 |

### 4.4 预期可量化证明的差异假设

- **语义/中文/跨语精确度**：`Hybrid-Prod` 凭借多语稠密向量与 `bge-reranker-v2-m3`，在 `semantic_paraphrase`、`cross_lingual` 桶的 `Precision@K` / `MRR` 预期显著高于依赖 `rg` 关键词的 `FAST`，且轮间方差接近零。
- **跨文档多跳召回**：`Sirchmunk-DEEP` 在 `multihop_cross_doc` 与 HotpotQA 桥接题上的 `All-Supporting Recall` 与 `Grounded Accuracy` 有望领先单轮 Top-K Hybrid，但 `FAST` 受单文件策略限制在多跳题预期明显落后。
- **数据新鲜度与总成本拐点**：语料增量变更后未重摄取时，`Hybrid-Stale` 召回跌落明显而 Sirchmunk 零延迟命中；低频查询（$Q < Q^*$）Sirchmunk 免建库更有优势，高频查询（$Q > Q^*$）Hybrid 摊薄建库成本后全面胜出。
- **在线延迟与并发边界**：热态在线延迟预期相差 1–2 个数量级（Hybrid 检索 0 检索 LLM token vs `FAST` 16–41K tok / `DEEP` 12–95K+ tok），且在多 PDF（`rga` 实时抽取）与并发请求下，Sirchmunk 延迟爬升斜率与超时风险显著高于 Hybrid。

---

## 5. 测试方案

- **离线确定性单测（纳入 `pytest tests`）**：
  - 覆盖相对路径归一与去重排序、L1 检索指标（Precision@K / Recall@K / MRR / NDCG@5 / All-Supporting Recall / Evidence Anchor Coverage）、L2 答案规范化匹配与拒答判定、盲审去标识化与还原、`indeterminate` 隔离、Bootstrap CI 与配对 McNemar 检验、生命周期 $Q^*$ 拟合，以及 `benchmark_sirchmunk_vs_hybrid.py` 编排主流程（全部注入 fake `QueryService` / `SirchmunkHttpBackend` / `AnswerGenerator` / Judge）。
  - 零网络、零真实模型、零外部语料依赖；遵守 `scripts/check_redlines.py`（主 venv 零 `import sirchmunk`）。
- **门控真实验证（`RAG_BENCHMARK_LIVE=1` + `RAG_AGENTIC_INTEGRATION=1`）**：
  - 需本机已启动 Sirchmunk sidecar（`.venv-sirchmunk`，`127.0.0.1:8584` + Bearer，复用与演化保持关闭）并配置有效 LLM/Embedding 密钥；所有原始响应、telemetry 与逐题日志落 gitignored `cache/benchmarks/<run_id>/`。
- **既有测试语义（不得破坏）**：
  - `tests/unit/test_agentic_*.py`、`tests/unit/test_hybrid_agentic_route.py`、`tests/unit/test_evaluate_modes.py`、`tests/unit/test_eval*.py`、`tests/unit/test_check_redlines.py`、`tests/unit/test_docs_links.py` 保持零回归；`tests/fixtures/golden_test_set.json` 保持原样不改动。

---

## 6. 隐私与许可证注记

- **私有语料与外发边界**：运行门控实测会将评测语料经 HTTP sidecar 与 `AnswerGenerator` 外发至配置的 LLM/Embedding 端点（与生产 Agentic/Chat 外发边界一致）；若 Suite A 包含本机非公开文档，原始文档片段、逐题 prompt/回答与个人路径只落 gitignored `cache/benchmarks/`，归档进 `docs/analysis/` 的报告遵循 RMU0 隐私先例——仅保留聚合指标、分布统计与脱敏误差摘要。
- **外部数据集边界**：Suite B（门控）所用的 HotpotQA（CC BY-SA 4.0）与 enwiki 摘要分片体量较大，不提交进 Switchyard 仓库，仅由脚本读取本机 `cache/benchmarks/` 路径并记录文件清单与抽样校验和。

---

## 7. 流转记录

- 2026-12-04：基于三路并行调研结果（官方 `modelscope/sirchmunk/benchmarks` 拆解、本项目 Sirchmunk 规格与既有测试盘点、Hybrid Search 生产链路与现有评估框架盘点）整理成候选提案草案，待用户裁决是否立项、是否先执行 Phase 1（Suite A + C + D）以及是否与姊妹规格 [LONGDOC_HYBRID_BENCHMARK_SPEC.md](26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md) 共享评测底座。
